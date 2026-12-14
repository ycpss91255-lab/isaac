import json
import runpy
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

pytestmark = pytest.mark.stream

ROOT = Path(__file__).resolve().parents[3]
VERIFY = ROOT / "script/ci/verify_stream_evidence.py"
IDENTITY = {"sha": "a" * 40, "run_id": "86201", "run_attempt": "2"}


@pytest.fixture
def evidence(tmp_path):
    directory = tmp_path / "evidence"
    directory.mkdir()
    for name in ("result.json", "video_frame.png"):
        shutil.copyfile(ROOT / "test/fixtures/stream_visual_evidence" / name, directory / name)
    (directory / "attestation.json").write_text(json.dumps(IDENTITY))
    return directory


def verify(directory):
    return runpy.run_path(str(VERIFY))["verify"](directory, **IDENTITY)


def test_good_evidence(evidence):
    assert verify(evidence) == []


@pytest.mark.parametrize("field", IDENTITY)
def test_wrong_run(evidence, field):
    (evidence / "attestation.json").write_text(json.dumps({**IDENTITY, field: "stale"}))
    problems = verify(evidence)
    assert len(problems) == 1 and field in problems[0]


@pytest.mark.parametrize("name", ["attestation.json", "result.json", "video_frame.png"])
def test_missing_file(evidence, name):
    (evidence / name).rename(evidence / "withheld")
    assert any(name in problem for problem in verify(evidence))


@pytest.mark.parametrize("value", [False, 1])
def test_result_must_pass(evidence, value):
    path = evidence / "result.json"
    result = json.loads(path.read_text())
    result["pass"] = value
    path.write_text(json.dumps(result))
    assert any("pass" in problem for problem in verify(evidence))


def test_empty_result(evidence):
    (evidence / "result.json").write_bytes(b"")
    assert any("result.json" in problem for problem in verify(evidence))


def test_invalid_json_number(evidence):
    path = evidence / "result.json"
    result = json.loads(path.read_text())
    result["attemptCount"] = float("nan")
    path.write_text(json.dumps(result))
    assert any("result.json" in problem for problem in verify(evidence))


def test_no_passing_sample(evidence):
    path = evidence / "result.json"
    result = json.loads(path.read_text())
    for attempt in result["attempts"]:
        for sample in attempt["samples"]:
            sample["pass"] = False
    path.write_text(json.dumps(result))
    assert any("passing sample" in problem for problem in verify(evidence))


@pytest.mark.parametrize("data", [b"", b"not a PNG", b"\x89PNG\r\n\x1a\n"])
def test_invalid_png(evidence, data):
    (evidence / "video_frame.png").write_bytes(data)
    assert any("video_frame.png" in problem for problem in verify(evidence))


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(width, height, color, rows):
    header = struct.pack(">IIBBBBB", width, height, 8, color, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def test_black_frame_despite_passing_result(evidence):
    path = evidence / "video_frame.png"
    width, height = struct.unpack_from(">II", path.read_bytes(), 16)
    path.write_bytes(png(width, height, 0, bytes((width + 1) * height)))
    assert any("threshold" in problem for problem in verify(evidence))


def rgb_frame(pixel_at, width=64, height=64):
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width):
            rows.extend(pixel_at(y * width + x))
    return png(width, height, 2, rows)


def lit_without_red(index):
    return (200, 200, 200)


def hud_only(index):
    # Sparse dim text pixels on black, as a clean host draws: passes idle, not release.
    return (40, 40, 40) if index % 140 == 0 else (0, 0, 0)


@pytest.mark.parametrize("pixel_at", [lit_without_red, hud_only], ids=["no_red", "hud_only"])
def test_release_requires_a_red_cube_frame(evidence, pixel_at):
    data = rgb_frame(pixel_at)
    (evidence / "video_frame.png").write_bytes(data)
    namespace = runpy.run_path(str(VERIFY))
    stats = namespace["verdict"].pixel_stats(namespace["decode_png"](data))
    rtc = {"connected": True, "tracks": 1, "video_width": 64}
    # The frame is good enough for idle mode, so only the stricter release check can reject it.
    assert namespace["verdict"].frame_passes(stats, **rtc, require_red=False)
    assert any("threshold" in problem for problem in verify(evidence))


@pytest.mark.parametrize(("field", "bad"), [("connected", False), ("tracks", 0), ("video_width", 0)])
def test_uses_last_passing_samples_rtc(evidence, field, bad):
    path = evidence / "result.json"
    result = json.loads(path.read_text())
    sample = next(sample for attempt in result["attempts"] for sample in attempt["samples"] if sample["pass"])
    result["attempts"].append({"samples": [{**sample, field: bad}, {**sample, "pass": False}]})
    path.write_text(json.dumps(result))
    assert any("threshold" in problem for problem in verify(evidence))


@pytest.mark.parametrize(("color", "channels"), [(0, 1), (2, 3), (6, 4)])
def test_png_filters_reconstruct_pixels(evidence, color, channels):
    # Re-encode 35 pixels from across the real frame, with a different filter on each row.
    decode = runpy.run_path(str(VERIFY))["decode_png"]
    source = decode((evidence / "video_frame.png").read_bytes())
    width, height = 7, 5
    stride = width * channels
    pixels = bytearray()
    for i in range(width * height):
        start = 4 * (i * (len(source) // 4) // (width * height))
        pixels.extend(source[start:start + channels])
    rows = bytearray()
    for y in range(height):
        rows.append(y)
        for x in range(stride):
            i = y * stride + x
            left = pixels[i - channels] if x >= channels else 0
            above = pixels[i - stride] if y else 0
            corner = pixels[i - stride - channels] if y and x >= channels else 0
            paeth = min((left, above, corner), key=lambda n: abs(left + above - corner - n))
            predictor = (0, left, above, (left + above) // 2, paeth)[y]
            rows.append((pixels[i] - predictor) % 256)
    expected = bytearray()
    for i in range(0, len(pixels), channels):
        pixel = pixels[i:i + channels]
        expected.extend(pixel * 3 if channels == 1 else pixel)
        if channels != 4:
            expected.append(255)
    assert decode(png(width, height, color, rows)) == expected


def test_cli_reports_each_missing_file(tmp_path):
    result = subprocess.run([sys.executable, VERIFY, tmp_path, "--sha", IDENTITY["sha"],
                             "--run-id", IDENTITY["run_id"], "--run-attempt", IDENTITY["run_attempt"]],
                            capture_output=True, text=True)
    assert result.returncode == 1
    lines = result.stderr.splitlines()
    assert len(lines) == 3
    assert all(any(name in line for line in lines) for name in ("result.json", "attestation.json", "video_frame.png"))


def test_attempt_unpinned_accepts_any_attested_attempt(evidence):
    (evidence / "attestation.json").write_text(json.dumps({**IDENTITY, "run_attempt": "1"}))
    run = runpy.run_path(str(VERIFY))["verify"]
    assert run(evidence, IDENTITY["sha"], IDENTITY["run_id"]) == []


@pytest.mark.parametrize("field", ["sha", "run_id"])
def test_attempt_unpinned_still_pins_sha_and_run(evidence, field):
    (evidence / "attestation.json").write_text(json.dumps({**IDENTITY, field: "stale"}))
    run = runpy.run_path(str(VERIFY))["verify"]
    problems = run(evidence, IDENTITY["sha"], IDENTITY["run_id"])
    assert len(problems) == 1 and field in problems[0]


@pytest.mark.parametrize("attempt", [None, "", "0", "x", 1])
def test_attempt_unpinned_requires_a_valid_attested_attempt(evidence, attempt):
    (evidence / "attestation.json").write_text(json.dumps({**IDENTITY, "run_attempt": attempt}))
    run = runpy.run_path(str(VERIFY))["verify"]
    assert any("run_attempt" in p for p in run(evidence, IDENTITY["sha"], IDENTITY["run_id"]))


def test_verifier_assumes_the_job_does_not_relax_the_red_check():
    # verify_stream_evidence recomputes with require_red=True; the GPU job must not relax it.
    paths = [*(ROOT / "script/ci").glob("stream_visual_e2e*.sh"), *(ROOT / "script/ci/visual_e2e").glob("*.sh"),
             *(ROOT / ".github/workflows").glob("*stream-visual*.yaml")]
    assert paths
    assert all("VISUAL_E2E_REQUIRE_RED" not in path.read_text() for path in paths)
