import json
import logging
import re
import threading
import time
from collections import deque
from pathlib import Path
from statistics import median


LOG = logging.getLogger(__name__)
PORT = "/dev/serial/by-id/usb-1a86_USB2.0-Serial-if00-port0"
BACKLIGHT = Path("/sys/class/backlight/10-0045")
STALE_SECONDS = 30
LEVELS = (20, 55, 90)


def parse_sample(line):
    match = re.fullmatch(rb"ENV,([0-9]{1,4}),([0-9]{1,4})\r?\n", line)
    if match:
        temperature, light = map(int, match.groups())
        if temperature <= 1023 and light <= 1023:
            return temperature, light
    return None


def raw_value(value):
    return type(value) is int and 0 < value < 1023


class SensorState:
    def __init__(self, temperature=None, light=None):
        self.temperature = temperature
        self.temperatures = deque(maxlen=5)
        self.last_temperature = self.last_light = None
        self.level = 1
        self.candidate = self.count = 0
        self.direction = 1 if light is None or light[0] < light[2] else -1
        self.boundaries = None
        if light is not None:
            dark, room, bright = (value * self.direction for value in light)
            self.boundaries = ((dark + room) / 2, (room + bright) / 2)
            self.margin = min(room - dark, bright - room) * 0.05

    def update(self, temperature, light, now):
        if self.temperature and raw_value(temperature):
            if self.last_temperature is None or now - self.last_temperature >= STALE_SECONDS:
                self.temperatures.clear()
            self.temperatures.append(temperature)
            self.last_temperature = now
        if self.boundaries is None:
            return
        if self.last_light is None or now - self.last_light >= STALE_SECONDS:
            self.level, self.count = 1, 0
        self.last_light = now
        low, high = self.boundaries
        value = light * self.direction
        candidate = self.level
        if value < low - self.margin:
            candidate = 0
        elif value > high + self.margin:
            candidate = 2
        elif low + self.margin < value < high - self.margin:
            candidate = 1
        if candidate == self.level:
            self.count = 0
        elif candidate != self.candidate:
            self.candidate, self.count = candidate, 1
        else:
            self.count += 1
            if self.count == 3:
                self.level, self.count = candidate, 0

    def temperature_at(self, now):
        if self.last_temperature is None or now - self.last_temperature >= STALE_SECONDS:
            return None
        (raw_a, temp_a), (raw_b, temp_b) = self.temperature
        value = temp_a + (median(self.temperatures) - raw_a) * (temp_b - temp_a) / (raw_b - raw_a)
        return round(value) if -10 <= value <= 55 else None

    def brightness_at(self, now):
        if self.last_light is None:
            return None
        if now - self.last_light >= STALE_SECONDS:
            return LEVELS[1]
        return LEVELS[self.level]


def load_calibration(path):
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return SensorState()
    except (OSError, ValueError):
        LOG.warning("센서 보정 파일을 읽을 수 없습니다: %s", path)
        return SensorState()
    if not isinstance(config, dict):
        LOG.warning("센서 보정 파일은 JSON 객체여야 합니다: %s", path)
        return SensorState()
    temperature = config.get("temperature")
    light = config.get("light")
    if temperature is not None and not (
        isinstance(temperature, list) and len(temperature) == 2
        and all(isinstance(point, list) and len(point) == 2 and raw_value(point[0])
                and type(point[1]) in (int, float) and -10 <= point[1] <= 55 for point in temperature)
        and temperature[0][0] != temperature[1][0] and temperature[0][1] != temperature[1][1]
    ):
        LOG.warning("온도 보정값 형식이 잘못되었습니다")
        temperature = None
    if light is not None and not (
        isinstance(light, list) and len(light) == 3
        and all(type(value) is int and 0 <= value <= 1023 for value in light)
        and (light[0] < light[1] < light[2] or light[0] > light[1] > light[2])
    ):
        LOG.warning("조도 보정값은 소등, 평상시, 밝은 환경 순으로 단조롭게 변해야 합니다")
        light = None
    return SensorState(temperature, light)


class SensorMonitor:
    def __init__(self, calibration):
        self.state = load_calibration(calibration)
        self.temperature = None
        self.applied_brightness = None
        self.next_backlight_attempt = 0
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, name="usb-sensors", daemon=True)

    def start(self):
        self.thread.start()

    def close(self):
        self.stop.set()
        self.thread.join(timeout=2)

    def publish(self):
        now = time.monotonic()
        self.temperature = self.state.temperature_at(now)
        percent = self.state.brightness_at(now)
        if percent is None or percent == self.applied_brightness or now < self.next_backlight_attempt:
            return
        try:
            maximum = int((BACKLIGHT / "max_brightness").read_text())
            if maximum < 1:
                raise ValueError("Invalid backlight range")
            (BACKLIGHT / "brightness").write_text(f"{max(1, round(maximum * percent / 100))}\n")
        except (OSError, ValueError) as error:
            LOG.warning("백라이트 조절 실패: %s", error)
            self.next_backlight_attempt = now + 30
        else:
            self.applied_brightness = percent

    def run(self):
        import serial

        connected = False
        while not self.stop.is_set():
            try:
                with serial.Serial(PORT, 9600, timeout=1, exclusive=True) as port:
                    connected = True
                    line = bytearray()
                    while not self.stop.is_set():
                        value = port.read_until(size=32)
                        line.extend(value[:max(0, 32 - len(line))])
                        if value.endswith(b"\n"):
                            if sample := parse_sample(line):
                                self.state.update(*sample, time.monotonic())
                            line.clear()
                        self.publish()
            except OSError as error:
                if connected or isinstance(error, PermissionError) or getattr(error, "errno", None) == 13:
                    LOG.warning("Nano 시리얼 연결 실패: %s", error)
                connected = False
                self.publish()
                self.stop.wait(3)
