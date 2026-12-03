# Pi Timetable

![Raspberry Pi](https://img.shields.io/badge/raspberrypi-%23A22846.svg?style=for-the-badge&logo=raspberrypi&logoColor=white)
![Python](https://img.shields.io/badge/python-%233670A0.svg?style=for-the-badge&logo=python&logoColor=white)

라즈베리파이를 이용해 날씨, 학교 시간표, 급식을 7인치 화면에 띄우는 단말기입니다.

## 기기 환경

- Raspberry Pi 4 Model B
- Raspberry Pi Touch Display (1세대, 7인치)
- DietPi v10.9.3

이 외 의존성 요구사항: [requirements.txt](requirements.txt)

## 설치와 사용

DSI 화면을 연결한 Pi에 이 폴더를 복사한 뒤, 폴더 안에서 실행합니다. `dietpi`는 앱을 자동 실행할 기존 일반 사용자 계정입니다.

```sh
sudo sh deploy/install.sh dietpi
sudo reboot
```

재부팅하면 LightDM이 세로 화면으로 앱을 띄웁니다. 날씨를 누르면 지역을, 학년·반을 누르면 학교와 학급을 바꿀 수 있습니다. 하단 아이콘으로 시간표와 급식 탭을 전환하거나 새로고침합니다.

- **시간표** — `pycomcigan`을 사용해 컴시간알리미에서 학교를 검색하고 이번 주와 다음 주의 학급 시간표를 조회합니다. [pycomcigan](https://pypi.org/project/pycomcigan/1.4.10/)
- **급식** — `neispy`를 사용해 나이스 교육정보 개방 포털에서 학교를 검색하고 오늘의 중식과 석식을 조회합니다. 발급받은 API 키는 앱 실행 환경의 `NEIS_API_KEY`에 설정합니다. [neispy](https://pypi.org/project/neispy/5.0.2/)
- **날씨**는 Open-Meteo에서 가져옵니다.

## 선택 하드웨어

- **실내 온도·자동 밝기** — Arduino Nano에서 온도 센서(KY-028)는 `A0`, 아날로그 조도 센서는 `A1`에 연결합니다. Nano는 USB 시리얼 9600 baud로 `ENV,온도ADC,조도ADC`를 보냅니다.
- **물리 켜기 버튼** — Pi를 종료하고 USB-C 전원을 분리한 뒤 순간 누름 버튼을 물리 5번(GPIO3)과 6번(GND)에 연결합니다. EEPROM에서 `WAKE_ON_GPIO=1`, `POWER_OFF_ON_HALT=0`을 확인합니다. 종료는 화면의 전원 아이콘으로 합니다.

Nano 보정값은 앱 계정의 `~/.config/pi-timetable/sensors.json`에 저장합니다. 아래 예시 숫자를 실측값으로 바꾼 뒤 앱을 다시 시작합니다. `temperature`는 `[온도 ADC, 기준 온도계 °C]` 두 쌍이고, `light`는 소등·평상시·밝은 환경 순서의 ADC 값입니다.

```json
{
  "temperature": [[600, 20], [400, 30]],
  "light": [900, 500, 100]
}
```

## 테스트

```sh
python -m unittest discover -s tests -v
```

## 라이선스

프로젝트 코드는 [MIT 라이선스](LICENSE)로 제공됩니다. 사용 라이브러리의 라이선스는 [서드파티 고지](THIRD_PARTY_NOTICES.md)를 참고하세요.
