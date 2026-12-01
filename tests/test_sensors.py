import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from dashboard.sensors import SensorMonitor, SensorState, parse_sample


class SensorTests(unittest.TestCase):
    def test_protocol_rejects_invalid_frames(self):
        self.assertEqual(parse_sample(b"ENV,512,730\r\n"), (512, 730))
        for frame in (b"ENV,512,1024\n", b"KY028,512\n", b"ENV,-1,3\n", b"ENV,1,2"):
            self.assertIsNone(parse_sample(frame))

    def test_temperature_calibration_and_expiry(self):
        state = SensorState(temperature=((400, 30), (600, 20)))
        for raw in (500, 540, 500):
            state.update(raw, 300, 1)
        self.assertEqual(state.temperature_at(30), 25)
        self.assertIsNone(state.temperature_at(31))
        state.update(600, 300, 32)
        self.assertEqual(state.temperature_at(32), 20)

    def test_brightness_handles_reversed_polarity_and_hysteresis(self):
        state = SensorState(light=(900, 500, 100))
        for tick in range(3):
            state.update(500, 850, tick * 5)
        self.assertEqual(state.brightness_at(10), 20)
        for tick in (15, 20, 25):
            state.update(500, 695, tick)
        self.assertEqual(state.brightness_at(25), 20)
        for tick in (30, 35):
            state.update(500, 500, tick)
        self.assertEqual(state.brightness_at(35), 20)
        state.update(500, 500, 40)
        self.assertEqual(state.brightness_at(40), 55)
        for tick in (45, 50, 55):
            state.update(500, 100, tick)
        self.assertEqual(state.brightness_at(55), 90)
        self.assertEqual(state.brightness_at(85), 55)

    def test_uncalibrated_sensors_do_not_invent_readings(self):
        state = SensorState()
        state.update(500, 500, 1)
        self.assertIsNone(state.temperature_at(1))
        self.assertIsNone(state.brightness_at(31))

    def test_monitor_uses_device_range_and_restores_normal_brightness(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            calibration = path / "sensors.json"
            calibration.write_text('{"temperature": [[600, 20], [400, 30]], "light": [900, 500, 100]}')
            (path / "max_brightness").write_text("255\n")
            monitor = SensorMonitor(calibration)
            for tick in (5, 10, 15):
                monitor.state.update(500, 850, tick)
            with patch("dashboard.sensors.BACKLIGHT", path), patch("dashboard.sensors.time.monotonic") as clock:
                clock.return_value = 15
                monitor.publish()
                self.assertEqual(monitor.temperature, 25)
                self.assertEqual((path / "brightness").read_text(), "51\n")
                clock.return_value = 45
                monitor.publish()
                self.assertIsNone(monitor.temperature)
                self.assertEqual((path / "brightness").read_text(), "140\n")
