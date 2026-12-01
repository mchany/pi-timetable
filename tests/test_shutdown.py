import subprocess
import unittest
from unittest.mock import patch

from dashboard.hardware import ShutdownError, poweroff


class PowerOffTests(unittest.TestCase):
    @patch("dashboard.hardware.subprocess.run")
    def test_requests_normal_noninteractive_logind_shutdown(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, "", "")
        poweroff()
        self.assertEqual(run.call_count, 1)
        command = run.call_args.args[0]
        self.assertEqual(command[-3:], ["PowerOff", "b", "false"])
        self.assertIn("--allow-interactive-authorization=no", command)
        self.assertNotIn("--force", command)

    @patch("dashboard.hardware.subprocess.run")
    def test_permission_failure_reports_logind_error_and_capability(self, run):
        run.side_effect = [
            subprocess.CompletedProcess([], 1, "", "Call failed: Interactive authentication required.\n"),
            subprocess.CompletedProcess([], 0, 's "challenge"\n', ""),
        ]
        with self.assertRaisesRegex(ShutdownError, "Interactive authentication required.*challenge"):
            poweroff()
        self.assertEqual(run.call_args.args[0][-1], "CanPowerOff")

    @patch("dashboard.hardware.subprocess.run", side_effect=subprocess.TimeoutExpired("busctl", 12))
    def test_timeout_does_not_retry_the_shutdown(self, run):
        with self.assertRaisesRegex(ShutdownError, "응답 시간 초과"):
            poweroff()
        self.assertEqual(run.call_count, 1)
