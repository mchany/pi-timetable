import json
import os
import re
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, distributions, version
from pathlib import Path

from packaging.version import Version

from .data import School


def parser_root():
    return Path.home() / ".local" / "share" / "pi-timetable" / "parser"


def active_parser_path(root=None):
    root = root if root is not None else parser_root()
    try:
        name = (root / "current.txt").read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return None
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
        return None
    candidate = root / name
    return candidate if candidate.is_dir() else None


def load_parser_path():
    override = os.environ.get("PI_TIMETABLE_PARSER_CANDIDATE")
    path = Path(override) if override else active_parser_path()
    if path is None:
        return
    if not override:
        try:
            candidate = Version(installed_version(path))
        except PackageNotFoundError:
            return
        try:
            if candidate < Version(installed_version()):
                return
        except PackageNotFoundError:
            pass
    sys.path.insert(0, str(path))


def installed_version(path=None):
    if path is None:
        return version("pycomcigan")
    for package in distributions(path=[str(path)]):
        if package.metadata["Name"].lower() == "pycomcigan":
            return package.version
    raise PackageNotFoundError("pycomcigan")


def run_parser(*arguments, candidate=None, timeout=35):
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    if candidate is not None:
        env["PI_TIMETABLE_PARSER_CANDIDATE"] = str(candidate)
    result = subprocess.run(
        [sys.executable, "-m", "dashboard", *arguments], env=env, timeout=timeout,
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return json.loads(result.stdout)


def query_schools(query):
    return [School(**item) for item in run_parser(f"--search-schools={query}")]
