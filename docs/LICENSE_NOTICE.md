# 라이선스 · 소스 · 무보증

Rlyeh Apocalypse Assistant v0.1.1

Copyright (c) 2026 kekwkekw.

직접 작성한 Python·C# 코드와 프로젝트 문서는 GNU Affero General Public License version 3 only (AGPL-3.0-only)로 제공합니다. 이 프로그램은 유용할 것을 기대하며 배포하지만 상품성이나 특정 목적 적합성을 포함하여 보증하지 않습니다. 해당 라이선스의 조건에 따라 사용·수정·재배포할 수 있습니다. 원문 전체는 `LICENSE`에 있습니다.

AGPL 원문: https://www.gnu.org/licenses/agpl-3.0.html

## 소스와 수정

실행 패키지의 `gui.py`, `fast.py`, `src/`는 실제 실행되는 수정 가능한 Python 소스입니다. `packaging/Launcher.cs`와 `packaging/launch_gui.py`는 exe 런처의 소스입니다. 빌드 도구와 테스트는 별도 source ZIP에도 제공합니다. 런처는 동봉 `runtime/pythonw.exe`를 실행하며 게임 입력을 직접 수행하지 않습니다.

MaaFramework 등의 동적 라이브러리를 실행 파일에 봉인하지 않았습니다. 실행 종료 후 호환 수정 DLL과 native/maa-touch/manifest.json을 함께 교체할 수 있습니다. 서명 키나 원격 인증은 필요하지 않습니다. 해시 갱신·빌드 절차는 docs/SOURCE_BUILD.md를 따르며 변경 후 실제 동작을 다시 검증해야 합니다.

## 별도 라이선스

- MaaFramework 5.16.0 및 수정 입력 모듈 v5.16.0-raa-prepare1: LGPL v3. native/maa-touch에 수정 모듈 전체 소스·패치·빌드 recipe·라이선스 원문을 동봉합니다. third-party-source ZIP에는 고정 upstream 전체 소스와 하위 모듈을 제공합니다.
- Python 3.14.2: PSF 라이선스 및 포함된 소프트웨어의 고지. Python 바이너리·표준 라이브러리는 수정하지 않았고 배포 폴더와 포함 파일 구성을 조정했습니다.
- OpenCV Python, NumPy, StrEnum, MaaAgentBinary, Tcl/Tk 및 MaaFramework 내장 의존성: 각 원저작자의 라이선스를 유지합니다. `licenses/`, 각 패키지의 LICENSE·dist-info, `THIRD_PARTY.md`, `DEPENDENCY_SOURCES.json`을 확인하세요.
- 게임 UI 이미지·폰트가 렌더링된 조각은 원저작자의 권리 대상이며 AGPL 허가 범위에 포함되지 않습니다. 자세한 범위는 `ASSET_NOTICE.md`에 있습니다.

이 프로젝트는 게임 제작사·운영사나 MaaFramework의 공식 제품이 아닙니다. 원본 게임, 로그인 정보, 한국어 패치 DLL, 번역 사전은 포함하지 않습니다.

## 배포 범위

자체 코드·도구·문서의 AGPL-3.0-only와 제삼자 구성요소·게임 인식 이미지의 권리는 구분합니다. 원본 게임, 계정·인증 정보, 한국어 패치 DLL·사전·폰트 파일은 포함하지 않습니다. 인식 이미지는 정상 UI 자동화에 필요한 작은 화면 조각이며 원저작자의 권리를 주장하거나 AGPL로 재허가하지 않습니다. [인식 리소스 안내](../ASSET_NOTICE.md)를 참고하세요.
