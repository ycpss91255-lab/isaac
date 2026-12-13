import argparse
import json
import os
import re
import subprocess
import sys

UPSTREAM_RE = re.compile(r"^Upstream:\s*([\w.-]+/[\w.-]+)#(\d+)", re.MULTILINE)
MARKER_RE = re.compile(r"<!-- upstream-watch (\{.*?\}) -->", re.DOTALL)

PATCH_RE = re.compile(
    r"```(?:diff|patch)\b|^diff --git |^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@|^--- a/|\]\([^)]*\.(?:patch|diff)(?:\)|\?)|\.(?:patch|diff)\b|\bpatch(?:es)?\b",
    re.IGNORECASE | re.MULTILINE,
)
VERSION_RE = re.compile(
    r"\bfixed in\b|\breleases?\b|\bv?\d+\.\d+(?:\.\d+)?\b", re.IGNORECASE
)
REQUEST_RE = re.compile(
    r"\bcould you\b|\bcan you\b|\bwould you\b|\bneed more info"
    r"|\bplease\s+(?:try|share|attach|test|provide|upload|send|confirm|check|verify|retest|post|include)\b",
    re.IGNORECASE,
)

LINK_RE = re.compile(
    r"https?://github\.com/[\w.-]+/[\w.-]+/(?:pull/\d+|commit/[0-9a-f]{7,40})", re.IGNORECASE
)

OURS = "輪到我們"
THEIRS = "官方進度"


def gh_api(path, paginate=False, method="GET", fields=None):
    cmd = ["gh", "api", path]
    if method != "GET":
        cmd += ["-X", method]
    if paginate:
        cmd.append("--paginate")
    for key, value in (fields or {}).items():
        cmd += ["-f", f"{key}={value}"]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    decoder, pos, items, merged = json.JSONDecoder(), 0, [], None
    while pos < len(out):
        if out[pos].isspace():
            pos += 1
            continue
        obj, pos = decoder.raw_decode(out, pos)
        if isinstance(obj, list):
            items.extend(obj)
            merged = items
        else:
            merged = obj
    return merged if merged is not None else []


def post_comment(repo, number, body):
    gh_api(f"repos/{repo}/issues/{number}/comments", method="POST", fields={"body": body})


def is_bot(user):
    user = user or {}
    return user.get("type") == "Bot" or str(user.get("login", "")).endswith("[bot]")


def is_self(user, self_login):
    return str((user or {}).get("login", "")).lower() == self_login.lower()


def parse_upstreams(body):
    seen, lowered = [], set()
    for repo, num in UPSTREAM_RE.findall(body or ""):
        ref = f"{repo}#{num}"
        if ref.lower() not in lowered:
            lowered.add(ref.lower())
            seen.append(ref)
    return seen


def _valid_state(obj):
    if not isinstance(obj, dict):
        return None
    clean = {k: v for k, v in obj.items() if isinstance(k, str) and isinstance(v, dict)}
    return clean or None


def parse_marker(comments, self_login=None):
    for comment in sorted(comments, key=lambda c: c["id"], reverse=True):
        if self_login is not None:
            user = comment.get("user")
            if not (is_bot(user) or is_self(user, self_login)):
                continue
        for match in reversed(MARKER_RE.findall(comment.get("body") or "")):
            try:
                state = _valid_state(json.loads(match))
            except ValueError:
                continue
            if state:
                return state
    return None


def render_marker(state):
    raw = json.dumps(state, sort_keys=True)
    raw = raw.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return "<!-- upstream-watch " + raw + " -->"


def timeline_keys(timeline):
    keys = set()
    for ev in timeline:
        kind = ev.get("event")
        if kind == "cross-referenced":
            issue = (ev.get("source") or {}).get("issue") or {}
            if "pull_request" in issue:
                repo = (issue.get("repository") or {}).get("full_name", "")
                keys.add(f"pr:{repo}#{issue.get('number')}")
        elif kind in ("referenced", "closed"):
            if ev.get("commit_id"):
                keys.add(f"commit:{ev['commit_id']}")
        elif kind == "connected":
            keys.add(f"connected:{ev.get('id')}")
    return keys


def timeline_url(timeline, key):
    for ev in timeline:
        if key.startswith("pr:") and ev.get("event") == "cross-referenced":
            issue = (ev.get("source") or {}).get("issue") or {}
            repo = (issue.get("repository") or {}).get("full_name", "")
            if key == f"pr:{repo}#{issue.get('number')}":
                return issue.get("html_url", "")
        if key.startswith("commit:") and ev.get("commit_id") == key[7:]:
            return ev.get("commit_url", "").replace("api.github.com/repos", "github.com")
    return ""


def fetch_upstream(ref):
    repo, num = ref.split("#")
    base = f"repos/{repo}/issues/{num}"
    return {
        "issue": gh_api(base),
        "comments": gh_api(f"{base}/comments?per_page=100", paginate=True),
        "timeline": gh_api(f"{base}/timeline?per_page=100", paginate=True),
    }


def snapshot(data):
    issue, comments = data["issue"], data["comments"]
    return {
        "last_comment_id": max([c["id"] for c in comments], default=0),
        "state": issue.get("state"),
        "state_reason": issue.get("state_reason"),
        "labels": sorted(l["name"] for l in issue.get("labels", [])),
        "events": sorted(timeline_keys(data["timeline"])),
    }


def compare(ref, prev, data, self_login):
    issue, comments, timeline = data["issue"], data["comments"], data["timeline"]
    url = issue.get("html_url") or f"https://github.com/{ref.split('#')[0]}/issues/{ref.split('#')[1]}"
    changes = []

    def add(who, text, link):
        changes.append({"ref": ref, "who": who, "text": text, "url": link})

    for c in sorted(comments, key=lambda c: c["id"]):
        if c["id"] <= prev.get("last_comment_id", 0):
            continue
        user = c.get("user")
        if is_self(user, self_login) or is_bot(user):
            continue
        body, link = c.get("body") or "", c.get("html_url", url)
        who = (user or {}).get("login", "?")
        flags = []
        owner = THEIRS
        if PATCH_RE.search(body):
            flags.append("附 patch/diff")
            owner = OURS
        if REQUEST_RE.search(body):
            flags.append("要求補資料/測試")
            owner = OURS
        links = list(dict.fromkeys(m.group(0) for m in LINK_RE.finditer(body)))
        if links:
            flags.append("附 PR/commit 連結 " + " ".join(links))
            owner = OURS
        if VERSION_RE.search(body):
            flags.append("提到版本/release")
        text = f"@{who} 新留言" + (f"（{'、'.join(flags)}）" if flags else "")
        add(owner, text, link)

    if (issue.get("state"), issue.get("state_reason")) != (prev.get("state"), prev.get("state_reason")):
        reason = f"/{issue['state_reason']}" if issue.get("state_reason") else ""
        text = f"狀態 {prev.get('state')} → {issue.get('state')}{reason}"
        add(OURS if issue.get("state") == "closed" else THEIRS, text, url)

    old, new = set(prev.get("labels", [])), {l["name"] for l in issue.get("labels", [])}
    for name in sorted(new - old):
        add(THEIRS, f"新增標籤 {name}", url)
    for name in sorted(old - new):
        add(THEIRS, f"移除標籤 {name}", url)

    for key in sorted(timeline_keys(timeline) - set(prev.get("events", []))):
        add(OURS, f"連結 PR/commit：{key}", timeline_url(timeline, key) or url)
    return changes


def baseline_summary(ref, data):
    issue = data["issue"]
    url = issue.get("html_url", "")
    labels = ", ".join(l["name"] for l in issue.get("labels", [])) or "無"
    reason = f"/{issue['state_reason']}" if issue.get("state_reason") else ""
    text = (
        f"首次記錄：{issue.get('state')}{reason}，{len(data['comments'])} 則留言，"
        f"{len(timeline_keys(data['timeline']))} 個 PR/commit 連結，標籤 {labels}"
    )
    return {"ref": ref, "who": THEIRS, "text": text, "url": url}


def render_comment(changes, state):
    rows = ["| 官方 issue | 變化 | 誰該動 | 連結 |", "| --- | --- | --- | --- |"]
    for ch in changes:
        text = ch["text"].replace("|", "\\|")
        rows.append(f"| {ch['ref']} | {text} | {ch['who']} | {ch['url']} |")
    head = "upstream-watch 偵測到官方 issue 有變化：\n\n"
    return head + "\n".join(rows) + "\n\n" + render_marker(state) + "\n"


def run(repo, label, self_login, dry_run):
    report, errors = [], 0
    issues = [
        i
        for i in gh_api(f"repos/{repo}/issues?state=open&labels={label}&per_page=100", paginate=True)
        if "pull_request" not in i
    ]
    report.append(f"{repo}: {len(issues)} open issue(s) labelled '{label}'")
    for issue in issues:
        num = issue["number"]
        refs = parse_upstreams(issue.get("body"))
        if not refs:
            report.append(f"WARNING #{num}: label '{label}' but no 'Upstream: OWNER/NAME#N' line")
            continue
        local_comments = gh_api(f"repos/{repo}/issues/{num}/comments?per_page=100", paginate=True)
        marker = parse_marker(local_comments, self_login)
        state = dict(marker or {})
        changes = []
        for ref in refs:
            try:
                data = fetch_upstream(ref)
            except (subprocess.CalledProcessError, OSError, ValueError) as exc:
                errors += 1
                report.append(f"ERROR #{num} {ref}: {exc}")
                continue
            if ref in state:
                changes += compare(ref, state[ref], data, self_login)
            else:
                changes.append(baseline_summary(ref, data))
            state[ref] = snapshot(data)
        report.append(f"#{num} -> {', '.join(refs)}: {len(changes)} change(s)")
        for ch in changes:
            report.append(f"  - [{ch['who']}] {ch['ref']}: {ch['text']} {ch['url']}")
        if not changes:
            continue
        body = render_comment(changes, state)
        if dry_run:
            report.append(f"  (dry-run) would comment on #{num}")
        else:
            post_comment(repo, num, body)
            report.append(f"  commented on #{num}")
    return (1 if errors else 0), report


def main(argv=None):
    ap = argparse.ArgumentParser(description="Watch upstream issues tracked by local labelled issues")
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"))
    ap.add_argument("--label", default="upstream")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--self-login", default="ycpss91255")
    args = ap.parse_args(argv)
    if not args.repo:
        ap.error("--repo is required (or set GITHUB_REPOSITORY)")
    try:
        code, report = run(args.repo, args.label, args.self_login, args.dry_run)
    except subprocess.CalledProcessError as exc:
        print(f"ERROR: gh failed: {exc.stderr or exc}", file=sys.stderr)
        return 1
    print("\n".join(report))
    return code


if __name__ == "__main__":
    sys.exit(main())
