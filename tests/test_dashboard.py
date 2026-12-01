import os
import subprocess
import tempfile
import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import ImageDraw

from dashboard.__main__ import Dashboard, query_weeks
from dashboard.data import DEFAULT_SETTINGS, SEOUL, Cache, decode_week, encode_week, read_parser_codes, parse_weather, read_week, select_week
from dashboard.render import BLUE, Fonts, render, touch_action


class DashboardTests(unittest.TestCase):
    now = datetime(2026, 11, 27, 8, 42, tzinfo=SEOUL)

    def week(self, start="2026-11-23"):
        periods = [[], [SimpleNamespace(period=2, subject="국어", teacher=" 김○○ ")], [], [], [],
                   [SimpleNamespace(period=8, subject="창의적체험활동")]]
        return read_week(SimpleNamespace(start_date=start, timetable=[[None, periods]]), 0, 1)

    def test_parser_uses_period_numbers_and_preserves_eighth_period(self):
        week = self.week()
        self.assertEqual(week.rows[0][0], "")
        self.assertEqual(week.rows[1][0], "국어")
        self.assertEqual(week.rows[7][4], "창의적체험활동")

    def test_teacher_round_trip_preserves_missing_names_and_old_cache(self):
        week = self.week()
        self.assertEqual(week.teachers[1][0], "김○○")
        self.assertEqual(week.teachers[7][4], "")
        encoded = encode_week(week)
        self.assertEqual(decode_week(encoded), week)
        encoded.pop("teachers")
        self.assertEqual(decode_week(encoded), replace(week, teachers=()))

    def test_teacher_label_is_smaller_and_below_subject(self):
        fonts = Fonts(
            Path("C:/Windows/Fonts/malgun.ttf") if os.name == "nt" else Fonts().regular,
            Path("C:/Windows/Fonts/malgunbd.ttf") if os.name == "nt" else Fonts().bold,
        )
        with patch.object(ImageDraw.ImageDraw, "text", autospec=True,
                          side_effect=ImageDraw.ImageDraw.text) as draw_text:
            render(self.now, "2학년 3반", self.week(), None, False, False, fonts)
        labels = {call.args[2]: call for call in draw_text.call_args_list}
        subject, teacher = labels["국어"], labels["김○○"]
        self.assertEqual(teacher.args[1][0], subject.args[1][0])
        self.assertGreater(teacher.args[1][1], subject.args[1][1])
        self.assertLess(teacher.kwargs["font"].size, subject.kwargs["font"].size)

    def test_parser_recovers_renamed_update_date_reference(self):
        def upstream(source):
            if "da1=H시간표.ABC123" in source:
                return ("ABC123",)
            raise RuntimeError("Unable to parse Comcigan update data")

        source = "da1=readDate(renamed.ABC123) || '0';"
        self.assertEqual(read_parser_codes(source, upstream), ("ABC123",))

    def test_parser_uses_adjacent_rendering_array_references(self):
        def upstream(source):
            if "일일자료=Q자료(자료.NEW123);원자료=Q자료(자료.OLD321);" in source:
                return ("NEW123", "OLD321")
            raise RuntimeError("Unable to parse Comcigan current timetable")

        source = ("var base=decode(자료.OLD321[학년][반][요일][교시]);"
                  "renamed=decode(자료.NEW123[학년][반][요일][교시]);"
                  "var result=compare(renamed,base,자료.변경알림);")
        self.assertEqual(read_parser_codes(source, upstream), ("NEW123", "OLD321"))

    def test_weekend_prefers_published_next_week(self):
        current = self.week()
        upcoming = self.week("2026-11-30")
        self.assertEqual(select_week(date(2026, 11, 28), [current]), current)
        self.assertEqual(select_week(date(2026, 11, 29), [current, upcoming]), upcoming)

    def test_old_timetable_is_not_shown_as_current(self):
        self.assertIsNone(select_week(date(2026, 11, 30), [self.week()]))

    def test_weekday_also_queries_next_week_and_keeps_the_first_copy_of_a_week(self):
        current = self.week()
        upcoming = self.week("2026-11-30")
        with patch("dashboard.__main__.run_parser", side_effect=[encode_week(current), encode_week(upcoming)]) as parser:
            weeks = query_weeks(self.now.date(), DEFAULT_SETTINGS.classroom)
        self.assertEqual(weeks, [current, upcoming])
        self.assertEqual([call.args[:2] for call in parser.call_args_list],
                         [("--fetch-week", "0"), ("--fetch-week", "1")])
        with patch("dashboard.__main__.run_parser", side_effect=[
            encode_week(current), encode_week(replace(current, teachers=())),
        ]):
            self.assertEqual(query_weeks(self.now.date(), DEFAULT_SETTINGS.classroom), [current])

    def test_explicit_week_selection_does_not_fall_back_to_the_other_week(self):
        current = self.week()
        upcoming = self.week("2026-11-30")
        self.assertEqual(select_week(date(2026, 11, 29), [current, upcoming], 0), current)
        self.assertEqual(select_week(self.now.date(), [current, upcoming], 1), upcoming)
        self.assertIsNone(select_week(self.now.date(), [current], 1))

    def test_next_week_retries_one_transient_protocol_mismatch(self):
        current, upcoming = self.week(), self.week("2026-11-30")
        error = subprocess.CalledProcessError(75, [], stderr="Encrypted response protocol mismatch")
        with patch("dashboard.__main__.time.sleep"), patch("dashboard.__main__.run_parser", side_effect=[
            encode_week(current), error, encode_week(upcoming),
        ]) as parser:
            self.assertEqual(query_weeks(self.now.date(), DEFAULT_SETTINGS.classroom), [current, upcoming])
        self.assertEqual([call.args[1] for call in parser.call_args_list], ["0", "1", "1"])

    def test_navigation_limits_week_range_and_preserves_selection_between_tabs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dashboard = Dashboard(None, Cache(root / "data.json"), lambda _: None, Cache(root / "settings.json"))
            self.addCleanup(dashboard.workers.shutdown)
            dashboard.navigate("week-previous")
            self.assertEqual(dashboard.week_offset, 0)
            dashboard.navigate("week-next")
            dashboard.navigate("week-next")
            self.assertEqual(dashboard.week_offset, 1)
            dashboard.navigate("meals")
            dashboard.navigate("timetable")
            self.assertEqual((dashboard.tab, dashboard.week_offset), ("timetable", 1))
        self.assertEqual(touch_action(43, 217), "week-previous")
        self.assertEqual(touch_action(285, 217), "week-next")
        self.assertEqual(touch_action(202, 770), "timetable")
        self.assertEqual(touch_action(278, 770), "meals")
        self.assertIsNone(touch_action(285, 217, "meals"))

    def test_next_week_date_is_under_the_title_and_meals_tab_has_its_own_body(self):
        fonts = self.display_fonts()
        with patch.object(ImageDraw.ImageDraw, "text", autospec=True,
                          side_effect=ImageDraw.ImageDraw.text) as draw_text:
            meals = render(self.now, "2학년 3반", self.week(), None, False, False, fonts, tab="meals")
        meal_labels = {call.args[2] for call in draw_text.call_args_list}
        self.assertNotIn("국어", meal_labels)
        self.assertTrue({"오늘의 급식", "중식", "석식"}.issubset(meal_labels))
        with patch.object(ImageDraw.ImageDraw, "text", autospec=True,
                          side_effect=ImageDraw.ImageDraw.text) as draw_text:
            render(self.now, "2학년 3반", None, None, False, False, fonts, week_offset=1)
        labels = {call.args[2]: call for call in draw_text.call_args_list}
        title = labels["다음주 시간표"].args[1]
        dates = labels["11월 30일 – 12월 4일"].args[1]
        self.assertGreater(dates[1], title[1])
        self.assertLess(dates[1], 270)

    def test_corrupt_cache_does_not_prevent_startup(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = Cache(Path(directory) / "cache.json")
            cache.path.write_text("{broken", encoding="utf-8")
            self.assertEqual(cache.read(), {})
            cache.write({"week": "2026-11-23"})
            self.assertEqual(cache.read(), {"week": "2026-11-23"})

    def test_weather_parses_seoul_timestamp_and_weather_code(self):
        weather = parse_weather({"current": {
            "time": "2026-11-27T08:30", "temperature_2m": -2.5, "weather_code": 3,
        }})
        self.assertEqual(weather.time.tzinfo, SEOUL)
        self.assertEqual(weather.label, "흐림")
        self.assertEqual(weather.temperature, -2.5)

    @staticmethod
    def display_fonts():
        windows = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        return Fonts(
            windows / "malgun.ttf" if windows.exists() else Path("/usr/share/fonts/truetype/nanum/NanumGothic.ttf"),
            windows / "malgunbd.ttf" if windows.exists() else Path("/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf"),
        )

    def test_render_highlights_friday_and_keeps_weekend_neutral(self):
        fonts = self.display_fonts()
        image = render(self.now, "2학년 3반", self.week(), None, False, False, fonts)
        self.assertEqual(image.size, (480, 800))
        self.assertEqual(image.getpixel((410, 280)), BLUE)
        weekend = render(self.now.replace(day=28), "2학년 3반", self.week(), None, False, False, fonts)
        self.assertNotEqual(weekend.getpixel((410, 280)), BLUE)
        upcoming = replace(self.week(), monday=self.week().monday + timedelta(days=7))
        preview = render(self.now, "2학년 3반", upcoming, None, False, False, fonts, week_offset=1)
        self.assertNotEqual(preview.getpixel((410, 280)), BLUE)
