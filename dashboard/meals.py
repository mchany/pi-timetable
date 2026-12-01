import asyncio
import os
import re
from dataclasses import dataclass
from datetime import date
from html import unescape


@dataclass(frozen=True)
class MealSchool:
    name: str
    office: str
    code: str
    region: str = ""

    def __post_init__(self):
        if (not isinstance(self.name, str) or not self.name.strip()
                or not isinstance(self.office, str) or not re.fullmatch(r"[A-Z]\d{2}", self.office)
                or not isinstance(self.code, str) or not re.fullmatch(r"\d{7}", self.code)
                or not isinstance(self.region, str)):
            raise ValueError("Invalid NEIS school")


DEFAULT_MEAL_SCHOOL = MealSchool("중일고등학교", "G10", "7430065", "대전광역시")


@dataclass(frozen=True)
class MealMenu:
    day: date
    lunch: tuple[str, ...] = ()
    dinner: tuple[str, ...] = ()


def read_menu(rows, day):
    by_meal = {"2": [], "3": []}
    ymd = day.strftime("%Y%m%d")
    for row in rows:
        code = str(row.MMEAL_SC_CODE)
        if code in by_meal and str(row.MLSV_YMD) == ymd:
            plain = re.sub(r"<br\s*/?>", "\n", unescape(row.DDISH_NM), flags=re.IGNORECASE)
            by_meal[code].extend(line.strip() for line in plain.splitlines() if line.strip())
    return MealMenu(day, tuple(dict.fromkeys(by_meal["2"])), tuple(dict.fromkeys(by_meal["3"])))


def dish_name(raw):
    # Keep the original NEIS string in the cache, including its allergy suffix.
    name = re.sub(r"\s*(?:\(\s*\d{1,2}(?:\.\d{1,2})*\.?\s*\)|(?<!\d)\d{1,2}(?:\.\d{1,2})*\.)\s*$", "", raw)
    return name or raw


def encode_menu(menu):
    return {"day": menu.day.isoformat(), "lunch": menu.lunch, "dinner": menu.dinner}


def decode_menu(values):
    lunch, dinner = values["lunch"], values["dinner"]
    if not all(isinstance(items, (list, tuple)) and all(isinstance(item, str) for item in items)
               for items in (lunch, dinner)):
        raise ValueError("Invalid cached NEIS menu")
    return MealMenu(date.fromisoformat(values["day"]), tuple(lunch), tuple(dinner))


def neis_client():
    from neispy import Neispy

    key = os.environ.get("NEIS_API_KEY")
    return Neispy(KEY=key) if key else Neispy()


async def school_rows(neis, query):
    from neispy.error import DataNotFound

    try:
        result = await neis.schoolInfo(SCHUL_NM=query, pSize=5)
    except DataNotFound:
        return []
    schools = {}
    for row in result.schoolInfo[1].row:
        school = MealSchool(row.SCHUL_NM, row.ATPT_OFCDC_SC_CODE, row.SD_SCHUL_CODE, row.LCTN_SC_NM)
        schools[(school.office, school.code)] = school
    return list(schools.values())


async def query_schools(query):
    async with neis_client() as neis:
        return await school_rows(neis, query)


async def query_menu(school, day):
    from neispy.error import DataNotFound

    async with neis_client() as neis:
        if isinstance(school, str):
            matches = [item for item in await school_rows(neis, school) if item.name == school]
            if len(matches) != 1:
                raise ValueError("Select the school for NEIS meals")
            school = matches[0]
        try:
            result = await neis.mealServiceDietInfo(
                ATPT_OFCDC_SC_CODE=school.office, SD_SCHUL_CODE=school.code,
                MLSV_YMD=day.strftime("%Y%m%d"), pSize=5,
            )
        except DataNotFound:
            return MealMenu(day)
        return read_menu(result.mealServiceDietInfo[1].row, day)


def search_meal_schools(query):
    return asyncio.run(asyncio.wait_for(query_schools(query), timeout=12))


def fetch_meals(school, day):
    return asyncio.run(asyncio.wait_for(query_menu(school, day), timeout=15))
