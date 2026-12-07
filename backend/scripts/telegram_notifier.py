#!/usr/bin/env python3
"""Task 4: forward committed Task 3 detections to Telegram.

Python 3.10+; standard library only. Run one instance per destination.
Configure once with --configure, then run without arguments.
The first successful poll establishes a baseline (no historical alerts).
"""

import argparse
import getpass
import json
import logging
import math
import os
import ssl
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import (HTTPRedirectHandler, HTTPSHandler, Request,
                            build_opener)

APP_DIR = Path.home() / ".config" / "drone-notification"
CONFIG_FILE = APP_DIR / "config.json"
STATE_FILE = APP_DIR / "checkpoint.json"
POLL_SECONDS = 5
PAGE_SIZE = 200
LOG = logging.getLogger("drone-notification")


class ApiError(Exception):
    def __init__(self, service, status, retry_after=0):
        super().__init__(f"{service}: HTTP {status}")
        self.status = status
        self.retry_after = retry_after


class ProtocolError(Exception):
    pass


class LocalError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never forward a bearer token or Telegram token to a redirect target.
        return None


def make_opener():
    # Use the system CA store; support the existing Intel Homebrew CA bundle
    # if macOS Python's default CA file is missing. Never disable verification.
    paths = ssl.get_default_verify_paths()
    fallback = Path("/usr/local/etc/ca-certificates/cert.pem")
    if (sys.platform == "darwin" and paths.cafile is None
            and not os.getenv("SSL_CERT_FILE") and fallback.is_file()):
        context = ssl.create_default_context(cafile=str(fallback))
    else:
        context = ssl.create_default_context()
    return build_opener(NoRedirect(), HTTPSHandler(context=context))


def private_write(path, data):
    """Atomically replace a private JSON file; do not log its contents."""
    tmp = None
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(path.parent, 0o700)
        fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=path.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), 0o600)
            json.dump(data, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        tmp = None
    except OSError:
        raise LocalError("Cannot write private configuration/checkpoint file") from None
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def private_read(path):
    try:
        with path.open(encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            raise ValueError
        return data
    except (OSError, ValueError):
        raise LocalError(f"Cannot read {path.name}") from None


def validate_url(value):
    value = value.strip().rstrip("/")
    try:
        parts = urlsplit(value)
        # Access the port to reject malformed port strings.
        _ = parts.port
    except ValueError:
        raise LocalError("Invalid backend URL") from None
    local = parts.hostname in {"localhost", "127.0.0.1", "::1"}
    if (not parts.hostname or parts.username is not None or parts.password is not None
            or parts.query or parts.fragment or any(c.isspace() for c in value)
            or not (parts.scheme == "https" or (parts.scheme == "http" and local))):
        raise LocalError("Use HTTPS for remote backend access; HTTP is allowed only on loopback")
    return value


def configure():
    url = validate_url(input("Backend base URL: "))
    api = getpass.getpass("Task 3 API token: ").strip()
    bot = getpass.getpass("Telegram bot token: ").strip()
    chat = input("Telegram chat ID: ").strip()
    if not api or not bot or not chat or any(c.isspace() for c in api + bot):
        raise LocalError("Missing or invalid credentials")
    if not bot.partition(":")[0].isdigit() or not bot.partition(":")[2] or any(
            c not in "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_-:"
            for c in bot):
        raise LocalError("Invalid Telegram bot token format")
    if not chat.lstrip("-").isdigit():
        raise LocalError("Use the numeric Telegram chat ID")
    private_write(CONFIG_FILE, {"backend_url": url, "api_token": api,
                                "bot_token": bot, "chat_id": chat})
    LOG.info("Configuration saved outside the repository: %s", CONFIG_FILE)


def read_json(opener, request, service):
    try:
        with opener.open(request, timeout=15) as response:
            result = json.load(response)
    except HTTPError as error:
        delay = 0
        if error.code == 429:
            try:
                delay = int(error.headers.get("Retry-After", "0"))
            except (TypeError, ValueError):
                pass
            if service == "Telegram":
                try:
                    body = json.loads(error.read())
                    delay = max(delay, int(body.get("parameters", {}).get("retry_after", 0)))
                except (ValueError, TypeError, AttributeError, OSError):
                    pass
        error.close()
        raise ApiError(service, error.code, max(0, delay)) from None
    except (URLError, TimeoutError, OSError, ValueError) as error:
        # Exception messages may contain URLs or secrets; log types only.
        reason = getattr(error, "reason", error)
        raise ProtocolError(f"{service}: {type(reason).__name__}") from None
    if not isinstance(result, dict):
        raise ProtocolError(f"{service}: expected a JSON object")
    return result


def row_id(row):
    if not isinstance(row, dict):
        raise ProtocolError("Backend: invalid detection row")
    value = row.get("id")
    if type(value) is not int or value <= 0:
        raise ProtocolError("Backend: expected a positive numeric detection id")
    return value


def get_page(opener, cfg, limit=PAGE_SIZE, before_id=None):
    params = {"limit": limit}
    if before_id is not None:
        params["before_id"] = before_id
    url = cfg["backend_url"] + "/api/v1/detections?" + urlencode(params)
    request = Request(url, headers={"Authorization": "Bearer " + cfg["api_token"],
                                    "Accept": "application/json"})
    page = read_json(opener, request, "Backend")
    if not isinstance(page.get("items"), list) or "next_before_id" not in page:
        raise ProtocolError("Backend: missing items or next_before_id")
    ids = [row_id(row) for row in page["items"]]
    if any(a <= b for a, b in zip(ids, ids[1:])):
        raise ProtocolError("Backend: detection IDs are not strictly descending")
    if before_id is not None and any(i >= before_id for i in ids):
        raise ProtocolError("Backend: pagination did not advance")
    return page


def new_detections(opener, cfg, last_id):
    """Read all pages up to the saved checkpoint; return oldest first."""
    rows = []
    before = None
    while True:
        page = get_page(opener, cfg, before_id=before)
        items = page["items"]
        rows.extend(row for row in items if row_id(row) > last_id)
        next_id = page["next_before_id"]
        if not items or row_id(items[-1]) <= last_id or next_id is None:
            break
        if (type(next_id) is not int or next_id <= 0
                or next_id != row_id(items[-1])
                or (before is not None and next_id >= before)):
            raise ProtocolError("Backend: invalid pagination cursor")
        before = next_id
    return sorted(rows, key=row_id)


def is_test_event(row):
    """Skip synthetic events generated by the existing evaluation scripts."""
    drone_id = str(row.get("drone_id") or "")
    sensor_id = str(row.get("sensor_id") or "")
    return (drone_id.startswith(("load-", "latency-"))
            or drone_id == "drone-load-test"
            or sensor_id in {"performance-test", "latency-test"})


def format_message(row):
    confidence = row.get("confidence")
    if (isinstance(confidence, (int, float)) and not isinstance(confidence, bool)
            and math.isfinite(confidence) and 0 <= confidence <= 1):
        confidence = f"{confidence:.1%}"
    else:
        confidence = "Unknown"

    def field(name):
        value = row.get(name)
        return str(value)[:300] if value is not None else "Unknown"

    return ("⚠️ Drone detected!\n\n"
            f"Detection ID: {row_id(row)}\n"
            f"Event ID: {field('event_id')}\n"
            f"Drone ID: {field('drone_id')}\n"
            f"Confidence: {confidence}\n"
            f"Status: {field('status')}\n"
            f"Sensor: {field('sensor_id')}\n"
            f"Detected at: {field('detected_at')}")


def send_telegram(opener, cfg, row):
    url = "https://api.telegram.org/bot" + cfg["bot_token"] + "/sendMessage"
    data = urlencode({"chat_id": cfg["chat_id"], "text": format_message(row)}).encode()
    result = read_json(opener, Request(url, data=data, method="POST"), "Telegram")
    if result.get("ok") is not True:
        raise ProtocolError("Telegram: sendMessage not confirmed")


def save_checkpoint(cfg, last_id):
    private_write(STATE_FILE, {"backend_url": cfg["backend_url"],
                               "chat_id": cfg["chat_id"], "last_id": last_id})


def load_checkpoint(cfg):
    if not STATE_FILE.exists():
        return None
    state = private_read(STATE_FILE)
    if (state.get("backend_url") != cfg["backend_url"]
            or state.get("chat_id") != cfg["chat_id"]):
        raise LocalError("Checkpoint belongs to a different backend/chat; review before reuse")
    last_id = state.get("last_id")
    if type(last_id) is not int or last_id < 0:
        raise LocalError("Invalid checkpoint; review before restarting")
    return last_id


def monitor(opener, cfg):
    last_id = load_checkpoint(cfg)
    delay = POLL_SECONDS
    LOG.info("Monitoring started; polling every %s seconds", POLL_SECONDS)
    while True:
        try:
            if last_id is None:
                items = get_page(opener, cfg, limit=1)["items"]
                initial_id = row_id(items[0]) if items else 0
                save_checkpoint(cfg, initial_id)
                last_id = initial_id
                LOG.info("Initial checkpoint %s; historical alerts skipped", last_id)
            else:
                for row in new_detections(opener, cfg, last_id):
                    event_id = row_id(row)
                    if is_test_event(row):
                        LOG.info("Skipped evaluation event; detection ID %s", event_id)
                    else:
                        send_telegram(opener, cfg, row)
                        LOG.info("Telegram notification sent; detection ID %s", event_id)
                    # Advance only after successful delivery or an intentional test skip.
                    save_checkpoint(cfg, event_id)
                    last_id = event_id
                    if not is_test_event(row):
                        time.sleep(1)
            delay = POLL_SECONDS
            time.sleep(POLL_SECONDS)
        except (ApiError, ProtocolError) as error:
            if isinstance(error, ApiError) and error.status in {400, 401, 403, 404}:
                # Avoid endless retry with bad credentials/endpoint/chat.
                raise LocalError(f"{error}; check configuration before restarting") from None
            retry = max(delay, getattr(error, "retry_after", 0))
            LOG.warning("%s; retrying in %s seconds", error, retry)
            time.sleep(retry)
            delay = min(delay * 2, 60)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--configure", action="store_true", help="save private credentials once")
    args = parser.parse_args()
    try:
        if args.configure:
            configure()
            return 0
        cfg = private_read(CONFIG_FILE)
        for key in ("backend_url", "api_token", "bot_token", "chat_id"):
            if not isinstance(cfg.get(key), str) or not cfg[key]:
                raise LocalError("Incomplete configuration; run with --configure")
        cfg["backend_url"] = validate_url(cfg["backend_url"])
        # Linux and macOS: prevent two instances from racing the checkpoint.
        import fcntl
        with (APP_DIR / "monitor.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise LocalError("Another monitoring instance is already running") from None
            monitor(make_opener(), cfg)
    except KeyboardInterrupt:
        LOG.info("Monitoring stopped")
        return 0
    except LocalError as error:
        LOG.error("%s", error)
        return 1
    except (OSError, ValueError) as error:
        LOG.error("Local failure: %s", type(error).__name__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
