"""Browser-side collection and evidence expected alongside the Python verdict."""

import re
import runpy
from math import nextafter
from pathlib import Path

import pytest

pytestmark = pytest.mark.stream

_PROBE = Path(__file__).resolve().parents[3] / "script/ci/visual_e2e/probe.mjs"


def _probe():
    assert _PROBE.is_file(), "missing the real viewer's Playwright probe"
    return _PROBE.read_text()


def _navigation_loop(probe):
    loop = re.search(
        r"^(?P<indent>[ \t]*)(?:for|while)\s*\((?P<header>[^{}]*)\)\s*\{"
        r"[^}]*?page\.(?:goto|reload)\(",
        probe, re.MULTILINE,
    )
    assert loop, "retry with a fresh viewer session"
    return loop


def _total_budget_seconds(probe):
    default = re.search(
        r"""process\.env\.VISUAL_E2E_TOTAL_TIMEOUT_S\s*\)*\s*(?:\?\?|\|\|)\s*(['"]?)(\d+)\1(?=\s*[);])""",
        probe,
    )
    assert default, "read the total timeout fallback from the probe"
    return int(default[2])


def _session_attempt_limit(probe):
    limit = re.search(r"^\s*const\s+MAX_SESSION_ATTEMPTS\s*=\s*(\d+)\s*;", probe, re.M)
    assert limit, "declare MAX_SESSION_ATTEMPTS in the probe"
    return int(limit[1])


def _session_window_ms(probe):
    attempt = probe[_navigation_loop(probe).end():]
    window = re.search(
        r"\b(\w+)\s*=\s*Math\.min\(\s*Date\.now\(\)\s*\+\s*([\d_]+)\s*,\s*deadline\s*\)",
        attempt,
    )
    assert window, "bound the session window by the remaining total budget"
    assert re.search(rf"while\s*\([^{{;]*\b{window[1]}\b", attempt[window.end():])
    return int(window[2])


def test_probe_samples_the_remote_video_and_delegates_the_verdict():
    probe = _probe()
    for api in ("chromium.launch(", "RTCPeerConnection", "connectionstatechange",
                "getVideoPlaybackQuality(", "remote-video", "videoWidth", "drawImage(",
                "getImageData(", "verdict.py"):
        assert api in probe, api
    assert re.search(r"""addEventListener\(\s*['"]track['"]""", probe)


def test_probe_retries_with_fresh_navigation_and_writes_failure_evidence():
    probe = _probe()
    _navigation_loop(probe)
    for evidence in ("result.json", ".png", "screenshot(", "tracing.start(", "tracing.stop(", ".zip"):
        assert evidence in probe, evidence


def test_chromium_launch_args_for_webrtc_autoplay_and_swiftshader():
    args = re.search(r"chromium\.launch\(\s*\{[^}]*?\bargs:\s*\[([^]]*)\]", _probe())
    assert args, "locate the args passed to chromium.launch"
    flags = {flag for _, flag in re.findall(r"""(['"])(--[^'"]+)\1""", args[1])}
    assert {
        "--disable-features=WebRtcHideLocalIpsWithMdns",
        "--autoplay-policy=no-user-gesture-required",
        "--use-gl=swiftshader",
        "--enable-unsafe-swiftshader",
    } <= flags


def test_total_budget_defaults_to_420_seconds_and_reads_the_environment():
    assert _total_budget_seconds(_probe()) == 420


def test_probe_container_forwards_the_total_timeout():
    driver = (_PROBE.parents[1] / "stream_visual_e2e.sh").read_text()
    run = re.search(
        r'^docker run (?P<options>[^\n]*?)\s+"?mcr\.microsoft\.com/playwright:',
        driver.replace("\\\n", ""), re.MULTILINE,
    )
    assert run, "locate the Playwright probe container"
    name = "VISUAL_E2E_TOTAL_TIMEOUT_S"
    assert re.search(
        rf'(?:^|\s)-e\s+(?P<quote>"?){name}=\$\{{{name}:-420\}}(?P=quote)(?:\s|$)',
        run["options"],
    ), f"forward {name} to the Playwright probe container"


def test_total_deadline_and_six_attempt_limit_bound_the_navigation_retry_loop():
    probe = _probe()
    retry = _navigation_loop(probe)
    header = retry["header"]
    clock_check = re.search(r"(?:Date|performance)\.now\(\)\s*<=?\s*(\w+)", header)
    assert clock_check, "check the total deadline before reconnecting"
    setup = probe[:retry.start()]
    budget = re.search(r"\b(\w+)\s*=\s*[^;=]*process\.env\.VISUAL_E2E_TOTAL_TIMEOUT_S\b[^;]*;", setup)
    assert budget, "read the total budget before the first attempt"
    deadline = re.search(rf"\b{clock_check[1]}\s*=\s*([^;]+);", setup)
    assert deadline and "+" in deadline[1], "add the budget to the start time"
    assert re.search(rf"\b{budget[1]}\b", deadline[1]), "derive the deadline from the budget"
    assert re.search(r"(?:\*\s*1_?000\b|\b1_?000\s*\*)", budget[0] + deadline[1]), "convert seconds to ms"
    assert _session_attempt_limit(setup) == 6
    assert re.search(r"\bresult\.attemptCount\s*<\s*MAX_SESSION_ATTEMPTS\b", header)
    assert "||" not in header, "both the attempt limit and deadline must hold"
    assert re.search(r"\battemptCount:\s*0\b", setup)
    assert re.search(r"\bresult\.attemptCount(?:\+\+|\s*\+=\s*1\b)", retry[0]), (
        "count each navigation even if it fails"
    )


def test_each_navigation_keeps_a_30_second_frame_polling_window():
    assert _session_window_ms(_probe()) == 30_000


def test_owv_tier_b_alignment():
    verdict = runpy.run_path(str(_PROBE.with_name("verdict.py")))
    rtc = dict(connected=True, tracks=1, video_width=1920)
    thresholds = dict(meanLuma=8, maxLuma=32, brightFraction=0.1)
    stats = dict(**thresholds, redFraction=0.01)
    assert verdict["frame_passes"](stats, **rtc)
    for key, threshold in thresholds.items():
        below = {**stats, key: nextafter(threshold, 0)}
        assert not verdict["frame_passes"](below, **rtc), key
    for luma, expected in [(16, 0), (17, 1)]:
        assert verdict["pixel_stats"](bytes([luma, luma, luma, 255]))["brightFraction"] == expected

    probe = _probe()
    assert _session_attempt_limit(probe) == 6
    assert _session_window_ms(probe) == 30_000
    assert _total_budget_seconds(probe) == 420

    ci = _PROBE.parents[1]
    visual = (ci / "stream_visual_e2e.sh").read_text()
    smoke = (ci / "stream_smoke.sh").read_text()
    viewer_default = r'^viewer_image="\$\{SMOKE_VIEWER_IMAGE:-([^}]+)\}"$'
    visual_image = re.search(viewer_default, visual, re.M)
    smoke_image = re.search(viewer_default, smoke, re.M)
    assert visual_image and smoke_image, "read the viewer default from both drivers"
    assert visual_image[1] == smoke_image[1] == "ghcr.io/ycpss91255-lab/omniverse_web_viewer:0.3.0"
    assert re.search(r'^playwright_version=1\.62\.1$', visual, re.M)


def test_failed_navigation_backs_off_and_caps_recorded_attempts():
    probe = _probe()
    retry = _navigation_loop(probe)
    body = re.split(rf"^{retry['indent']}\}}", probe[retry.end():], maxsplit=1, flags=re.M)[0]
    catch = re.search(r"\bcatch\s*\([^)]*\)\s*\{", body)
    assert catch, "handle a failed navigation inside the retry loop"
    tail = body[catch.end():]
    integer = r"[1-9][\d_]*"
    delay = rf"(?:{integer}|[A-Za-z_$][\w$]*)"
    # A refused connection skips the wait in the frame polling loop.
    remaining = r"deadline\s*-\s*Date\.now\(\)"
    assert re.search(
        rf"await\s+page\.waitForTimeout\(\s*Math\.min\(\s*"
        rf"(?:{delay}\s*,\s*{remaining}|{remaining}\s*,\s*{delay})\s*\)\s*\)", tail,
    ), "back off after a failed attempt within the remaining total budget"

    # Accept a literal cap or a named integer constant for either retention policy.
    constants = re.findall(rf"\bconst\s+(\w+)\s*=\s*{integer}\s*;", probe)
    cap = "(?:" + "|".join([integer, *constants]) + ")"
    attempts = r"result\.attempts"
    guard = r"\s*\)\s*\{?\s*"
    keep_first = rf"\bif\s*\(\s*(?:n|{attempts}\.length)\s*<=?\s*{cap}{guard}{attempts}\.push\("
    drop_oldest = rf"\bif\s*\(\s*{attempts}\.length\s*>=?\s*{cap}{guard}{attempts}\.shift\("
    keep_last = rf"{attempts}\s*=\s*{attempts}\.slice\(\s*-{cap}\s*\)"
    assert any(re.search(pattern, tail) for pattern in (keep_first, drop_oldest, keep_last)), (
        "limit recorded attempts to a constant number"
    )


@pytest.mark.parametrize("value", [
    pytest.param(r"elapsed\w*|waited\w*|totalWait\w*|Date\.now\(\)\s*-", id="total-wait"),
    pytest.param(r"last_?(?:frame_?)?verdict\b", id="last-frame-verdict"),
])
def test_failure_log_reports_total_wait_and_last_frame_verdict(value):
    probe = _probe()
    retry = _navigation_loop(probe)
    # Inspect output after the outer loop closes, skipping the per-attempt log.
    after_attempts = re.split(rf"^{retry['indent']}\}}", probe[retry.end():], maxsplit=1, flags=re.M)[-1]
    logs = re.findall(r"console\.(?:log|warn|error)\((.*?)\);[ \t]*$", after_attempts, re.M | re.S)
    expression = rf"""(?:^|\$\{{|[(:,{{])\s*[^"'`}};]*?(?:{value})"""
    assert any(re.search(expression, log, re.I) for log in logs), "include the value in the final log"
