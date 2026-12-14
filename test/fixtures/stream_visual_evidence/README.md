# Real stream visual E2E evidence

`video_frame.png` and `result.json` are unmodified outputs of one real run of
`script/ci/stream_visual_e2e.sh` (stream stage, Playwright probe, RTX GPU on a local
workstation via `cc-gpu-run`, isaac#862). They are the source for the
`verify_stream_evidence.py` tests; do not hand-edit them. Negative cases are derived from
them in the tests.
