import re
import subprocess
from pathlib import Path

LOGIN_CALL = [
    "busctl", "--system", "--allow-interactive-authorization=no", "--timeout=10s", "call",
    "org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager",
]


def power_state(output):
    match = re.fullmatch(r"throttled=0x([a-fA-F0-9]+)", output.strip())
    if match is None:
        return "unknown"
    return "low" if int(match[1], 16) & 1 else "normal"


def wifi_state(output):
    if output.startswith("Connected to "):
        return "connected"
    if output.strip() == "Not connected.":
        return "offline"
    return "unknown"


def read_command(*args):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=2, check=True)
        return result.stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def read_power_status():
    state = power_state(read_command("vcgencmd", "get_throttled"))
    if state != "unknown":
        return state
    for device in Path("/sys/class/hwmon").glob("hwmon*"):
        try:
            if (device / "name").read_text().strip() == "rpi_volt":
                alarm = (device / "in0_lcrit_alarm").read_text().strip()
                return {"0": "normal", "1": "low"}.get(alarm, "unknown")
        except OSError:
            continue
    return "unknown"


def read_status():
    interfaces = Path("/sys/class/net")
    wireless = [path for path in interfaces.glob("*")
                if (path / "wireless").is_dir() or (path / "phy80211").exists()]
    states = []
    for path in wireless:
        state = wifi_state(read_command("iw", "dev", path.name, "link"))
        if state == "unknown":
            try:
                carrier = (path / "carrier").read_text().strip()
                state = {"1": "connected", "0": "offline"}.get(carrier, "unknown")
            except OSError:
                state = "offline" if (path / "operstate").exists() else "unknown"
        states.append(state)
    wifi = next((state for state in ("connected", "offline") if state in states), "unknown")
    return wifi, read_power_status()


class ShutdownError(RuntimeError):
    pass


def poweroff():
    try:
        result = subprocess.run(LOGIN_CALL + ["PowerOff", "b", "false"], timeout=12,
                                capture_output=True, text=True)
    except subprocess.TimeoutExpired as error:
        raise ShutdownError("종료 요청 응답 시간 초과") from error
    except OSError as error:
        raise ShutdownError(f"종료 서비스 실행 오류: {error}") from error
    if result.returncode == 0:
        return
    detail = " ".join(result.stderr.split()) or f"종료 코드 {result.returncode}"
    capability = read_command(*LOGIN_CALL, "CanPowerOff").strip()
    match = re.fullmatch(r's "(yes|no|challenge|na)"', capability)
    if match:
        detail += f" (CanPowerOff: {match[1]})"
    raise ShutdownError(detail)
