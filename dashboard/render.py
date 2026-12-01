from datetime import timedelta
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .data import LOCATION, Weather, Week, monday_of
from .meals import DEFAULT_MEAL_SCHOOL, MealMenu, dish_name

SIZE = (480, 800)
BLUE = (23, 77, 181)
INK = "#17253B"
MUTED = "#52627A"
DAYS = "월화수목금토일"
MEAL_BODY = (274, 734)
MEAL_ROW_HEIGHT = 28
TOUCH_TARGETS = {
    "weather": (280, 0, 480, 178), "school": (322, 190, 480, 260),
    "week-previous": (15, 191, 70, 243), "week-next": (255, 191, 313, 243),
    "shutdown": (10, 740, 59, 800), "refresh": (404, 740, 476, 800),
    "timetable": (172, 742, 240, 798), "meals": (240, 742, 308, 798),
}


def touch_action(x, y, tab="timetable"):
    if tab == "meals" and 290 <= x < 480 and 190 <= y < 260:
        return "meal-school"
    action = next((action for action, (left, top, right, bottom) in TOUCH_TARGETS.items()
                   if left <= x < right and top <= y < bottom), None)
    if tab == "meals":
        if action in ("week-previous", "week-next"):
            return None
    return action


def draw_footer(draw, wifi, power, refreshing, tab):
    draw.line((24, 740, 456, 740), fill="#D5DEEA")
    draw.arc((22, 757, 46, 781), -59, 240, fill=INK, width=3)
    draw.line((34, 753, 34, 767), fill=INK, width=3)

    wifi_color = BLUE if wifi == "connected" else "#77869B"
    for radius in (7, 12, 17):
        draw.arc((81 - radius, 775 - radius, 81 + radius, 775 + radius),
                 220, 320, fill=wifi_color, width=2)
    draw.ellipse((79, 774, 83, 778), fill=wifi_color)
    if wifi == "offline":
        draw.line((69, 780, 92, 757), fill=wifi_color, width=2)

    power_color = {"normal": BLUE, "low": "#AB3A21"}.get(power, "#77869B")
    draw.rounded_rectangle((108, 761, 124, 771), radius=2, outline=power_color, width=2)
    draw.line((112, 755, 112, 761), fill=power_color, width=2)
    draw.line((120, 755, 120, 761), fill=power_color, width=2)
    draw.line((116, 772, 116, 779, 122, 779), fill=power_color, width=2)

    selected_x = 206 if tab == "timetable" else 274
    draw.rounded_rectangle((selected_x - 28, 748, selected_x + 28, 789), radius=13, fill="#DBE9FF")
    calendar = BLUE if tab == "timetable" else MUTED
    draw.rounded_rectangle((194, 758, 218, 780), radius=3, outline=calendar, width=2)
    draw.line((195, 764, 217, 764), fill=calendar, width=2)
    for x in (200, 212):
        draw.line((x, 754, x, 761), fill=calendar, width=2)
    for x in (200, 206, 212):
        draw.rectangle((x - 1, 769, x + 1, 771), fill=calendar)
        draw.rectangle((x - 1, 774, x + 1, 776), fill=calendar)
    meal = BLUE if tab == "meals" else MUTED
    draw.arc((259, 751, 289, 779), 0, 180, fill=meal, width=2)
    draw.line((259, 765, 289, 765), fill=meal, width=2)
    draw.line((266, 781, 282, 781), fill=meal, width=2)

    refresh_color = "#77869B" if refreshing else BLUE
    draw.arc((426, 756, 450, 780), 35, 328, fill=refresh_color, width=3)
    draw.polygon(((451, 759), (452, 769), (442, 768)), fill=refresh_color)


class Fonts:
    def __init__(
        self,
        regular: Path = Path("/usr/share/fonts/truetype/nanum/NanumGothic.ttf"),
        bold: Path = Path("/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf"),
    ):
        self.regular, self.bold = regular, bold

    @lru_cache(maxsize=64)
    def get(self, size, bold=False):
        return ImageFont.truetype(str(self.bold if bold else self.regular), size)


def draw_subject(draw, fonts, text, x, y, width, color, bold):
    text = text or "—"
    for size in range(23, 15, -1):
        font = fonts.get(size, bold)
        if draw.textlength(text, font=font) <= width:
            draw.text((x, y), text, fill=color, font=font, anchor="mm")
            return
    lines = []
    for _ in range(2):
        if not text:
            break
        end = 0
        while end < len(text) and draw.textlength(text[:end + 1], font=font) <= width:
            end += 1
        line, text = text[:end].rstrip(), text[end:].lstrip()
        lines.append(line)
    if text:
        while draw.textlength(lines[-1] + "…", font=font) > width:
            lines[-1] = lines[-1][:-1]
        lines[-1] += "…"
    for index, line in enumerate(lines):
        draw.text((x, y + 19 * (index - (len(lines) - 1) / 2)), line,
                  fill=color, font=font, anchor="mm")


def meal_sections(menu, fonts):
    font = fonts.get(21)
    sections = []
    for title, dishes in (("중식", menu.lunch if menu else ()), ("석식", menu.dinner if menu else ())):
        lines = []
        for raw in dishes:
            remaining = dish_name(raw)
            while remaining:
                end = 1
                while end < len(remaining) and font.getlength(remaining[:end + 1]) <= 396:
                    end += 1
                lines.append(remaining[:end].rstrip())
                remaining = remaining[end:].lstrip()
        sections.append((title, lines or [f"등록된 {title} 없음" if menu else "—"], bool(lines)))
    return sections


def meal_scroll_limit(menu, fonts):
    if menu is None:
        return 0
    sections = meal_sections(menu, fonts)
    height = sum(56 + MEAL_ROW_HEIGHT * len(lines) for _, lines, _ in sections) + 14
    return max(0, height - (MEAL_BODY[1] - MEAL_BODY[0]))


def draw_meals(image, fonts, menu, scroll):
    sections = meal_sections(menu, fonts)
    height = sum(56 + MEAL_ROW_HEIGHT * len(lines) for _, lines, _ in sections) + 14
    viewport = MEAL_BODY[1] - MEAL_BODY[0]
    surface = Image.new("RGB", (SIZE[0], max(height, viewport)), "#F3F6FA")
    draw = ImageDraw.Draw(surface)
    y = 0
    for title, lines, has_menu in sections:
        card_height = 56 + MEAL_ROW_HEIGHT * len(lines)
        draw.rounded_rectangle((24, y, 456, y + card_height - 1), radius=8,
                               fill="#FFFFFF", outline="#A7B3C4", width=1)
        draw.text((42, y + 26), title, fill=INK, font=fonts.get(25, True), anchor="lm")
        for line_index, line in enumerate(lines):
            draw.text((42, y + 59 + line_index * MEAL_ROW_HEIGHT), line,
                      fill=INK if has_menu else MUTED, font=fonts.get(21), anchor="lm")
        y += card_height + 14
    offset = min(scroll, max(0, surface.height - viewport))
    image.paste(surface.crop((0, offset, SIZE[0], offset + viewport)), (0, MEAL_BODY[0]))


def render(now, class_label, week, weather, week_stale, weather_stale, fonts, *,
           location=LOCATION, wifi="unknown", power="unknown", refreshing=False,
           week_offset=0, tab="timetable", week_loading=False, meal_school=DEFAULT_MEAL_SCHOOL.name,
           meal_menu=None, meal_loading=False, meal_error=False, meal_fetched=None, meal_scroll=0,
           indoor_temperature=None):
    image = Image.new("RGB", SIZE, "#F3F6FA")
    draw = ImageDraw.Draw(image)

    def text(x, y, value, size, fill=INK, bold=False, anchor="lm"):
        draw.text((x, y), value, font=fonts.get(size, bold), fill=fill, anchor=anchor)

    draw.rectangle((0, 0, 480, 177), fill="#FFFFFF")
    draw.line((24, 177, 456, 177), fill="#D5DEEA")
    draw.line((279, 33, 279, 140), fill="#DFE6EF")
    text(24, 69, now.strftime("%H:%M"), 76, bold=True)
    text(27, 124, f"{now.month}월 {now.day}일 {DAYS[now.weekday()]}요일", 23, MUTED, True)
    name = location
    while draw.textlength(name, font=fonts.get(17, True)) > 166:
        space = name.find(" ")
        name = name[space + 1:] if space > 0 else "…" + name[2:]
    text(455, 29, name, 17, BLUE, True, "rm")
    indoor = "—" if indoor_temperature is None else f"{indoor_temperature}°C"
    outdoor = f"{weather.temperature:.0f}°C" if weather else "—"
    temperature_size = 36
    while temperature_size > 24 and any(
        draw.textlength(value, font=fonts.get(temperature_size, True)) > 86 for value in (indoor, outdoor)
    ):
        temperature_size -= 1
    text(328, 77, indoor, temperature_size, bold=True, anchor="mm")
    text(420, 77, outdoor, temperature_size, INK if weather else MUTED, True, "mm")
    text(328, 113, "실내", 17, MUTED, True, "mm")
    if weather:
        text(420, 113, weather.label, 17, MUTED, True, "mm")
        weather_label = "open-meteo.com"
        if weather_stale:
            weather_label = f"{weather.time:%m/%d %H:%M} 기준 · {weather_label}"
        text(455, 143, weather_label, 13, MUTED, False, "rm")
    else:
        text(420, 113, "실외", 17, MUTED, True, "mm")

    draw_footer(draw, wifi, power, refreshing, tab)
    if tab == "meals":
        text(24, 211, "오늘의 급식", 28, bold=True)
        text(24, 241, f"{now.month}월 {now.day}일 {DAYS[now.weekday()]}요일", 17, MUTED)
        school_label = meal_school
        school_font = fonts.get(20, True)
        if school_font.getlength(school_label) > 146:
            while school_font.getlength(school_label + "…") > 146:
                school_label = school_label[:-1]
            school_label += "…"
        text(442, 215, school_label, 20, BLUE, True, "rm")
        draw.line((449, 211, 453, 215, 449, 219), fill=BLUE, width=2)
        if meal_loading:
            text(24, 260, "급식을 불러오는 중입니다", 12, MUTED)
        elif meal_error:
            status = f"{meal_fetched:%H:%M} 저장본" if meal_menu is not None and meal_fetched else "급식을 불러오지 못했습니다"
            text(24, 260, status, 12, MUTED)
        draw_meals(image, fonts, meal_menu, meal_scroll)
        return image

    monday = monday_of(now.date())
    shown_monday = monday + timedelta(weeks=week_offset)
    friday = shown_monday + timedelta(days=4)
    text(164, 211, "다음주 시간표" if week_offset else "이번주 시간표", 28, bold=True, anchor="mm")
    caption = f"{shown_monday.month}월 {shown_monday.day}일 – {friday.month}월 {friday.day}일"
    text(164, 241, caption, 17, MUTED, False, "mm")
    detail = "새로고침 중" if refreshing else (
        f"{week.fetched:%m/%d %H:%M} 저장" if week_stale and week and week.fetched else ""
    )
    if detail:
        text(164, 260, detail, 12, MUTED, False, "mm")
    draw.line((49, 207, 39, 217, 49, 227), fill=BLUE if week_offset else "#A7B3C4", width=3)
    draw.line((279, 207, 289, 217, 279, 227), fill="#A7B3C4" if week_offset else BLUE, width=3)
    text(442, 215, class_label, 20, BLUE, True, "rm")
    draw.line((449, 211, 453, 215, 449, 219), fill=BLUE, width=2)
    if not week:
        if week_loading:
            message = "시간표를 불러오는 중입니다"
        else:
            message = "다음주 시간표를 불러오지 못했습니다" if week_offset else "시간표를 불러오지 못했습니다"
        text(240, 490, message, 23, MUTED, True, "mm")
        return image

    day_width = 78
    table_top, head_height, table_bottom = 274, 44, 733
    highlight = now.weekday() if now.weekday() < 5 and week.monday == monday else -1
    for col, heading in enumerate(("교시", *DAYS[:5])):
        x = 24 if col == 0 else 66 + (col - 1) * day_width
        width = 42 if col == 0 else day_width
        active = col != 0 and col - 1 == highlight
        draw.rectangle((x, table_top, x + width - 1, table_top + head_height - 1),
                       fill=BLUE if active else "#E6EDF6")
        center = x + width / 2
        text(center, table_top + head_height / 2, heading, 16 if col == 0 else 24,
             "#FFFFFF" if active else INK, True, "mm")
        body_top = table_top + head_height
        for index, row in enumerate(week.rows):
            y = body_top + (table_bottom - body_top) * index // len(week.rows)
            bottom = body_top + (table_bottom - body_top) * (index + 1) // len(week.rows)
            fill = "#FFFFFF" if index % 2 == 0 else "#F9FBFE"
            if active:
                fill = "#DBE9FF"
            if col == 0:
                fill = "#EAF0F7"
            draw.rectangle((x, y, x + width - 1, bottom - 1), fill=fill)
            draw.line((x, bottom - 1, x + width - 1, bottom - 1), fill="#D5DEEA")
            draw.line((x + width - 1, y, x + width - 1, bottom - 1), fill="#DCE5F1")
            if col == 0:
                text(center, (y + bottom) / 2, str(index + 1), 20, MUTED, True, "mm")
            else:
                subject = row[col - 1]
                teacher = week.teachers[index][col - 1] if subject and week.teachers else ""
                middle = (y + bottom) / 2
                draw_subject(draw, fonts, subject, center, middle - (8 if teacher else 0),
                             width - 10, "#123F91" if active else INK, active)
                if teacher:
                    font = fonts.get(14)
                    if draw.textlength(teacher, font=font) > width - 10:
                        while draw.textlength(teacher + "…", font=font) > width - 10:
                            teacher = teacher[:-1]
                        teacher += "…"
                    text(center, middle + 16, teacher, 14, MUTED, False, "mm")
    return image


def demo(fonts, *, week_offset=0, tab="timetable"):
    from datetime import date, datetime

    from .data import SEOUL

    now = datetime(2026, 11, 27, 18, 42, tzinfo=SEOUL)
    if tab == "meals":
        now = datetime(2026, 11, 30, 10, 42, tzinfo=SEOUL)
    rows = (
        ("국어", "수학", "영어", "과학", "수학"),
        ("수학", "국어", "사회", "영어", "국어"),
        ("영어", "체육", "수학", "국어", "과학"),
        ("과학", "영어", "국어", "수학", "체육"),
        ("사회", "과학", "음악", "사회", "영어"),
        ("체육", "미술", "기술", "음악", "사회"),
        ("자율", "동아리", "", "기술", ""),
    )
    sample_names = {"국어": "김○○", "수학": "이○○", "영어": "박○○", "과학": "최○○",
                    "사회": "정○○", "체육": "강○○", "음악": "윤○○", "미술": "한○○", "기술": "오○○"}
    teachers = tuple(tuple(sample_names.get(subject, "") for subject in row) for row in rows)
    monday = date(2026, 11, 23) + timedelta(weeks=week_offset)
    menu = MealMenu(now.date(),
                    ("현미밥", "어묵국", "닭갈비", "오이무침", "배추김치"),
                    ("참치주먹밥", "미소된장국", "돈가스", "양배추샐러드", "깍두기"))
    return render(now, "2학년 1반", Week(monday, rows, teachers=teachers),
                  Weather(7, "흐림", now), False, False, fonts, wifi="connected", power="normal",
                  week_offset=week_offset, tab=tab, meal_menu=menu, indoor_temperature=23)
