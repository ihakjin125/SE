"""과제 4 테스트 케이스 실행 결과 기록기.

각 TC의 단계마다 입력값·예상 출력값·실제 실행 결과를 남기고, 시험이 끝나면
logs/tc_results.json으로 저장한다 (강의 SE_07의 Test Case 양식에 그대로 옮기기 위함).
예상값과 실제값의 비교는 assert로 하므로, 기록된 실제값은 시험이 실제로 관찰한 값이다.
"""
from __future__ import annotations

import json
from pathlib import Path

RESULTS: list[dict] = []


def rec(tc: str, step: int, given: str, expected: str, actual) -> None:
    ok = str(actual) == str(expected)
    RESULTS.append({"tc": tc, "step": step, "input": given, "expected": str(expected),
                    "actual": str(actual), "ok": ok})
    assert ok, f"{tc} 단계 {step}: 예상 {expected!r}, 실제 {actual!r}"


def save(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(RESULTS, ensure_ascii=False, indent=1), encoding="utf-8")
