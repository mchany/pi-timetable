# Pi 시간표

Raspberry Pi 4B 4GB, DietPi 64비트, 1세대 7인치 Raspberry Pi Touch Display에서 쓰는 화면입니다. 세로 480×800에 한국 시각(24시간제), 대전 유성구 관평동 날씨, 중일고등학교 2학년 1반 시간표를 표시합니다. 담당 교사명이 제공되면 과목명 아래에 더 작은 글씨로 표시합니다. 이번주 표의 오늘 열은 파란색으로 강조됩니다. 토·일에는 게시된 다음주 표를 우선 표시합니다.

## DietPi에 설치

1. Pi를 켜고 7인치 DSI 화면에 로그인 콘솔이 보이는지 확인합니다.
2. 이 디렉터리를 Pi의 일반 사용자 홈으로 복사하고, SSH 또는 로컬 콘솔에서 그 디렉터리로 이동합니다.
3. 자동 로그인에 쓸 기존 일반 사용자 계정으로 설치합니다. 예시는 DietPi 계정 `dietpi`입니다.

   ```sh
   sudo sh deploy/install.sh dietpi
   sudo reboot
   ```

설치 스크립트는 X11, LightDM, 한글 글꼴과 Python 의존성을 설치합니다. LightDM은 다음 부팅부터 지정한 계정으로 로그인해 시간표 화면을 띄웁니다. 기존에 부팅 파티션에 적용한 DSI 오버레이와 콘솔 설정은 설치 과정에서 수정하지 않습니다.

화면 방향은 실기기에 맞춰 `left`를 기본값으로 사용합니다. 반대 방향이 필요하면 `/usr/local/bin/pi-timetable-session`의 기본값을 `right`로 바꾼 뒤 재시작합니다. 세션은 인식된 공식 DSI 터치 입력을 같은 화면에 매핑합니다.

## 화면에서 설정

- 날씨를 눌러 지역을 검색하고 저장합니다. 같은 이름의 동이 여러 곳에 있으면 `대전 관평동`처럼 상위 지역명을 함께 입력합니다. 검색은 Open-Meteo 지오코딩을 사용하며, 서비스에 등록된 지역으로 제한됩니다.
- 학년·반을 눌러 학교를 검색하고, 결과에서 지역을 확인해 학교를 선택한 뒤 학년과 반을 저장합니다.
- 시간표 제목 양옆 화살표로 이번주와 다음주를 오갈 수 있습니다. 표시 기간은 제목 아래에 보입니다. 하단 가운데의 달력과 그릇 아이콘은 각각 시간표와 급식 탭을 엽니다.
- 급식 탭은 한국 날짜 기준 오늘의 중식과 석식을 표시합니다. 급식 학교는 기본적으로 시간표 학교를 따르며, 제목 오른쪽 학교 이름을 눌러 별도로 설정할 수 있습니다. 메뉴가 길면 카드 영역을 위아래로 밀어 더 볼 수 있습니다.
- 검색창은 앱 내 한글 두벌식 및 영문 키보드를 지원합니다. 하단 오른쪽 새로고침 버튼은 두 탭에서 모두 날씨, 시간표, 급식을 다시 불러옵니다.
- 하단 왼쪽에는 종료, Wi‑Fi, 전원 상태 아이콘이 있습니다. 종료 아이콘을 누르고 확인하면 Pi가 정상 종료합니다. 종료 권한은 설치한 계정의 로컬 활성 세션에만 부여됩니다.

종료가 실패하면 화면과 실행 계정의 `~/.xsession-errors`에 오류가 표시됩니다. `CanPowerOff: challenge` 또는 권한 오류가 나오면, SSH에서 `loginctl list-sessions`를 실행해 시간표 계정의 로컬 세션이 등록됐는지 확인할 수 있습니다. 설치 스크립트는 그 등록에 필요한 `libpam-systemd`와 종료 권한 규칙을 설치합니다.

이전 설치에서 `dbus-org.freedesktop.login1.service`와 `File exists`가 함께 표시되면 DietPi의 서비스 마스크를 해제하고 서비스를 시작합니다. 재부팅하면 LightDM이 새 로그인 세션을 등록합니다.

```sh
sudo systemctl unmask dbus.service systemd-logind.service
sudo systemctl start dbus.service systemd-logind.service
systemctl is-active systemd-logind.service
sudo reboot
```

## Pi 4B 물리 켜기 버튼

평소 열린 상태의 순간 누름 버튼(NO, momentary)을 사용합니다. Pi를 정상 종료하고 USB‑C 전원을 분리한 상태에서, 버튼의 두 접점을 40핀 헤더의 **물리 5번(GPIO3)**과 **물리 6번(GND)**에 연결합니다. 2핀 버튼은 극성이 없습니다. GPIO3은 I²C SCL과 공유하므로 이 핀에 별도 장치가 연결되어 있는지 확인합니다. 기존 DSI 화면의 전원선은 그대로 연결합니다.

전원을 다시 연결해 부팅한 뒤 `rpi-eeprom-config`로 `WAKE_ON_GPIO=1`을 확인합니다. 1이면 기존 EEPROM 설정을 사용합니다. 0이거나 항목이 없을 때만 안정적인 전원을 연결한 상태에서 `sudo rpi-eeprom-config --edit`로 기존 설정을 유지하며 `WAKE_ON_GPIO=1`과 `POWER_OFF_ON_HALT=0`을 설정하고 재부팅합니다.

부팅 설정에는 이 버튼에 대한 `gpio-shutdown` 오버레이를 추가하지 않습니다. 물리 버튼은 종료 상태의 Pi를 깨우고, 실행 중에는 화면의 종료 버튼이 정상 종료를 담당합니다. 검증할 때는 실행 중 물리 버튼을 짧게 눌러 앱이 계속 동작하는지 확인한 뒤, 화면에서 종료하고 USB‑C 전원이 연결된 상태에서 물리 버튼을 다시 짧게 눌러 부팅되는지 확인합니다.

[Raspberry Pi 4B GPIO 회로도](https://datasheets.raspberrypi.com/rpi4/raspberry-pi-4-reduced-schematics.pdf) · [EEPROM 깨우기 설정](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#wake_on_gpio)

## 화면과 조회 확인

실제 시간표 없이 레이아웃을 시험하려면 X11 세션 안에서 아래 명령을 실행합니다. SSH에서는 PNG를 생성해 별도로 확인할 수 있습니다.

```sh
cd /opt/pi-timetable
.venv/bin/python -m dashboard --demo
.venv/bin/python -m dashboard --png preview.png
```

`Esc`로 화면을 닫습니다. Pi에서 앱이 뜨지 않으면 `journalctl -u lightdm -b`의 로그와 로그인 사용자의 `~/.xsession-errors`를 확인합니다. 설치된 경로에서 `.venv/bin/python -m dashboard --fetch-week 0`으로 시간표 조회만 시험할 수 있습니다.

기본값은 중일고등학교 2학년 1반과 관평동 행정복지센터 기준 좌표(36.42317, 127.38876)입니다. 화면에서 변경한 설정은 실행 계정의 `~/.config/pi-timetable/settings.json`에 저장됩니다. 시계는 매분 바뀝니다. 날씨와 시간표는 부팅 직후와 한국 시간 매 정각에 다시 조회합니다. 수동 새로고침과 설정 변경으로도 조회할 수 있습니다. 현재 설정에 해당하는 캐시가 있으면 연결 실패 시 저장 시각과 함께 표시합니다. 캐시는 `~/.cache/pi-timetable/dashboard.json`에 저장됩니다.

날씨 출처는 Open-Meteo입니다. 초기 파서는 pycomcigan 1.4.10입니다. 시간표는 이번주와 다음주를 조회하고 응답 날짜가 표시 기간과 일치하는 자료를 사용합니다. 설치 시 활성화되는 systemd 타이머는 매일 **한국 시간 07:00**에 PyPI의 새 정식 버전을 확인합니다. Pi가 꺼져 있어 실행을 놓치면 부팅 후 확인합니다. 새 버전에서 기준 학교 검색과 현재 주 시간표 조회가 성공하면 다음 요청부터 적용하고, 실패하면 기존 버전을 사용합니다. 업데이트는 시간표 앱 계정으로 실행됩니다.

급식은 [neispy](https://github.com/SaidBySolo/neispy)로 나이스 교육정보 개방 포털에서 조회합니다. 급식 탭을 열 때와 열어 둔 상태에서 한국 시간 매 정각에 확인합니다. 등록된 메뉴가 없는 끼니는 카드 안에 안내를 표시하고, 연결 실패 시 같은 학교의 당일 저장본이 있으면 저장 시각과 함께 표시합니다. 앱 실행 환경에 `NEIS_API_KEY`를 지정할 수 있습니다. 기본값으로는 neispy의 샘플 키를 사용합니다.

```sh
systemctl list-timers pi-timetable-parser-update.timer
journalctl -u pi-timetable-parser-update.service -n 40 --no-pager
```

## Nano 실내 온도와 화면 자동 밝기

Nano를 데이터 전송이 되는 USB 케이블로 Pi에 연결합니다. Nano는 KY-028을 `A0`, 아날로그 조도센서를 `A1`에서 읽고 `9600` baud로 `ENV,512,730` 같은 줄을 5초마다 보냅니다. 앱은 `/dev/serial/by-id/usb-1a86_USB2.0-Serial-if00-port0`에서 읽고 DSI 백라이트 `10-0045`를 제어합니다. 새 설치 스크립트가 자동 로그인 계정에 권한을 설정합니다.

실기기 보정 후 자동 로그인 계정의 `~/.config/pi-timetable/sensors.json`을 작성하고 앱을 다시 시작합니다. 다음은 **형식 예시**입니다. 숫자는 실제로 측정한 값으로 바꿉니다.

```json
{
  "temperature": [[600, 20.0], [400, 30.0]],
  "light": [900, 500, 100]
}
```

- `temperature`에는 서로 다른 두 실내 온도에서 안정된 `[온도 ADC 값, 기준 온도계 °C]` 쌍을 넣습니다. 해당 범위 근처에서 두 점을 기준으로 환산하며 실외 온도 왼쪽에 정수로 표시합니다.
- `light`에는 센서를 최종 위치에 두고 잰 `[소등, 평상시, 밝은 환경]` 조도 ADC 값을 넣습니다. 20%·55%·90% 백라이트를 사용하며, 새 구간이 세 번 연속 확인되면 밝기를 바꿉니다.
- 두 항목은 따로 설정할 수 있습니다. 보정 전에는 실내 온도 자리에 `—`를 표시하고 백라이트를 기존 밝기로 둡니다. 작동 중 센서 데이터가 30초 이상 끊기면 온도 표시를 지우고 백라이트를 55%로 복귀시킵니다.

Pi에서 원시값을 수집할 때는 앱과 측정 명령이 같은 포트를 동시에 읽지 않도록 먼저 LightDM을 중지합니다. SSH 연결은 계속 사용할 수 있습니다. 측정이 끝나면 LightDM을 다시 시작합니다.

```sh
sudo systemctl stop lightdm
PORT=/dev/serial/by-id/usb-1a86_USB2.0-Serial-if00-port0
sudo stty -F "$PORT" 9600 raw -echo
sudo timeout 25s head -n 3 "$PORT"
sudo systemctl start lightdm
```

## 로컬 테스트

```sh
python -m unittest discover -s tests -v
```
