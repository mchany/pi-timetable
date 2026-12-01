import tempfile
import unittest
from concurrent.futures import Future
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from dashboard.__main__ import Dashboard, query_weeks
from dashboard.data import SEOUL, Cache, fetch_weather
from dashboard.parser_runtime import load_parser_path
from dashboard.parser_update import update_parser


class SchedulingTests(unittest.TestCase):
    def test_old_update_cannot_override_newer_installed_version(self):
        candidate = Path("old-parser")
        with patch("dashboard.parser_runtime.active_parser_path", return_value=candidate), \
                patch("dashboard.parser_runtime.installed_version", side_effect=["1.4.9", "1.4.10"]), \
                patch("dashboard.parser_runtime.sys.path") as search_path:
            load_parser_path()
        search_path.insert.assert_not_called()

    def test_requeries_on_the_hour_even_if_the_previous_request_is_running(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            dashboard = Dashboard(None, Cache(path / "cache.json"), lambda _: None,
                                  Cache(path / "settings.json"))
            jobs = {}

            def submit(operation, *_):
                job = Future()
                jobs.setdefault(operation, []).append(job)
                return job

            with patch.object(dashboard.workers, "submit", side_effect=submit), \
                    patch("dashboard.__main__.render"):
                dashboard.poll(datetime(2026, 11, 27, 6, 59, tzinfo=SEOUL))
                dashboard.poll(datetime(2026, 11, 27, 7, 0, tzinfo=SEOUL))
                self.assertEqual(len(jobs[fetch_weather]), 1)
                with patch("dashboard.__main__.LOG"):
                    jobs[fetch_weather][0].set_exception(TimeoutError())
                    jobs[query_weeks][0].set_result([])
                    dashboard.poll(datetime(2026, 11, 27, 7, 0, 5, tzinfo=SEOUL))
                self.assertEqual(len(jobs[fetch_weather]), 2)
                self.assertEqual(len(jobs[query_weeks]), 2)
                dashboard.poll(datetime(2026, 11, 27, 7, 20, tzinfo=SEOUL))
                self.assertEqual(len(jobs[query_weeks]), 2)
            dashboard.workers.shutdown()

    def test_failed_candidate_leaves_current_parser_and_cleans_staging(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            previous = root / "previous"
            previous.mkdir()
            (root / "current.txt").write_text("previous", encoding="ascii")
            with patch("dashboard.parser_update.installed_version", side_effect=["1.4.8", "1.4.9"]), \
                    patch("dashboard.parser_update.subprocess.run"), \
                    patch("dashboard.parser_update.run_parser", side_effect=RuntimeError("bad parser")):
                with self.assertRaisesRegex(RuntimeError, "bad parser"):
                    update_parser(root)
            self.assertEqual((root / "current.txt").read_text(encoding="ascii"), "previous")
            self.assertEqual({path.name for path in root.iterdir()}, {"previous", "current.txt"})

    def test_success_switches_candidate_and_keeps_previous_parser(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            previous = root / "previous"
            previous.mkdir()
            (root / "current.txt").write_text("previous", encoding="ascii")
            with patch("dashboard.parser_update.installed_version", side_effect=["1.4.8", "1.4.9"]), \
                    patch("dashboard.parser_update.subprocess.run"), \
                    patch("dashboard.parser_update.run_parser", return_value={"ok": True}):
                self.assertEqual(update_parser(root), "1.4.9")
            candidate = root / (root / "current.txt").read_text(encoding="ascii").strip()
            self.assertTrue(candidate.is_dir())
            self.assertNotEqual(candidate, previous)
            self.assertTrue(previous.is_dir())
