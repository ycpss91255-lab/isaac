import importlib.util
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from textwrap import dedent

import pytest

pytestmark = pytest.mark.docs

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = Path("script/ci/commands_table.py")
SOURCE = Path("doc/test/commands.toml")
TABLE = Path("doc/test/COMMANDS.md")
REGENERATE = "Run python3 script/ci/commands_table.py --write"
JOB_LINK = re.compile(r"\[([^\]]+)\]\(\.\./\.\./\.github/workflows/([^)]+)\)")


def generator(root=ROOT):
    path = root / SCRIPT
    assert path.is_file(), f"Missing {SCRIPT}"
    spec = importlib.util.spec_from_file_location("commands_table", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def commands():
    assert (ROOT / SOURCE).is_file(), f"Missing {SOURCE}"
    with (ROOT / SOURCE).open("rb") as source:
        rows = tomllib.load(source)["command"]
    assert rows
    return rows


def has_gap(row):
    issues = row.get("gap")
    return isinstance(issues, list) and issues and all(
        re.fullmatch(r"#\d+", issue) for issue in issues
    )


def has_manual_reason(row):
    reason = row.get("manual", "")
    explanation = re.sub(r"#751|人工驗收|manual step", "", reason).strip(" ，,：:()（）")
    return "#751" in reason and bool(explanation)


def test_checked_in_table_matches_generator():
    assert (ROOT / TABLE).is_file(), REGENERATE
    assert (ROOT / TABLE).read_bytes() == generator().render().encode("utf-8"), REGENERATE


def assert_isaac_rows_reference_recipes(rows, recipes):
    modules = {recipe.split()[1] for recipe in recipes}
    for row in rows:
        prefix = row["cmd"].split(maxsplit=3)[:3]
        if (row["provider"] == "isaac" and len(prefix) == 3
                and prefix[0] == "just" and prefix[1] in modules):
            recipe = " ".join(prefix)
            assert recipe in recipes, recipe


def test_local_recipes_have_isaac_rows_and_exclude_external_modules():
    module = generator()
    recipes = module.isaac_recipes()
    assert recipes
    registrations = re.findall(
        r"""^mod\?\s+([\w-]+)\s+['"]([^'"]+)['"]""",
        (ROOT / "justfile").read_text(), re.MULTILINE,
    )
    external = {name for name, path in registrations if not path.startswith("script/local/")}
    rows = module.load_commands()
    assert_isaac_rows_reference_recipes(rows, recipes)
    isaac_commands = [row["cmd"] for row in rows if row["provider"] == "isaac"]
    for recipe in recipes:
        assert recipe.split()[1] not in external, recipe
        assert any(cmd == recipe or cmd.startswith(recipe + " ") for cmd in isaac_commands), recipe


def test_user_buildable_dockerfile_stages_have_command_rows():
    stages = set(re.findall(
        r"^[ \t]*FROM[ \t]+[^\n]+?[ \t]+AS[ \t]+([\w.-]+)[ \t]*$",
        (ROOT / "Dockerfile").read_text(), re.IGNORECASE | re.MULTILINE,
    ))
    public = stages - {"base", "sys", "devel-base", "test-tools-stage"}
    assert public, "No user-buildable stages found in Dockerfile"
    documented = set()
    for row in commands():
        documented.update(re.findall(r"(?:^|\s)-t\s+([\w.-]+)(?=\s|$)", row["cmd"]))
        documented.update(re.findall(r"\bDockerfile stage ([a-zA-Z0-9_.-]+)", row["triggers"]))
    assert public <= documented


def test_substantive_hooks_have_documented_coverage():
    module = generator()
    hooks = {str(path) for path in module.substantive_hooks()}
    expected = {
        path.relative_to(ROOT).as_posix()
        for phase in ("pre", "post")
        for path in (ROOT / "script/hooks" / phase).rglob("*")
        if path.is_file() and len(path.read_text().splitlines()) > 2
    }
    assert hooks == expected
    rows = commands()
    for hook in hooks:
        matches = [row for row in rows if hook in row["triggers"]]
        assert matches, hook
        for row in matches:
            assert (
                module.ci_jobs_for(row.get("ci_needle", row["cmd"]))
                or has_manual_reason(row) or has_gap(row)
            ), (hook, row["cmd"])


def test_command_rows_document_provider_and_evidence():
    rows = commands()
    module = generator()
    assert module.load_commands() == rows
    for row in rows:
        cmd = row["cmd"]
        assert cmd.strip() and row["triggers"].strip(), row
        assert not ("manual" in row and "gap" in row), cmd
        if "manual" in row:
            assert has_manual_reason(row), cmd
        if "gap" in row:
            assert has_gap(row), cmd
        if row["provider"] == "base":
            assert row.get("base_ci", "").strip(), cmd
        else:
            assert row["provider"] == "isaac", cmd
            assert (
                has_manual_reason(row) or has_gap(row)
                or module.ci_jobs_for(row.get("ci_needle", cmd))
            ), cmd


def test_every_base_row_has_isaac_ci_evidence():
    index = generator().CiIndex()
    for row in commands():
        if row["provider"] == "base":
            assert row["triggers"] != "-", row["cmd"]
            assert "gap" not in row, row["cmd"]
            assert index.jobs_for(row.get("ci_needle", row["cmd"])), row["cmd"]


def test_base_command_inventory_includes_stage_and_setup_variants():
    rows = [row["cmd"] for row in commands() if row["provider"] == "base"]
    required = {
        "just", "just docker build", "just docker run -d", "just docker exec bash",
        "just docker stop", "just docker help", "just docker start",
        "just docker exec -t gui /isaac-sim/isaac-sim.sh", "just docker setup-tui",
    }
    for stage in ("headless", "gui", "stream"):
        required.update({f"just docker build -t {stage}", f"just docker run -t {stage} -d"})
    assert required <= set(rows)
    prefixes = [
        "just docker exec -T", "just docker prune",
        "just docker setup set --local",
        "just base help", "just base init", "just base update", "just base upgrade",
        "just base completions", "just template help", "just template new",
    ]
    verbs = ("apply", "show", "list", "set", "add", "remove", "check-drift", "reset", "deploy")
    prefixes.extend(f"just docker setup {verb}" for verb in verbs)
    for prefix in prefixes:
        assert any(cmd == prefix or cmd.startswith(prefix + " ") for cmd in rows), prefix


def test_previously_missing_commands_have_ci_jobs():
    nova_scene, = re.findall(r"^just run scene https://\S+/nova_carter\.usd .+$",
                             (ROOT / "README.md").read_text(), re.MULTILINE)
    rows = {row["cmd"]: row for row in commands()}
    module = generator()
    for cmd in (
        nova_scene, "just run scene <usd> --driver <file.py>",
        "just docker exec -t gui /isaac-sim/isaac-sim.sh", "just docker run -t stream -d",
        "just run stream", "just docker start", "just docker build -t test",
        'just docker setup set --local environment.env_11 "OMNICLIENT_HUB_MODE=disabled"',
        "just docker run", "just test", "just --list --list-submodules",
    ):
        row = rows[cmd]
        assert "gap" not in row and "manual" not in row, cmd
        assert module.ci_jobs_for(row.get("ci_needle", cmd)), cmd


def write(root, path, content):
    path = root / path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(content).lstrip("\n"), encoding="utf-8")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write(tmp_path, "justfile", "import? 'script/local/justfile.local'\n")
    write(tmp_path, "script/local/justfile.local", "mod? sample 'sample/justfile.sample'\n")
    write(tmp_path, "script/local/sample/justfile.sample", """
        default:
            @just --list sample
        [private]
        helper:
            @true
        _hidden:
            @true
        launch version *args:
            @true
    """)
    write(tmp_path, SOURCE, """
        [[command]]
        cmd = "just demo sample"
        ci_needle = "just demo build"
        provider = "isaac"
        triggers = "demo recipe"

        [[command]]
        cmd = "just demo desktop"
        provider = "isaac"
        triggers = "desktop"
        manual = "需要實體螢幕，見 #751 人工驗收"

        [[command]]
        cmd = "just demo future"
        provider = "isaac"
        triggers = "future"
        gap = ["#829", "#830"]

        [[command]]
        cmd = "just docker build"
        provider = "base"
        triggers = "Dockerfile stage devel"
        base_ci = "base acceptance.sh (self-test)"

        [[command]]
        cmd = "just docker help"
        provider = "base"
        triggers = "-"
        base_ci = "base#3014"
    """)
    (tmp_path / ".github/workflows").mkdir(parents=True)
    (tmp_path / SCRIPT.parent).mkdir(parents=True)
    if (ROOT / SCRIPT).is_file():
        shutil.copyfile(ROOT / SCRIPT, tmp_path / SCRIPT)
    return tmp_path


def cli(repo, *args):
    assert (repo / SCRIPT).is_file(), f"Missing {SCRIPT}"
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], cwd=repo, capture_output=True, text=True,
    )


def render_rows(repo):
    result = cli(repo)
    assert result.returncode == 0, result.stderr
    lines = [line.strip().strip("|") for line in result.stdout.splitlines()
             if line.lstrip().startswith("|")]
    header, _, *body = lines
    assert [cell.strip() for cell in header.split("|")] == [
        "指令", "提供者", "觸發的 isaac 內容", "CI job", "狀態",
    ]
    rows = {}
    for line in body:
        cmd, provider, triggers, jobs, status = (cell.strip() for cell in line.split("|"))
        rows[cmd.strip("`")] = (jobs, status)
    return rows


def test_recipe_discovery_reads_registered_modules_and_skips_private_recipes(repo):
    write(repo, "script/local/unused/justfile.unused", "public:\n    @true\n")
    assert generator(repo).isaac_recipes() == {"just sample launch"}


def test_unknown_recipe_in_isaac_command_row_is_rejected(repo):
    module = generator(repo)
    recipes = module.isaac_recipes()
    assert_isaac_rows_reference_recipes(module.load_commands(), recipes)
    with (repo / SOURCE).open("a") as source:
        source.write(dedent("""
            [[command]]
            cmd = "just sample launch-missing --verbose"
            provider = "isaac"
            triggers = "sample recipe"
        """))
    with pytest.raises(AssertionError, match="just sample launch-missing"):
        assert_isaac_rows_reference_recipes(module.load_commands(), recipes)


def test_ci_matches_complete_command_tokens_in_the_owning_job(repo):
    workflow = "jobs:\n"
    lines = {
        "longer": "just demo build -t headless", "suffix": "just demo builder",
        "embedded": "unjust demo build", "exact": "just demo build",
        "substitution": "result=$(just demo build)", "fallback": "just demo build || exit 1",
        "sequence": "just demo build; echo done", "pipe": "just demo build | cat",
        "and": "just demo build && echo done",
        "quoted": "for c in 'just demo build'; do $c; done",
        "quoted-longer": "for c in 'just demo build -t headless'; do $c; done",
    }
    for job, line in lines.items():
        workflow += f"  {job}:\n    steps:\n      - run: {line}\n"
    write(repo, ".github/workflows/direct.yaml", workflow)
    jobs, status = render_rows(repo)["just demo sample"]
    expected = {"exact", "substitution", "fallback", "sequence", "pipe", "and", "quoted"}
    assert sorted(JOB_LINK.findall(jobs)) == sorted((job, "direct.yaml") for job in expected)
    assert status == "已實跑"


@pytest.mark.parametrize("ending", [" >file", " <file", " &"])
def test_ci_finds_redirected_and_background_commands(repo, ending):
    write(repo, ".github/workflows/direct.yaml",
          f"jobs:\n  demo:\n    steps:\n      - run: just demo build{ending}\n")
    assert generator(repo).ci_jobs_for("just demo build") == ["[demo](../../.github/workflows/direct.yaml)"]


def test_ci_rejects_a_word_prefix_before_redirection(repo):
    write(repo, ".github/workflows/direct.yaml",
          "jobs:\n  demo:\n    steps:\n      - run: just demo builder >file\n")
    assert not generator(repo).ci_jobs_for("just demo build")


def test_ci_follows_script_and_workflow_references_to_each_job(repo):
    write(repo, "script/ci/sub/shared.sh", "just demo build\n")
    write(repo, "script/ci/wrapper.sh", ". ./script/ci/sub/shared.sh\n")
    write(repo, ".github/workflows/worker.yaml", """
        on: workflow_call
        jobs:
          unrelated:
            steps:
              - run: echo ready
          worker:
            steps:
              - run: bash script/ci/wrapper.sh
    """)
    write(repo, ".github/workflows/main.yaml", """
        jobs:
          caller:
            uses: ./.github/workflows/worker.yaml
          parallel:
            uses: example/org/.github/workflows/test.yaml@main
            with:
              run-script: script/ci/wrapper.sh
    """)
    jobs, _ = render_rows(repo)["just demo sample"]
    assert sorted(JOB_LINK.findall(jobs)) == [
        ("caller", "main.yaml"), ("parallel", "main.yaml"), ("worker", "worker.yaml"),
    ]


def test_table_preserves_source_order_and_renders_coverage_status(repo):
    write(repo, ".github/workflows/build.yaml", """
        jobs:
          build:
            steps:
              - run: just demo build
              - run: just docker build
    """)
    rows = render_rows(repo)
    assert list(rows) == [
        "just demo sample", "just demo desktop", "just demo future",
        "just docker build", "just docker help",
    ]
    assert rows["just demo desktop"][1] == "無法 CI：需要實體螢幕，見 #751 人工驗收"
    assert rows["just demo future"][1] == "缺（#829, #830）"
    assert rows["just docker help"] == ("base#3014", "base 負責")
    jobs, status = rows["just docker build"]
    assert status == "已實跑（isaac 部分）"
    assert jobs.index("[build](../../.github/workflows/build.yaml)") < jobs.index("base acceptance.sh")


def test_check_detects_edited_cell_and_write_restores_identical_output(repo):
    write(repo, ".github/workflows/test.yaml", """
        jobs:
          demo:
            steps:
              - run: just demo build
    """)
    original = cli(repo)
    assert original.returncode == 0, original.stderr
    assert cli(repo, "--write").returncode == 0
    table = repo / TABLE
    assert table.read_text() == original.stdout
    assert cli(repo, "--check").returncode == 0
    assert "base#3014" in original.stdout
    mutated = original.stdout.replace("base#3014", "edited", 1)
    table.write_text(mutated)
    assert cli(repo, "--check").returncode == 1
    assert table.read_text() == mutated
    assert cli(repo, "--write").returncode == 0
    assert table.read_text() == original.stdout == cli(repo).stdout
    assert cli(repo, "--check").returncode == 0


@pytest.mark.parametrize(("filename", "heading"), [
    ("README.md", "Development and tests"),
    ("doc/README.zh-TW.md", "開發與測試"),
    ("doc/README.zh-CN.md", "开发与测试"),
    ("doc/README.ja.md", "開発とテスト"),
    ("doc/test/TEST.md", None),
])
def test_documentation_links_to_command_table(filename, heading):
    doc = ROOT / filename
    content = doc.read_text()
    if heading:
        content = content.split(f"\n## {heading}\n", 1)[1].split("\n## ", 1)[0]
    links = re.findall(r"(?<!!)\[[^\]]+\]\(([^)]+)\)", content)
    assert any(
        not Path(link).is_absolute() and (doc.parent / link).resolve() == ROOT / TABLE
        for link in links
    ), f"{filename} needs a relative link to {TABLE}"


def test_contributing_explains_recipe_coverage_under_ci_maintenance():
    content = (ROOT / "CONTRIBUTING.md").read_text()
    maintenance = content.split("\n## 維護 CI\n", 1)[1].split("\n## ", 1)[0]
    sections = maintenance.split("\n### ")[1:]
    assert any(
        all(term in section for term in (
            "新增", "升級", "recipe", "CI", str(SOURCE), "python3 script/ci/commands_table.py --write",
        ))
        and re.search(r"(?<!!)\[[^\]]+\]\(doc/test/COMMANDS\.md\)", section)
        for section in sections
    ), "維護 CI needs a subsection on running CI and updating the command table for new recipes"


def test_nova_row_states_the_verified_values_and_ci_needle_lines_match_readme():
    rows = {row["cmd"]: row for row in commands()}
    nova, = [row for cmd, row in rows.items() if "nova_carter.usd" in cmd]
    assert "不驗證六種輸出" not in nova["triggers"]
    assert "只驗證場景載入" not in nova["triggers"]
    for term in ("模擬時間", "IMU", "光達", "RGB", "nav_only", "輪子位移"):
        assert term in nova["triggers"]
    assert "-vv" in rows["just docker run -t stream -d"]["triggers"]
    script = (ROOT / "script/ci/stream_readme_acceptance.sh").read_text()
    needle = rows["just run stream"]["ci_needle"].removesuffix(" /dev/null")
    line, = [ln for ln in script.splitlines() if needle in ln]
    assert 'just run stream --config "$stream_config"' in line
    assert rows["just run stream"]["cmd"] in (ROOT / "README.md").read_text().splitlines()


def test_build_test_row_is_backed_by_a_test_stage_in_the_build_matrix():
    import yaml

    row, = [r for r in commands() if r["cmd"] == "just docker build -t test"]
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/ci-just-build-stages.yaml").read_text())
    job, = [j for j in workflow["jobs"].values()
            if any(step.get("run") == row["ci_needle"] for step in j["steps"])
            and "stage" in j.get("strategy", {}).get("matrix", {})]
    assert "test" in job["strategy"]["matrix"]["stage"]
    assert any(step.get("env", {}).get("STAGE") == "${{ matrix.stage }}"
               for step in job["steps"] if step.get("run") == row["ci_needle"])


def test_rows_without_gpu_evidence_render_as_pending_not_as_run(repo):
    write(repo, ".github/workflows/gpu.yaml", """
        jobs:
          gpu:
            steps:
              - run: just demo build
    """)
    module = generator(repo)
    row = {"cmd": "just demo build", "provider": "isaac", "triggers": "x"}
    assert module.coverage(row, module.CiIndex())[1] == "已實跑"
    row["unverified"] = ["#834"]
    jobs, status = module.coverage(row, module.CiIndex())
    assert status == "已接線，待 GPU CI 驗證（#834）"
    assert "gpu.yaml" in jobs


def test_nova_and_env_11_rows_are_marked_run_after_gpu_ci_ran_them():
    rows = {row["cmd"]: row for row in commands()}
    ran = [row for cmd, row in rows.items()
           if "nova_carter.usd" in cmd or "environment.env_11" in cmd]
    assert len(ran) == 2
    for row in ran:
        assert not row.get("unverified")
    table = (ROOT / TABLE).read_text()
    assert "待 GPU CI 驗證（#834）" not in table
