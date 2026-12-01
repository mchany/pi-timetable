import argparse
import json
import logging
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path
from urllib.error import URLError

from .data import (
    DEFAULT_SETTINGS, SEOUL, Cache, Classroom, decode_weather, decode_week, encode_weather,
    encode_week, fetch_weather, fetch_week, load_settings, monday_of, save_settings, search_schools,
    select_week,
)
from .hardware import read_status
from .meals import DEFAULT_MEAL_SCHOOL, decode_menu, encode_menu, fetch_meals
from .parser_runtime import active_parser_path, load_parser_path, run_parser
from .render import MEAL_BODY, SIZE, Fonts, demo, meal_scroll_limit, render, touch_action
from .sensors import SensorMonitor

LOG = logging.getLogger(__name__)
RETRYABLE_PARSER_EXIT = 75


def query_weeks(today, classroom):
    weeks = {}
    monday = monday_of(today)
    expected = (monday, monday + timedelta(weeks=1))
    for slot in (0, 1):
        arguments = ("--fetch-week", str(slot), "--classroom", json.dumps(asdict(classroom)))
        try:
            try:
                result = run_parser(*arguments)
            except subprocess.CalledProcessError as error:
                if error.returncode != RETRYABLE_PARSER_EXIT:
                    raise
                time.sleep(1)
                result = run_parser(*arguments)
            week = decode_week(result)
            if week.monday in expected:
                weeks.setdefault(week.monday, week)
        except subprocess.CalledProcessError as error:
            LOG.warning("컴시간 조회 실패 (%s): %s", slot, (error.stderr or "").strip())
        except (OSError, ValueError, subprocess.TimeoutExpired):
            LOG.exception("컴시간 조회 실패 (%s)", slot)
    return list(weeks.values())


class Dashboard:
    def __init__(self, fonts, cache, publish, settings_store, sensors=None):
        self.fonts, self.cache, self.publish = fonts, cache, publish
        self.sensors = sensors
        self.settings_store = settings_store
        self.settings = load_settings(settings_store)
        self.workers = ThreadPoolExecutor(max_workers=4)
        self.weather_job = self.week_job = None
        self.meal_job = self.meal_hour = self.meal_menu = self.meal_fetched = None
        self.meal_failed = False
        self.meal_refresh_requested = False
        self.meal_scroll = 0
        self.weather_hour = self.week_hour = None
        self.next_status = 0
        self.status_job = None
        self.status = ("unknown", "unknown")
        self.tab = "timetable"
        self.week_offset = None
        self.refreshing = False
        self.last_frame = None
        self.parser_path = active_parser_path()
        self.fresh_weeks = set()
        self.weather_failed = True
        self.weather = None
        self.weeks = {}
        saved = cache.read()
        cached_room = saved.get("classroom", asdict(DEFAULT_SETTINGS.classroom))
        cached_place = saved.get("location", asdict(DEFAULT_SETTINGS.location))
        if cached_room == asdict(self.settings.classroom) and isinstance(saved.get("weeks"), list):
            for value in saved["weeks"]:
                try:
                    week = decode_week(value)
                    self.weeks[week.monday] = week
                except (KeyError, TypeError, ValueError):
                    LOG.warning("저장된 시간표 항목을 읽을 수 없습니다")
        if cached_place == asdict(self.settings.location) and saved.get("weather") is not None:
            try:
                self.weather = decode_weather(saved["weather"])
            except (KeyError, TypeError, ValueError):
                LOG.warning("저장된 날씨를 읽을 수 없습니다")
        saved_meal = saved.get("meal")
        if isinstance(saved_meal, dict) and saved_meal.get("source") == self.meal_cache_key:
            try:
                self.meal_menu = decode_menu(saved_meal["menu"])
                self.meal_fetched = datetime.fromisoformat(saved_meal["fetched"]).astimezone(SEOUL)
            except (KeyError, TypeError, ValueError):
                self.meal_menu = None
                LOG.warning("저장된 급식을 읽을 수 없습니다")

    @property
    def meal_source(self):
        if self.settings.meal_school is not None:
            return self.settings.meal_school
        school = self.settings.classroom
        if school.code == DEFAULT_SETTINGS.classroom.code and school.school == DEFAULT_MEAL_SCHOOL.name:
            return DEFAULT_MEAL_SCHOOL
        return school.school

    @property
    def meal_cache_key(self):
        school = self.meal_source
        return school if isinstance(school, str) else asdict(school)

    def apply_settings(self, settings):
        save_settings(self.settings_store, settings)
        meal_source = self.meal_source
        if settings.classroom != self.settings.classroom:
            self.weeks.clear()
            self.fresh_weeks.clear()
            self.week_hour = None
        if settings.location != self.settings.location:
            self.weather = None
            self.weather_failed = True
            self.weather_hour = None
        self.settings = settings
        if self.meal_source != meal_source:
            self.meal_menu = self.meal_fetched = self.meal_hour = None
            self.meal_failed = False
            self.meal_scroll = 0

    def request_refresh(self):
        if not self.refreshing:
            self.refreshing = True
            if self.weather_job is None:
                self.weather_hour = None
            if self.week_job is None:
                self.week_hour = None
            self.meal_refresh_requested = True
            if self.meal_job is None:
                self.meal_hour = None

    def navigate(self, action):
        if action in ("timetable", "meals"):
            self.tab = action
        elif action == "week-previous":
            self.week_offset = 0
        elif action == "week-next":
            self.week_offset = 1

    def scroll_meals(self, pixels):
        limit = meal_scroll_limit(self.meal_menu, self.fonts)
        self.meal_scroll = min(limit, max(0, self.meal_scroll + pixels))

    def poll_meals(self, now, hour):
        today = now.date()
        source = self.meal_source
        changed = False
        if self.meal_menu is not None and self.meal_menu.day != today:
            self.meal_menu = self.meal_fetched = None
            self.meal_scroll = 0
        if self.meal_job is not None and self.meal_job[2].done():
            school, day, job = self.meal_job
            self.meal_job = None
            if (school, day) == (source, today):
                try:
                    menu = job.result()
                    if menu.day != today:
                        raise ValueError("Unexpected NEIS meal date")
                    self.meal_menu, self.meal_fetched = menu, now
                    self.meal_failed = False
                    self.meal_scroll = min(self.meal_scroll, meal_scroll_limit(menu, self.fonts))
                    changed = True
                except Exception as error:
                    self.meal_failed = True
                    LOG.warning("급식 조회 실패 (%s)", type(error).__name__)
        if (self.tab == "meals" or self.meal_refresh_requested) and self.meal_job is None:
            if self.meal_hour != hour:
                self.meal_job = (source, today, self.workers.submit(fetch_meals, source, today))
                self.meal_hour = hour
            self.meal_refresh_requested = False
        return changed

    def poll(self, now=None):
        now = now if now is not None else datetime.now(SEOUL)
        hour = now.replace(minute=0, second=0, microsecond=0)
        tick = time.monotonic()
        cache_changed = self.poll_meals(now, hour)
        if self.weather_job is not None and self.weather_job[1].done():
            location, job = self.weather_job
            self.weather_job = None
            if location == self.settings.location:
                try:
                    self.weather = job.result()
                    self.weather_failed = False
                    cache_changed = True
                except Exception:
                    LOG.exception("날씨 조회 실패")
                    self.weather_failed = True
        if self.week_job is not None and self.week_job[1].done():
            classroom, job = self.week_job
            self.week_job = None
            if classroom == self.settings.classroom:
                try:
                    received = job.result()
                    monday = monday_of(now.date())
                    upcoming = monday + timedelta(days=7)
                    self.weeks = {
                        day: week for day, week in self.weeks.items() if day in (monday, upcoming)
                    }
                    self.fresh_weeks = {
                        week.monday for week in received if week.monday in (monday, upcoming)
                    }
                    self.weeks.update(
                        (week.monday, week) for week in received if week.monday in self.fresh_weeks
                    )
                    cache_changed = cache_changed or bool(self.fresh_weeks)
                except Exception:
                    LOG.exception("시간표 조회 실패")
                    self.fresh_weeks.clear()
        if self.status_job is not None and self.status_job.done():
            self.status = self.status_job.result()
            self.status_job = None
            self.next_status = tick + 5
        if self.status_job is None and tick >= self.next_status:
            self.status_job = self.workers.submit(read_status)
        parser_path = active_parser_path()
        if parser_path != self.parser_path:
            self.parser_path = parser_path
            self.week_hour = None
        if self.weather_job is None and self.weather_hour != hour:
            location = self.settings.location
            self.weather_job = (location, self.workers.submit(fetch_weather, location))
            self.weather_hour = hour
        if self.week_job is None and self.week_hour != hour:
            classroom = self.settings.classroom
            self.week_job = (classroom, self.workers.submit(query_weeks, now.date(), classroom))
            self.week_hour = hour
        if self.weather_job is None and self.week_job is None and self.meal_job is None:
            self.refreshing = False
        if cache_changed:
            try:
                self.cache.write({
                    "classroom": asdict(self.settings.classroom),
                    "location": asdict(self.settings.location),
                    "weather": encode_weather(self.weather) if self.weather else None,
                    "weeks": [encode_week(week) for week in self.weeks.values()],
                    "meal": {
                        "source": self.meal_cache_key, "menu": encode_menu(self.meal_menu),
                        "fetched": self.meal_fetched.isoformat(),
                    } if self.meal_menu is not None and self.meal_fetched is not None else None,
                })
            except OSError:
                LOG.exception("캐시 저장 실패")
        week = select_week(now.date(), self.weeks.values(), self.week_offset)
        offset = self.week_offset
        if offset is None:
            offset = int(week is not None and week.monday > monday_of(now.date()))
        weather_stale = bool(self.weather and (
            self.weather_failed or now - self.weather.time > timedelta(minutes=75)
        ))
        frame = (now.replace(second=0, microsecond=0), week, self.weather,
                 bool(week and week.monday not in self.fresh_weeks), weather_stale,
                 self.status, self.settings, self.refreshing, offset, self.tab, self.week_job is not None,
                 (self.meal_menu, self.meal_fetched, self.meal_failed, self.meal_job is not None,
                  self.meal_scroll) if self.tab == "meals" else (),
                 self.sensors.temperature if self.sensors else None)
        if frame != self.last_frame:
            (clock, week, weather, week_stale, weather_stale, status, settings,
             refreshing, offset, tab, loading, _, indoor_temperature) = frame
            room = settings.classroom
            source = self.meal_source
            self.publish(render(clock, f"{room.grade}학년 {room.number}반", week, weather,
                                week_stale, weather_stale, self.fonts, location=settings.location.name,
                                wifi=status[0], power=status[1], refreshing=refreshing,
                                week_offset=offset, tab=tab, week_loading=loading,
                                meal_school=source if isinstance(source, str) else source.name,
                                meal_menu=self.meal_menu, meal_loading=self.meal_job is not None,
                                meal_error=self.meal_failed, meal_fetched=self.meal_fetched,
                                meal_scroll=self.meal_scroll, indoor_temperature=indoor_temperature))
            self.last_frame = frame


def show(fonts, use_demo, cache, settings_store):
    import tkinter as tk
    from PIL import ImageTk

    from .touch import SettingsSheet, confirm_shutdown

    root = tk.Tk()
    root.title("주간 시간표")
    root.overrideredirect(True)
    root.geometry(f"{SIZE[0]}x{SIZE[1]}+0+0")
    root.configure(cursor="none", background="#F3F6FA")
    root.bind("<Escape>", lambda _: root.destroy())
    label = tk.Label(root, background="#F3F6FA", borderwidth=0, highlightthickness=0)
    label.place(x=0, y=0, width=SIZE[0], height=SIZE[1])
    root.after_idle(root.focus_force)

    def publish(image):
        label.image = ImageTk.PhotoImage(image)
        label.configure(image=label.image)

    if use_demo:
        publish(demo(fonts))
        root.mainloop()
        return
    sensors = SensorMonitor(settings_store.path.with_name("sensors.json"))
    dashboard = Dashboard(fonts, cache, publish, settings_store, sensors)

    def tap(event):
        action = touch_action(event.x, event.y, dashboard.tab)
        if action in ("school", "meal-school", "weather"):
            SettingsSheet(root, dashboard, action)
        elif action == "refresh":
            dashboard.request_refresh()
        elif action == "shutdown":
            confirm_shutdown(root, dashboard.workers)
        else:
            dashboard.navigate(action)

    drag_start = None
    dragging = False

    def press(event):
        nonlocal drag_start, dragging
        drag_start = event.y if dashboard.tab == "meals" and MEAL_BODY[0] <= event.y < MEAL_BODY[1] else None
        dragging = False

    def drag(event):
        nonlocal drag_start, dragging
        if drag_start is not None and (dragging or abs(drag_start - event.y) >= 7):
            dashboard.scroll_meals(drag_start - event.y)
            drag_start = event.y
            dragging = True

    def release(event):
        if not dragging:
            tap(event)

    def wheel(event, direction):
        if dashboard.tab == "meals" and MEAL_BODY[0] <= event.y < MEAL_BODY[1]:
            dashboard.scroll_meals(direction * 45)

    label.bind("<ButtonPress-1>", press)
    label.bind("<B1-Motion>", drag)
    label.bind("<ButtonRelease-1>", release)
    label.bind("<MouseWheel>", lambda event: wheel(event, -1 if event.delta > 0 else 1))
    label.bind("<Button-4>", lambda event: wheel(event, -1))
    label.bind("<Button-5>", lambda event: wheel(event, 1))

    def update():
        dashboard.poll()
        root.after(250, update)

    sensors.start()
    try:
        update()
        root.mainloop()
    finally:
        sensors.close()
        dashboard.workers.shutdown(wait=False, cancel_futures=True)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    parser = argparse.ArgumentParser(description="Raspberry Pi 주간 시간표")
    parser.add_argument("--demo", action="store_true", help="예시 데이터로 화면 표시")
    parser.add_argument("--png", type=Path, help="480×800 시안을 PNG로 저장")
    parser.add_argument("--font", type=Path)
    parser.add_argument("--bold-font", type=Path)
    parser.add_argument("--fetch-week", type=int, choices=(0, 1), help=argparse.SUPPRESS)
    parser.add_argument("--classroom", help=argparse.SUPPRESS)
    parser.add_argument("--search-schools", help=argparse.SUPPRESS)
    parser.add_argument("--check-parser", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    settings_root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    settings_store = Cache(settings_root / "pi-timetable" / "settings.json")
    if args.fetch_week is not None or args.search_schools is not None or args.check_parser:
        load_parser_path()
        try:
            if args.check_parser:
                classroom = DEFAULT_SETTINGS.classroom
                if not any(school.code == classroom.code for school in search_schools(classroom.school)):
                    raise RuntimeError("Parser compatibility check could not find the reference school")
                fetch_week(0, classroom)
                result = {"ok": True}
            elif args.search_schools is not None:
                result = [asdict(school) for school in search_schools(args.search_schools)]
            else:
                classroom = (Classroom(**json.loads(args.classroom)) if args.classroom
                             else load_settings(settings_store).classroom)
                result = encode_week(fetch_week(args.fetch_week, classroom))
            print(json.dumps(result, ensure_ascii=False))
        except (OSError, RuntimeError, KeyError, IndexError, TypeError, ValueError) as error:
            LOG.error("%s", error)
            cause = error.reason if isinstance(error, URLError) else error
            if args.fetch_week is not None and (
                isinstance(cause, (ConnectionError, TimeoutError))
                or str(error) == "Encrypted response protocol mismatch"
            ):
                return RETRYABLE_PARSER_EXIT
            return 1
        return 0
    defaults = Fonts()
    fonts = Fonts(args.font or defaults.regular, args.bold_font or defaults.bold)
    if args.png:
        demo(fonts).save(args.png)
        return 0
    cache_root = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    show(fonts, args.demo, Cache(cache_root / "pi-timetable" / "dashboard.json"), settings_store)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
