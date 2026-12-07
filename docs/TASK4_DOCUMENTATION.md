# Task 4 – Monitoring, Fault Tolerance, and Evaluation

**Project:** Drone Detection Infrastructure  
**Status (7 December 2026):** Infrastructure monitoring implemented and partially validated. Local Telegram prototype tested; live application integration pending.

## 1. Goal

- Monitor cluster availability, CPU, RAM, temperature, storage and network traffic.
- Visualize system and application metrics and send Telegram alerts.
- Evaluate failure detection, recovery, backend throughput and latency.
- Identify single points of failure and document limitations.

## 2. Architecture and Tools

The cluster consists of one Raspberry Pi 4 master and eight Raspberry Pi 3 workers, connected via Ethernet. A separate Raspberry Pi 5 acts as the sensor node.

```text
9 Raspberry Pis → Node Exporter → Prometheus (master)
                                    ↓ Remote Write
                              Grafana Cloud → Telegram

Task 1/2 sensor and AI → Task 3 backend (MQTT, PostgreSQL, MinIO, FastAPI)
                           ├─ /metrics → Prometheus → Grafana Cloud
                           └─ REST API → Python notifier → Telegram
```

Prometheus scrapes the cluster every 15 seconds. The backend paths in the diagram represent the planned integration.

## 3. Implementation Status

| Component | Status |
|---|---|
| Node Exporter, Prometheus and Grafana Cloud Remote Write | Implemented; cluster metrics observed |
| System Monitoring dashboard | Implemented |
| Application Monitoring dashboard | Four panels configured; live data pending |
| Infrastructure alerting and Telegram | Configured; selected failure/recovery tests passed |
| Backend Offline Alert | Configured; live validation pending |
| Python detection notification | Local prototype send successful; deployment implementation prepared |
| Backend scraping, throughput and latency scripts | Prepared; live tests pending |
| Sensor and camera monitoring | Pending |

## 4. Monitoring and Alerting

The **System Monitoring** dashboard displays node availability, CPU and RAM utilization, temperature, network RX/TX and storage usage. Six infrastructure alerts are configured: NodeDown, MissingNodeData (fewer than nine node series), HighTemperature (>70 °C), HighCPUUsage (>90%), HighMemoryUsage (>85%) and LowDiskSpace (>85%). Not all alerts have been individually validated.

The **Application Monitoring** dashboard contains Total Drone Detections, Sensor Status, Backend Availability (`up{job="drone-backend"}`) and Backend Readiness (`drone_backend_ready{job="drone-backend"}`). The backend metrics require an authenticated scrape and Remote Write configuration. Missing data must not be interpreted as a healthy state. Detection history, confidence, tracking and media can be obtained through Task 3's API/dashboard; sensor and camera health metrics still need to be agreed.

A Python notifier has been prepared to poll `/api/v1/detections` with a Bearer token, handle pagination and persist a checkpoint after successful Telegram delivery. The local prototype successfully submitted a simulated detection (94% confidence) to Telegram on 7 December. A missing CA certificate path on macOS was resolved using an existing Homebrew CA bundle without disabling TLS verification. In-memory duplicate detection also passed. The new deployment script has not yet been validated against the live backend; select one canonical notifier before deployment and prevent synthetic load tests from generating production alerts. Credentials must remain outside Git.

## 5. Evaluation Results

### Infrastructure failure and recovery

| Scenario | Observed result |
|---|---|
| Worker 8 power interruption / recovery | 46 s / 61 s |
| Short network interruption / recovery | 23 s / 15 s |
| Extended network interruption / recovery | 85 s / 20 s |
| Extended network Telegram notification | 120 s after interruption |
| Worker 3 Node Exporter failure | 25 s; no Telegram notification observed |
| Prometheus service interruption | Missing node series after ~90 s; no Telegram notification within 300 s |

These are individual measurements, not guaranteed response times. Recovery times are measured from the recovery action. The Prometheus test is a service interruption, not a physical master failure.

### Resource monitoring

| Worker 8 test | Observed result |
|---|---|
| CPU utilization | 1.7–26.2% |
| RAM utilization | 30.9–52.2% |
| Temperature | 41.3–47.2 °C |
| Storage utilization | ~25.5% |
| Network connectivity | 120 ping packets, 0% loss, average RTT ~0.727 ms |

Task 5 independently measured 94 Mbit/s Ethernet bandwidth on Pi 3, 19.597 GFLOPS HPL performance with eight workers (3.75× speedup), and a maximum temperature of 62 °C with cooling, compared with above 80 °C without cooling. These results support resource monitoring and bottleneck analysis, not backend throughput estimates.

### Backend performance

Throughput and latency scripts are prepared. Planned loads are 1, 5, 10, 25, 50 and 100 events/s for 60 s each. Verified throughput is stored events divided by observation time; the success rate is verified events divided by attempted events. Latency measurements cover simulated event publishing through API retrieval, including polling delay, but exclude camera capture and AI inference. Live throughput, latency (including median and P95) and application failure tests remain pending. MQTT acknowledgement alone does not establish database persistence.

## 6. Robustness and Remaining Work

Prometheus on the master is a single point of failure for metric collection. The switch, internet connection, cloud alerting, backend dependencies and notifier are further potential failure points. Grafana Cloud does not make collection redundant. Persistent checkpoints reduce repeated Telegram messages but cannot guarantee exactly-once delivery.

Before final submission:

- Confirm Task 3's deployed URL, secure API access and metrics; enable backend scraping, Remote Write and validate the Backend Offline Alert.
- Select and deploy one notifier, verify delivery and restart behavior, and integrate sensor/camera and detection data.
- Investigate missing infrastructure alerts; validate restart, internet interruption and recovery, missing-data behavior and remaining dashboard queries.
- Run coordinated backend/sensor failure, throughput and latency tests; record results and evidence. No separate Backend Not Ready alert is planned; readiness remains visible in Grafana. Confirm the scope with the team/instructor if required.

## 7. Repository Structure and AI Use

- `docs/MONITORING_SETUP.md`: deployment and configuration instructions.
- `docs/TASK5_INTEGRATION.md`: Task 5 benchmark reference and integration.
- `monitoring/`: Prometheus configuration, backend scrape example, alert rules and Grafana files.
- `backend/scripts/`: throughput, latency and original notifier scripts. The new `drone_notification.py` is prepared locally; canonical path and upload remain to be confirmed.
- `prototype/`: initial macOS monitoring prototype.
- `evaluation/`: measurement spreadsheet and screenshots in `evidence/`.

ChatGPT assisted with architecture, PromQL, Python scripts, evaluation design and documentation. AI-assisted implementation requires technical review and live validation. Results above are recorded project observations; Task 5 benchmark results are attributed to the Task 5 team member.
