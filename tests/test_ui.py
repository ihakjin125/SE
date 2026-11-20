"""C-09 관리 화면 시험 (화면 없이 offscreen으로 실행). PySide6가 없으면 건너뛴다."""
from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from pcrm.model import Protection  # noqa: E402
from pcrm.ui.main import build  # noqa: E402
from tests.test_runtime import rt  # noqa: E402,F401  (fixture)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def step(rt, n=1):
    for _ in range(n):
        with rt.lock:
            rt.ctl.step()
        rt.clock.advance(2)
    rt.store.flush()


def test_live_view_toggle_allows_target(app, rt):  # noqa: F811
    """UC-02 (FR-08): 표의 체크를 켜면 저장소에 '허용'으로 저장된다."""
    win, model, ctl = build(rt)
    step(rt, 3)
    model.push_status(rt.ctl.status())
    win.live.only_used.setChecked(False)
    table = win.live.table
    row = win.live._keys.index("tab:news.com")
    table.item(row, 0).setCheckState(Qt.Checked)
    assert rt.store.protections()["tab:news.com"] == Protection.ALLOWED
    win.quit()


def test_start_stop_and_history(app, rt):  # noqa: F811
    """UC-03, UC-04 (FR-27, FR-29, FR-30): 화면에서 시작·중지하면 시험이 기록되고 비교표에 나온다."""
    win, model, ctl = build(rt)
    step(rt, 1)
    win.live.mode.setCurrentIndex(win.live.mode.findData("B"))
    win.live.btn_start.click()
    assert ctl.mode == "B"
    step(rt, 10)
    win.live.btn_stop.click()
    assert ctl.mode is None
    win.history.reload()
    assert win.history.runs.rowCount() == 1 and win.history.runs.item(0, 1).text() == "B"
    win.quit()


def test_bundle_view_create_and_apply(app, rt):  # noqa: F811
    """UC-01 (FR-07, FR-10): 묶음 생성·구성원 저장·적용."""
    win, model, ctl = build(rt)
    step(rt, 1)
    bid = ctl.create_bundle("과제")
    win.bundles.reload()
    m = win.bundles.members
    for i in range(m.count()):
        if m.item(i).data(Qt.UserRole) == "tab:docs.com":
            m.item(i).setCheckState(Qt.Checked)
    win.bundles._save()
    win.bundles.b_apply.click()
    assert rt.store.active_bundle() == bid and rt.ctl.bundle_keys == {"tab:docs.com"}
    win.quit()


def test_d08_duplicate_start_no_new_run(app, rt):  # noqa: F811
    """D-08: 이미 같은 방식으로 실행 중이면 '관리 시작'을 다시 눌러도 새 시험을 만들지 않는다."""
    win, model, ctl = build(rt)
    step(rt, 1)
    a = ctl.start("BC", "abtest")
    assert ctl.start("BC", "abtest") == a
    b = ctl.start("C", "abtest")
    assert b != a
    win.quit()


def test_abc_rotation_start(app, rt):  # noqa: F811
    """A·B·C 교대: 기준선(A)을 같은 기간에 포함한다."""
    win, model, ctl = build(rt)
    step(rt, 1)
    ctl.start("ABC", "abc")
    assert ctl.rotation_key == "ABC" and ctl.mode == "A"
    assert ctl.start("ABC", "abc") == rt.ctl.run_id
    win.quit()
