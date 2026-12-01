import tempfile
import unittest
from concurrent.futures import Future
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from dashboard.__main__ import Dashboard
from dashboard.data import SEOUL, Cache, load_settings
from dashboard.meals import DEFAULT_MEAL_SCHOOL, MealMenu, MealSchool, decode_menu, dish_name, encode_menu, read_menu
from dashboard.render import touch_action


class MealTests(unittest.TestCase):
    day = date(2026, 11, 30)

    def test_only_lunch_and_dinner_for_the_selected_day(self):
        def row(code, dishes, day="20261130"):
            return SimpleNamespace(MMEAL_SC_CODE=code, MLSV_YMD=day, DDISH_NM=dishes)

        menu = read_menu([
            row("1", "조식"), row("2", "현미밥<br />카레(채식) (2.5.6)<BR/>어묵국5.6."),
            row("3", "미소된장국"), row("3", "다른 날짜", "20261201"),
        ], self.day)
        self.assertEqual(menu.lunch, ("현미밥", "카레(채식) (2.5.6)", "어묵국5.6."))
        self.assertEqual(tuple(map(dish_name, menu.lunch)), ("현미밥", "카레(채식)", "어묵국"))
        self.assertEqual(menu.dinner, ("미소된장국",))
        self.assertEqual(decode_menu(encode_menu(menu)), menu)

    def test_meal_school_target_is_available_in_the_meals_tab(self):
        self.assertEqual(touch_action(408, 213, "meals"), "meal-school")
        self.assertEqual(touch_action(408, 213, "timetable"), "school")

    def test_changing_meal_school_persists_without_accepting_previous_results(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            settings_store = Cache(path / "settings.json")
            dashboard = Dashboard(None, Cache(path / "data.json"), lambda _: None, settings_store)
            self.addCleanup(dashboard.workers.shutdown)
            now = datetime(2026, 11, 30, 10, tzinfo=SEOUL)
            previous_job, current_job = Future(), Future()
            previous = MealMenu(self.day, ("이전 학교 메뉴",))
            dashboard.meal_menu = previous
            dashboard.meal_job = (DEFAULT_MEAL_SCHOOL, self.day, previous_job)
            previous_job.set_result(previous)
            classroom = dashboard.settings.classroom
            school = MealSchool("테스트고등학교", "G10", "7000000", "대전광역시")
            dashboard.navigate("meals")
            dashboard.apply_settings(replace(dashboard.settings, meal_school=school))
            with patch.object(dashboard.workers, "submit", return_value=current_job) as submit:
                dashboard.poll_meals(now, now)
            self.assertIsNone(dashboard.meal_menu)
            self.assertEqual(submit.call_args.args[1:], (school, self.day))
            self.assertEqual(load_settings(settings_store).meal_school, school)
            self.assertEqual(load_settings(settings_store).classroom, classroom)

    def test_refresh_fetches_meals_from_the_timetable_tab_and_ignores_yesterday(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            dashboard = Dashboard(None, Cache(path / "data.json"), lambda _: None,
                                  Cache(path / "settings.json"))
            self.addCleanup(dashboard.workers.shutdown)
            yesterday = datetime(2026, 11, 29, 23, 59, tzinfo=SEOUL)
            today = yesterday + timedelta(minutes=1)
            previous_job, today_job = Future(), Future()
            previous_job.set_result(MealMenu(yesterday.date(), ("어제 메뉴",), ()))
            dashboard.meal_job = (DEFAULT_MEAL_SCHOOL, yesterday.date(), previous_job)
            dashboard.request_refresh()
            with patch.object(dashboard.workers, "submit", return_value=today_job) as submit, \
                    patch("dashboard.__main__.render"):
                dashboard.poll(today)
            self.assertIsNone(dashboard.meal_menu)
            self.assertTrue(any(call.args[1:] == (DEFAULT_MEAL_SCHOOL, self.day)
                                for call in submit.call_args_list))
