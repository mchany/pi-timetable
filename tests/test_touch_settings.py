import tempfile
import unittest
from concurrent.futures import Future
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from dashboard.__main__ import Dashboard
from dashboard.data import (
    DEFAULT_SETTINGS, SEOUL, Cache, Classroom, Location, Settings, Weather, load_settings, location_results,
    save_settings, school_results,
)
from dashboard.hardware import power_state, wifi_state
from dashboard.keyboard import compose
from dashboard.render import touch_action


class TouchSettingsTests(unittest.TestCase):
    def test_round_trip_and_invalid_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Cache(Path(directory) / "settings.json")
            updated = Settings(Location("부산", 35.2, 129.0), Classroom("학교", 17, 1, 2))
            save_settings(store, updated)
            self.assertEqual(load_settings(store), updated)
            store.write({"location": {"name": "잘못된 좌표", "latitude": 99, "longitude": 0}})
            self.assertEqual(load_settings(store), DEFAULT_SETTINGS)

    def test_korean_compound_vowels_and_moving_final(self):
        self.assertEqual(compose("ㄱㅘㄴㅍㅕㅇㄷㅗㅇ"), "관평동")
        self.assertEqual(compose("ㄱㅗㅏㄴㅍㅕㅇㄷㅗㅇ"), "관평동")
        self.assertEqual(compose("ㅇㅣㄹㄱㅓ"), "일거")
        self.assertEqual(compose("ㅇㅣㄹㄱㅇㅓ"), "읽어")
        self.assertEqual(compose("ㅎㅏㄱㄱㅛ 2"), "학교 2")

    def test_status_indicators_distinguish_unknown_and_low_power(self):
        self.assertEqual(power_state("throttled=0x10000"), "normal")
        self.assertEqual(power_state("throttled=0x10001"), "low")
        self.assertEqual(power_state(""), "unknown")
        self.assertEqual(wifi_state("Connected to aa:bb:cc:dd:ee:ff\n\tSSID: test"), "connected")
        self.assertEqual(wifi_state("Not connected."), "offline")

    def test_footer_touch_targets_are_separate(self):
        self.assertEqual(touch_action(32, 768), "shutdown")
        self.assertIsNone(touch_action(75, 768))
        self.assertEqual(touch_action(434, 768), "refresh")
        self.assertEqual(touch_action(400, 75), "weather")
        self.assertEqual(touch_action(388, 217), "school")

    def test_schools_keep_exact_identity(self):
        rows = [[1, "대전", "중일고등학교", 29318], [2, "서울", "중일고등학교", 100],
                [0, "알림", "없는 학교", 0]]
        self.assertEqual([(x.region, x.code) for x in school_results(rows)],
                         [("대전", 29318), ("서울", 100)])

    def test_location_results_filter_region_qualifier(self):
        rows = [
            {"name": "Gwanpyeongdong", "admin1": "대전광역시", "country_code": "KR",
             "latitude": 36.42, "longitude": 127.39},
            {"name": "관평동", "admin1": "다른 지역", "country_code": "KR",
             "latitude": 35.42, "longitude": 127.39},
        ]
        self.assertEqual(location_results(rows, "대전 관평동"),
                         [Location("대전광역시 Gwanpyeongdong", 36.42, 127.39)])

    def test_old_weather_result_is_discarded_after_location_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dashboard = Dashboard(None, Cache(root / "data.json"), lambda _: None,
                                  Cache(root / "settings.json"))
            old_weather = Future()
            old_weather.set_result(Weather(7, "맑음", datetime.now(SEOUL)))
            dashboard.weather_job = (DEFAULT_SETTINGS.location, old_weather)
            settings = Settings(Location("부산", 35.2, 129.0), DEFAULT_SETTINGS.classroom)
            dashboard.apply_settings(settings)

            with patch.object(dashboard.workers, "submit") as submit, patch("dashboard.__main__.render"):
                dashboard.poll()

            self.assertIsNone(dashboard.weather)
            self.assertEqual(dashboard.weather_job[0], settings.location)
            self.assertTrue(any(call.args[1:] == (settings.location,) for call in submit.call_args_list))
            dashboard.workers.shutdown()

    def test_repeated_refresh_taps_do_not_enqueue_more_requests(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dashboard = Dashboard(None, Cache(root / "data.json"), lambda _: None,
                                  Cache(root / "settings.json"))
            with patch.object(dashboard.workers, "submit", side_effect=lambda *_: Future()) as submit, \
                    patch("dashboard.__main__.render"):
                dashboard.request_refresh()
                dashboard.poll()
                dashboard.request_refresh()
                dashboard.poll()
            self.assertEqual(submit.call_count, 4)  # Weather, timetable, meals and status.
            dashboard.workers.shutdown()
