"""C-05 정책 엔진 (U-03). 무엇을 할지만 결정하고 실행은 U-04에 맡긴다.

FR-10~FR-17, FR-22, FR-25, FR-29, NFR-03. 모든 임계값은 PolicyConfig 한 곳에 모은다
(임계값 변경의 영향을 이 클래스로 국한, 과제 3 2.5.2 조건 4).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, IntEnum
from typing import Callable

from pcrm.model import Control, Kind, Protection, Snapshot, Target


class MemState(IntEnum):
    NORMAL = 0
    ELEVATED = 1
    CRITICAL = 2


class CpuState(IntEnum):
    NORMAL = 0
    HIGH = 1


class RunMode(str, Enum):
    A_OBSERVE = "A"      # 판단만 기록하고 실행하지 않음 (비교 기준선)
    B_FIXED = "B"        # 고정 규칙 (비활성 시간 순)
    C_PERSONAL = "C"     # 재사용 예측·개인화


class ActionKind(str, Enum):
    DISCARD_TAB = "DISCARD_TAB"
    TRIM_WS = "TRIM_WS"
    LOWER_PRIO = "LOWER_PRIO"
    RESTORE_PRIO = "RESTORE_PRIO"

    @property
    def restricting(self) -> bool:
        return self is not ActionKind.RESTORE_PRIO


@dataclass(frozen=True)
class TabRule:
    min_idle_s: int
    max_p: float
    min_gap_s: int


def _tab_rules() -> dict[MemState, TabRule]:
    return {MemState.NORMAL: TabRule(1800, 0.1, 300),
            MemState.ELEVATED: TabRule(900, 0.2, 60),
            MemState.CRITICAL: TabRule(300, 0.4, 20)}


@dataclass(frozen=True)
class PolicyConfig:
    """과제 1·2의 초기 정책값. 설계 가정값은 주석으로 표시."""
    tab: dict[MemState, TabRule] = field(default_factory=_tab_rules)
    mem_up: dict[MemState, float] = field(default_factory=lambda: {
        MemState.ELEVATED: 75.0, MemState.CRITICAL: 85.0})
    mem_down: dict[MemState, float] = field(default_factory=lambda: {
        MemState.CRITICAL: 80.0, MemState.ELEVATED: 70.0})
    app_idle_s: int = 1800
    app_max_p: float = 0.1
    app_gap_s: int = 600
    cpu_high: float = 90.0
    cpu_low: float = 70.0
    consecutive: int = 2
    bg_cpu_min_pct: float = 5.0        # 설계 가정값: 'CPU 작업 실행 중' 판정 기준
    regrow_skip_ratio: float = 0.8     # 설계 가정값: 60초 내 80% 이상 재증가한 앱은 보류
    app_min_ws_mb: float = 50.0        # 설계 가정값: 이보다 작은 앱은 줄여도 효과가 없음 (DC-22)


@dataclass(frozen=True)
class Decision:
    kind: ActionKind
    target_key: str
    reason: str
    mem_state: MemState
    p: float | None = None


@dataclass(frozen=True)
class EvalContext:
    snap: Snapshot
    targets: list[Target]
    p: dict[str, float] | None                 # None = 예측 없음 → 고정 규칙 (FR-25)
    tabs_available: bool
    grace: dict[str, float] = field(default_factory=dict)        # 개인화 유예 배수 (U-05)
    regrow_ratio: Callable[[str], float] = lambda key: 0.0        # 최근 작업 집합 재증가율
    bundle: frozenset[str] = frozenset()      # 적용 중인 작업 묶음 구성원: 함께 유지 (FR-07)


@dataclass(frozen=True)
class StateChange:
    kind: str           # "mem" | "cpu"
    old: int
    new: int


class StateMachine:
    """메모리·CPU 상태 머신. 올라가는 기준과 내려가는 기준을 달리해 반복 전환을 막는다 (FR-13, FR-14)."""

    def __init__(self, cfg: PolicyConfig) -> None:
        self.cfg = cfg
        self.mem = MemState.NORMAL
        self.cpu = CpuState.NORMAL
        self._mem_up = self._mem_down = self._cpu_up = self._cpu_down = 0

    def _mem_target(self, mem: float) -> MemState:
        up = self.mem
        for s in (MemState.ELEVATED, MemState.CRITICAL):
            if s > up and mem >= self.cfg.mem_up[s]:
                up = s
        return up

    def update_state(self, snap: Snapshot) -> list[StateChange]:
        changes: list[StateChange] = []
        n = self.cfg.consecutive
        up = self._mem_target(snap.mem_pct)
        down = self.mem != MemState.NORMAL and snap.mem_pct < self.cfg.mem_down[self.mem]
        self._mem_up = self._mem_up + 1 if up > self.mem else 0
        self._mem_down = self._mem_down + 1 if down else 0
        if self._mem_up >= n:
            changes.append(StateChange("mem", self.mem, up))
            self.mem, self._mem_up, self._mem_down = up, 0, 0
        elif self._mem_down >= n:
            new = MemState(self.mem - 1)          # 한 번에 한 단계씩만 내려감 (FR-14)
            changes.append(StateChange("mem", self.mem, new))
            self.mem, self._mem_up, self._mem_down = new, 0, 0

        hi = self.cpu == CpuState.NORMAL and snap.cpu_pct >= self.cfg.cpu_high
        lo = self.cpu == CpuState.HIGH and snap.cpu_pct < self.cfg.cpu_low
        self._cpu_up = self._cpu_up + 1 if hi else 0
        self._cpu_down = self._cpu_down + 1 if lo else 0
        if self._cpu_up >= n:
            changes.append(StateChange("cpu", self.cpu, CpuState.HIGH))
            self.cpu, self._cpu_up = CpuState.HIGH, 0
        elif self._cpu_down >= n:
            changes.append(StateChange("cpu", self.cpu, CpuState.NORMAL))
            self.cpu, self._cpu_down = CpuState.NORMAL, 0
        return changes


class PolicyEngine:
    def __init__(self, cfg: PolicyConfig | None = None, mode: RunMode = RunMode.B_FIXED) -> None:
        self.cfg = cfg or PolicyConfig()
        self.mode = mode
        self.sm = StateMachine(self.cfg)
        self._last_tab_action = float("-inf")
        self._last_trim: dict[str, float] = {}
        self._lowered: set[str] = set()
        self.unexecuted: list[Decision] = []      # 모드 A에서 실행하지 않은 결정 (비교용 기록)
        # 모드 A의 가상 실행: 실제로는 내리지 않으므로, 사용자가 돌아오기 전까지는
        # 이미 정리한 것으로 보고 같은 결정을 반복하지 않는다 (D-01)
        self._virtual: dict[str, float] = {}      # target_key → 결정 당시 비활성 시간
        self.bundle_switch_pending = False

    @property
    def lowered(self) -> frozenset[str]:
        return frozenset(self._lowered)

    def on_bundle_switch(self) -> None:          # FR-10: 다음 주기를 기다리지 않고 재평가
        self.bundle_switch_pending = True

    def on_stop(self) -> list[Decision]:
        out = [Decision(ActionKind.RESTORE_PRIO, k, "관리 중지", self.sm.mem) for k in
               sorted(self._lowered)]
        self._lowered.clear()
        return out

    def on_protection_changed(self, key: str, p: Protection) -> list[Decision]:
        """보호로 바뀌면 다음 평가를 기다리지 않고 바로 복구한다."""
        if p == Protection.PROTECTED and key in self._lowered:
            self._lowered.discard(key)
            return [Decision(ActionKind.RESTORE_PRIO, key, "보호로 전환", self.sm.mem)]
        return []

    def evaluate(self, ctx: EvalContext) -> list[Decision]:
        self.bundle_switch_pending = False
        self.sm.update_state(ctx.snap)
        now, cfg, state = ctx.snap.ts, self.cfg, self.sm.mem
        use_p = self.mode == RunMode.C_PERSONAL and ctx.p is not None
        tag = "" if self.mode != RunMode.C_PERSONAL else (" [MODEL]" if use_p else " [FALLBACK]")
        p = ctx.p or {}

        def grace(t: Target) -> float:
            return ctx.grace.get(t.key, 1.0) if use_p else 1.0

        if self.mode == RunMode.A_OBSERVE:
            for t in ctx.targets:
                if t.key in self._virtual and (t.active or t.idle_s < self._virtual[t.key]):
                    del self._virtual[t.key]       # 사용자가 돌아옴 → 가상 정리 해제
        eligible = [t for t in ctx.targets
                    if t.protection == Protection.ALLOWED and t.control == Control.OK
                    and not t.active and not t.audible and not t.pinned
                    and t.key not in self._virtual and t.key not in ctx.bundle]  # FR-07, FR-11
        decisions: list[Decision] = []

        # (1) 탭 내용 내리기 — 확장이 연결되어 있을 때만 (FR-15, FR-18)
        rule = cfg.tab[state]
        if ctx.tabs_available and now - self._last_tab_action >= rule.min_gap_s:
            cand = [t for t in eligible if t.kind == Kind.TAB and not t.discarded
                    and t.extra.get("discardable", 1) > 0            # D-05
                    and t.idle_s >= rule.min_idle_s * grace(t)
                    and (not use_p or p.get(t.key, 1.0) < rule.max_p)]
            if use_p:
                cand.sort(key=lambda t: (p.get(t.key, 1.0), -t.idle_s))      # FR-22
            else:
                cand.sort(key=lambda t: -t.idle_s)
            if cand:
                t = cand[0]
                decisions.append(Decision(
                    ActionKind.DISCARD_TAB, t.key,
                    f"{state.name} 비활성 {t.idle_s:.0f}s ≥ {rule.min_idle_s * grace(t):.0f}s"
                    + (f", p={p.get(t.key, 1.0):.2f} < {rule.max_p}" if use_p else "") + tag,
                    state, p.get(t.key) if use_p else None))
                self._last_tab_action = now

        # (2) 앱 작업 집합 줄이기 — 부담 증가 이상에서만 (FR-16)
        if state >= MemState.ELEVATED:
            cand = [t for t in eligible if t.kind == Kind.APP
                    and t.ws_bytes >= cfg.app_min_ws_mb * 2**20      # DC-22
                    and t.idle_s >= cfg.app_idle_s * grace(t)
                    and (not use_p or p.get(t.key, 1.0) < cfg.app_max_p)
                    and now - self._last_trim.get(t.key, float("-inf")) >= cfg.app_gap_s
                    and ctx.regrow_ratio(t.key) < cfg.regrow_skip_ratio]
            cand.sort(key=lambda t: -t.ws_bytes)
            if cand:
                t = cand[0]
                decisions.append(Decision(
                    ActionKind.TRIM_WS, t.key,
                    f"{state.name} 비활성 {t.idle_s:.0f}s, 작업 집합 {t.ws_bytes / 2**20:.0f}MB"
                    + tag, state, p.get(t.key) if use_p else None))
                self._last_trim[t.key] = now

        # (3) CPU 우선순위 (FR-17)
        if self.sm.cpu == CpuState.HIGH:
            for t in eligible:
                if t.kind == Kind.APP and t.cpu_pct >= cfg.bg_cpu_min_pct and \
                        t.key not in self._lowered:
                    decisions.append(Decision(ActionKind.LOWER_PRIO, t.key,
                                              f"CPU HIGH, 백그라운드 {t.cpu_pct:.1f}%", state))
                    self._lowered.add(t.key)
        by_key = {t.key: t for t in ctx.targets}
        for key in sorted(self._lowered):
            t = by_key.get(key)
            if t is None:                        # 종료된 앱은 복구할 필요 없음
                self._lowered.discard(key)
                continue
            why = ("CPU NORMAL" if self.sm.cpu == CpuState.NORMAL else
                   "보호로 전환" if t.protection == Protection.PROTECTED else
                   "사용자 복귀" if t.active else
                   "작업 묶음 적용" if t.key in ctx.bundle else None)
            if why:                              # 복구는 보호 여부와 무관하게 허용
                decisions.append(Decision(ActionKind.RESTORE_PRIO, key, why, state))
                self._lowered.discard(key)

        if self.mode == RunMode.A_OBSERVE:
            by_key = {t.key: t for t in ctx.targets}
            for d in decisions:
                if d.kind in (ActionKind.DISCARD_TAB, ActionKind.TRIM_WS):
                    self._virtual[d.target_key] = by_key[d.target_key].idle_s
            self.unexecuted = decisions
            return []
        return decisions
