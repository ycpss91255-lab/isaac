import pytest

GROUPS = ("core", "gui", "stream", "headless", "docs")

_DESCRIPTIONS = {
    "core": "framework, shared Docker layers, shared scripts and CI tooling",
    "gui": "the gui stage",
    "stream": "the stream stage and the WebRTC livestream",
    "headless": "the headless stage",
    "docs": "documentation and commit lint checks",
}


def pytest_configure(config):
    for group in GROUPS:
        config.addinivalue_line("markers", f"{group}: {_DESCRIPTIONS[group]}")
    config.addinivalue_line("markers", "perf: GPU timing assertions that require exclusive use")


def pytest_collection_modifyitems(config, items):
    bad = []
    for item in items:
        groups = {m.name for m in item.iter_markers() if m.name in GROUPS}
        if len(groups) != 1:
            bad.append(f"  {item.nodeid}: {sorted(groups) or 'no group'}")
    if bad:
        raise pytest.UsageError(
            "every test must belong to exactly one group "
            f"({', '.join(GROUPS)}); set `pytestmark = pytest.mark.<group>` "
            "at module level:\n" + "\n".join(bad)
        )
