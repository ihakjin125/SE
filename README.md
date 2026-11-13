# PCRM: 작업 묶음 및 재사용 예측 기반 개인화 PC 자원 관리 제어기

소프트웨어공학 프로젝트 (22212050 이학진). 과제 문서: `assignment1.md`(프로젝트 관리) · `assignment2.md`(요구사항) · `assignment3.md`(설계)

## 현재 단계

| 단계 | 내용 | 상태 |
| --- | --- | --- |
| 기술 검증 (WBS 2.1·2.2) | Windows API·Edge 연동 확인 → `docs/spike_report.md` | 완료 |
| 관찰 (WBS 3.1·3.2·3.3) | 자원 수집, 앱·탭 식별, 사용 이력 기록 | 구현 |
| 정책·실행 (WBS 3.4) | 상태 머신, 보호 검사, 탭 내리기·작업 집합·우선순위, 효과·복귀 측정, A·B·C 모드 | 구현 |
| 예측·개인화 (WBS 4.x) | 사용 이벤트 재생 학습, 로지스틱 회귀, 유예 배수, `python -m pcrm train` | 구현 |
| 화면 (WBS 3.5) | 실시간 상태·작업 묶음·기록 비교 (PySide6, MVC), 알림 영역 상주 | 구현 |

설계와 달라진 점은 `docs/design_changes.md`, 발견한 결함은 `docs/defects.md`에 기록한다.

## 사용법 (Windows 11, Python 3.11)

**보통은 `PCRM.bat`(관리 화면) 하나로 충분하다.** 창을 닫아도 알림 영역에서 계속 기록하며, 실행 방식(A·B·C) 선택, 대상별 허용, 작업 묶음, 시험 비교를 화면에서 한다.

1. `setup.bat` — 패키지 설치, 단위 시험, Edge 연결 프로그램 등록
2. Edge `edge://extensions` → 개발자 모드 → 압축 풀린 확장 로드 → `extension` 폴더
3. `start_observer.bat` — 모드 A(판단만 기록)로 창 없이 시작 / `stop_observer.bat` — 종료 / `status.bat` — 상태 / `targets.bat` — 대상 목록·최근 조치
4. 조절해도 되는 대상만 허용: `python -m pcrm allow tab:example.com` (처음 보는 대상은 모두 보호 상태)
5. 실제 조절: `python -m pcrm start --mode B` (고정 규칙) 또는 `--mode C` (개인화)

기록은 `%LOCALAPPDATA%\pcrm\pcrm.db`(로컬 SQLite)에만 저장되며, 탭은 호스트 이름만 저장한다. `python -m pcrm reset`으로 사용 이력을 지울 수 있다.

## 구조

| 경로 | 구성 요소 (과제 3) |
| --- | --- |
| `pcrm/observe/collector.py` | C-01 자원 수집기 |
| `pcrm/observe/registry.py` | C-02 대상 레지스트리 |
| `extension/` | C-03 Edge 확장 |
| `pcrm/bridge/` | C-04 연결 브리지 (앱 쪽 서버, Native Messaging 호스트) |
| `pcrm/store/db.py` | C-08 이력 저장소 |
| `pcrm/platform/` | Windows API 접근 (정보 은닉) |
| `pcrm/control/policy.py` | C-05 정책 엔진 (U-03) |
| `pcrm/control/executor.py` | C-06 조치 실행기 (U-04) |
| `pcrm/predict/` | C-07 재사용 예측기 (U-05) |
| `pcrm/ui/` | C-09 관리 화면 (model·controller·view 분리) |
| `pcrm/runtime.py` | 실행 구성 (CLI·화면 공용) |
| `pcrm/app.py` | 제어 루프 (수집 → 식별 → 판단 → 실행 → 기록) |
| `tests/` | 단위 시험 (UT-xx-x). `python -m pytest` |
| `spikes/` | 기술 검증 코드와 결과 |
