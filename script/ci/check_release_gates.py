"""Check that releases depend on a successful gate covering all upstream jobs."""

import argparse
import re
import sys
from pathlib import Path

import yaml

_ALWAYS = re.compile(r"\balways\s*\(\s*\)", re.IGNORECASE)
_FAILURE = re.compile(r"\bfailure\s*\(\s*\)", re.IGNORECASE)
_CANCELLED = re.compile(r"\bcancelled\s*\(\s*\)", re.IGNORECASE)
_STRING = re.compile(r"'(?:[^']|'')*'")
_GATE_SUCCESS = "needs.gate.result == 'success'"
_GATE_COMMAND = re.compile(
    r"(?:python3?[ \t]+)?(?:\./)?script/ci/gate_result\.py",
)
_GATE_ENV = {"NEEDS_JSON": "${{toJSON(needs)}}", "EVENT_NAME": "${{github.event_name}}"}


def _strip_strings(condition: str) -> str:
    return _STRING.sub("''", condition)


def _top_level(condition: str) -> tuple[list[str], bool]:
    """Splits an expression on top-level &&; also reports a top-level ||."""
    factors, current, depth, has_or = [], [], 0, False
    text = _STRING.sub(lambda m: "\0" * len(m.group()), condition)
    index = 0
    while index < len(text):
        char = text[index]
        pair = text[index:index + 2]
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif depth == 0 and pair == "&&":
            factors.append("".join(current))
            current = []
            index += 2
            continue
        elif depth == 0 and pair == "||":
            has_or = True
        current.append(condition[index])
        index += 1
    factors.append("".join(current))
    return [" ".join(factor.split()) for factor in factors], has_or


def _has_gate_factor(condition: str) -> bool:
    factors, has_or = _top_level(condition)
    return not has_or and _GATE_SUCCESS in factors


def _needs(job: dict) -> set[str]:
    needs = job.get("needs") or []
    return {needs} if isinstance(needs, str) else set(needs)


def _condition(node: dict) -> str:
    condition = str(node.get("if", "")).strip()
    if condition.startswith("${{") and condition.endswith("}}"):
        return condition[3:-2].strip()
    return condition


def _gate_env_ok(step: dict) -> bool:
    env = step.get("env") or {}
    return all("".join(str(env.get(key, "")).split()) == want for key, want in _GATE_ENV.items())


def _check_gate(gate: dict, jobs: dict) -> list[str]:
    violations = []
    needs = _needs(gate)
    for missing in sorted(jobs.keys() - {"gate", "release"} - needs):
        violations.append(f"gate.needs must include {missing}")
    for unknown in sorted(needs - jobs.keys()):
        violations.append(f"gate.needs references unknown job {unknown}")
    shell = ((gate.get("defaults") or {}).get("run") or {}).get("shell")
    candidates = [
        step for step in gate.get("steps", [])
        if "if" not in step
        and "continue-on-error" not in step
        and "shell" not in step
        and shell is None
        and _GATE_COMMAND.fullmatch(str(step.get("run", "")).strip())
    ]
    if not candidates:
        violations.append("gate must run script/ci/gate_result.py without if or continue-on-error")
    elif not any(_gate_env_ok(step) for step in candidates):
        violations.append(
            "gate result step env must set NEEDS_JSON: ${{ toJSON(needs) }} "
            "and EVENT_NAME: ${{ github.event_name }}"
        )
    return violations


def check(workflow: dict) -> list[str]:
    """Reports violations of the release and gate job requirements."""
    jobs = workflow.get("jobs", {})
    violations = []
    for name in ("gate", "release"):
        if name not in jobs:
            violations.append(f"workflow must define the {name} job")

    upstream = jobs.keys() - {"gate", "release"}
    for name, job in jobs.items():
        condition = _strip_strings(_condition(job))
        if name != "gate" and _ALWAYS.search(condition):
            violations.append(f"{name}.if must not use always()")
        if name in upstream or name == "release":
            if _FAILURE.search(condition):
                violations.append(f"{name}.if must not use failure()")
        if name not in upstream and name not in ("release", "gate"):
            continue
        if "continue-on-error" in job:
            violations.append(f"{name} must omit continue-on-error")

        if name == "release":
            if "gate" not in _needs(job):
                violations.append("release.needs must include gate")
            if not _has_gate_factor(_condition(job)):
                violations.append(
                    f"release.if must contain {_GATE_SUCCESS} as a top-level && factor"
                )
        elif name == "gate":
            violations.extend(_check_gate(job, jobs))

        for index, step in enumerate(job.get("steps", [])):
            location = f"{name}.steps[{index}]"
            if "continue-on-error" in step:
                violations.append(f"{location} must omit continue-on-error")
            if name == "release":
                condition = _strip_strings(_condition(step))
                if (
                    _ALWAYS.search(condition) or _FAILURE.search(condition)
                    or _CANCELLED.search(condition) or condition.lower() == "true"
                ):
                    violations.append(
                        f"{location}.if must not use always(), failure(), cancelled() or bare true"
                    )
    return violations


def main() -> int:
    """Checks a workflow file and prints each violation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "workflow", type=Path, nargs="?",
        default=Path(__file__).resolve().parents[2] / ".github/workflows/main.yaml",
    )
    path = parser.parse_args().workflow
    violations = check(yaml.safe_load(path.read_text(encoding="utf-8")))
    for violation in violations:
        print(violation, file=sys.stderr)
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
