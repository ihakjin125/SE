# 4부. 과제 4: 구현 및 테스트

과제 4는 과제 3에서 설계한 유닛을 실제 코드로 구현한 결과(1장)와, 요구사항·설계·구현을 대상으로 한 테스트 케이스와 그 실행 결과(2장)를 다룬다. 구현은 강의자료 SE_06(Implementation)의 코딩 표준을, 테스트는 SE_07(Software testing)의 테스트 수준·기법·Test Case 양식을 따랐다. 과제 1~3과의 연결은 아래 번호로 이어진다.

| 이어지는 번호 | 처음 정의 | 4부에서 쓰는 곳 |
| --- | --- | --- |
| 필수 기능 F-01~F-08, LOC 추정 | 1부 5·6단계 | 1.2 유닛별 예상 LOC와 실제 규모 비교 |
| 요구사항 FR-xx, NFR-xx | 2부 3장 | 2.2 요구사항 대상 테스트 케이스 |
| 구성 요소 C-xx, 상태 전이표, 인터페이스 I-xx | 3부 2장 | 2.3 설계 대상 테스트 케이스 |
| 유닛 U-01~U-05, 의사코드 | 3부 3장 | 1장 코드 결과물, 2.4 구현 대상 테스트 케이스 |

## 1. Unit 설계: 코드 결과물

### 1.1 구현의 의미와 구현 환경

구현은 설계의 최하위 상세화 과정으로, 코드 작성·디버깅·통합·개발자 테스트(단위·통합 테스트)를 포함한다(SE_06). 본 프로젝트는 과제 3의 유닛 5개를 모두 구현했으며, 구현한 프로그램을 개발자의 노트북에서 2026-11-12부터 실제로 운영하며 기록을 모았다. 과제는 최소 3개를 요구하지만, 제어 루프가 다섯 유닛이 모두 있어야 동작하므로 5개 모두를 기술한다.

| 항목 | 내용 |
| --- | --- |
| 언어 | Python 3.11 (데스크톱 앱), JavaScript (Edge 확장, Manifest V3) |
| 운영 환경 | Windows 11, Microsoft Edge, 노트북 RAM 16GB |
| 주요 라이브러리 | psutil, PySide6-Essentials, scikit-learn, NumPy, Windows API(ctypes) |
| 저장소·도구 | SQLite(로컬 파일), Git(로컬 저장소), pytest·pytest-cov |
| 규모 | Python 37개 파일 {{PYLINES}}줄, JavaScript 110줄, 시험 코드 16개 파일 {{TESTLINES}}줄 |
| 운영 기록 | {{OPS}} |

### 1.2 유닛과 소스 파일

과제 1의 LOC 추정과 실제 코드의 유효 줄 수(빈 줄·주석·문서 문자열 제외)를 비교하면, 정책 엔진과 실행기(U-03·U-04)는 추정보다 26% 많았다. 결함 D-01~D-09를 고치며 추가된 반복 판단 방지·복귀 측정 코드가 대부분이다.

| 유닛 | 이름 | 소스 파일 | 과제 1 추정 LOC | 실제 유효 줄 수 |
| --- | --- | --- | --: | --: |
| U-01 | 자원 수집·대상 식별 | `observe/collector.py`, `observe/registry.py`, `platform/win_procs.py` | 236.7 | 231 |
| U-02 | Edge 연동 | `bridge/protocol.py`·`server.py`·`host.py`·`install.py`, `extension/background.js` | 416.7 | 340 |
| U-03 | 정책 엔진 | `control/policy.py` | 475.0 (U-03+U-04) | 221 |
| U-04 | 조치 실행 | `control/executor.py`, `platform/win_control.py` | ↑ | 376 |
| U-05 | 재사용 예측 | `predict/features.py`·`labeler.py`·`model.py`·`predictor.py`·`personalize.py` | 358.3 | 396 |

구성 요소가 주고받는 데이터 객체(과제 3의 인터페이스 I-01~I-05: `Snapshot`, `TabInfo`, `Target`, `Decision` 등)는 `pcrm/model.py` 한 곳에 모아 데이터 결합만 쓰도록 했다.

### 1.3 코딩 표준 적용 (SE_06)

강의의 주요 코딩 규칙과 좋은 코드의 조건을 다음과 같이 적용·점검했다. 지키지 못한 항목은 그 이유를 함께 적었다.

| 규칙 (SE_06) | 적용 방법 | 점검 결과 |
| --- | --- | --- |
| 함수는 70줄 이내 | 정책 엔진 `evaluate()`(88줄)를 단계별 함수 6개로 나눔 | 유닛 함수 128개 중 최대 49줄(`train_and_evaluate`) — 지킴 |
| 소스 파일 하나는 200줄 이내 | 유닛을 파일 16개로 나눔 | `policy.py` 289줄, `executor.py` 366줄 초과. 실행 직전 재검사·복귀 측정을 한 클래스에 모아 보호 우회를 막으려는 설계(과제 3 2.5.1) 때문 |
| 한 줄은 80자 이내 | 프로젝트 기준을 100자로 정함 | 유닛 코드 2,037줄 중 80자 초과 131줄(6.4%), 100자 초과 0줄 |
| 변수명과 함수명 구분, 의미 있는 이름 | 함수는 동사(`collect`, `evaluate`, `execute`), 데이터는 명사(`Snapshot`, `Decision`) | 지킴 |
| 주석 머리말(작성자·작성일·목적·개정 이력) | 유닛 핵심 파일 7개 머리에 강의 형식의 주석 작성 (아래 예) | 지킴 |
| 하드 코딩 금지 (키·비밀번호 등) | 브리지 인증 키는 실행 시 만들어 사용자 폴더에 저장, 임계값은 `PolicyConfig` 한 곳에 모음 | 지킴 |
| 자동화 도구 사용 | pytest로 시험 113개 자동 실행, pytest-cov로 커버리지 측정 | 지킴 |

```python
# ==============================================================================
# 최초 작성자 : 이학진 (22212050)
# 최초 작성일 : 2026-11-12
# 최종 변경일 : 2026-11-24
# 목적       : U-03 정책 엔진(C-05): 자원 상태 판단과 조치 결정
# 개정 이력  :
#   2026-11-12 ver.01 최초 작성
#   2026-11-13 ver.02 모드 A 반복 판단 결함 수정 (D-01), 작업 묶음 반영
#   2026-11-17 ver.03 내릴 탭 없는 호스트 제외 (D-05), 작은 앱 제외 (DC-22)
#   2026-11-24 ver.04 evaluate()를 단계별 함수로 분리 (함수 70줄 규칙),
#                     결정 객체를 model.py로 이동 (TC-DES-02)
# ==============================================================================
```

### 1.4 U-01 자원 수집·대상 식별 유닛

**설계 → 코드 대응.** 과제 3의 `collect()`·`update()`·`resolve()`를 그대로 구현했다. 프로세스별 수집은 기술 검증에서 psutil 개별 조회가 348개에 6.5초 걸려, Windows의 `NtQuerySystemInformation` 1회 조회로 바꿨다(DC-01).

| 설계 (3부 3.1) | 코드 | 비고 |
| --- | --- | --- |
| `collect()` | `ResourceCollector.collect()` | PID와 시작 시각이 같을 때만 CPU 차분 계산 (FR-06) |
| `update(snap, tabs, now)` | `TargetRegistry.update(snap, tabs)` | 앱은 실행 파일, 탭은 호스트 단위로 묶음 (DC-06) |
| `resolve(key)` | `TargetRegistry.lookup(key)` | 실행기가 실행 직전 재검사에 사용 |

{{CODE:pcrm/observe/collector.py:collect}}

**실행 결과.** {{U01RESULT}}

### 1.5 U-02 Edge 연동 유닛

**설계 → 코드 대응.** 클라이언트-서버 구조로, Edge 확장(클라이언트)이 탭 정보를 보내고 데스크톱 앱(서버)이 판단한다. 확장은 URL·제목을 보내지 않고 호스트 이름만 보낸다(NFR-04). 탭 내리기 명령은 확장에서도 마지막으로 한 번 더 막는다(DC-03, 3중 보호).

| 설계 (3부 3.2) | 코드 | 비고 |
| --- | --- | --- |
| `BridgeClient.tabs()` | `BridgeServer.state()` | 300ms마다 전체 탭 목록 수신 (DC-07) |
| `send(cmd)` | `BridgeServer.send(cmd, timeout=3.0)` | 같은 `req_id`의 결과를 기다림, 끊기면 즉시 실패 (FR-18) |
| Native Messaging 형식 | `protocol.read_msg()`·`write_msg()` | 4바이트 길이 + UTF-8 JSON, 1MB 제한 |
| 확장의 탭 내리기 | `background.js`의 `discard()` | 활성·재생·고정·이미 내린 탭은 거부 |

```javascript
// DC-03: 앱의 판단과 실행기 재검사를 통과했더라도 마지막으로 한 번 더 막는다.
async function discard(msg) {
  const reply = { type: "discard_result", req_id: msg.req_id, old_tab_id: msg.tab_id };
  try {
    const t = await chrome.tabs.get(msg.tab_id);
    const guard = t.active ? "active" : t.audible ? "audible" : t.pinned ? "pinned"
                : t.discarded ? "already_discarded" : null;
    if (guard) return post({ ...reply, ok: false, error: "guarded: " + guard });
    const d = await chrome.tabs.discard(msg.tab_id);
    post({ ...reply, ok: !!d, new_tab_id: d ? d.id : null,
           error: d ? null : "discard returned undefined" });
  } catch (e) {
    post({ ...reply, ok: false, error: String((e && e.message) || e) });
  }
}
```

**실행 결과.** {{U02RESULT}}

### 1.6 U-03 정책 엔진 유닛

**설계 → 코드 대응.** 상태 머신과 후보 선정은 과제 3의 의사코드와 같다. 구현 중 `evaluate()`가 88줄로 커져, 이번 과제에서 코딩 규칙(함수 70줄)에 맞춰 단계별 함수로 나눴다. 나눈 뒤 기존 시험 90개가 그대로 통과해 동작이 바뀌지 않았음을 확인했다(회귀 테스트).

| 설계 (3부 3.3) | 코드 | 비고 |
| --- | --- | --- |
| `update_state(snap)` | `StateMachine.update_state()` | 연속 2회, 한 번에 한 단계씩 내려감 (FR-13·14) |
| `evaluate(ctx)` | `PolicyEngine.evaluate()` → `_eligible()`·`_tab_decision()`·`_trim_decision()`·`_lower_decisions()`·`_restore_decisions()` | 탭 → 앱 작업 집합 → CPU 우선순위 → 복구 순서 |
| 실행 방식 A·B·C | `RunMode`, `_observe_only()` | A는 판단만 기록 (D-01 반복 방지 포함) |

{{CODE:pcrm/control/policy.py:evaluate}}

**실행 결과.** {{U03RESULT}}

### 1.7 U-04 조치 실행 유닛

**설계 → 코드 대응.** 시스템에 제어 명령을 내보내는 유일한 구성 요소다. 실행 직전에 보호·활성·제어 가능 여부를 다시 검사하고(NFR-03 이중 검사), 우선순위를 낮출 때는 원래 값을 장부(`prio_ledger`)에 먼저 적어 비정상 종료 뒤에도 복구한다.

| 설계 (3부 3.4) | 코드 | 비고 |
| --- | --- | --- |
| `execute(d)` | `ActionExecutor.execute()` → `_discard()`·`_trim()`·`_lower()`·`_restore()` | 결과 상태 10가지 (`Status`) |
| `on_target_activated(key, ts)` | `on_usage_events()`, `on_tab_event()`, `tick()` | 복귀 지연·30초 내 복귀 측정 (FR-19) |
| `restore_all()` | `restore_all()` | 관리 중지·종료·다음 시작 시 |

{{CODE:pcrm/control/executor.py:execute}}

**실행 결과.** {{U04RESULT}}

### 1.8 U-05 재사용 예측 유닛

**설계 → 코드 대응.** 특징 10개로 "5분 안에 다시 쓸 확률"을 예측하는 로지스틱 회귀다. 학습은 scikit-learn, 추론은 저장된 계수로 순수 파이썬 계산을 한다(DC-16). 새 모델은 시험 구간 F1이 기존 모델과 고정 규칙 기준선을 모두 넘을 때만 채택한다(FR-24).

| 설계 (3부 3.5) | 코드 | 비고 |
| --- | --- | --- |
| `sample()`·`label_matured()` | `labeler.build_samples()` | 저장된 사용 이벤트를 재생해 표본 생성 (DC-15) |
| 입력 특징 (FR-20) | `features.features()` | 시각 t 이전 이벤트만 사용 (미래 정보 누출 방지) |
| `retrain()` | `ReusePredictor.retrain()` → `model.train_and_evaluate()` | 6시간마다 자식 프로세스에서 실행 (TC-REQ-04에서 찾은 메모리 결함 수정) |
| `grace(keys)` | `personalize.grace_factor()` | 30초 내 복귀가 잦은 대상은 최대 2배 더 기다림 |

{{CODE:pcrm/predict/features.py:features}}

**실행 결과.** {{U05RESULT}}

### 1.9 오픈소스 활용 (SE_06)

강의의 오픈소스 활용 시 주의사항에 따라 사용한 라이브러리의 라이선스를 확인했다. 모두 수정 없이 라이브러리로 불러 쓰며 재배포하지 않으므로 라이선스 조건과 충돌하지 않는다.

| 오픈소스 | 용도 | 라이선스 | 확인 사항 |
| --- | --- | --- | --- |
| psutil | 전체 CPU·메모리, 프로세스 제어 | BSD-3-Clause | 수정 없이 사용 |
| PySide6-Essentials (Qt) | 관리 화면 | LGPL-3.0 | 동적 연결로만 사용, 소스 수정 없음 |
| scikit-learn, NumPy | 모델 학습 | BSD-3-Clause | 학습에만 사용, 추론은 자체 코드 |
| pytest, pytest-cov | 자동 시험·커버리지 | MIT | 개발 도구 (배포 안 함) |

## 2. Test Case 작성

### 2.1 테스트 개요

테스트는 정해진 입력으로 시스템을 실행해 실제 결과를 예상 결과와 비교하고, 그 차이로 결함을 찾는 활동이다(SE_07). 모든 입력을 시험할 수는 없으므로, 오류를 찾을 확률이 높은 입력을 동치 분할·경계값 분석·오류 추측(블랙박스)과 커버리지 기준(화이트박스)으로 골랐다. 정상 입력뿐 아니라 "해야 할 일을 하지 않는"(INVALID) 경우와 "하면 안 되는 일을 하는"(UNEXPECTED) 경우를 함께 넣었다.

| 대상 | 테스트 수준 | 기법 | 확인하는 것 | V&V |
| --- | --- | --- | --- | --- |
| 요구사항 (2부) | 시스템·인수 테스트 | 블랙박스: 동치 분할, 경계값 분석, 오류 추측 | 요구사항 문장이 말하는 외부 동작, 실제 PC·실제 사용 기록에서의 충족 | Validation |
| 설계 (3부 2장) | 통합 테스트 | 설계 산출물 기반 (상태 전이표, 계층, 인터페이스, 시퀀스) | 구성 요소 사이의 인터페이스·구조가 설계대로인가 | Verification |
| 구현 (3부 3장) | 단위 테스트 | 화이트박스: 문장·분기·조건·다중 조건 커버리지, 반복문 시험 | 코드의 각 경로가 올바른 결과를 내는가 | Verification |

**시험 환경 (IEEE 829).** 하드웨어는 Windows 11 노트북(논리 CPU {{NCPU}}개, RAM 16GB), 소프트웨어는 Python 3.11·pytest·Microsoft Edge이다. 자동 테스트 케이스(`tests/test_tc_*.py`)는 가짜 Windows·Edge 객체로 같은 조건을 반복 재현하고, 실제 PC가 필요한 요구사항 테스트 케이스(`pcrm/acceptance.py`)는 관리 프로그램이 실행 중인 노트북에서 실제 사용 기록 저장소를 읽기 전용으로 열어 확인했다. 각 단계의 "실행 결과"는 시험 코드가 실제로 관찰해 기록한 값이다.

**Test Case 양식.** SE_07 22쪽의 양식(테스트 케이스 ID, 목적, 테스트 조건, 테스터, 테스트 일자, 단계별 입력값·예상 출력 값·실행 결과·조치사항·조치 후 시험결과)을 그대로 따랐다. 테스터는 모두 이학진, 테스트 일자는 {{DATE}}이다.

{{SUMMARY}}

### 2.2 요구사항 대상 테스트 케이스

{{TCS:REQ}}

### 2.3 설계 대상 테스트 케이스

{{TCS:DES}}

### 2.4 구현 대상 테스트 케이스

{{TCS:IMP}}

**커버리지.** 구현 대상 테스트 케이스와 기존 단위 시험을 함께 실행해 유닛별 문장·분기 커버리지를 쟀다(pytest-cov). Windows API를 직접 부르는 `platform/` 코드는 실제 PC에서만 돌아 별도 시험(6개)으로 확인했다.

| 유닛 | 문장 수 | 문장 커버리지 | 분기 수 | 분기 커버리지 | 덜 지난 부분 |
| --- | --: | --: | --: | --: | --- |
{{COVERAGE}}

### 2.5 시험 결과와 결함 조치

{{RESULTSUM}}

구현 기간에 실사용에서 발견한 결함 D-01~D-09는 모두 고친 뒤 같은 상황을 재현하는 회귀 테스트를 남겼다. 예를 들어 D-01(모드 A에서 같은 판단이 20초마다 반복 기록)은 단위 시험이 1회 평가만 확인해 놓쳤던 것으로, 반복 평가를 확인하는 `test_mode_a_no_repeated_decision`을 추가했다. D-05(정책과 실행기의 "내릴 수 있는 탭" 기준 불일치)는 단위 시험만으로는 드러나지 않은 인터페이스 결함으로, 통합 테스트(TC-DES-03)가 필요한 이유를 보여 준다.

## 결론 및 과제 간 연계

과제 1에서 정한 필수 기능 F-01~F-08은 과제 2의 요구사항 37개로 구체화되었고, 과제 3에서 구성 요소 9개와 유닛 5개로 설계되었으며, 과제 4에서 실제 코드로 구현되어 노트북에서 운영되었다. 테스트 케이스는 요구사항(블랙박스·시스템)·설계(통합)·구현(화이트박스·단위)의 세 수준에서 {{TCCOUNT}}개를 작성해 모두 실행했고, 실제 PC 시험에서 메모리 목표를 넘는 성능 결함 1건, 설계 대상 테스트에서 하위 계층이 상위 계층을 참조하는 구조 결함 1건을 찾아 고쳤고, 시험 케이스 자체의 측정·판정 결함 4건도 바로잡았다.

남은 과제는 두 가지다. 첫째, 재사용 예측 모델은 11-28부터 고정 규칙 기준선을 넘기 시작했으므로, 이 성능이 계속 유지되는지 지켜봐야 한다. 둘째, A·B·C 교대 시험(방식별 약 12시간)에서 C는 B보다 정리를 85% 적게 하면서도 불필요한 정리 0건을 유지했지만, C의 실제 조치가 5건뿐이라 메모리 지표의 차이를 C의 효과로 단정하기는 어렵다. 시간대와 작업 종류를 맞춘 더 긴 비교가 필요하다.

## 참고자료

1. 과제 1~3 (1~3부).
2. [SE] 06_Implementation, 영남대학교 소프트웨어공학 강의자료 — 구현의 의미, 좋은 코드의 6가지 공통점, 코딩 규칙, 오픈소스 활용.
3. [SE] 07_Software testing, 영남대학교 소프트웨어공학 강의자료 — Error·Fault·Failure, V&V, 테스트 4수준, Test Case 양식(IEEE 829), 블랙박스·화이트박스 기법.
4. 프로젝트 저장소 문서: `docs/defects.md`(결함 D-01~D-09), `docs/design_changes.md`(설계 변경 DC-01~DC-22).
