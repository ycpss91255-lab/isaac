import re
import shlex
import subprocess
import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs
ROOT = Path(__file__).resolve().parents[3]
READMES = ["README.md", "doc/README.zh-TW.md", "doc/README.zh-CN.md", "doc/README.ja.md"]
CHECKOUT_LINES = ["git clone https://github.com/ycpss91255-lab/isaac.git", "cd isaac"]
NOVA_CARTER_URL = (
    "https://omniverse-content-production.s3-us-west-2.amazonaws.com/"
    "Assets/Isaac/6.2/Isaac/Robots/NVIDIA/NovaCarter/nova_carter.usd"
)
JUST_INSTALL_CURL = (
    "curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh "
    '| bash -s -- --to "$HOME/.local/bin" --tag "$(./.base/dist/script/base/just-version.sh)"'
)
JUST_INSTALL_WGET = (
    "wget --https-only --secure-protocol=TLSv1_2 -qO- https://just.systems/install.sh "
    '| bash -s -- --to "$HOME/.local/bin" --tag "$(./.base/dist/script/base/just-version.sh)"'
)


def shell_lines(content):
    blocks = re.findall(r"^```(?:bash|sh|shell)\n(.*?)^```", content, re.MULTILINE | re.DOTALL)
    return [
        line.strip() for block in blocks for line in block.replace("\\\n", " ").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def launch_lines(readme):
    lines = shell_lines((ROOT / readme).read_text(encoding="utf-8"))
    assert lines[:2] == CHECKOUT_LINES
    assert lines[2:4] == [JUST_INSTALL_CURL, JUST_INSTALL_WGET]
    return lines[4:]


@pytest.mark.parametrize("readme", READMES)
def test_quick_start_shows_checkout_before_just_install(readme):
    content = (ROOT / readme).read_text(encoding="utf-8")
    quick_start = next(section for section in content.split("\n## ") if JUST_INSTALL_CURL in section)
    after_prerequisites = quick_start.split("NVIDIA Container Toolkit", 1)[1]
    first_block = re.search(r"^```bash\n(.*?)^```", after_prerequisites, re.MULTILINE | re.DOTALL)
    assert first_block and first_block[1].splitlines() == CHECKOUT_LINES


def example_commands(readme):
    content = (ROOT / readme).read_text(encoding="utf-8")
    sections = content.split("\n## ")
    stream = next(i for i, section in enumerate(sections) if "just run stream" in shell_lines(section))
    example = sections[stream + 1]
    title = example.splitlines()[0]
    assert "NVIDIA" in title
    if readme == READMES[0]:
        assert title == "Example: official NVIDIA robot"
    assert "search_path" in sections[stream + 2]
    return shell_lines(example)


@pytest.mark.parametrize("readme", READMES)
def test_official_robot_example_commands(readme):
    commands = example_commands(readme)
    assert commands == [
        "just docker build -t headless",
        "just docker run -t headless -d",
        f"just run scene {NOVA_CARTER_URL} --ground --outputs joint_state,rgb,depth,imu,lidar_3d,lidar_2d",
        "just docker stop",
    ]
    assert commands == example_commands(READMES[0])


def test_nova_carter_asset_is_not_tracked():
    paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).lower().split(b"\0")
    assert not [path for path in paths if re.search(rb"nova[_-]?carter", path)]


@pytest.mark.parametrize("readme", READMES)
def test_user_commands_use_just(readme):
    lines = launch_lines(readme)
    assert lines
    for line in lines:
        lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        command, *args = lexer
        assert command == "just", line
        assert not any(re.fullmatch(r"[();<>|&]+", arg) for arg in args), line
        assert "$(" not in line and "`" not in line, line


@pytest.mark.parametrize("readme", READMES)
def test_localized_commands_cover_first_launch(readme):
    lines = launch_lines(readme)
    assert lines == launch_lines(READMES[0])
    commands = [shlex.split(line) for line in lines]
    setup = commands.index(["just", "docker", "setup", "apply"])
    for stage, prefix in (
        ([], ["just", "docker", "exec", "bash"]),
        (["-t", "gui"], ["just", "docker", "exec", "-t", "gui", "/isaac-sim/isaac-sim.sh"]),
        (["-t", "headless"], ["just", "run", "scene"]),
    ):
        build = commands.index(["just", "docker", "build", *stage])
        run = commands.index(["just", "docker", "run", *stage, "-d"])
        assert setup < build < run
        assert commands[run + 1][:len(prefix)] == prefix
    stream_build = commands.index(["just", "docker", "build", "-t", "stream"])
    assert setup < stream_build
    assert commands[stream_build + 1] == ["just", "run", "stream"]
    assert commands.count(["just", "docker", "stop"]) == 2
    for command in commands:
        if command[0] == "just":
            subprocess.run(["just", "--dry-run", *command[1:]], cwd=ROOT, check=True)


def test_first_launch_configures_checkout_before_apply():
    assert launch_lines(READMES[0])[:2] == ["just setup slug", "just docker setup apply"]


@pytest.mark.parametrize("readme", READMES)
def test_prerequisites_list_host_python3(readme):
    host_command = re.compile(r"^[ \t]+@?(?:exec[ \t]+)?python3\b", re.MULTILINE)
    recipes = (ROOT / "script").rglob("justfile*")
    if any(host_command.search(recipe.read_text(encoding="utf-8")) for recipe in recipes):
        paragraphs = (ROOT / readme).read_text(encoding="utf-8").split("\n\n")
        prerequisites = next(p for p in paragraphs if "NVIDIA Container Toolkit" in p)
        assert re.search(r"\bpython3\b", prerequisites), f"{readme} prerequisites must list python3"


@pytest.mark.parametrize("readme", READMES)
def test_first_launch_prerequisites_and_expected_behavior(readme):
    content = (ROOT / readme).read_text(encoding="utf-8")
    before_build, _ = content.split("just docker build -t headless", 1)
    paragraphs = content.split("\n\n")
    prerequisites = next(p for p in paragraphs if "NVIDIA Container Toolkit" in p)
    assert re.search(r"\bcurl\b", prerequisites)
    assert re.search(r"\bwget\b", prerequisites)
    assert "`~/.local/bin`" in before_build and "`PATH`" in before_build
    assert any(
        "`just --version`" in p and "`./.base/dist/script/base/just-version.sh`" in p
        and "`--force`" in p and "`already exists`" in p
        for p in before_build.split("\n\n")
    )
    assert "nvcr.io/nvidia/isaac-sim" in before_build
    assert any("Ctrl+C" in p and "130" in p and "`recipe scene failed`" in p for p in paragraphs)
    assert any("`DISPLAY`" in p and "`GUI=false`" in p for p in paragraphs)
    assert any("5173" in p and "`just run stream`" in p and "`Viewer:`" in p for p in paragraphs)
    assert any(
        "`just test`" in p and "hosted" in p and "118" in p and "131" in p
        and "pip install" in p and "85" not in p
        for p in paragraphs
    )


@pytest.mark.parametrize("readme", READMES)
def test_wget_install_matches_pinned_curl_install(readme):
    content = (ROOT / readme).read_text(encoding="utf-8")
    assert content.count(JUST_INSTALL_WGET) == 1
    assert content.index(JUST_INSTALL_CURL) < content.index(JUST_INSTALL_WGET)
    assert content.index(JUST_INSTALL_WGET) < content.index("just setup slug")


@pytest.mark.parametrize("readme", READMES)
def test_contents_link_to_each_workflow(readme):
    path = ROOT / readme
    content = path.read_text(encoding="utf-8")
    contents, *sections = re.split(r"^## ", content, flags=re.MULTILINE)[1:]
    entries = re.findall(r"^- \[([^\]]+)\]\(#([^)]+)\)$", contents, re.MULTILINE)
    titles = [section.splitlines()[0] for section in sections]
    assert [label for label, _ in entries] == titles
    for title, anchor in entries:
        assert anchor == re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
    workflows = (
        "just docker build -t headless", "just docker build -t gui",
        "just run stream", NOVA_CARTER_URL, "--ground --outputs", "config/config.local.toml", "isaac_ros_io",
        "just test hosted",
    )
    assert len(sections) == len(workflows) + 2
    for section, marker in zip(sections[:-2], workflows, strict=True):
        assert marker in section
    table_rows = [line for line in sections[-1].splitlines() if line.startswith("|")]
    assert len(table_rows) == 3
    assert "](https://github.com/ycpss91255-lab/isaac_ros_io)" in table_rows[2]
    for target in re.findall(r"\]\(([^)#]+)\)", content):
        if "://" not in target:
            assert (path.parent / target).is_file(), target


@pytest.mark.parametrize("readme", READMES)
def test_release_badges_and_eula(readme):
    path = ROOT / readme
    content = path.read_text(encoding="utf-8")
    badges = dict(re.findall(r"!\[([^\]]+)\]\(([^)]+)\)", content))
    assert set(badges) >= {"CI", "Language", "Testing", "ShellCheck", "Coverage", "License"}
    assert (path.parent / badges["Coverage"]).resolve() == ROOT / "doc/badge/coverage.svg"
    assert "actions/workflows/main.yaml/badge.svg" in badges["CI"]
    assert any(
        "ACCEPT_EULA=Y" in paragraph and "setup.toml" in paragraph
        and "nvidia.com/en-us/agreements/enterprise-software/isaac-sim-" in paragraph
        for paragraph in content.split("\n\n")
    )


def assert_consent_defaults_documented(readme_text, env_dict):
    names = set()
    for assignment in env_dict.values():
        name, _ = assignment.split("=", 1)
        names.add(name)
        if re.search(r"ACCEPT|CONSENT|EULA|TELEMETRY|PRIVACY", name):
            assert f"`{assignment}`" in readme_text, f"Missing `{assignment}`"
    if "PRIVACY_CONSENT" not in names:
        assert "`PRIVACY_CONSENT`" in readme_text, "Missing unset `PRIVACY_CONSENT`"


@pytest.mark.parametrize("readme", READMES)
def test_readme_documents_consent_defaults(readme):
    with (ROOT / "setup.toml").open("rb") as setup:
        environment = tomllib.load(setup)["environment"]
    assert_consent_defaults_documented((ROOT / readme).read_text(encoding="utf-8"), environment)


@pytest.mark.parametrize("assignment", ["PRIVACY_CONSENT=Y", "FOO_ACCEPT=Y"])
def test_new_consent_default_requires_documentation(assignment):
    environment = {"env_1": "ACCEPT_EULA=Y", "env_2": assignment}
    readme_text = "`ACCEPT_EULA=Y`\n`PRIVACY_CONSENT`"
    with pytest.raises(AssertionError, match=assignment):
        assert_consent_defaults_documented(readme_text, environment)
    assert_consent_defaults_documented(f"{readme_text}\n`{assignment}`", environment)


def official_robot_section(readme):
    content = (ROOT / readme).read_text(encoding="utf-8")
    sections = content.split("\n## ")
    stream = next(i for i, section in enumerate(sections) if "just run stream" in shell_lines(section))
    return sections[stream + 1]


@pytest.mark.parametrize("readme", READMES)
def test_official_robot_example_notes_newton_joint_state_limit(readme):
    section = official_robot_section(readme)
    assert "```toml" not in section
    for sentence in re.split(r"(?<=[.!?])\s+|[。！？]", section):
        if "config/config.local.toml" in sentence:
            assert not re.search(r"\bcreate\b|建立|创建|作成してください", sentence, re.I)
    assert 'engine = "newton"' in section
    assert any("joint_state" in paragraph and "newton" in paragraph.lower()
               for paragraph in section.split("\n\n"))
