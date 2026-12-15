#!/usr/bin/env python3
import json
import os
import sys

_PASS = ("success", "skipped")

_GPU_JOBS = {
    "gui-runtime", "core-gpu", "core-gpu-perf", "core-gpu-startuptests", "core-gpu-pythontests-asset",
    "core-gpu-pythontests-core", "core-gpu-pythontests-sensors",
    "core-official-nativepython", "headless-smoke", "stream-smoke",
    "stream-visual-e2e", "stream-readme-acceptance", "headless-readme-acceptance",
    "gui-readme-acceptance", "headless-just-commands",
}

_RELEASE_JOBS = _GPU_JOBS | {
    "changes", "docs-unit", "docs-readme-dev-commands", "docs-base-commands", "core-unit", "gui-unit",
    "stream-unit", "headless-unit",
    "core-build",
}


def evaluate(needs, event=""):
    lines = []
    ok = True
    if not needs:
        return False, ["no upstream jobs: the gate has nothing to judge"]
    if needs.get("changes", {}).get("result") != "success":
        ok = False
        lines.append(
            "FAIL changes: "
            f"{needs.get('changes', {}).get('result', 'missing')} "
            "(scope selection must succeed or nothing was checked)"
        )
    full = needs.get("changes", {}).get("outputs", {}).get("release_lane") == "full"
    policy_skips = _GPU_JOBS if not full and event in ("pull_request", "merge_group") else set()
    jobs = needs.keys() | (_RELEASE_JOBS if full else policy_skips)
    passing = ("success",) if full else _PASS
    for name in sorted(jobs):
        result = needs.get(name, {}).get("result", "missing")
        if name in policy_skips and (result in _PASS or result == "missing"):
            lines.append(f"skip {name}: not run on {event} (GPU, skipped-by-policy)")
            continue
        if result in passing:
            lines.append(f"ok   {name}: {result}")
        elif name != "changes":
            ok = False
            lines.append(f"FAIL {name}: {result}")
    return ok, lines


def main():
    raw = os.environ.get("NEEDS_JSON")
    if not raw:
        print("error: NEEDS_JSON is not set", file=sys.stderr)
        return 2
    ok, lines = evaluate(json.loads(raw), event=os.environ.get("EVENT_NAME", ""))
    print("\n".join(lines))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
