import json
import math
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
from zoneinfo import ZoneInfo

from .meals import MealSchool

SEOUL = ZoneInfo("Asia/Seoul")
SCHOOL = "중일고등학교"
SCHOOL_CODE = 29318
GRADE = 2
CLASS = 1
LOCATION = "대전 관평동"
LATITUDE, LONGITUDE = 36.42317, 127.38876


@dataclass(frozen=True)
class Location:
    name: str
    latitude: float
    longitude: float

    def __post_init__(self):
        if (not isinstance(self.name, str) or not self.name.strip()
                or type(self.latitude) not in (int, float) or not -90 <= self.latitude <= 90
                or type(self.longitude) not in (int, float) or not -180 <= self.longitude <= 180):
            raise ValueError("Invalid location")


@dataclass(frozen=True)
class School:
    name: str
    code: int
    region: str = ""


@dataclass(frozen=True)
class Classroom:
    school: str
    code: int
    grade: int
    number: int

    def __post_init__(self):
        if (not isinstance(self.school, str) or not self.school.strip()
                or type(self.code) is not int or self.code < 1
                or type(self.grade) is not int or not 1 <= self.grade <= 6
                or type(self.number) is not int or not 1 <= self.number <= 99):
            raise ValueError("Invalid classroom")


@dataclass(frozen=True)
class Settings:
    location: Location
    classroom: Classroom
    meal_school: MealSchool | None = None


DEFAULT_SETTINGS = Settings(Location(LOCATION, LATITUDE, LONGITUDE),
                            Classroom(SCHOOL, SCHOOL_CODE, GRADE, CLASS))


def load_settings(store):
    saved = store.read()
    try:
        location = Location(**saved["location"])
    except (KeyError, TypeError, ValueError):
        location = DEFAULT_SETTINGS.location
    try:
        classroom = Classroom(**saved["classroom"])
    except (KeyError, TypeError, ValueError):
        classroom = DEFAULT_SETTINGS.classroom
    try:
        meal_school = MealSchool(**saved["meal_school"])
    except (KeyError, TypeError, ValueError):
        meal_school = None
    return Settings(location, classroom, meal_school)


def save_settings(store, settings):
    store.write(asdict(settings))


def school_results(rows):
    result = {}
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) != 4:
            continue
        _, region, name, code = row
        if type(code) is int and code > 0 and isinstance(name, str) and name.strip() and isinstance(region, str):
            result[code] = School(name, code, region)
    return list(result.values())


def search_schools(query):
    from pycomcigan import get_school_code

    return school_results(get_school_code(query.strip()))


CITY_ALIASES = {
    "서울": "Seoul", "부산": "Busan", "대구": "Daegu", "인천": "Incheon",
    "광주": "Gwangju", "대전": "Daejeon", "울산": "Ulsan", "세종": "Sejong",
    "제주": "Jeju",
}


def location_results(rows, query):
    *qualifiers, term = query.split()
    result = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("country_code") != "KR":
            continue
        name = row.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        admin = tuple(dict.fromkeys(
            item for key in ("admin1", "admin2", "admin3", "admin4")
            if isinstance(item := row.get(key), str) and item and item != name
        ))
        parent = " ".join(admin)
        if not all(part in parent for part in qualifiers):
            continue
        if name.casefold() == CITY_ALIASES.get(term, "").casefold():
            name = term
        try:
            location = Location(" ".join((*admin, name)), row["latitude"], row["longitude"])
        except (KeyError, TypeError, ValueError):
            continue
        result[(location.latitude, location.longitude)] = location
    return list(result.values())


def search_locations(query):
    terms = query.split()
    if not terms:
        return []
    if query in ("관평동", "대전 관평동", "대전광역시 관평동", "대전 유성구 관평동"):
        return [DEFAULT_SETTINGS.location]
    params = urlencode({
        "name": CITY_ALIASES.get(terms[-1], terms[-1]), "countryCode": "KR",
        "language": "ko", "count": 20,
    })
    with urlopen(f"https://geocoding-api.open-meteo.com/v1/search?{params}", timeout=10) as response:
        payload = json.load(response)
    return location_results(payload.get("results", []), query)


@dataclass(frozen=True)
class Week:
    monday: date
    rows: tuple[tuple[str, ...], ...]
    fetched: datetime | None = None
    teachers: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True)
class Weather:
    temperature: float
    label: str
    time: datetime


def monday_of(day):
    return day - timedelta(days=day.weekday())


def select_week(today, weeks, offset=None):
    monday = monday_of(today)
    by_date = {week.monday: week for week in weeks}
    if offset is not None:
        return by_date.get(monday + timedelta(weeks=offset))
    if today.weekday() >= 5 and monday + timedelta(days=7) in by_date:
        return by_date[monday + timedelta(days=7)]
    return by_date.get(monday)


def read_week(timetable, grade, class_number, fetched=None):
    value = str(timetable.start_date).strip()
    match = re.fullmatch(r"(\d{4})[-./]?(\d{1,2})[-./]?(\d{1,2})", value)
    if not match:
        raise ValueError("Unsupported timetable start date format")
    start = date(*(int(part) for part in match.groups()))
    rows = [[""] * 5 for _ in range(8)]
    teachers = [[""] * 5 for _ in rows]
    days = timetable.timetable[grade][class_number]
    for day in range(1, 6):
        if day >= len(days):
            continue
        for lesson in days[day]:
            if 1 <= lesson.period <= len(rows):
                period = lesson.period - 1
                subject = " ".join(lesson.subject.split())
                rows[period][day - 1] = subject
                teacher = getattr(lesson, "teacher", "")
                teachers[period][day - 1] = " ".join(teacher.split()) if subject and isinstance(teacher, str) else ""
    if not any(any(row) for row in rows):
        raise ValueError("No published lessons for this class")
    if not any(rows[-1]):
        rows.pop()
        teachers.pop()
    return Week(monday_of(start), tuple(tuple(row) for row in rows), fetched,
                tuple(tuple(row) for row in teachers))


def fetch_week(week_number, classroom=DEFAULT_SETTINGS.classroom):
    from pycomcigan import TimeTable

    class CompatibleTimeTable(TimeTable):
        @staticmethod
        def _get_comcigan_codes(content):
            return read_parser_codes(content, TimeTable._get_comcigan_codes)

    timetable = CompatibleTimeTable(classroom.school, school_code=classroom.code, week_num=week_number)
    return read_week(timetable, classroom.grade, classroom.number, datetime.now(SEOUL))


def read_parser_codes(content, upstream):
    normalized = content
    try:
        return upstream(normalized)
    except RuntimeError as error:
        if str(error).startswith("Unable to parse Comcigan update data"):
            fields = set(re.findall(
                r"\bda1\s*=\s*[\w$]+\s*\(\s*[\w$]+\.([\w$]+)\s*\)\s*\|\|\s*['\"]0['\"]",
                content,
            ))
            if len(fields) != 1:
                raise
            normalized += f"\n;da1=H시간표.{fields.pop()};"
        elif not timetable_reference_error(error):
            raise

    try:
        return upstream(normalized)
    except RuntimeError as error:
        if not timetable_reference_error(error):
            raise
        # Match adjacent lesson reads whose values are used in the change comparison.
        indexes = r"\s*\[\s*학년\s*\]\s*\[\s*반\s*\]\s*\[\s*요일\s*\]\s*\[\s*교시\s*\]"
        pairs = {
            (match["current"], match["original"])
            for match in re.finditer(
                r"(?P<old_var>[\w$]+)\s*=\s*(?P<decoder>[\w$]+)\(\s*자료\.(?P<original>[\w$]+)"
                + indexes + r"\s*\)\s*;\s*"
                r"(?P<new_var>[\w$]+)\s*=\s*(?P=decoder)\(\s*자료\.(?P<current>[\w$]+)"
                + indexes + r"\s*\)\s*;.{0,900}?"
                r"\(\s*(?P=new_var)\s*,\s*(?P=old_var)\s*,\s*자료\.변경알림\s*\)",
                content,
                re.DOTALL,
            )
        }
        if len(pairs) != 1:
            raise
        current, original = pairs.pop()
        if current == original:
            raise
        # Only normalize identifiers for the existing parser. The page is never executed.
        return upstream(normalized + f"\n;일일자료=Q자료(자료.{current});원자료=Q자료(자료.{original});")


def timetable_reference_error(error):
    return str(error).startswith((
        "Unable to parse Comcigan current timetable",
        "Unable to parse Comcigan original timetable",
    ))


WEATHER_LABELS = {
    0: "맑음", 1: "대체로 맑음", 2: "구름 조금", 3: "흐림",
    45: "안개", 48: "안개", 51: "이슬비", 53: "이슬비", 55: "이슬비",
    56: "어는 이슬비", 57: "어는 이슬비", 61: "비", 63: "비", 65: "강한 비",
    66: "어는 비", 67: "어는 비", 71: "눈", 73: "눈", 75: "강한 눈", 77: "눈",
    80: "소나기", 81: "소나기", 82: "강한 소나기", 85: "눈 소나기", 86: "눈 소나기",
    95: "뇌우", 96: "뇌우·우박", 99: "뇌우·우박",
}


def parse_weather(payload):
    current = payload["current"]
    temperature = current["temperature_2m"]
    code = current["weather_code"]
    if type(temperature) not in (float, int) or not math.isfinite(temperature) or type(code) is not int:
        raise ValueError("Invalid current weather")
    time = datetime.fromisoformat(current["time"])
    time = time.replace(tzinfo=SEOUL) if time.tzinfo is None else time.astimezone(SEOUL)
    return Weather(temperature, WEATHER_LABELS.get(code, "날씨 정보 없음"), time)


def fetch_weather(location=DEFAULT_SETTINGS.location):
    params = urlencode({
        "latitude": location.latitude, "longitude": location.longitude, "timezone": "Asia/Seoul",
        "current": "temperature_2m,weather_code",
    })
    with urlopen(f"https://api.open-meteo.com/v1/forecast?{params}", timeout=10) as response:
        return parse_weather(json.load(response))


class Cache:
    def __init__(self, path: Path):
        self.path = path

    def read(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def write(self, data):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=self.path.parent, delete=False,
        ) as temporary:
            name = Path(temporary.name)
            try:
                json.dump(data, temporary, ensure_ascii=False)
                temporary.flush()
                os.fsync(temporary.fileno())
                temporary.close()
                os.replace(name, self.path)
            finally:
                name.unlink(missing_ok=True)


def encode_week(week):
    return {
        "monday": week.monday.isoformat(), "rows": week.rows,
        "fetched": week.fetched.isoformat() if week.fetched else None,
        "teachers": week.teachers,
    }


def is_week_grid(grid, allowed_lengths):
    return isinstance(grid, (list, tuple)) and len(grid) in allowed_lengths and all(
        isinstance(row, (list, tuple)) and len(row) == 5 and all(isinstance(cell, str) for cell in row)
        for row in grid
    )


def decode_week(value):
    rows = value["rows"]
    if not is_week_grid(rows, (7, 8)):
        raise ValueError("Invalid cached timetable")
    teachers = value.get("teachers")
    teacher_grid = tuple(tuple(row) for row in teachers) if is_week_grid(teachers, (len(rows),)) else ()
    fetched = datetime.fromisoformat(value["fetched"]) if value.get("fetched") else None
    return Week(date.fromisoformat(value["monday"]), tuple(tuple(row) for row in rows), fetched, teacher_grid)


def encode_weather(weather):
    return {"temperature": weather.temperature, "label": weather.label,
            "time": weather.time.isoformat()}


def decode_weather(value):
    temperature = value["temperature"]
    label = value["label"]
    time = datetime.fromisoformat(value["time"])
    if type(temperature) not in (float, int) or not math.isfinite(temperature) or not isinstance(label, str) or time.tzinfo is None:
        raise ValueError("Invalid cached weather")
    return Weather(temperature, label, time.astimezone(SEOUL))
