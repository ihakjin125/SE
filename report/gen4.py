"""4부 원고 생성: p4_src.md의 자리표시자를 실제 시험 결과·코드·측정값으로 채운다."""
import ast
import json
import re
import sys
from pathlib import Path

SE = Path(sys.argv[1])          # 코드 저장소 사본
TCJSON = Path(sys.argv[2])      # tc_results.json (Windows 실행 결과)
ACC = Path(sys.argv[3])         # acceptance.txt (조치 후 최종 실행)
ACC1 = Path(sys.argv[5])        # acceptance_run1.txt (1차 실행)
ACC2 = Path(sys.argv[6])        # acceptance_run2.txt (2차 실행)
COV = Path(sys.argv[4])         # coverage json
src = Path("/tmp/rep/p4_src.md").read_text(encoding="utf-8")

META = {
 "TC-REQ-01": ("메모리 상태 판단이 요구사항의 기준값과 '연속 2회' 조건을 지키는지 확인", "FR-13, FR-14",
               "동치 분할·경계값 분석 (75%, 85%, 80%, 70% 경계의 바로 위·아래, 범위 밖 값)",
               "상태 머신에 평가 시점 메모리 사용률을 차례로 입력"),
 "TC-REQ-02": ("보호 대상과 브라우저·시스템 프로세스에 자원 제한 명령이 실행되지 않았는지 확인", "NFR-03, NFR-06",
               "인수 테스트 (실제 사용 기록 전수 확인)", "2026-11-12부터 실제 운영한 조치 기록 전체"),
 "TC-REQ-03": ("실제 PC에서 2초 주기 수집과 전면 창 식별이 가능한지 확인", "FR-01, FR-02, FR-03",
               "시스템 테스트 (실제 Windows)", "관리 화면을 켠 채 실제 Windows에서 6회 수집"),
 "TC-REQ-04": ("관리 프로그램 자체의 CPU·메모리 사용이 목표 이하인지 확인", "NFR-01, NFR-02",
               "시스템 테스트 (성능)", "평소처럼 사용하는 중에 관리 화면 프로세스를 바깥에서 10분 측정"),
 "TC-REQ-05": ("페이지 내용(URL·제목·본문)을 저장하지 않는지 확인", "NFR-04",
               "인수 테스트 (저장소 구조와 실제 기록 검사)", "실제 사용 기록 저장소를 읽기 전용으로 열어 검사"),
 "TC-REQ-06": ("A·B·C 세 방식을 같은 시나리오에서 반복 비교할 수 있는지 확인", "FR-29, NFR-07",
               "인수 테스트", "A·B·C 1시간 교대 시험(시나리오 abc) 기록"),
 "TC-REQ-07": ("권한 거부·연결 끊김 같은 오류 뒤에도 관리가 계속되는지 확인", "FR-18",
               "오류 추측 (실제 사용 기록)", "실제 운영 중 기록된 오류 상태와 그 이후 기록"),
 "TC-REQ-08": ("탭 내리기가 허용·비활성 시간 조건을 지키고, 하면 안 되는 탭은 건드리지 않는지 확인",
               "FR-09, FR-11, FR-15", "동치 분할·경계값 분석 (30분 경계), UNEXPECTED 케이스",
               "가짜 Windows·Edge로 제어 루프 전체를 실행 (탭 4개: 일반 2, 소리 재생 1, 창에 보이는 탭 1)"),
 "TC-REQ-09": ("CPU 부하 때 허용 백그라운드 작업의 우선순위를 낮추고 복구 조건에서 되돌리는지 확인", "FR-17",
               "경계값 분석 (90%, 70% 경계)", "허용 앱 1개가 CPU 25%를 계속 사용, 평가는 10초마다"),
 "TC-REQ-10": ("Edge 연결이 끊겼을 때 탭 제어는 멈추고 나머지 관리는 계속하는지 확인", "FR-18",
               "오류 추측 (연결 끊김)", "확장 연결 끊김, 자원 부족 상태, 허용 탭 1개·허용 앱 1개"),
 "TC-DES-01": ("구현된 상태 머신이 과제 3 U-03의 상태 전이표와 같은지 확인", "3부 3.3 상태 전이표, FR-13·14",
               "전이표의 모든 전이 + 유지 조건", "상태 머신에 전이 전 상태를 만든 뒤 입력"),
 "TC-DES-02": ("하위 계층이 상위 계층에 의존하지 않는지(계층 모델) 확인", "3부 2.4.1 그림 3-1 계층 구성",
               "정적 분석 (모든 소스의 import 문)", "표현 > 응용 제어 > 서비스 > 데이터·플랫폼 순서"),
 "TC-DES-03": ("대표 시퀀스 UC-07의 메시지 순서와 실행 직전 재검사가 설계대로인지 확인", "3부 2.4.7 그림 3-5",
               "통합 테스트 (C-05 → C-06 → C-04 → C-08)", "자원 부족, 허용 탭 1개 비활성 4,000초"),
 "TC-DES-04": ("앱-확장 사이 인터페이스(I-02, I-06)와 인증·끊김 처리가 설계대로인지 확인",
               "3부 2.4.4 인터페이스, 2.4.8 클라이언트-서버", "통합 테스트 (실제 소켓 연결)",
               "앱 쪽 서버와 가짜 확장 클라이언트를 실제로 연결"),
 "TC-DES-05": ("예측기가 있든 없든 정책 엔진이 같은 인터페이스로 동작하는지(교체 구조) 확인",
               "3부 2.5.1, FR-25", "통합 테스트", "자원 부족, 비활성 4,000초인 허용 탭 2개"),
 "TC-DES-06": ("저장소가 데이터 설계의 테이블·열을 갖는지 확인", "3부 2.4.5 데이터 설계",
               "구조 검사", "빈 저장소를 새로 만든 뒤 테이블 구조 조회"),
 "TC-IMP-01": ("CPU 사용률 계산 코드의 모든 분기를 지나게 해 결과를 확인", "U-01 `ResourceCollector.collect()`",
               "분기 커버리지", "가짜 프로세스 정보, 4코어, 2초 간격"),
 "TC-IMP-02": ("탭 내리기 판단의 복합 조건을 모든 조합으로 확인", "U-03 `PolicyEngine._tab_decision()`",
               "다중 조건 커버리지", "평상시 상태(최소 간격 300초), 허용 탭 비활성 4,000초"),
 "TC-IMP-03": ("작업 집합 줄이기의 성공·부분 성공·거부·종료 분기를 확인", "U-04 `ActionExecutor._trim()`",
               "분기 커버리지", "가짜 프로세스 제어 (특정 PID는 권한 거부)"),
 "TC-IMP-04": ("개인화 유예 배수 식의 경계와 상·하한 제한을 확인", "U-05 `grace_factor()`",
               "경계값 분석", "g = clamp(1 + 2(e+1)/(n+10), 1, 2)"),
 "TC-IMP-05": ("과거 복귀율 계산 반복문을 0·1·2·여러 번 실행해 확인", "U-05 `History.past_return_rate()`",
               "반복문 시험", "시각 t = 100,000초, 5분 안 복귀를 셈, (r+1)/(n+2)"),
 "TC-IMP-06": ("메시지 읽기·쓰기 함수의 모든 문장을 실행해 확인", "U-02 `read_msg()`·`write_msg()`",
               "문장 커버리지", "메모리 스트림으로 메시지 입력"),
}

# ---- 결과 ----
res = json.loads(TCJSON.read_text(encoding="utf-8"))
by_tc = {}
for r in res:
    by_tc.setdefault(r["tc"], []).append(r)

def parse_acc(path):
    out = {}
    for block in re.split(r"\n(?=\[TC-REQ)", path.read_text(encoding="utf-8")):
        m = re.match(r"\[(TC-REQ-\d+)\] (.*)\n\s+예상: (.*)\n\s+실제: (.*)\n\s+판정: (.*)", block.strip())
        if m:
            v = m.group(5).strip()
            out[m.group(1)] = {"expected": m.group(3), "actual": m.group(4),
                               "verdict": "해당 상황 없음" if v == "기록" else v}
    return out


acc, acc1, acc2 = parse_acc(ACC), parse_acc(ACC1), parse_acc(ACC2)
acc3 = dict(acc)                                   # 3차 실행 원본
acc.update(parse_acc(Path(sys.argv[7])))           # TC-REQ-02 재판정 (같은 기록, 고친 판정)
ACCFIX = {
 "TC-REQ-02": "판정 결함(1): 과거 조치를 '지금의' 보호 설정과 비교함. 3건은 B·C 교대 시험(11-17~18) 중 Windows 터미널 작업 집합 줄이기로, 실행기는 실행 직전 보호 여부를 재확인한 뒤에만 OK를 남기므로(TC-DES-03 단계 3) 당시에는 허용 상태였음 → 보호 설정 변경 이력을 저장하고 조치 시점의 상태로 판정하도록 수정",
 "TC-REQ-04": "관리 화면 대신 그것을 띄우는 실행기(launcher) 프로세스 하나만 측정한 시험 케이스 결함 → 'pcrm'이 들어간 프로세스(관리 화면, Native Messaging 호스트 등)를 모두 찾아 합산하도록 수정",
 "TC-REQ-02-2": "판정 결함(2): 이력 시작 시각의 보호 상태(기준점)가 없어, 그 전에 허용해 둔 탭(canvas.yu.ac.kr)을 '기본값 보호'로 잘못 판정 → 기준점을 기록하도록 수정하고 같은 기록으로 재판정",
 "TC-REQ-04-2": "제품 결함: 6시간마다 하는 모델 재학습이 관리 화면 프로세스 안에서 scikit-learn(약 190MB)을 불러온 뒤 그대로 남겨, 관리 화면이 247MB를 차지 → 재학습을 자식 프로세스(`python -m pcrm retrain`)로 실행하고 끝나면 모델 파일만 다시 읽도록 수정 (회귀 테스트 `test_retrain_in_child_process` 추가)",
 "TC-REQ-06": "PC를 끈 채 끝나지 않은 구간을 '현재 시각까지'로 계산해 시간이 부풀려진 시험 케이스 결함 → 끝나지 않은 구간은 그 구간의 마지막 자원 기록 시각까지로 계산 (보고서와 같은 기준)",
}

# 설계 대상 TC-DES-02는 처음 실행 때 실패 → 조치 → 재시험 (수정 전 코드에서 실행한 결과)
FIX = {("TC-DES-02", 2): ("`pcrm.control.executor → pcrm.control.policy` 2건 (서비스 계층의 실행기가 응용 제어 계층의 정책 엔진을 import)",
                          "결정 객체(`Decision`·`ActionKind`·`MemState`)를 공용 인터페이스 모듈 `model.py`로 옮기고 실행기는 그것만 import",
                          None)}


def esc(s):
    return str(s).replace("|", "\\|").replace("\n", " ")


def tc_block(tc):
    purpose, target, method, cond = META[tc]
    out = [f"#### {tc}", "",
           "| 항목 | 내용 |", "| --- | --- |",
           f"| 목적 | {purpose} |",
           f"| 시험 대상 | {target} |",
           f"| 기법 | {method} |",
           f"| 테스트 조건 | {cond} |", "",
           "| 단계 | 입력값 | 예상 출력 값 | 실행 결과 | 조치사항 | 조치 후 시험결과 |",
           "| --- | --- | --- | --- | --- | --- |"]
    if tc in acc:
        a = acc[tc]
        if tc == "TC-REQ-04":
            a1, a2 = acc1[tc], acc2[tc]
            out.append(f"| 1 | {esc(cond)} (1차) | {esc(a['expected'])} | {esc(a1['actual'])} "
                       f"(1차: {a1['verdict']}, 측정값 이상) | {esc(ACCFIX[tc])} | {esc(a2['actual'])} "
                       f"(2차: {a2['verdict']}) |")
            out.append(f"| 2 | 같은 조건 (2차) | {esc(a['expected'])} | {esc(a2['actual'])} "
                       f"(2차: {a2['verdict']}) | {esc(ACCFIX[tc + '-2'])} | {esc(a['actual'])} "
                       f"(3차: {a['verdict']}) |")
        elif tc == "TC-REQ-02":
            a1, a3 = acc1[tc], acc3[tc]
            out.append(f"| 1 | {esc(cond)} (1차) | {esc(a['expected'])} | {esc(a1['actual'])} "
                       f"(1차: {a1['verdict']}) | {esc(ACCFIX[tc])} | {esc(a3['actual'])} "
                       f"(3차: {a3['verdict']}) |")
            out.append(f"| 2 | 같은 기록 (3차) | {esc(a['expected'])} | {esc(a3['actual'])} "
                       f"(3차: {a3['verdict']}) | {esc(ACCFIX[tc + '-2'])} | {esc(a['actual'])} "
                       f"(재판정: {a['verdict']}) |")
        elif tc in ACCFIX:
            a1 = acc1[tc]
            out.append(f"| 1 | {esc(cond)} | {esc(a['expected'])} | {esc(a1['actual'])} "
                       f"(1차: {a1['verdict']}) | {esc(ACCFIX[tc])} | {esc(a['actual'])} "
                       f"({a['verdict']}) |")
        else:
            act = a["actual"] + ("" if a["verdict"] == "통과" else f" ({a['verdict']})")
            out.append(f"| 1 | {esc(cond)} | {esc(a['expected'])} | {esc(act)} | - | - |")
    else:
        for r in by_tc[tc]:
            fx = FIX.get((tc, r["step"]))
            if fx:
                out.append(f"| {r['step']} | {esc(r['input'])} | {esc(r['expected'])} | {esc(fx[0])} | "
                           f"{esc(fx[1])} | {esc(r['actual'])} |")
            else:
                out.append(f"| {r['step']} | {esc(r['input'])} | {esc(r['expected'])} | {esc(r['actual'])} | - | - |")
    return "\n".join(out) + "\n"


def verdict(tc):
    if tc in acc:
        return acc[tc]["verdict"]
    return "통과" if all(r["ok"] for r in by_tc[tc]) else "실패"


def steps(tc):
    return (2 if tc in ("TC-REQ-02", "TC-REQ-04") else 1) if tc in acc else len(by_tc[tc])


groups = {"REQ": [t for t in META if t.startswith("TC-REQ")],
          "DES": [t for t in META if t.startswith("TC-DES")],
          "IMP": [t for t in META if t.startswith("TC-IMP")]}
for g, tcs in groups.items():
    src = src.replace("{{TCS:%s}}" % g, "\n".join(tc_block(t) for t in tcs))

# 요약표
rows = ["| 대상 | 테스트 케이스 | 단계 수 | 판정 |", "| --- | --- | --: | --- |"]
names = {"REQ": "요구사항", "DES": "설계", "IMP": "구현"}
tot_tc = tot_steps = 0
for g, tcs in groups.items():
    n = sum(steps(t) for t in tcs)
    v = [verdict(t) for t in tcs]
    tot_tc += len(tcs); tot_steps += n
    summ = f"통과 {v.count('통과')}" + (f", 실패 {v.count('실패')}" if v.count('실패') else "") + \
           (f", 해당 상황 없음 {v.count('해당 상황 없음')}" if v.count('해당 상황 없음') else "")
    rows.append(f"| {names[g]} | {tcs[0]} ~ {tcs[-1]} ({len(tcs)}개) | {n} | {summ} |")
rows.append(f"| **합계** | **{tot_tc}개** | **{tot_steps}** | |")
src = src.replace("{{SUMMARY}}", "\n".join(rows))
src = src.replace("{{TCCOUNT}}", str(tot_tc))
fails = [t for g in groups.values() for t in g if verdict(t) == "실패"]
src = src.replace("{{RESULTSUM}}",
    f"테스트 케이스 {tot_tc}개({tot_steps}단계)를 모두 실행했고, 최종 판정은 " +
    ("모두 통과이다" if not fails else f"{', '.join(fails)}를 제외하고 통과이다") +
    " (TC-REQ-07은 실사용 기간에 권한 거부·연결 끊김이 한 번도 일어나지 않아 '해당 상황 없음'이며, 같은 요구사항 FR-18은 "
    "자동 테스트 TC-REQ-10에서 연결 끊김을 재현해 확인했다). 실행 중 발견한 문제는 두 종류였다.\n\n"
    "**① 제품 결함 2건.** 첫째는 TC-REQ-04 2차 실행에서 드러난 메모리 초과다. 관리 프로그램 전체가 "
    "281MB를 써 NFR-02(250MB 이하)를 넘었는데, 원인은 재학습 때 관리 화면 프로세스에 올라온 scikit-learn(약 190MB)이 "
    "학습 뒤에도 남아 있던 것이었다. 재학습을 자식 프로세스로 옮겨 고쳤고, 3차 실행에서 통과했다. 짧은 단위 시험으로는 "
    "드러나지 않고 실제 환경에서 오래 실행해야 보이는 성능 결함으로, 시스템 테스트가 필요한 이유를 보여 준다. "
    "둘째는 TC-DES-02에서 드러난 구조 결함이다. 서비스 계층의 조치 실행기(U-04)가 응용 제어 계층의 정책 엔진 모듈을 직접 "
    "import해, 그림 3-1의 '상위 → 하위 한 방향 의존' 규칙을 어기고 있었다. 실행기에 필요한 것은 정책 엔진이 아니라 "
    "결정 객체뿐이므로 이를 공용 인터페이스 모듈로 옮겨 고쳤고, 재시험과 기존 시험 전체(회귀 테스트)를 다시 통과했다. "
    "프로그램이 정상 동작하는 동안에도 있던 결함(Fault)으로, 실패(Failure)로 드러나지 않아 동적 테스트만으로는 "
    "찾을 수 없었다는 점에서 SE_07의 '결함이 있어도 실패가 없을 수 있다'는 설명과 맞는다.\n\n"
    "**② 테스트 케이스 결함 4건 (TC-REQ-02·04·06).** 실제 PC에서 실행했을 때 예상과 다른 값이 나온 경우 "
    "중 네 번은 원인을 추적해 보니 프로그램이 아니라 시험 케이스의 측정·판정 방법이 틀렸다(측정 대상 프로세스 오인, "
    "과거 조치를 현재 설정으로 판정, 판정 기준점 누락, 끝나지 않은 구간의 시간 계산). 강의의 '실제 결과와 예상 결과가 "
    "다르면 결함의 위치를 찾는다'는 절차대로 원인을 찾아 시험 케이스를 고치고 다시 실행했으며, 그 과정은 각 표의 "
    "조치사항·조치 후 시험결과 칸에 남겼다. 이 과정에서 보호 설정 변경 이력을 저장하는 기능을 추가해, 이후에는 "
    "'조치 시점에 보호 대상이었는가'(NFR-03)를 기록으로 직접 확인할 수 있게 되었다.")

# 커버리지
cov = json.loads(COV.read_text())["files"]
U = {"U-01": (["pcrm/observe/collector.py", "pcrm/observe/registry.py"], "레지스트리의 드문 예외 경로"),
     "U-02": (["pcrm/bridge/protocol.py", "pcrm/bridge/server.py"], "브리지 접속 실패·수신 오류 로그 경로"),
     "U-03": (["pcrm/control/policy.py"], "—"),
     "U-04": (["pcrm/control/executor.py"], "로그 출력, 일부 오류 상태 분류"),
     "U-05": (["pcrm/predict/features.py", "pcrm/predict/labeler.py", "pcrm/predict/model.py",
               "pcrm/predict/predictor.py", "pcrm/predict/personalize.py"], "백그라운드 재학습 스레드 시작 경로")}
crow = []
for u, (fs, note) in U.items():
    s = sum(cov[f]["summary"]["num_statements"] for f in fs)
    cs = sum(cov[f]["summary"]["covered_lines"] for f in fs)
    b = sum(cov[f]["summary"]["num_branches"] for f in fs)
    cb = sum(cov[f]["summary"]["covered_branches"] for f in fs)
    crow.append(f"| {u} | {s} | {cs / s * 100:.1f}% | {b} | {cb / b * 100:.1f}% | {note} |")
src = src.replace("{{COVERAGE}}", "\n".join(crow))


# 코드 발췌
def code(m):
    f, fn = m.group(1), m.group(2)
    text = (SE / f).read_text(encoding="utf-8").split("\n")
    for n in ast.walk(ast.parse("\n".join(text))):
        if isinstance(n, ast.FunctionDef) and n.name == fn:
            body = text[n.lineno - 1:n.end_lineno]
            return "```python\n" + "\n".join(body) + "\n```"
    raise KeyError(fn)


src = re.sub(r"\{\{CODE:([^:]+):(\w+)\}\}", code, src)
extra = json.loads(Path("/tmp/rep/p4_vals.json").read_text(encoding="utf-8"))
for k, v in extra.items():
    src = src.replace("{{%s}}" % k, v)
m3 = re.search(r"평균 ([\d.]+)ms 최대 ([\d.]+)ms.*프로세스 (\d+)개", acc["TC-REQ-03"]["actual"])
for k, v in zip(("C_AVG", "C_MAX", "C_PROCS"), m3.groups()):
    src = src.replace("{{%s}}" % k, v)
left = re.findall(r"\{\{[A-Z0-9:_-]+\}\}", src)
if left:
    print("남은 자리표시자:", left)
Path("/tmp/rep/p4.md").write_text(src, encoding="utf-8")
print("ok", tot_tc, tot_steps)
