import logging
import subprocess
import sys
import tempfile
from pathlib import Path

from .parser_runtime import active_parser_path, installed_version, parser_root, run_parser

LOG = logging.getLogger(__name__)


def update_parser(root):
    current = installed_version(active_parser_path(root))
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="stage-", dir=root) as directory:
        stage = Path(directory)
        packages = stage / "packages"
        packages.mkdir()
        subprocess.run(
            [sys.executable, "-m", "pip", "--isolated", "install", "--disable-pip-version-check",
             "--index-url", "https://pypi.org/simple", "--only-binary=:all:", "--upgrade",
             "--target", str(packages), f"pycomcigan>={current}"],
            check=True, timeout=210,
        )
        candidate = installed_version(packages)
        if candidate == current:
            LOG.info("pycomcigan %s is already active", current)
            return current

        run_parser("--check-parser", candidate=packages, timeout=60)
        build = root / f"build-{stage.name.removeprefix('stage-')}"
        packages.replace(build)
        pointer = stage / "current.txt"
        pointer.write_text(build.name + "\n", encoding="ascii")
        pointer.replace(root / "current.txt")
        LOG.info("Activated pycomcigan %s (previous: %s)", candidate, current)
        return candidate


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    try:
        update_parser(parser_root())
    except subprocess.CalledProcessError as error:
        LOG.error("Parser update failed (%s): %s", error.returncode, (error.stderr or "").strip())
        return 1
    except Exception:
        LOG.exception("Parser update failed")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
