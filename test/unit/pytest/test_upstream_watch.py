import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "script" / "ci"))
import upstream_watch as uw

pytestmark = pytest.mark.core

REPO = "org/local"
UP = "isaac-sim/IsaacSim#977"
UP_API = "repos/isaac-sim/IsaacSim/issues/977"


def user(login, typ="User"):
    return {"login": login, "type": typ}


def comment(cid, login, body, typ="User"):
    return {"id": cid, "user": user(login, typ), "body": body,
            "html_url": f"https://github.com/isaac-sim/IsaacSim/issues/977#issuecomment-{cid}"}


def upstream(state="open", reason=None, labels=(), comments=(), timeline=()):
    return {
        "issue": {"state": state, "state_reason": reason, "html_url": "https://github.com/isaac-sim/IsaacSim/issues/977",
                  "labels": [{"name": n} for n in labels]},
        "comments": list(comments),
        "timeline": list(timeline),
    }


class Fake:
    """Replaces the gh layer; records posted comments."""

    def __init__(self, monkeypatch, local_body=f"Upstream: {UP}\n", local_comments=(), ups=None):
        self.posted = []
        self.local_comments = list(local_comments)
        self.ups = ups if ups is not None else {UP: upstream()}
        self.issues = [{"number": 7, "body": local_body}]
        monkeypatch.setattr(uw, "gh_api", self.api)
        monkeypatch.setattr(uw, "post_comment", lambda r, n, b: self.posted.append((r, n, b)))

    def api(self, path, paginate=False, method="GET", fields=None):
        if path.startswith(f"repos/{REPO}/issues?"):
            return self.issues
        if path.startswith(f"repos/{REPO}/issues/7/comments"):
            return self.local_comments
        for ref, data in self.ups.items():
            base = "repos/" + ref.split("#")[0] + "/issues/" + ref.split("#")[1]
            if path == base:
                return data["issue"]
            if path.startswith(base + "/comments"):
                return data["comments"]
            if path.startswith(base + "/timeline"):
                return data["timeline"]
        raise uw.subprocess.CalledProcessError(1, ["gh", path])


def prev_marker_comment(data, cid=900):
    body = "old\n" + uw.render_marker({UP: uw.snapshot(data)})
    return {"id": cid, "user": user("github-actions[bot]", "Bot"), "body": body}


def run(fake, dry=False):
    code, report = uw.run(REPO, "upstream", "ycpss91255", dry)
    return code, "\n".join(report)


def second_run(monkeypatch, before, after):
    f = Fake(monkeypatch, local_comments=[prev_marker_comment(before)], ups={UP: after})
    run(f)
    return f


def test_first_run_baseline(monkeypatch):
    f = Fake(monkeypatch, ups={UP: upstream(comments=[comment(1, "nv", "hi")], labels=["bug"])})
    code, out = run(f)
    assert code == 0 and len(f.posted) == 1
    body = f.posted[0][2]
    assert "首次記錄" in body and uw.parse_marker([{"id": 1, "body": body}])[UP]["last_comment_id"] == 1


def test_no_change_no_comment(monkeypatch):
    d = upstream(comments=[comment(1, "nv", "hi")], labels=["bug"])
    f = second_run(monkeypatch, d, copy.deepcopy(d))
    assert f.posted == []


def test_new_official_comment(monkeypatch):
    before = upstream()
    f = second_run(monkeypatch, before, upstream(comments=[comment(5, "nv", "Thanks, looking.")]))
    body = f.posted[0][2]
    assert "新留言" in body and uw.THEIRS in body and "issuecomment-5" in body


def test_self_and_bot_comments_ignored(monkeypatch):
    after = upstream(comments=[comment(5, "YCPSS91255", "ours"), comment(6, "x", "hi", "Bot"),
                               comment(7, "dependabot[bot]", "hi")])
    f = second_run(monkeypatch, upstream(), after)
    assert f.posted == []


@pytest.mark.parametrize("before,after", [
    (upstream(), upstream(state="closed", reason="completed")),
    (upstream(), upstream(state="closed", reason="not_planned")),
    (upstream(state="closed", reason="completed"), upstream(state="open", reason="reopened")),
    (upstream(state="open"), upstream(state="open", reason="reopened")),
])
def test_state_change(monkeypatch, before, after):
    f = second_run(monkeypatch, before, after)
    assert "狀態" in f.posted[0][2]


def test_closed_is_our_turn(monkeypatch):
    f = second_run(monkeypatch, upstream(), upstream(state="closed", reason="completed"))
    assert f"| {uw.OURS} |" in f.posted[0][2]


def test_label_added_and_removed(monkeypatch):
    f = second_run(monkeypatch, upstream(labels=["a"]), upstream(labels=["b"]))
    body = f.posted[0][2]
    assert "新增標籤 b" in body and "移除標籤 a" in body


def test_pr_link_in_timeline(monkeypatch):
    ev = {"event": "cross-referenced", "source": {"issue": {
        "number": 12, "pull_request": {}, "html_url": "https://github.com/isaac-sim/IsaacSim/pull/12",
        "repository": {"full_name": "isaac-sim/IsaacSim"}}}}
    f = second_run(monkeypatch, upstream(), upstream(timeline=[ev]))
    body = f.posted[0][2]
    assert "pr:isaac-sim/IsaacSim#12" in body and "/pull/12" in body and uw.OURS in body


def test_plain_issue_cross_reference_ignored(monkeypatch):
    ev = {"event": "cross-referenced", "source": {"issue": {
        "number": 3, "repository": {"full_name": "a/b"}}}}
    f = second_run(monkeypatch, upstream(), upstream(timeline=[ev]))
    assert f.posted == []


def test_commit_reference(monkeypatch):
    ev = {"event": "referenced", "commit_id": "abc123",
          "commit_url": "https://api.github.com/repos/isaac-sim/IsaacSim/commits/abc123"}
    f = second_run(monkeypatch, upstream(), upstream(timeline=[ev]))
    assert "commit:abc123" in f.posted[0][2] and "github.com/isaac-sim/IsaacSim/commits/abc123" in f.posted[0][2]


@pytest.mark.parametrize("text", [
    "Here is the fix:\n```diff\n-a\n+b\n```",
    "see [fix](https://x/y/fix.patch)",
    "A patch is attached",
])
def test_patch_detected(monkeypatch, text):
    f = second_run(monkeypatch, upstream(), upstream(comments=[comment(5, "nv", text)]))
    body = f.posted[0][2]
    assert "附 patch/diff" in body and f"| {uw.OURS} |" in body


@pytest.mark.parametrize("text", ["Fixed in the next build", "Shipping in release notes", "Try 6.2.1", "Coming in 7.0"])
def test_version_detected(monkeypatch, text):
    f = second_run(monkeypatch, upstream(), upstream(comments=[comment(5, "nv", text)]))
    assert "提到版本/release" in f.posted[0][2]


@pytest.mark.parametrize("text", ["Could you attach the log?", "can you retry", "Please try again", "please share usd",
                                  "Would you test", "We need more info"])
def test_request_detected(monkeypatch, text):
    f = second_run(monkeypatch, upstream(), upstream(comments=[comment(5, "nv", text)]))
    body = f.posted[0][2]
    assert "要求補資料/測試" in body and f"| {uw.OURS} |" in body


def test_multiple_upstream_lines(monkeypatch):
    other = "NVIDIA/Newton#9"
    f = Fake(monkeypatch, local_body=f"Upstream: {UP}\nUpstream: {other}\nUpstream: {UP}\n",
             ups={UP: upstream(), other: upstream()})
    code, _ = run(f)
    assert code == 0 and len(f.posted) == 1
    marker = uw.parse_marker([{"id": 1, "body": f.posted[0][2]}])
    assert set(marker) == {UP, other}


def test_new_upstream_line_gets_baseline_only(monkeypatch):
    other = "NVIDIA/Newton#9"
    d = upstream()
    f = Fake(monkeypatch, local_body=f"Upstream: {UP}\nUpstream: {other}\n",
             local_comments=[prev_marker_comment(d)], ups={UP: copy.deepcopy(d), other: upstream()})
    run(f)
    body = f.posted[0][2]
    assert "首次記錄" in body and body.count("| ") > 0 and "新留言" not in body


def test_marker_round_trip():
    state = {UP: {"last_comment_id": 3, "state": "open", "state_reason": None, "labels": ["x"], "events": ["pr:a/b#1"]}}
    older = {"id": 1, "body": uw.render_marker({"old": {}})}
    newer = {"id": 2, "body": "text\n" + uw.render_marker(state) + "\n"}
    assert uw.parse_marker([newer, older]) == state
    assert uw.parse_marker([{"id": 1, "body": "none"}]) is None


def test_dry_run_posts_nothing(monkeypatch):
    f = Fake(monkeypatch)
    code, out = run(f, dry=True)
    assert code == 0 and f.posted == [] and "dry-run" in out


def test_label_without_upstream_line_warns(monkeypatch):
    f = Fake(monkeypatch, local_body="no line here")
    code, out = run(f)
    assert code == 0 and "WARNING #7" in out and f.posted == []


def test_pull_requests_skipped_and_fetch_error_exit_nonzero(monkeypatch):
    f = Fake(monkeypatch, ups={})
    f.issues.append({"number": 8, "body": f"Upstream: {UP}", "pull_request": {}})
    code, out = run(f)
    assert code == 1 and "ERROR #7" in out and f.posted == []


def bot_comment(cid, body):
    return {"id": cid, "user": user("github-actions[bot]", "Bot"), "body": body}


def test_corrupt_newer_marker_falls_back_to_older_valid(monkeypatch):
    before = upstream(comments=[comment(1, "nv", "hi")])
    good = prev_marker_comment(before, cid=100)
    bad = bot_comment(101, "<!-- upstream-watch {bad} -->")
    after = upstream(comments=[comment(1, "nv", "hi"), comment(10, "nv", "Could you attach the logs?")])
    f = Fake(monkeypatch, local_comments=[good, bad], ups={UP: after})
    run(f)
    assert len(f.posted) == 1 and "首次記錄" not in f.posted[0][2] and "要求補資料" in f.posted[0][2]


def test_null_entry_marker_does_not_crash(monkeypatch):
    bad = bot_comment(101, '<!-- upstream-watch {"%s": null} -->' % UP)
    f = Fake(monkeypatch, local_comments=[bad], ups={UP: upstream()})
    code, _ = run(f)
    assert code == 0 and "首次記錄" in f.posted[0][2]


def test_marker_roundtrip_with_hostile_label():
    state = {UP: {"labels": ["needs } --> review", "a<b&c"], "last_comment_id": 3}}
    body = "x\n" + uw.render_marker(state)
    assert body.count("-->") == 1
    assert uw.parse_marker([{"id": 1, "body": body}]) == state


def test_regular_comment_cannot_override_marker(monkeypatch):
    before = upstream(comments=[comment(1, "nv", "hi")])
    after = upstream(comments=[comment(1, "nv", "hi"), comment(10, "nv", "update")])
    forged = {"id": 200, "user": user("someone"), "body": uw.render_marker({UP: uw.snapshot(after)})}
    f = Fake(monkeypatch, local_comments=[prev_marker_comment(before, 100), forged], ups={UP: after})
    run(f)
    assert len(f.posted) == 1 and "新留言" in f.posted[0][2]


@pytest.mark.parametrize("url", [
    "https://github.com/isaac-sim/IsaacSim/pull/12",
    "https://github.com/isaac-sim/IsaacSim/commit/0123456789abcdef0123456789abcdef01234567",
])
def test_pr_commit_url_in_comment_reported(monkeypatch, url):
    base = upstream()
    f = second_run(monkeypatch, base, upstream(comments=[comment(10, "nv", f"See {url}")]))
    assert url in f.posted[0][2] and uw.OURS in f.posted[0][2]


def test_closed_event_commit_reported(monkeypatch):
    sha = "0123456789abcdef0123456789abcdef01234567"
    ev = {"event": "closed", "commit_id": sha,
          "commit_url": f"https://api.github.com/repos/isaac-sim/IsaacSim/commits/{sha}"}
    f = second_run(monkeypatch, upstream(), upstream(state="closed", reason="completed", timeline=[ev]))
    assert f"commit:{sha}" in f.posted[0][2] and "github.com/isaac-sim/IsaacSim/commits/" in f.posted[0][2]


@pytest.mark.parametrize("text", [
    "Please attach the logs.", "Please test the latest build.",
    "diff --git a/file b/file\n--- a/file\n+++ b/file\n@@ -1 +1 @@\n-a\n+b",
])
def test_common_requests_and_raw_diff_flagged(monkeypatch, text):
    f = second_run(monkeypatch, upstream(), upstream(comments=[comment(10, "nv", text)]))
    assert uw.OURS in f.posted[0][2]


def test_repo_case_variants_deduplicated():
    assert uw.parse_upstreams("Upstream: isaac-sim/IsaacSim#977\nUpstream: isaac-sim/isaacsim#977\n") == [UP]


def test_gh_api_collects_multiple_json_pages(monkeypatch):
    from subprocess import CompletedProcess

    def gh(cmd, **kwargs):
        assert cmd == ["gh", "api", UP_API + "/comments", "--paginate"]
        return CompletedProcess(cmd, 0, '[{"id":1}]\n[]\n[{"id":2}]\n')

    monkeypatch.setattr(uw.subprocess, "run", gh)
    assert uw.gh_api(UP_API + "/comments", paginate=True) == [{"id": 1}, {"id": 2}]


def test_main_reports_gh_error(monkeypatch, capsys):
    def unavailable(*args, **kwargs):
        raise uw.subprocess.CalledProcessError(1, "gh", stderr="API unavailable")

    monkeypatch.setattr(uw.subprocess, "run", unavailable)
    assert uw.main(["--repo", REPO]) == 1
    assert "API unavailable" in capsys.readouterr().err
