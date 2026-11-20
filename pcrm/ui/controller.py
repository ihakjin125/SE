"""C-09 관리 화면의 컨트롤러 (MVC의 C). 사용자 명령을 Runtime(I-08)에 전달한다.

뷰는 이 객체의 메서드만 부르고, 정책 엔진·저장소를 직접 바꾸지 않는다.
"""
from __future__ import annotations

from pcrm.control.policy import RunMode
from pcrm.model import Protection
from pcrm.runtime import Runtime
from pcrm.ui.model import UiModel


class UiController:
    def __init__(self, runtime: Runtime, model: UiModel) -> None:
        self.rt, self.model = runtime, model

    # UC-03 관리 시작·중지 (FR-27, FR-29)
    def start(self, mode: str | None, scenario: str) -> int | None:
        rotation = {"BC": (RunMode.B_FIXED, RunMode.C_PERSONAL),
                    "ABC": (RunMode.A_OBSERVE, RunMode.B_FIXED, RunMode.C_PERSONAL)}
        same = (self.rt.alternate == rotation[mode] if mode in rotation else
                (not self.alternating and self.mode == mode))
        if same and mode is not None and scenario == (self.rt._scenario or scenario):
            return self.rt.ctl.run_id          # 이미 같은 방식으로 실행 중이면 새 시험을 만들지 않음 (D-08)
        if mode in rotation:                   # NFR-07 교대 비교 시험
            run_id = self.rt.start_alternating(rotation[mode], scenario=scenario or "abtest")
        else:
            run_id = self.rt.switch(RunMode(mode) if mode else None, scenario or "daily")
        self.rt.store.set_meta("gui_mode", mode or "")
        self.model.push_status(self.rt.ctl.status())
        return run_id

    def stop(self) -> None:
        self.start(None, "")

    @property
    def mode(self) -> str | None:
        m = self.rt.mode
        return m.value if m else None

    @property
    def alternating(self) -> bool:
        return self.rt.alternate is not None

    @property
    def rotation_key(self) -> str | None:
        alt = self.rt.alternate
        return None if alt is None else "".join(m.value for m in alt)

    # UC-02 보호·허용 (FR-08)
    def set_allowed(self, key: str, allowed: bool) -> None:
        self.rt.set_protection(key, Protection.ALLOWED if allowed else Protection.PROTECTED)
        self.model.data_changed.emit()

    # UC-01 작업 묶음 (FR-07, FR-10)
    def create_bundle(self, name: str) -> int:
        bid = self.rt.store.create_bundle(name)
        self.model.data_changed.emit()
        return bid

    def rename_bundle(self, bid: int, name: str) -> None:
        self.rt.store.rename_bundle(bid, name); self.rt.store.flush()
        self.model.data_changed.emit()

    def delete_bundle(self, bid: int) -> None:
        self.rt.store.delete_bundle(bid); self.rt.store.flush()
        if self.rt.store.active_bundle() is None:
            self.rt.switch_bundle(None)
        self.model.data_changed.emit()

    def save_members(self, bid: int, keys: list[str]) -> None:
        self.rt.store.set_bundle_members(bid, keys); self.rt.store.flush()
        if self.rt.store.active_bundle() == bid:
            self.rt.switch_bundle(bid)            # 적용 중인 묶음이면 바로 재평가
        self.model.data_changed.emit()

    def apply_bundle(self, bid: int | None) -> None:
        self.rt.switch_bundle(bid)
        self.model.data_changed.emit()

    # NFR-04 이력 초기화
    def reset_history(self) -> None:
        with self.rt.lock:
            self.rt.store.reset_history()
            self.rt.store.flush()
        self.model.data_changed.emit()
