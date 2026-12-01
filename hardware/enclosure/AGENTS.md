# 케이스 모델링

- 케이스의 실제 형상은 Text-to-CAD와 build123d로 작성한다. 작업 전에 [제작 계획](../../docs/superpowers/plans/2026-11-30-dp200-portrait-enclosure.md)과 `.local-tools/text-to-cad/skills/cad/SKILL.md`를 읽는다. 스킬 문서의 `cad` 명령은 이 프로젝트의 `hardware\enclosure\cad.cmd`를 통해 실행한다.
- FreeCAD를 쓰는 경우 STEP을 열어 치수나 단면을 검토하는 용도로 사용한다. 형상의 원본은 `hardware/enclosure/`의 Python 모델이다.
- 케이스 본체, 후면 커버, 받침대를 개별 STEP 및 mm 단위 STL로 내보낸다. 조립체는 STEP으로 검토하고 출력용 STL은 DP200 프로필을 적용한 3DWOX Desktop에서 슬라이스한다.

## Windows 설치 복원

프로젝트 루트에서 Python 3.12로 가상환경을 만든 후 아래 명령을 실행한다. 이미 설치된 환경은 바로 `cad.cmd`를 사용한다.

```powershell
git clone https://github.com/earthtojake/text-to-cad.git .local-tools/text-to-cad
git -C .local-tools/text-to-cad checkout --detach bc9d27d8b271c797c9d3d3ede56ddbca1eb0cd24
py -3.12 -m venv .local-tools/cad-venv
& .\.local-tools\cad-venv\Scripts\python.exe -m pip install -r .\hardware\enclosure\requirements-cad.txt
& .\hardware\enclosure\cad.cmd --version
```

뷰어가 필요하면 `cad.cmd server start`로 프로젝트 서버를 기동하고 `cad.cmd viewer`를 사용한다. 상태, 캐시, Python 패키지는 `.local-tools/`에 둔다.
