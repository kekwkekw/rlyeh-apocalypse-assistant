# 코드 출처 및 의존성

조사일: 2026-11-13, 공개 배포 갱신: 2026-12-03 KST. 직접 작성 코드·문서는 AGPL-3.0-only다. 원문은 LICENSE, 게임 인식 이미지의 별도 권리는 ASSET_NOTICE.md를 따른다.

| 구분 | 대상 | 사용 범위 |
|---|---|---|
| 직접 작성 | `src/`, `tools/`, `tests/`, 문서 | 독립 프로그램 코드. 번역 패치나 참고 봇 코드 복사 없음 |
| 런타임 의존 | [MaaFramework](https://github.com/MaaXYZ/MaaFramework) 5.16.0 | Win32Controller, Toolkit, Resource, Tasker, TemplateMatch |
| 수정한 의존 코드·v0.1.0 포함 | `native/maa-touch/force-prepare.patch` | v5.16.0 AnchoredTouch의 창 준비 조건 보완 및 유휴 종료와 입력 시작의 동기화. LGPL v3, 해당 폴더에 원본 라이선스·패치·빌드 방법 보존. 독립 프로그램의 AGPL 코드와 구분 |
| 런타임 의존 | OpenCV Python / NumPy / StrEnum / MaaAgentBinary | 로컬 이미지 I/O·배열·Maa 바인딩 의존. 버전은 requirements.lock.txt |
| 설계 참고 | [MaaPracticeBoilerplate](https://github.com/MaaXYZ/MaaPracticeBoilerplate) | 자원/agent 분리 방향 검토. 템플릿 복제하지 않음 |
| 설계 참고 | [Assist_MuvLuv](https://github.com/LaunchLee/Assist_MuvLuv) | 관측→입력→전이·watchdog 문제 형태. 코드/이미지 미복사 |
| 설계 참고 | [MAA RoguelikeTask](https://github.com/MaaAssistantArknights/MaaAssistantArknights/blob/dev-v2/src/MaaCore/Task/Interface/RoguelikeTask.cpp) | 전투·쇼핑·경로·전략 플러그인 분리 구조 확인. 전체 포크/코드 복사 없음 |
| 읽기 전용 기준 | [Rlyeh Korean](https://github.com/kekwkekw/rlyeh-ko) | 독립 한국어 패치 프로젝트. 한국어 UI를 기준으로 인식하며 코드 재사용 없음 |

MaaFramework 고정 태그 `v5.16.0`의 커밋은 `11ea6b57fdd50322a462a3d39d77f110a8326335`이다. [LICENSE.md](https://github.com/MaaXYZ/MaaFramework/blob/v5.16.0/LICENSE.md)는 LGPL v3를 표시한다. rc4는 수정하지 않은 DLL을 사용했다. v0.2.0은 MaaWin32ControlUnit.dll만 v5.16.0-raa-prepare2로 교체하고 나머지 DLL과 Python binding을 유지한다. 수정 모듈 전체 소스·라이선스·빌드 자료는 native/maa-touch에, 실제 해시는 해당 manifest와 MAA_BINARY_PROVENANCE.json에 기록한다. 동적 라이브러리를 교체할 수 있으며 프로그램의 실행 코드는 함께 제공한다. 제삼자 소스 묶음은 MaaFramework와 MaaUtils 등 고정 하위 모듈, MaaDeps 및 고정 vcpkg 빌드 자료를 포함한다. 출처와 SHA-256은 DEPENDENCY_SOURCES.json에 기록한다.

Assist_MuvLuv의 [licenses.txt](https://github.com/LaunchLee/Assist_MuvLuv/blob/main/licenses.txt)는 GPL v3 또는 이후 버전을 표시한다. MAA는 AGPL-3.0 표시, MaaPracticeBoilerplate는 MIT 표시를 확인했다. 한국어 패치 자체 코드는 사용자가 지정한 AGPL-3.0-only 기준선이다. RAA의 자체 코드도 사용자의 별도 결정에 따라 AGPL-3.0-only로 제공한다.

Maa API 구현은 설치된 5.16.0 Python 바인딩을 기준으로 확인했다. [Win32Controller](https://github.com/MaaXYZ/MaaFramework/blob/v5.16.0/source/binding/Python/maa/controller.py), [capture/input enum](https://github.com/MaaXYZ/MaaFramework/blob/v5.16.0/source/binding/Python/maa/define.py), [Tasker recognition](https://github.com/MaaXYZ/MaaFramework/blob/v5.16.0/source/binding/Python/maa/tasker.py) 참조. 최신 main과 설치 버전을 혼용하지 않는다.

## 동봉 의존성 및 고지 위치

| 구성 | 버전 | 동봉 고지 / 출처 |
|---|---|---|
| CPython Windows x64 | 3.14.2 | runtime/LICENSE.txt, licenses/Python-3.14.2.txt, [공식 소스](https://www.python.org/ftp/python/3.14.2/Python-3.14.2.tar.xz) |
| Tcl/Tk, CPython DLL 의존성 | 설치된 3.14.2 배포본 | runtime/tcl 및 licenses/TclTk, Python 라이선스와 공식 배포 고지 |
| MaaFramework | 5.16.0 | runtime/Lib/site-packages/maafw-5.16.0.dist-info/licenses, LGPL v3 및 licenses/GPL-3.0.txt |
| MaaDeps | v3.0.2 build | licenses/MaaDeps의 공식 배포 copyright; OpenCV, ONNX Runtime, FastDeploy, Boost, ZeroMQ, DirectML/DXC 등 포함 |
| XDeviceBridge | framework 고정 commit | licenses/MaaFramework/XDeviceBridge, GPL v3 및 원문 고지. iOS 기능을 호출하지 않지만 upstream DLL 배포 구성은 유지 |
| MaaAgentBinary | 1.0.1 | runtime/Lib/site-packages/MaaAgentBinary/LICENSE와 dist-info; AGPL v3 표시. Windows 실행은 Android 터치 도구를 사용하지 않음 |
| NumPy | 2.5.4 | numpy-2.5.4.dist-info/licenses; BSD 및 포함된 BLAS·컴파일러 라이브러리별 고지 |
| OpenCV Python | 5.0.0.93 | cv2/LICENSE.txt 및 LICENSE-3RD-PARTY.txt, dist-info 복사; Apache 2.0 및 포함 라이브러리별 고지 |
| StrEnum | 0.5.0 | strenum-0.5.0.dist-info/licenses/LICENSE |

설치 wheel의 dist-info 및 각 패키지 내 원문을 보존한다. 실제 파일 목록과 SHA-256은 PACKAGE_MANIFEST.json이다. Python 개인 스크립트·site-packages 전체를 무차별 복사하지 않는다. pip·가상환경은 배포하지 않는다. Python 바이너리·표준 라이브러리 내용은 수정하지 않고 테스트·개발용 도구 등 불필요한 구성은 제외했다. C# 런처는 Windows .NET Framework 4로 실행되며 Python/Maa DLL을 포함한 단일 실행 파일로 병합하지 않는다.

## 공식 입력 자료와 소스 제공

- [MaaFramework Windows x64 v5.16.0 SDK](https://github.com/MaaXYZ/MaaFramework/releases/download/v5.16.0/MAA-win-x86_64-v5.16.0.zip)
- [MaaFramework 고정 소스](https://github.com/MaaXYZ/MaaFramework/tree/v5.16.0)
- [MaaDeps v3.0.2 Windows x64 배포본](https://github.com/MaaXYZ/MaaDeps/releases/download/v3.0.2/MaaDeps-x64-windows.tar.xz)
- [MaaDeps 고정 소스·빌드 recipe](https://github.com/MaaXYZ/MaaDeps/tree/v3.0.2)
- [MaaAgentBinary 원본](https://github.com/MaaXYZ/MaaAgentBinary), [OpenCV Python 원본](https://github.com/opencv/opencv-python), [NumPy 원본](https://github.com/numpy/numpy), [StrEnum 원본](https://github.com/irgeek/StrEnum)

tools/collect-release-deps.py는 고정 source ZIP과 라이선스를 수집하고 실행하지 않는다. third-party-source ZIP에는 수집된 소스와 정확한 모듈 commit을 포함한다. 이 작업은 모든 제삼자 바이너리를 소스에서 재빌드하여 바이트 일치를 입증한 작업은 아니다. 중첩 의존성의 출처와 빌드 구성은 동봉 upstream recipe·고지·DEPENDENCY_SOURCES.json에 기록한다. 일부 의존성이 사용되지 않는다는 이유로 그 동봉 파일의 고지를 제거하지 않는다.
