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
"""C-05 정책 엔진 (U-03). 무엇을 할지만 결정하고 실행은 U-04에 맡긴다.

FR-10~FR-17, FR-22, FR-25, FR-29, NFR-03. 모든 임계값은 PolicyConfig 한 곳에 모은다
(임계값 변경의 영향을 이 클래스로 국한, 과제 3 2.5.2 조건 4).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, IntEnum
from typing import Callable

from pcrm.model import (ActionKind, Control, Decision, Kind, MemState, Protection, Snapshot,
                        Target)


class CpuState(IntEnum):
    NORMAL = 0
    HIGH = 1


class RunMode(str, Enum):
    A_OBSERVE = "A"      # 판단만 기록하고 실행하지 않음 (비교 기준선)
    B_FIXED = "B"        # 고정 규칙 (비활성 시간 순)
    C_PERSONAL = "C"     # 재사용 예측·개인화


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
        """한 주기의 판단. 탭 → 앱 작업 집합 → CPU 우선순위 → 복구 순서로 결정한다."""
        self.bundle_switch_pending = False
        self.sm.update_state(ctx.snap)
        use_p = self.mode == RunMode.C_PERSONAL and ctx.p is not None
        if self.mode == RunMode.A_OBSERVE:
            self._release_virtual(ctx.targets)
        eligible = self._eligible(ctx)
        decisions = (self._tab_decision(ctx, eligible, use_p)
                     + self._trim_decision(ctx, eligible, use_p)
                     + self._lower_decisions(eligible)
                     + self._restore_decisions(ctx))
        if self.mode == RunMode.A_OBSERVE:
            return self._observe_only(ctx, decisions)
        return decisions

    # ── evaluate()의 단계별 도우미 (함수 70줄 이내 규칙에 맞춰 분리) ──
    def _tag(self, use_p: bool) -> str:
        if self.mode != RunMode.C_PERSONAL:
            return ""
        return " [MODEL]" if use_p else " [FALLBACK]"

    @staticmethod
    def _grace(ctx: EvalContext, t: Target, use_p: bool) -> float:
        return ctx.grace.get(t.key, 1.0) if use_p else 1.0

    def _release_virtual(self, targets: list[Target]) -> None:
        for t in targets:
            if t.key in self._virtual and (t.active or t.idle_s < self._virtual[t.key]):
                del self._virtual[t.key]           # 사용자가 돌아옴 → 가상 정리 해제

    def _eligible(self, ctx: EvalContext) -> list[Target]:
        """조절해도 되는 대상: 허용·제어 가능·비활성·소리/고정 아님·묶음 밖 (FR-07, FR-11)."""
        return [t for t in ctx.targets
                if t.protection == Protection.ALLOWED and t.control == Control.OK
                and not t.active and not t.audible and not t.pinned
                and t.key not in self._virtual and t.key not in ctx.bundle]

    def _tab_decision(self, ctx: EvalContext, eligible: list[Target],
                      use_p: bool) -> list[Decision]:
        """탭 내용 내리기 — 확장이 연결되어 있을 때만, 한 번에 하나 (FR-15, FR-18, FR-22)."""
        now, state, p = ctx.snap.ts, self.sm.mem, ctx.p or {}
        rule = self.cfg.tab[state]
        if not ctx.tabs_available or now - self._last_tab_action < rule.min_gap_s:
            return []
        cand = [t for t in eligible if t.kind == Kind.TAB and not t.discarded
                and t.extra.get("discardable", 1) > 0                # D-05
                and t.idle_s >= rule.min_idle_s * self._grace(ctx, t, use_p)
                and (not use_p or p.get(t.key, 1.0) < rule.max_p)]
        if not cand:
            return []
        if use_p:
            cand.sort(key=lambda t: (p.get(t.key, 1.0), -t.idle_s))   # 낮은 재사용 확률 먼저
        else:
            cand.sort(key=lambda t: -t.idle_s)                        # 오래 쉰 탭 먼저
        t = cand[0]
        limit = rule.min_idle_s * self._grace(ctx, t, use_p)
        reason = f"{state.name} 비활성 {t.idle_s:.0f}s ≥ {limit:.0f}s"
        if use_p:
            reason += f", p={p.get(t.key, 1.0):.2f} < {rule.max_p}"
        self._last_tab_action = now
        return [Decision(ActionKind.DISCARD_TAB, t.key, reason + self._tag(use_p),
                         state, p.get(t.key) if use_p else None)]

    def _trim_decision(self, ctx: EvalContext, eligible: list[Target],
                       use_p: bool) -> list[Decision]:
        """앱 작업 집합 줄이기 — 부담 증가 이상에서만, 큰 앱 하나 (FR-16, DC-22)."""
        now, state, cfg, p = ctx.snap.ts, self.sm.mem, self.cfg, ctx.p or {}
        if state < MemState.ELEVATED:
            return []
        cand = [t for t in eligible if t.kind == Kind.APP
                and t.ws_bytes >= cfg.app_min_ws_mb * 2**20
                and t.idle_s >= cfg.app_idle_s * self._grace(ctx, t, use_p)
                and (not use_p or p.get(t.key, 1.0) < cfg.app_max_p)
                and now - self._last_trim.get(t.key, float("-inf")) >= cfg.app_gap_s
                and ctx.regrow_ratio(t.key) < cfg.regrow_skip_ratio]
        if not cand:
            return []
        t = max(cand, key=lambda t: t.ws_bytes)
        self._last_trim[t.key] = now
        reason = f"{state.name} 비활성 {t.idle_s:.0f}s, 작업 집합 {t.ws_bytes / 2**20:.0f}MB"
        return [Decision(ActionKind.TRIM_WS, t.key, reason + self._tag(use_p),
                         state, p.get(t.key) if use_p else None)]

    def _lower_decisions(self, eligible: list[Target]) -> list[Decision]:
        """CPU HIGH일 때 CPU를 쓰는 허용 백그라운드 앱의 우선순위를 낮춘다 (FR-17)."""
        if self.sm.cpu != CpuState.HIGH:
            return []
        out = []
        for t in eligible:
            if (t.kind == Kind.APP and t.cpu_pct >= self.cfg.bg_cpu_min_pct
                    and t.key not in self._lowered):
                out.append(Decision(ActionKind.LOWER_PRIO, t.key,
                                    f"CPU HIGH, 백그라운드 {t.cpu_pct:.1f}%", self.sm.mem))
                self._lowered.add(t.key)
        return out

    def _restore_decisions(self, ctx: EvalContext) -> list[Decision]:
        """낮춘 우선순위의 복구 조건 확인. 복구는 보호 여부와 무관하게 허용 (FR-17)."""
        by_key = {t.key: t for t in ctx.targets}
        out = []
        for key in sorted(self._lowered):
            t = by_key.get(key)
            if t is None:                        # 종료된 앱은 복구할 필요 없음
                self._lowered.discard(key)
                continue
            why = ("CPU NORMAL" if self.sm.cpu == CpuState.NORMAL else
                   "보호로 전환" if t.protection == Protection.PROTECTED else
                   "사용자 복귀" if t.active else
                   "작업 묶음 적용" if t.key in ctx.bundle else None)
            if why:
                out.append(Decision(ActionKind.RESTORE_PRIO, key, why, self.sm.mem))
                self._lowered.discard(key)
        return out

    def _observe_only(self, ctx: EvalContext, decisions: list[Decision]) -> list[Decision]:
        """모드 A: 결정은 기록만 하고 실행하지 않으며, 같은 결정의 반복을 막는다 (D-01)."""
        by_key = {t.key: t for t in ctx.targets}
        for d in decisions:
            if d.kind in (ActionKind.DISCARD_TAB, ActionKind.TRIM_WS):
                self._virtual[d.target_key] = by_key[d.target_key].idle_s
        self.unexecuted = decisions
        return []
