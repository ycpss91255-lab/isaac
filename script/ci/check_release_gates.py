"""Check that releases depend on a successful gate covering all upstream jobs."""

import argparse
import re
import sys
from pathlib import Path

import yaml

_ALWAYS = re.compile(r"\balways\s*\(\s*\)", re.IGNORECASE)
_GATE_SUCCESS = re.compile(r"(?<![\w.-])needs\.gate\.result\s*==\s*'success'")
_GATE_COMMAND = re.compile(
    r"^[ \t]*(?:python3?[ \t]+)?(?:\./)?script/ci/gate_result\.py[ \t]*$",
    re.MULTILINE,
)


def _needs(job: dict) -> set[str]:
    needs = job.get("needs") or []
    return {needs} if isinstance(needs, str) else set(needs)


def _condition(node: dict) -> str:
    condition = str(node.get("if", "")).strip()
    if condition.startswith("${{") and condition.endswith("}}"):
        return condition[3:-2].strip()
    return condition


def _check_gate(gate: dict, jobs: dict) -> list[str]:
    violations = []
    needs = _needs(gate)
    for missing in sorted(jobs.keys() - {"gate", "release"} - needs):
        violations.append(f"gate.needs must include {missing}")
    for unknown in sorted(needs - jobs.keys()):
        violations.append(f"gate.needs references unknown job {unknown}")
    if not any(
        "if" not in step
        and "continue-on-error" not in step
        and _GATE_COMMAND.search(step.get("run", ""))
        for step in gate.get("steps", [])
    ):
        violations.append("gate must run script/ci/gate_result.py without if or continue-on-error")
    return violations


def check(workflow: dict) -> list[str]:
    """Reports violations of the release and gate job requirements."""
    jobs = workflow.get("jobs", {})
    violations = []
    for name in ("gate", "release"):
        if name not in jobs:
            violations.append(f"workflow must define the {name} job")

    for name, job in jobs.items():
        condition = _condition(job)
        if name != "gate" and _ALWAYS.search(condition):
            violations.append(f"{name}.if must not use always()")
        if name not in ("release", "gate"):
            continue
        if "continue-on-error" in job:
            violations.append(f"{name} must omit continue-on-error")

        if name == "release":
            if "gate" not in _needs(job):
                violations.append("release.needs must include gate")
            if not _GATE_SUCCESS.search(condition):
                violations.append("release.if must contain needs.gate.result == 'success'")
        else:
            violations.extend(_check_gate(job, jobs))

        for index, step in enumerate(job.get("steps", [])):
            location = f"{name}.steps[{index}]"
            if "continue-on-error" in step:
                violations.append(f"{location} must omit continue-on-error")
            if name == "release":
                condition = _condition(step)
                if _ALWAYS.search(condition) or condition.lower() == "true":
                    violations.append(f"{location}.if must not use always() or bare true")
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
