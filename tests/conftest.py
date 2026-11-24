from pathlib import Path

from tests import tc_log


def pytest_sessionfinish(session, exitstatus):
    if tc_log.RESULTS:
        tc_log.save(Path(__file__).resolve().parent.parent / "logs" / "tc_results.json")
