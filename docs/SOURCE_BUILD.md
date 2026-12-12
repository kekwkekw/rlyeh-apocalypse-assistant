# v0.2.0 소스와 빌드

직접 작성 코드는 AGPL-3.0-only. 수정 Maa 코드는 LGPL v3이며 native/maa-touch/LICENSE.md를 유지합니다. 게임 인식 조각은 ASSET_NOTICE.md의 별도 권리를 따릅니다.

## 준비

Windows x64, Python 3.14.2, Visual Studio 2022 C++ 및 CMake가 필요합니다. python -m venv .venv 후 .venv\Scripts\python.exe -m pip install -r requirements.lock.txt로 고정 의존성을 설치합니다. Git 소스에서는 resources/*.json을 fixtures-private/에 복사하고, 동일 버전 Windows 실행 ZIP의 fixtures-private/image를 준비합니다. source ZIP에는 정제된 JSON도 들어 있습니다. 개인 캡처 대신 배포용 인식 조각만 사용합니다. source ZIP에는 개인 캡처·계정·게임 DLL이 없습니다.

공식 입력 자료를 local/release-inputs에 준비합니다. 링크는 THIRD_PARTY.md에 있습니다.

- MaaFramework v5.16.0 Windows x64 SDK → MaaFramework-sdk.zip, SHA-256 8be6c200d7b4bdaad2a116fbcc4d3c20107d76081e19a353ac54a3b77d854ef3
- MaaDeps v3.0.2 Windows x64 → MaaDeps-x64-windows.tar.xz, SHA-256 31f43f9fb52d11ce421029444f7676dde583eba8a9c944cb08a0f0c9769473f0
- MaaFramework v5.16.0 고정 소스 → sources/MaaFramework-v5.16.0.zip, SHA-256 ee34b26c555338994ceb13aad9b7d9faa3e930070071569aee797462c9a710c0
- GNU GPL v3 원문 → GPL-3.0.txt

tools/collect-release-deps.py는 고정 소스·하위 모듈·고지를 수집합니다. third-party-source ZIP의 대응 소스와 DEPENDENCY_SOURCES.json도 제공합니다. 바이너리 전체를 원소스에서 재빌드하여 바이트 일치를 입증한 것은 아닙니다.

## 수정 Maa 모듈 빌드

.venv\Scripts\python.exe tools/build-touch-runtime.py를 실행합니다. GUI/worker는 종료해야 합니다. 스크립트는 입력 아카이브 해시를 확인하고 local/touch-native-build에 풀어 force-prepare.patch를 적용합니다. VS 2022 x64와 native/maa-touch/CMakeLists.txt로 Win32ControlUnit만 빌드하며 SDK의 MaaUtils와 MaaDeps 라이브러리를 연결합니다.

결과는 local/touch-runtime/bin 및 manifest.json입니다. 설치된 .venv와 게임·번역 파일은 교체하지 않습니다. manifest에는 원본 commit, 입력 ZIP·패치·CMake·전체 수정 모듈 소스·DLL 해시가 기록됩니다. 전체 수정 소스는 각 ZIP의 native/maa-touch/source 또는 maa-touch-modification/source에도 들어 있습니다.

## 실행 패키지 빌드

.venv\Scripts\python.exe tools/build-release.py로 새 dist/v0.2.0를 만듭니다. 기존 출력 폴더는 덮어쓰지 않습니다. 후보 재빌드는 --candidate rcN으로 사용하지 않은 번호를 지정합니다. 정식 릴리스는 해당 태그의 소스에서 빌드합니다.

빌더는 동봉 Python·고정 패키지·인식 조각만 허용 목록으로 복사하고 MaaWin32ControlUnit.dll만 수정 빌드로 교체합니다. 다른 Maa DLL은 manifest와 일치해야 합니다. source·third-party-source ZIP과 SHA256SUMS.txt를 만듭니다. .NET Framework 4 csc.exe로 Launcher.cs를 컴파일하며 python314._pth로 시스템 Python 경로를 차단합니다.

runtime\python.exe -I -B tools/verify-package.py는 게임을 탐색하거나 입력하지 않고 파일·격리 경로·DLL·템플릿·Tk·GUI worker 옵션을 검사합니다. 실제 완주 검증과는 별개입니다.

## 수정본 교체

프로그램을 종료한 뒤 호환 수정 DLL을 runtime/Lib/site-packages/maa/bin에 교체할 수 있습니다. 수정 소스에서 tools/build-touch-runtime.py로 생성한 manifest.json도 native/maa-touch/manifest.json으로 함께 복사합니다. 수정 모듈의 버전/force-prepare 계약을 바꾸는 경우 src/rlyeh_assistant/touch_runtime.py 검사도 해당 구현에 맞게 수정합니다. 실행은 필요한 모듈·버전·정상 로딩을 확인하며 전체 해시 검사는 오프라인 패키지 검사에서 수행합니다.

오프라인 패키지 무결성 검사를 계속 사용하려면 PACKAGE_MANIFEST.json의 files에 파일별 SHA-256을 다시 기록합니다. manifest 자체는 files에 넣지 않습니다. 서명 키·원격 인증·특별한 설치 비밀은 필요하지 않습니다. 이 검사는 잘못된 DLL 혼합을 찾는 검사입니다.

개발 실행은 .venv\Scripts\pythonw.exe gui.py입니다. 릴리스 빌더는 소스 Git 커밋을 PACKAGE_MANIFEST.json에 기록합니다. source ZIP에서 재빌드하려면 먼저 git init 후 자체 소스를 커밋하거나 공개 저장소의 해당 태그를 체크아웃하세요.

portable GUI는 runtime Python과 native/maa-touch manifest만 사용하며 개발 디렉터리로 fallback하지 않습니다. 교체 후 실제 동작을 다시 검증하세요.

## 테스트

.venv\Scripts\python.exe -m unittest discover -s tests -v. 비공개 전체 캡처가 필요한 검사는 자료가 없으면 skip될 수 있습니다. 개인 실기 캡처를 공개 source ZIP에 추가하지 않습니다.

## 터치 작업 스레드

prepare2는 노출 지점의 창 준비 조건과 60초 유휴 종료 시점의 입력 동기화를 포함합니다. 두 수정이 적용됐는지 확인한 뒤 컴파일합니다.
