"""
hardware.py — Glyph LED and IMU abstraction for SLEEPER / Nothing Phone

LED paths and IIO device index must be set to match your specific phone.
Run  `python3 hardware.py discover`  to auto-detect available hardware.
"""

import sys
import time
import threading
from pathlib import Path

# ---------------------------------------------------------------------------
# Configuration — update these after running `python3 hardware.py discover`
# ---------------------------------------------------------------------------

GLYPH_LEDS: dict[str, str] = {
    "top":          "aw200xx:white:1",
    "middle":       "aw200xx:white:2",
    "bottom":       "aw200xx:white:3",
    "camera_ring":  "aw200xx:white:4",
    "usb_dot":      "aw200xx:white:5",
}

IIO_DEVICE = "iio:device0"   # update if your IMU is at a different index

LED_BASE  = Path("/sys/class/leds")
IIO_BASE  = Path("/sys/bus/iio/devices")

# ---------------------------------------------------------------------------
# Glyph LED controller
# ---------------------------------------------------------------------------

class GlyphController:
    """Controls Nothing Phone Glyph LEDs via sysfs."""

    def __init__(self):
        self.available_leds = self._discover()
        self.available = len(self.available_leds) > 0
        self._lock = threading.Lock()

    def _discover(self) -> dict[str, Path]:
        found = {}
        for name, led_name in GLYPH_LEDS.items():
            p = LED_BASE / led_name / "brightness"
            if p.exists():
                found[name] = p
        return found

    def _write(self, path: Path, value: int) -> None:
        try:
            path.write_text(str(max(0, min(255, value))))
        except OSError:
            pass

    def set(self, led: str, brightness: int) -> None:
        """Set a single LED (0–255)."""
        with self._lock:
            p = self.available_leds.get(led)
            if p:
                self._write(p, brightness)

    def all_on(self, brightness: int = 128) -> None:
        with self._lock:
            for p in self.available_leds.values():
                self._write(p, brightness)

    def all_off(self) -> None:
        with self._lock:
            for p in self.available_leds.values():
                self._write(p, 0)

    def pulse_once(self, led: str = "camera_ring", steps: int = 12, delay: float = 0.04) -> None:
        """Single fade-up / fade-down pulse on one LED."""
        for i in range(steps + 1):
            self.set(led, int(255 * i / steps))
            time.sleep(delay)
        for i in range(steps, -1, -1):
            self.set(led, int(255 * i / steps))
            time.sleep(delay)

    def animate_thinking(self, stop_event: threading.Event) -> None:
        """Cascade animation across all LEDs while Claude is thinking."""
        leds = list(self.available_leds.keys())
        if not leds:
            return
        i = 0
        while not stop_event.is_set():
            with self._lock:
                for j, led in enumerate(leds):
                    dist = abs(j - (i % len(leds)))
                    brightness = max(0, 200 - dist * 60)
                    p = self.available_leds[led]
                    self._write(p, brightness)
            time.sleep(0.12)
            i += 1
        self.all_off()

    def animate_response(self, sentiment: str = "positive") -> None:
        """Flash pattern when Claude finishes a response."""
        if sentiment == "positive":
            self.all_on(255)
            time.sleep(0.08)
            self.all_off()
            time.sleep(0.04)
            self.all_on(160)
            time.sleep(0.08)
            self.all_off()
        elif sentiment == "negative":
            self.pulse_once("usb_dot", steps=8, delay=0.03)
        else:
            self.pulse_once("camera_ring")

# ---------------------------------------------------------------------------
# IMU / Gyroscope reader (Linux IIO subsystem)
# ---------------------------------------------------------------------------

class ImuReader:
    """Reads gyroscope and accelerometer via Linux IIO sysfs."""

    def __init__(self, device: str = IIO_DEVICE):
        self.base = IIO_BASE / device
        self.available = self.base.exists()
        self._scale_gyro  = self._read_float("in_gyro_scale",  fallback=1.0)
        self._scale_accel = self._read_float("in_accel_scale", fallback=1.0)

    def _read_float(self, filename: str, fallback: float = 0.0) -> float:
        p = self.base / filename
        if p.exists():
            try:
                return float(p.read_text().strip())
            except (ValueError, OSError):
                pass
        return fallback

    def _read_raw(self, sensor: str, axis: str) -> int:
        p = self.base / f"in_{sensor}_{axis}_raw"
        if p.exists():
            try:
                return int(p.read_text().strip())
            except (ValueError, OSError):
                pass
        return 0

    def read_gyro(self) -> dict:
        if not self.available:
            return {"x": 0.0, "y": 0.0, "z": 0.0, "available": False}
        s = self._scale_gyro
        return {
            "x": round(self._read_raw("gyro", "x") * s, 4),
            "y": round(self._read_raw("gyro", "y") * s, 4),
            "z": round(self._read_raw("gyro", "z") * s, 4),
            "available": True,
        }

    def read_accel(self) -> dict:
        if not self.available:
            return {"x": 0.0, "y": 0.0, "z": 0.0, "available": False}
        s = self._scale_accel
        return {
            "x": round(self._read_raw("accel", "x") * s, 4),
            "y": round(self._read_raw("accel", "y") * s, 4),
            "z": round(self._read_raw("accel", "z") * s, 4),
            "available": True,
        }

    def read_all(self) -> dict:
        return {"gyro": self.read_gyro(), "accel": self.read_accel()}

# ---------------------------------------------------------------------------
# Sensor broadcaster (pushes IMU data over Socket.IO at fixed interval)
# ---------------------------------------------------------------------------

class SensorBroadcast:
    """Continuously reads IMU and emits 'sensors' events over Socket.IO."""

    def __init__(self, imu: ImuReader, socketio, interval: float = 0.1):
        self.imu = imu
        self.socketio = socketio
        self.interval = interval
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while True:
            try:
                self.socketio.emit("sensors", self.imu.read_all())
            except Exception:
                pass
            time.sleep(self.interval)

# ---------------------------------------------------------------------------
# CLI discovery tool — run: python3 hardware.py discover
# ---------------------------------------------------------------------------

def _discover_cli() -> None:
    print("=" * 50)
    print("SLEEPER Hardware Discovery")
    print("=" * 50)

    print("\n[Glyph LEDs]  /sys/class/leds/")
    if LED_BASE.exists():
        for p in sorted(LED_BASE.iterdir()):
            has_brightness = (p / "brightness").exists()
            print(f"  {'✓' if has_brightness else ' '} {p.name}")
    else:
        print("  /sys/class/leds not found — not on target hardware?")

    print("\n[IIO Devices]  /sys/bus/iio/devices/")
    if IIO_BASE.exists():
        for d in sorted(IIO_BASE.iterdir()):
            name = (d / "name").read_text().strip() if (d / "name").exists() else "?"
            print(f"  {d.name}  ({name})")
    else:
        print("  /sys/bus/iio/devices not found — not on target hardware?")

    print("\n[GlyphController]")
    g = GlyphController()
    if g.available:
        print(f"  Matched LEDs: {list(g.available_leds.keys())}")
        print("  Testing all LEDs — they should flash once...")
        g.all_on(180)
        time.sleep(0.5)
        g.all_off()
        print("  Done.")
    else:
        print("  No LEDs matched. Update GLYPH_LEDS in hardware.py.")

    print("\n[ImuReader]")
    imu = ImuReader()
    if imu.available:
        print(f"  Device: {IIO_DEVICE}")
        data = imu.read_all()
        print(f"  Gyro:  {data['gyro']}")
        print(f"  Accel: {data['accel']}")
    else:
        print(f"  Device {IIO_DEVICE} not found. Update IIO_DEVICE in hardware.py.")

    print("\n[Done]")
    print("Update GLYPH_LEDS and IIO_DEVICE at the top of hardware.py as needed.")


if __name__ == "__main__":
    if "discover" in sys.argv:
        _discover_cli()
    else:
        print("Usage: python3 hardware.py discover")
