import json
import xml.etree.ElementTree as ET

import pytest

pytestmark = pytest.mark.core


@pytest.fixture
def checker(load_ci_script):
    return load_ci_script("check_official_pythontests.py")


@pytest.fixture
def suite():
    root = ET.Element("testsuite", name="pythontests.deprecated", tests="2",
                      failures="0", errors="0", skipped="0", time="1.25")
    for name in ("case1", "case2"):
        ET.SubElement(root, "testcase", name=name)
    return root


def test_report_summarizes_valid_suite(checker, suite, capsys):
    assert checker.check_report("deprecated", suite)
    assert "deprecated: 2/2 passed" in capsys.readouterr().out


@pytest.mark.parametrize(("attribute", "value", "message"), [
    ("name", "pythontests.core", "expected testsuite"),
    ("tests", "3", "matching totals"),
    ("failures", "1", "inconsistent failure count"),
])
def test_report_rejects_inconsistent_junit(checker, suite, attribute, value, message):
    suite.set(attribute, value)
    with pytest.raises(ValueError, match=message):
        checker.check_report("deprecated", suite)


@pytest.mark.parametrize(("tag", "attribute"), [("failure", "failures"), ("error", "errors"), ("skipped", "skipped")])
def test_report_counts_unsuccessful_cases(checker, suite, capsys, tag, attribute):
    ET.SubElement(suite.find("testcase"), tag)
    suite.set(attribute, "1")
    assert not checker.check_report("deprecated", suite)
    assert "deprecated: 1/2 passed" in capsys.readouterr().out


def write_events(root, extension, results):
    report = root / ("exttest_" + extension.replace(".", "_")) / "report.jsonl"
    report.parent.mkdir()
    events = [{"event": "start"}, {"event": "stop", "test_type": "benchmark"}]
    for name, skipped, reason in results:
        events.append({"event": "stop", "test_type": "unittest", "test_id": f"{extension}.tests.{name}",
                       "skipped": skipped, "skip_reason": reason, "passed": not skipped})
    report.write_text("".join(json.dumps(event) + "\n" for event in events))


@pytest.mark.parametrize("reason", ["torch not installed", "unrelated failure"])
def test_core_allows_only_expected_actuator_skips(checker, tmp_path, capsys, reason):
    cases = sorted(checker.ACTUATOR_SKIPS)
    write_events(tmp_path, checker.ACTUATORS_EXTENSION, [(case, True, reason) for case in cases])
    if reason == "torch not installed":
        checker.check_kit("core", tmp_path)
        assert set(capsys.readouterr().out.splitlines()) == {
            f"allowed actuator skip: {case}: {reason}" for case in cases
        }
    else:
        with pytest.raises(ValueError, match="unexpected actuator skip"):
            checker.check_kit("core", tmp_path)


def test_core_rejects_absent_actuator_report(checker, tmp_path):
    with pytest.raises(ValueError, match="missing actuator cases"):
        checker.check_kit("core", tmp_path)


@pytest.mark.parametrize("case", ["complete", "tiled", "skipped"])
def test_sensors_require_regression_passes_and_tiled_exclusion(checker, tmp_path, capsys, case):
    rows = [(name, False, "") for name in checker.RTX_REGRESSIONS]
    if case == "tiled":
        rows.append((checker.TILED_CASE, False, ""))
    if case == "skipped":
        rows[0] = (checker.RTX_REGRESSIONS[0], True, "unsupported")
    write_events(tmp_path, checker.RTX_EXTENSION, rows)
    if case == "complete":
        checker.check_kit("sensors", tmp_path)
        assert capsys.readouterr().out.splitlines() == [
            f"RTX regression passed: {name}" for name in checker.RTX_REGRESSIONS
        ]
    else:
        error = "exclusion did not take effect" if case == "tiled" else "missing RTX regression pass"
        with pytest.raises(ValueError, match=error):
            checker.check_kit("sensors", tmp_path)
