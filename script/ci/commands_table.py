#!/usr/bin/env python3
import argparse
import re
import sys
import tomllib
from collections import defaultdict, deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "doc/test/commands.toml"
TABLE = ROOT / "doc/test/COMMANDS.md"
MODULE = re.compile(r"""^mod\?\s+([\w-]+)\s+['"]([^'"]+)['"]""", re.MULTILINE)
SCRIPT_REFERENCE = re.compile(
    r"""(?:^|[\s("'=]|\$\{\w+\}/)(?:\./)?"""
    r"""(script/ci/[\w./-]+\.(?:sh|py))"""
    r"""(?=$|[\s)"';&|])"""
)
WORKFLOW_CALL = re.compile(r"""^\s*uses:\s*['"]?\./(\.github/workflows/[\w.-]+\.yaml)['"]?\s*(?:#.*)?$""")


def load_commands():
    with SOURCE.open("rb") as source:
        return tomllib.load(source)["command"]


def isaac_recipes():
    local = ROOT / "script/local"
    external = {
        name for name, path in MODULE.findall((ROOT / "justfile").read_text())
        if not path.startswith("script/local/")
    }
    recipes = set()
    for module, path in MODULE.findall((local / "justfile.local").read_text()):
        justfile = local / path
        if module in external or not justfile.is_file():
            continue
        private = False
        for line in justfile.read_text().splitlines():
            if not line.strip() or line.startswith((" ", "\t", "#")):
                continue
            if line.startswith("["):
                private |= bool(re.search(r"(?:\[|,)\s*private\s*(?:,|\])", line))
                continue
            recipe = re.match(r"^@?([\w-]+)(?:\s+[^:]*)?:(?!=)", line)
            if recipe and not private:
                name = recipe[1]
                if name != "default" and not name.startswith("_"):
                    recipes.add(f"just {module} {name}")
            private = False
    return recipes


def substantive_hooks():
    return {
        path.relative_to(ROOT).as_posix()
        for phase in ("pre", "post")
        for path in (ROOT / "script/hooks" / phase).rglob("*")
        if path.is_file() and len(path.read_text().splitlines()) > 2
    }


def workflow_lines(lines):
    """Yield job IDs with their lines, ignoring keys outside the jobs mapping."""
    in_jobs = False
    indent = None
    job = None
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" "):
            in_jobs = bool(re.fullmatch(r"jobs:\s*(?:#.*)?", line))
            indent = job = None
        elif in_jobs:
            key = re.fullmatch(r"( +)([\w-]+):\s*(?:#.*)?", line)
            if key and (indent is None or len(key[1]) == indent):
                indent, job = len(key[1]), key[2]
            elif job:
                yield job, line


class CiIndex:
    def __init__(self):
        self.lines = defaultdict(list)
        self.callers = defaultdict(set)
        paths = list((ROOT / ".github/workflows").glob("*.yaml"))
        for extension in ("*.sh", "*.py"):
            paths.extend((ROOT / "script/ci").rglob(extension))
        for path in paths:
            relative = path.relative_to(ROOT).as_posix()
            lines = path.read_text(encoding="utf-8").splitlines()
            if path.suffix == ".yaml":
                entries = workflow_lines(lines)
            else:
                entries = ((None, line) for line in lines if not line.lstrip().startswith("#"))
            for job, line in entries:
                node = (relative, job)
                self.lines[node].append(line)
                for reference in SCRIPT_REFERENCE.findall(line):
                    self.callers[reference].add(node)
                if job and (call := WORKFLOW_CALL.fullmatch(line)):
                    self.callers[call[1]].add(node)

    def jobs_for(self, needle):
        pattern = re.compile(r"""(?:^|[\s(;&|'"])""" + re.escape(needle) + r"""(?=['"]?\s*(?:$|\)|&&|[;|\\&<>]))""")
        queue = deque(
            node for node, lines in self.lines.items()
            if any(pattern.search(line) for line in lines)
        )
        seen = set()
        while queue:
            node = queue.popleft()
            if node not in seen:
                seen.add(node)
                queue.extend(self.callers[node[0]])
        jobs = sorted((path, job) for path, job in seen if job is not None)
        return [f"[{job}](../../{path})" for path, job in jobs]


def ci_jobs_for(cmd_needle):
    return CiIndex().jobs_for(cmd_needle)


def coverage(row, index):
    base = row["provider"] == "base"
    if base and row["triggers"] == "-":
        return row["base_ci"], "base 負責"

    jobs = index.jobs_for(row.get("ci_needle", row["cmd"]))
    if jobs and row.get("unverified"):
        status = "已接線，待 GPU CI 驗證（" + ", ".join(row["unverified"]) + "）"
    elif jobs:
        status = "已實跑（isaac 部分）" if base else "已實跑"
    elif "manual" in row:
        status = "無法 CI：" + row["manual"]
    elif "gap" in row:
        status = "缺（" + ", ".join(row["gap"]) + "）"
    elif base:
        status = "base 負責"
    else:
        raise ValueError(f"Missing CI evidence, manual reason or gap for {row['cmd']}")
    if base:
        jobs.append(row["base_ci"])
    return ", ".join(jobs) or "-", status


def render():
    lines = [
        "# 使用者指令與 CI 覆蓋",
        "",
        "指令、提供者與已知缺口記錄在 [doc/test/commands.toml](commands.toml)。"
        "修改後，在儲存庫根目錄執行 `python3 script/ci/commands_table.py --write` 重新產生此表。",
        "",
        "CI job 欄掃描工作流程與 CI 腳本，沿呼叫關係找出執行指令的 job。"
        "連結指向 isaac 的工作流程，base 指令另列上游測試或追蹤議題。"
        "「缺」指 isaac 尚待補上的驗證；「已接線，待 GPU CI 驗證」指 CI 步驟已加入，但 GPU 作業尚未實際跑過。",
        "",
        "| 指令 | 提供者 | 觸發的 isaac 內容 | CI job | 狀態 |",
        "| --- | --- | --- | --- | --- |",
    ]
    index = CiIndex()
    for row in load_commands():
        jobs, status = coverage(row, index)
        cells = [f"`{row['cmd']}`", row["provider"], row["triggers"], jobs, status]
        lines.append("| " + " | ".join(cell.replace("|", r"\|") for cell in cells) + " |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Generate the user command coverage table.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    markdown = render()
    if args.write:
        TABLE.write_bytes(markdown.encode("utf-8"))
    elif args.check:
        if not TABLE.is_file() or TABLE.read_bytes() != markdown.encode("utf-8"):
            print("Run python3 script/ci/commands_table.py --write", file=sys.stderr)
            return 1
    else:
        sys.stdout.write(markdown)
    return 0


if __name__ == "__main__":
    sys.exit(main())
