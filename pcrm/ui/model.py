"""C-09 관리 화면의 모델 (MVC의 M).

제어 스레드가 만든 상태를 받아 보관하고, 바뀌면 Qt 신호로 뷰에 알린다.
저장소 조회는 뷰가 직접 하지 않고 이 객체를 거친다 (뷰는 저장소 구조를 모름).
"""
from __future__ import annotations

import time
from collections import deque

from PySide6.QtCore import QObject, Signal

from pcrm.store.db import Store

MEM_STATE_KO = {"NORMAL": "평상시", "ELEVATED": "부담 증가", "CRITICAL": "자원 부족", None: "-"}
KIND_KO = {"DISCARD_TAB": "탭 내용 내리기", "TRIM_WS": "작업 집합 줄이기",
           "LOWER_PRIO": "우선순위 낮춤", "RESTORE_PRIO": "우선순위 복구"}
STATUS_KO = {"OK": "실행", "PARTIAL": "일부 실행", "UNEXECUTED": "판단만(A)",
             "SKIPPED_PROTECTED": "생략: 보호", "SKIPPED_ACTIVE": "생략: 사용 중",
             "GONE": "생략: 종료됨", "DENIED": "실패: 권한", "DISCONNECTED": "실패: Edge 미연결",
             "REFUSED": "거부: 확장", "ERROR": "오류"}
MODE_KO = {None: "관찰만 (조절 안 함)", "A": "A: 판단만 기록", "B": "B: 고정 규칙",
           "C": "C: 개인화 (재사용 예측)", "BC": "B·C 교대 (1시간마다, 비교 시험)",
           "ABC": "A·B·C 교대 (1시간마다, 기준선 포함)"}
HISTORY_POINTS = 300          # 2초 × 300 = 최근 10분


class UiModel(QObject):
    status_changed = Signal(dict)
    data_changed = Signal()          # 묶음·보호 설정 등 저장소 내용이 바뀜

    def __init__(self, store: Store) -> None:
        super().__init__()
        self.store = store
        self.status: dict = {}
        self.cpu: deque[tuple[float, float]] = deque(maxlen=HISTORY_POINTS)
        self.mem: deque[tuple[float, float]] = deque(maxlen=HISTORY_POINTS)

    def preload(self, minutes: int = 10) -> None:
        for ts, cpu, mem, _ in self.store.resource_series(time.time() - minutes * 60):
            self.cpu.append((ts, cpu)); self.mem.append((ts, mem))

    # 제어 스레드에서 호출됨 → 신호는 Qt가 UI 스레드로 옮겨 전달한다
    def push_status(self, st: dict) -> None:
        if not st:
            return
        self.cpu.append((st["ts"], st["cpu_pct"]))
        self.mem.append((st["ts"], st["mem_pct"]))
        self.status = st
        self.status_changed.emit(st)

    # ---- 저장소 조회 (화면용) ----
    def bundles(self):
        return self.store.bundles()

    def active_bundle(self):
        return self.store.active_bundle()

    def all_targets(self):
        return self.store.targets_table()

    def new_protected_targets(self, hours: float = 24):
        since = time.time() - hours * 3600
        return [r for r in self.store.targets_table() if r[3] == "PROTECTED" and r[4] >= since]

    def runs(self):
        return self.store.run_summaries()

    def actions(self, since: float, until: float | None = None):
        return self.store.actions_between(since, until or time.time())

    def mode_comparison(self, scenario: str):
        return self.store.mode_comparison(scenario)

    def scenarios(self):
        return self.store.scenarios()

    def run_series(self, run_id: int):
        return self.store.resource_series(0, run_id)

    def models(self):
        return self.store.model_history()

    def usage_rank(self, hours: float = 24):
        return dict(self.store.usage_summary(time.time() - hours * 3600, limit=1000))
