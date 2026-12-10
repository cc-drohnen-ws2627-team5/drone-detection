import sys
import select
from machine import Pin, PWM
from time import sleep_ms, ticks_diff, ticks_ms

# Mit montierter Kamera hier die getesteten Grenzen
# für jede Achse in Mikrosekunden eintragen.
PAN_MIN, PAN_MAX = 500, 2500
TILT_MIN, TILT_MAX = 500, 2500

MITTE_US = 1500
SCHRITT_US = 100
TEMPO_MS_PRO_US = 3
MIN_DAUER_MS = 250


class Achse:
    def __init__(self, gpio, minimum, maximum):
        self.minimum = minimum
        self.maximum = maximum
        self.aktuell = max(minimum, min(maximum, MITTE_US))
        self.start = self.ziel = self.aktuell
        self.startzeit = ticks_ms()
        self.dauer = 1
        self.pwm = PWM(Pin(gpio), freq=50, duty_ns=self.aktuell * 1000)

    def bewegen(self, ziel, jetzt):
        ziel = max(self.minimum, min(self.maximum, ziel))
        if ziel == self.ziel:
            return

        self.start = self.aktuell
        self.ziel = ziel
        self.startzeit = jetzt
        entfernung = abs(self.ziel - self.start)
        self.dauer = max(MIN_DAUER_MS, entfernung * TEMPO_MS_PRO_US)

    def aktualisieren(self, jetzt):
        if self.aktuell == self.ziel:
            return

        vergangen = ticks_diff(jetzt, self.startzeit)
        t = max(0.0, min(1.0, vergangen / self.dauer))
        weich = t**3 * (10 + t * (-15 + 6 * t))
        position = round(self.start + (self.ziel - self.start) * weich)

        if position != self.aktuell:
            self.pwm.duty_ns(position * 1000)
            self.aktuell = position


eingabe = select.poll()
eingabe.register(sys.stdin, select.POLLIN)

pan = Achse(6, PAN_MIN, PAN_MAX)  # GP6, physischer Pin 9
tilt = None

try:
    tilt = Achse(4, TILT_MIN, TILT_MAX)  # GP4, physischer Pin 6

    tasten = {
        "a": (pan, -SCHRITT_US),
        "d": (pan, SCHRITT_US),
        "w": (tilt, SCHRITT_US),
        "s": (tilt, -SCHRITT_US),
    }

    print("A/D horizontal | W/S vertikal | M Mitte | Q Ende")

    while True:
        jetzt = ticks_ms()
        pan.aktualisieren(jetzt)
        tilt.aktualisieren(jetzt)

        ereignisse = eingabe.poll(0)
        if ereignisse and ereignisse[0][1] & select.POLLIN:
            taste = sys.stdin.read(1).lower()

            if taste == "q":
                break
            elif taste == "m":
                pan.bewegen(MITTE_US, jetzt)
                tilt.bewegen(MITTE_US, jetzt)
            elif taste in tasten:
                achse, schritt = tasten[taste]
                achse.bewegen(achse.ziel + schritt, jetzt)
                print("Sollwert in us | Pan:", pan.ziel, "| Tilt:", tilt.ziel)

        sleep_ms(20)
finally:
    pan.pwm.deinit()
    if tilt is not None:
        tilt.pwm.deinit()
    print("PWM aus.")