import logging
import tkinter as tk
from dataclasses import replace

from .data import Classroom, School, search_locations
from .hardware import ShutdownError, poweroff
from .keyboard import KEY_ROWS, LATIN_ROWS, SHIFTED, compose
from .meals import search_meal_schools
from .parser_runtime import query_schools

BACKGROUND = "#F3F6FA"
INK = "#17253B"
BLUE = "#174DB5"
FONT = "NanumGothic"
LOG = logging.getLogger(__name__)


def button(parent, label, command, primary=False):
    return tk.Button(parent, text=label, command=command, font=(FONT, 15, "bold"),
                     relief="flat", bd=0, padx=8, pady=9, takefocus=False,
                     bg=BLUE if primary else "#E3EBF6", fg="white" if primary else INK,
                     activebackground="#B9D2FA", activeforeground=INK)


def sheet(root, title):
    window = tk.Toplevel(root, bg=BACKGROUND)
    window.overrideredirect(True)
    window.geometry("480x800+0+0")
    window.transient(root)
    window.lift()
    window.grab_set()
    window.bind("<Escape>", lambda event: window.destroy())
    bar = tk.Frame(window, bg=BACKGROUND)
    bar.pack(fill="x", padx=20, pady=(18, 10))
    tk.Label(bar, text=title, font=(FONT, 22, "bold"), bg=BACKGROUND, fg=INK).pack(side="left")
    button(bar, "닫기", window.destroy).pack(side="right")
    return window


class Keyboard:
    def __init__(self, container, entry, query, submit):
        self.frame = tk.Frame(container, bg=BACKGROUND)
        self.frame.pack(side="bottom", fill="x", padx=10, pady=(5, 14))
        self.entry, self.query, self.submit = entry, query, submit
        self.keys = []
        self.prefix = None
        self.korean, self.shift = True, False
        self.entry.bind("<KeyPress>", self.commit, add="+")
        self.entry.bind("<Return>", lambda _: submit(), add="+")
        self.draw()

    def commit(self, _=None):
        self.prefix = None
        self.keys.clear()

    def type_key(self, key):
        if self.prefix is None:
            self.prefix = self.query.get()
        self.keys.append(key)
        self.query.set(self.prefix + compose(self.keys))
        self.entry.icursor("end")
        if self.shift:
            self.shift = False
            self.draw()
        self.entry.focus_set()

    def erase(self):
        if self.keys:
            self.keys.pop()
            self.query.set(self.prefix + compose(self.keys))
        else:
            self.query.set(self.query.get()[:-1])
            self.commit()
        self.entry.icursor("end")
        self.entry.focus_set()

    def draw(self):
        for child in self.frame.winfo_children():
            child.destroy()
        for letters in (KEY_ROWS if self.korean else LATIN_ROWS):
            row = tk.Frame(self.frame, bg=BACKGROUND)
            row.pack(fill="x", pady=2)
            for col, letter in enumerate(letters):
                row.columnconfigure(col, weight=1, uniform="key")
                upper = SHIFTED.get(letter, letter) if self.korean else letter.upper()
                key = upper if self.shift else letter
                button(row, key, lambda key=key: self.type_key(key)).grid(
                    row=0, column=col, sticky="ew", padx=2)
        row = tk.Frame(self.frame, bg=BACKGROUND)
        row.pack(fill="x", pady=2)
        for label, action in (
            ("영문" if self.korean else "한글", self.change_language),
            ("Shift", self.change_shift), ("띄어쓰기", lambda: self.type_key(" ")),
            ("지우기", self.erase), ("검색", self.submit),
        ):
            button(row, label, action, label == "검색").pack(side="left", fill="x", expand=True, padx=2)

    def change_language(self):
        self.commit()
        self.korean = not self.korean
        self.shift = False
        self.draw()

    def change_shift(self):
        self.shift = not self.shift
        self.draw()


def when_done(window, future, callback):
    if future.done():
        callback(future)
    else:
        window.after(100, lambda: when_done(window, future, callback))


class SettingsSheet:
    def __init__(self, root, dashboard, kind):
        self.dashboard, self.kind = dashboard, kind
        self.is_school = kind == "school"
        self.is_meal_school = kind == "meal-school"
        title = {"school": "학교·학급 설정", "meal-school": "급식 학교 선택", "weather": "날씨 지역 설정"}
        self.window = sheet(root, title[kind])
        self.query = tk.StringVar(self.window)
        self.message = tk.StringVar(self.window)
        self.selected = tk.StringVar(self.window)
        self.results = []
        self.search_job = None
        settings = dashboard.settings
        room = settings.classroom
        self.choice = School(room.school, room.code) if self.is_school else settings.location
        if self.is_meal_school:
            self.choice = settings.meal_school
        self.grade = tk.IntVar(self.window, room.grade)
        self.number = tk.IntVar(self.window, room.number)
        self.selected.set(self.choice.name if self.choice else room.school)

        row = tk.Frame(self.window, bg=BACKGROUND)
        row.pack(fill="x", padx=20, pady=(3, 7))
        self.entry = tk.Entry(row, textvariable=self.query, font=(FONT, 19), relief="flat", bd=8)
        self.entry.pack(side="left", fill="x", expand=True)
        self.search_button = button(row, "검색", self.search, True)
        self.search_button.pack(side="right", padx=(8, 0))
        self.message.set("학교 이름을 입력하세요" if self.is_school or self.is_meal_school else "예: 대전 관평동")
        tk.Label(self.window, textvariable=self.message, font=(FONT, 13), fg=INK,
                 bg=BACKGROUND, anchor="w", wraplength=440).pack(fill="x", padx=20, pady=(0, 5))

        actions = tk.Frame(self.window, bg=BACKGROUND)
        actions.pack(side="bottom", fill="x", padx=20, pady=(0, 16))
        self.save_button = button(actions, "저장", self.save, True)
        self.save_button.pack(side="right")
        if self.choice is None:
            self.save_button.configure(state="disabled")
        tk.Label(actions, textvariable=self.selected, font=(FONT, 14, "bold"), fg=INK, bg=BACKGROUND,
                 wraplength=320, justify="left", anchor="w").pack(side="left")
        if self.is_school:
            numbers = tk.Frame(self.window, bg=BACKGROUND)
            numbers.pack(side="bottom", fill="x", padx=20, pady=(0, 9))
            self.stepper(numbers, "학년", self.grade, 6)
            self.stepper(numbers, "반", self.number, 99)
        Keyboard(self.window, self.entry, self.query, self.search)

        content = tk.Frame(self.window, bg=BACKGROUND)
        content.pack(fill="both", expand=True, padx=20, pady=(4, 8))
        scrollbar = tk.Scrollbar(content, width=21)
        scrollbar.pack(side="right", fill="y")
        self.list = tk.Listbox(content, height=4, font=(FONT, 17), activestyle="none",
                               relief="flat", exportselection=False, yscrollcommand=scrollbar.set)
        self.list.pack(side="left", fill="both", expand=True)
        scrollbar.configure(command=self.list.yview)
        self.list.bind("<<ListboxSelect>>", self.select)
        self.window.after_idle(self.entry.focus_force)

    def stepper(self, parent, label, value, maximum):
        group = tk.Frame(parent, bg=BACKGROUND)
        group.pack(side="left", fill="x", expand=True)
        tk.Label(group, text=label, font=(FONT, 14, "bold"), bg=BACKGROUND, fg=INK).pack(side="left")
        button(group, "−", lambda: value.set(max(1, value.get() - 1))).pack(side="left", padx=(5, 0))
        tk.Spinbox(group, from_=1, to=maximum, textvariable=value, font=(FONT, 16),
                   width=3, justify="center", relief="flat", state="readonly").pack(side="left", ipady=5)
        button(group, "+", lambda: value.set(min(maximum, value.get() + 1))).pack(side="left")

    def search(self):
        if self.search_job is not None:
            return
        query = " ".join(self.query.get().split())
        if len(query) < 2:
            self.message.set("두 글자 이상 입력하세요")
            return
        self.list.delete(0, "end")
        self.results = []
        self.message.set("검색 중…")
        self.search_button.configure(state="disabled")
        self.save_button.configure(state="disabled")
        search = {"school": query_schools, "meal-school": search_meal_schools, "weather": search_locations}
        self.search_job = self.dashboard.workers.submit(search[self.kind], query)
        when_done(self.window, self.search_job, self.display_results)

    def display_results(self, future):
        self.search_job = None
        self.search_button.configure(state="normal")
        self.save_button.configure(state="normal" if self.choice is not None else "disabled")
        try:
            self.results = future.result()
        except Exception:
            self.message.set("검색에 실패했습니다. 연결을 확인한 뒤 다시 시도하세요.")
            return
        if not self.results:
            self.message.set("검색 결과가 없습니다. 다른 이름으로 검색하세요.")
            return
        self.choice = None
        self.save_button.configure(state="disabled")
        self.selected.set("결과를 선택하세요")
        self.message.set(f"검색 결과 {len(self.results)}개")
        for result in self.results:
            region = f" · {result.region}" if (self.is_school or self.is_meal_school) and result.region else ""
            self.list.insert("end", result.name + region)

    def select(self, _):
        index = self.list.curselection()
        if index:
            self.choice = self.results[index[0]]
            self.selected.set(self.choice.name)
            self.save_button.configure(state="normal")

    def save(self):
        if self.choice is None:
            return
        try:
            settings = self.dashboard.settings
            if self.is_school:
                classroom = Classroom(self.choice.name, self.choice.code, self.grade.get(), self.number.get())
                settings = replace(settings, classroom=classroom)
            elif self.is_meal_school:
                settings = replace(settings, meal_school=self.choice)
            else:
                settings = replace(settings, location=self.choice)
            self.dashboard.apply_settings(settings)
        except (ValueError, tk.TclError):
            self.message.set("학년과 반을 확인하세요")
            return
        except OSError:
            self.message.set("설정을 저장할 수 없습니다")
            return
        self.window.destroy()


def confirm_shutdown(root, workers):
    window = sheet(root, "시스템 종료")
    message = tk.StringVar(window, "라즈베리 파이를 종료할까요?")
    tk.Label(window, textvariable=message, font=(FONT, 19), wraplength=420,
             bg=BACKGROUND, fg=INK).pack(pady=(190, 24))

    def finish(future):
        try:
            future.result()
        except ShutdownError as error:
            LOG.error("시스템 종료 실패: %s", error)
            message.set(f"종료 요청이 실패했습니다.\n{str(error)[:220]}")
            confirm.configure(state="normal")

    def shutdown():
        confirm.configure(state="disabled")
        message.set("종료 요청 중…")
        when_done(window, workers.submit(poweroff), finish)

    actions = tk.Frame(window, bg=BACKGROUND)
    actions.pack()
    button(actions, "취소", window.destroy).pack(side="left", padx=8)
    confirm = button(actions, "시스템 종료", shutdown, True)
    confirm.pack(side="left", padx=8)
