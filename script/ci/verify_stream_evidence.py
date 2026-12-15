#!/usr/bin/env python3
import argparse
import importlib.util
import json
import struct
import sys
import zlib
from pathlib import Path

_spec = importlib.util.spec_from_file_location("verdict", Path(__file__).parent / "visual_e2e/verdict.py")
verdict = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verdict)


def _chunks(data):
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("invalid PNG signature")
    offset = 8
    while offset + 12 <= len(data):
        size, kind = struct.unpack_from(">I4s", data, offset)
        start = offset + 8
        end = start + size
        if end + 4 > len(data):
            raise ValueError("truncated PNG chunk")
        payload = data[start:end]
        crc, = struct.unpack_from(">I", data, end)
        if zlib.crc32(payload, zlib.crc32(kind)) != crc:
            raise ValueError("invalid PNG checksum")
        if not kind.isalpha() or not kind[2:3].isupper():
            raise ValueError("invalid PNG chunk type")
        offset = end + 4
        if kind == b"IEND" and (size or offset != len(data)):
            raise ValueError("invalid PNG end")
        yield kind, payload
        if kind == b"IEND":
            return
    raise ValueError("missing PNG end")


def _paeth(left, above, corner):
    p = left + above - corner
    a, b, c = abs(p - left), abs(p - above), abs(p - corner)
    if a <= b and a <= c:
        return left
    return above if b <= c else corner


def _unfilter(raw, width, height, channels):
    stride = width * channels
    previous = bytearray(stride)
    pixels = bytearray()
    for y in range(height):
        start = y * (stride + 1)
        method = raw[start]
        row = bytearray(raw[start + 1:start + 1 + stride])
        if method > 4:
            raise ValueError("invalid PNG row filter")
        if method:
            for x in range(stride):
                left = row[x - channels] if x >= channels else 0
                above = previous[x]
                if method == 1:
                    prediction = left
                elif method == 2:
                    prediction = above
                elif method == 3:
                    prediction = (left + above) // 2
                else:
                    corner = previous[x - channels] if x >= channels else 0
                    prediction = _paeth(left, above, corner)
                row[x] = (row[x] + prediction) & 255
        pixels.extend(row)
        previous = row
    if channels == 4:
        return pixels
    rgba = bytearray(b"\xff") * (width * height * 4)
    for channel in range(3):
        source = 0 if channels == 1 else channel
        rgba[channel::4] = pixels[source::channels]
    return rgba


def decode_png(data):
    """Decode an 8-bit, non-interlaced grayscale, RGB or RGBA PNG for pixel_stats."""
    chunks = _chunks(data)
    kind, header = next(chunks)
    if kind != b"IHDR" or len(header) != 13:
        raise ValueError("invalid PNG header")
    width, height, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", header)
    channels = {0: 1, 2: 3, 6: 4}.get(color)
    if not (0 < width < 2**31 and 0 < height < 2**31):
        raise ValueError("invalid PNG dimensions")
    if depth != 8 or not channels or compression or filtering or interlace:
        raise ValueError("unsupported PNG format")

    compressed = bytearray()
    seen_data = seen_palette = False
    previous = b"IHDR"
    for kind, payload in chunks:
        if kind == b"IDAT":
            if seen_data and previous != b"IDAT":
                raise ValueError("non-consecutive PNG image data")
            compressed.extend(payload)
            seen_data = True
        elif kind == b"PLTE":
            if seen_palette or seen_data or color == 0 or not 0 < len(payload) <= 768 or len(payload) % 3:
                raise ValueError("invalid PNG palette")
            seen_palette = True
        elif kind != b"IEND" and kind[:1].isupper():
            raise ValueError(f"unexpected PNG chunk {kind!r}")
        previous = kind

    size = height * (1 + width * channels)
    stream = zlib.decompressobj()
    raw = stream.decompress(compressed, min(size + 1, sys.maxsize))
    if not stream.eof or stream.unused_data or len(raw) != size:
        raise ValueError("invalid PNG image data")
    return _unfilter(raw, width, height, channels)


def _read_object(path):
    def invalid_number(token):
        raise ValueError(f"invalid JSON number {token}")

    value = json.loads(path.read_text(encoding="utf-8"), parse_constant=invalid_number)
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return value


def _last_passing_rtc(result):
    if result.get("pass") is not True:
        raise ValueError("pass must be true")
    attempts = result.get("attempts")
    if not isinstance(attempts, list):
        raise ValueError("missing attempts")
    for attempt in reversed(attempts):
        if not isinstance(attempt, dict) or not isinstance(attempt.get("samples"), list):
            raise ValueError("invalid attempt samples")
        for sample in reversed(attempt["samples"]):
            if not isinstance(sample, dict):
                raise ValueError("invalid sample")
            if sample.get("pass") is True:
                if (type(sample.get("connected")) is not bool or type(sample.get("tracks")) is not int
                        or type(sample.get("video_width")) is not int):
                    raise ValueError("invalid WebRTC fields in passing sample")
                return {key: sample[key] for key in ("connected", "tracks", "video_width")}
    raise ValueError("missing passing sample")


def verify(directory, sha, run_id, run_attempt=None):
    """run_attempt=None accepts any attempt the artifact itself attests.

    A release-only "Re-run failed jobs" keeps the GPU job's attempt-1 artifact
    while the release job runs as attempt 2, so the full lane cannot pin it.
    """
    directory = Path(directory)
    problems = []
    try:
        attestation = _read_object(directory / "attestation.json")
        expected = [("sha", sha), ("run_id", run_id)]
        if run_attempt is not None:
            expected.append(("run_attempt", run_attempt))
        for key, value in expected:
            if attestation.get(key) != value:
                problems.append(f"attestation.json: expected {key} {value!r}, got {attestation.get(key)!r}")
        attested = attestation.get("run_attempt")
        if run_attempt is None and not (isinstance(attested, str) and attested.isdigit() and int(attested) > 0):
            problems.append(f"attestation.json: invalid run_attempt {attested!r}")
    except (OSError, ValueError) as error:
        problems.append(f"attestation.json: {error}")

    rtc = None
    try:
        rtc = _last_passing_rtc(_read_object(directory / "result.json"))
    except (OSError, ValueError) as error:
        problems.append(f"result.json: {error}")

    try:
        rgba = decode_png((directory / "video_frame.png").read_bytes())
        if rtc is not None and not verdict.frame_passes(verdict.pixel_stats(rgba), **rtc, require_red=True):
            problems.append("video_frame.png: frame does not pass stream visual verdict thresholds")
    except (OSError, ValueError, zlib.error) as error:
        problems.append(f"video_frame.png: {error}")
    return problems


def main():
    parser = argparse.ArgumentParser(
        description="Verify a stream visual E2E artifact before publishing a release.",
    )
    parser.add_argument("directory", type=Path)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--run-attempt")
    args = parser.parse_args()
    problems = verify(args.directory, args.sha, args.run_id, args.run_attempt)
    for problem in problems:
        print(problem, file=sys.stderr)
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main())
