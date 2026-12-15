import importlib.util
import re
import shlex
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.headless

_ROOT = Path(__file__).resolve().parents[3]
_SCRIPT = "script/ci/headless_just_commands.sh"
_DRIVER = "test/fixtures/headless_just_driver.py"
_HTTP_FIXTURE = Path("test/fixtures/readme-models/sample rig.usda")
_PROJECT_LABEL = "label=com.docker.compose.project="
_TIMEOUT = (
    r"timeout[ \t]+(?:(?:--foreground|--preserve-status|"
    r"(?:-k[ \t]+|--kill-after=)\d+[smhd]?|(?:-s[ \t]+|--signal=)\w+)[ \t]+)*"
    r"[1-9][0-9]*[smhd]?[ \t]+"
)
_JUST_LINE = re.compile(
    r"^[ \t]*(?:if[ \t]+(?:![ \t]+)?)?"
    rf"(?:(?:{_TIMEOUT})|setsid[ \t]+|printf[ \t]+[^|\n]+\|[ \t]+|"
    r"(?!docker\b|echo\b|printf\b)[^\s#][^#\n]*?[ \t]--[ \t]+)?"
    r'''(just(?:[ \t]+(?:"[^"\n]*"|'[^'\n]*'|[^\s#;|&<>"']+))*?)'''
    r"(?=[ \t]*(?:[0-9]*[<>]|[#;|&]|$))",
    re.MULTILINE,
)


def _read(path):
    return (_ROOT / path).read_text(encoding="utf-8")


def _script():
    assert (_ROOT / _SCRIPT).is_file(), f"Missing CI acceptance script: {_SCRIPT}"
    return _read(_SCRIPT)


def _commands(source):
    return set(_JUST_LINE.findall(source.replace("\\\n", " ")))


def _configured_script():
    source = _script().replace("\\\n", " ")
    for match in _JUST_LINE.finditer(source):
        if match[1] == "just docker setup apply":
            previous = _commands(source[:match.start()])
            assert 'just docker setup set --local project.name "$project"' in previous
            return source[match.end():]
    pytest.fail("Apply the per-run project settings before the lifecycle checks")


def _command_step(source, command):
    source = source.replace("\\\n", " ")
    matches = list(_JUST_LINE.finditer(source))
    for index, match in enumerate(matches):
        if match[1] == command:
            end = matches[index + 1].start() if index + 1 < len(matches) else len(source)
            return source[match.start():end]
    pytest.fail(f"Missing user command: {command}")


def _job_for_script():
    jobs = yaml.safe_load(_read(".github/workflows/main.yaml"))["jobs"]
    for name, job in jobs.items():
        args = shlex.split(job.get("with", {}).get("run-script", ""))
        if not args:
            continue
        entry = args[1] if args[0] == "bash" and len(args) > 1 else args[0]
        entry = entry.removeprefix("./")
        if entry == _SCRIPT:
            return jobs, name, _read(entry)
        if (_ROOT / entry).is_file() and entry.endswith(".sh"):
            source = _read(entry)
            if re.search(rf"(?m)^[ \t]*(?:bash|source) (?:\./)?{re.escape(_SCRIPT)}\b", source):
                return jobs, name, source
    pytest.fail(f"No main workflow job runs {_SCRIPT}")


def test_the_ci_script_launches_scenes_through_just():
    source = _script()
    assert any(command.startswith("just run scene ") for command in _commands(source))
    assert not re.search(r"(?m)^[ \t]*[^#\s].*\brun_scene\.py\b", source)


def test_failed_run_saves_each_project_containers_logs_before_teardown():
    cleanup = _script().split("cleanup() {", 1)[1].split("\n}", 1)[0]
    before_teardown = cleanup.split("kill -KILL", 1)[0]
    assert re.search(r"if \(\( result != 0 \)\); then", before_teardown)
    assert 'docker ps -a --filter "label=com.docker.compose.project=$project"' in before_teardown
    assert "--format '{{.Names}}'" in before_teardown
    assert 'docker logs "$container" >"$artifacts/$container.log" 2>&1' in before_teardown
    assert "trap cleanup EXIT" in _script()


def test_remote_scene_loads_the_http_fixture_and_plays():
    source = _script()
    assert _read(_HTTP_FIXTURE).startswith("#usda 1.0\n")
    assert re.search(r"(?m)^[ \t]*python3? -m http\.server\b", source)
    assert str(_HTTP_FIXTURE.parent) in source
    assert re.search(r'(?m)^[ \t]*remote_url="http://(?:127\.0\.0\.1|localhost):', source)
    assert "sample%20rig.usda" in source
    assert 'just run scene "$remote_url"' in _commands(source)
    assert "usd=$remote_url " in source
    assert "defaultPrim=/MountedFixture " in source
    assert "playing=True" in source


def test_nova_carter_scene_plays_the_command_extracted_from_the_readme():
    source = _script().replace("\\\n", " ")
    extract = re.search(r"^readme_remote_scene=\$\(grep -Ex '([^']+)' README\.md\)$", source, re.M)
    assert extract
    command, = [line for line in _read("README.md").splitlines() if re.fullmatch(extract[1], line)]
    assert command.startswith("just run scene https://") and "/nova_carter.usd --ground --outputs " in command
    assert command.split()[3] not in source
    after = source[extract.end():]
    split = 'read -r -a readme_remote_command <<<"$readme_remote_scene"'
    run = ('python3 "$root/script/ci/headless_readme_acceptance.py" --values "$artifacts/nova-carter.log" '
           '"${readme_remote_command[3]}" -- "${readme_remote_command[@]}"')
    check = ('grep -F "usd=${readme_remote_command[3]} " "$artifacts/nova-carter.log"'
             " | grep -F 'playing=True'")
    assert after.index(split) < after.index(run) < after.index(check)


def test_unreachable_remote_scene_reports_the_url_it_could_not_open():
    source = _script().replace("\\\n", " ")
    assert re.search(
        r'(?m)^[ \t]*unreachable_url="(?:http://(?:127\.0\.0\.1|localhost):|\$\{?remote_url)',
        source,
    )
    assert 'just run scene "$unreachable_url"' in _commands(source)
    assert re.search(r"(?m)^[ \t]*grep\b[^\n]*open_stage failed for \$unreachable_url", source)


def test_unreachable_remote_scene_searches_console_and_kit_logs():
    step = _command_step(_script(), 'just run scene "$unreachable_url"')
    assert re.search(
        r'(?m)^[ \t]*grep[ \t]+(?:-rF|-Fr|-r[ \t]+-F|-F[ \t]+-r)[ \t]+'
        r'"open_stage failed for \$unreachable_url"[ \t]+'
        r'"\$artifacts/unreachable\.log"[ \t]+"\$bundle/isaac-sim/kit/logs"',
        step,
    ), "Search both the console log and the Kit log tree with recursive fixed-string grep"


def test_custom_driver_reports_the_usd_it_receives():
    source = _script()
    assert f'just run scene "$usd" --driver {_DRIVER} --config "$runtime"' in _commands(source)
    fixture = _ROOT / _DRIVER
    assert fixture.is_file(), f"Missing custom driver fixture: {_DRIVER}"
    driver = _read(_DRIVER)
    assert "[headless_just_driver]" in driver and "self.USD" in driver
    assert "[headless_just_driver] usd=$usd" in source


def test_custom_driver_command_has_a_timeout():
    command = f'just run scene "$usd" --driver {_DRIVER} --config "$runtime"'
    step = _command_step(_script(), command)
    assert re.match(rf"[ \t]*{_TIMEOUT}{re.escape(command)}(?=\s)", step), (
        "Bound the custom driver invocation with timeout"
    )


@pytest.mark.parametrize("command", [
    "just docker run -t headless -- bash -c 'exit 7'",
    "just docker exec -T -t headless -- bash -c 'exit 7'",
], ids=["foreground-run", "non-tty-exec"])
def test_user_command_forwards_exit_seven(command):
    step = _command_step(_configured_script(), command)
    status = re.search(r"\b(\w+)=\$\?", step)
    assert status, "Capture the exit status of the user command"
    assert re.search(rf'\b{status[1]}\b\}}?"?\s+(?:-eq|==)\s+7\b', step[status.end():]), (
        "Require the exact exit status from bash"
    )


def _assert_project_resources(step, listing, predicate):
    query = (
        rf"\$\({listing}\b(?=[^)\n]*{re.escape(_PROJECT_LABEL)}"
        r'(?:\$project|\$\{project\})(?=["\s)]))[^)\n]*\)'
    )
    if re.search(rf'{predicate}\s+"?{query}', step):
        return
    capture = re.search(rf'\b(\w+)="?{query}', step)
    assert capture, f"Query {listing} with the CI project's label"
    assert re.search(rf'{predicate}\s+"?\$\{{?{capture[1]}\b', step[capture.end():]), (
        f"Check {predicate} on the project-scoped {listing} result"
    )


def test_foreground_sigint_removes_the_project_container_and_network():
    step = _command_step(_configured_script(), "just docker run -t headless")
    signal = re.search(r"(?:\bkill\s+-s?\s*|\btimeout\s+(?:-s\s+|--signal=))(?:SIG)?INT\b", step)
    assert signal, "Interrupt the foreground invocation with SIGINT"
    after_int = step[signal.end():]
    all_containers = r"docker ps(?=[^)\n]*\s(?:-[a-z]*a[a-z]*|--all)\b)"
    _assert_project_resources(after_int, all_containers, "-z")
    _assert_project_resources(after_int, "docker network ls", "-z")


def test_foreground_no_rm_keeps_the_project_container():
    step = _command_step(_configured_script(), "just docker run -t headless --no-rm")
    _assert_project_resources(step, "docker ps", "-n")


@pytest.mark.parametrize("command", [
    "just docker start",
    "just docker start -h",
    "just docker start --no-cache -vv",
], ids=["build-then-run", "help", "no-cache"])
def test_ci_invokes_docker_start_verbatim(command):
    assert command in _commands(_configured_script())


def test_run_build_checks_the_running_headless_service_before_stopping_it():
    source = _configured_script()
    step = _command_step(source, "just docker run -t headless --build -d")
    assert '>"$artifacts/run-build.log" 2>&1' in step.splitlines()[0]
    running_headless = r"docker ps -q(?=[^()\n]*--filter label=com\.docker\.compose\.service=headless\b)"
    _assert_project_resources(step, running_headless, "-n")
    assert not re.search(r"(?m)^\s*grep\b.*verification:", source)
    following = source.split(step, 1)[1]
    assert following.startswith("just docker stop\n")


def test_start_help_preserves_project_containers_and_headless_image():
    source = _configured_script()
    step = _command_step(source, "just docker start -h")
    before = source[:source.index(step)]
    assert """headless_ref=$(docker inspect --format '{{.Config.Image}}' "$headless")""" in before
    for resource, query in [
        ("containers", 'docker ps -aq --filter "label=com.docker.compose.project=$project" | sort'),
        ("image", "docker image inspect --format '{{.Id}}' \"$headless_ref\""),
    ]:
        assert f'{resource}_before=$({query})' in before
        assert f'{resource}_after=$({query})' in step
        assert f'[[ "${resource}_before" == "${resource}_after" ]]' in step


def test_start_checks_devel_build_before_run_and_observes_live_container():
    step = _command_step(_configured_script(), "just docker start")
    assert '>"$artifacts/start.log" 2>&1 &' in step.splitlines()[0]
    assert re.search(r'awk .*:devel".*?naming to .*?built = 1.*?built && .*?run.*?'
                     r'END \{ exit !ran \}.*?"\$artifacts/start.log"', step, re.S)
    assert step.index("wait_for_devel") < step.index('wait "$foreground_pid"')


def test_foreground_run_observes_live_devel_and_removes_project_containers_on_exit():
    source = _configured_script()
    poll = source.split("wait_for_devel() {", 1)[1].split("\n}", 1)[0]
    _assert_project_resources(poll, r"docker ps -q(?=[^)\n]*label=com\.docker\.compose\.service=devel\b)", "-n")
    assert re.search(r'if ! kill -0 "\$foreground_pid".*?return 1', poll, re.S)
    step = _command_step(source, "just docker run")
    before = source[:source.index(step)]
    assert 'mkfifo "$scratch/run-input"\nexec 4<>"$scratch/run-input"\nset -m' in before
    assert step.startswith('just docker run <"$scratch/run-input" 4>&- >"$artifacts/run-foreground.log" 2>&1 &\n')
    assert ('foreground_pid=$!\nwait_for_devel\n'
            "printf 'exit\\n' >&4\nexec 4>&-\n"
            'wait "$foreground_pid"') in step
    _assert_project_resources(step.split("set +m", 1)[1], "docker ps -aq", "-z")


def test_start_no_cache_checks_the_compose_build_trace():
    step = _command_step(_configured_script(), "just docker start --no-cache -vv")
    assert '>"$artifacts/start-no-cache.log" 2>&1' in step.splitlines()[0]
    assert re.search(r"(?m)^grep -E .*\^.*docker compose .* build .*--no-cache.*devel"
                     r'''.*"\$artifacts/start-no-cache.log"''', step)


def _daemon_prune_section():
    source = _script().replace("\\\n", " ")
    guard = re.compile(
        r'(?m)^[ \t]*if \[\[ "\$\{ISAAC_CI_DAEMON_PRUNE:-\}" == (?:1|"1") \]\]; then[ \t]*$'
    )
    for match in guard.finditer(source):
        depth = 1
        for token in re.finditer(r"(?m)^[ \t]*(if|fi|else|elif)\b", source[match.end():]):
            if token[1] == "if":
                depth += 1
            elif token[1] == "fi":
                depth -= 1
            if depth == 0 or (depth == 1 and token[1] in ("else", "elif")):
                end = match.end() + token.start()
                branch = source[match.end():end]
                if "just docker stop --prune" in _commands(branch):
                    return branch, source[:match.start()] + source[end:]
                break
    pytest.fail("Run just docker stop --prune inside the ISAAC_CI_DAEMON_PRUNE=1 branch")


def test_stop_prune_requires_explicit_opt_in():
    _, outside = _daemon_prune_section()
    assert "just docker stop --prune" not in _commands(outside)


def test_prune_fixtures_and_wait_share_the_stop_prune_guard():
    branch, outside = _daemon_prune_section()
    for marker in (
        "docker network create", "network_prunable_at", 'sleep "$network_wait"',
        "$scratch/prune-image", "dangling=true", "networks_after", "images_after",
    ):
        assert marker in branch, f"Expected {marker} inside the daemon prune branch"
        assert marker not in outside, f"Found {marker} outside the daemon prune branch"


def test_stop_prune_removes_the_eligible_orphan_network():
    source = _script().replace("\\\n", " ")
    step = _command_step(source, "just docker stop --prune")
    before = source[:source.index(step)]
    assert re.search(r'^[ \t]*orphan_network="cc-', before, re.M)
    assert re.search(r'docker network create .*com.docker.compose.project=\$project-orphan.*'
                     r'--label "\$fixture_label".*"\$orphan_network"', before)
    assert 'docker network inspect "$orphan_network"' in before
    listing = 'docker network ls -q --filter "label=$fixture_label"'
    assert f'networks_after=$({listing})' in step
    assert '[[ -z "$networks_after" ]]' in step
    assert f'{listing} | xargs -r docker network rm' in before.split("trap cleanup EXIT")[0]


def test_stop_prune_removes_the_eligible_dangling_image():
    source = _script().replace("\\\n", " ")
    step = _command_step(source, "just docker stop --prune")
    before = source[:source.index(step)]
    assert re.search(r'docker build .*SOURCE_DATE_EPOCH=.*--label "\$fixture_label"', before)
    assert 'docker image ls -q --no-trunc --filter dangling=true --filter "label=$fixture_label"' in before
    assert '[[ "$dangling_image" == "$fixture_image" ]]' in before
    assert 'images_after=$(docker image ls -aq --no-trunc --filter "label=$fixture_label")' in step
    assert '[[ -z "$images_after" ]]' in step
    assert ('docker image ls -aq --filter "label=$fixture_label" | xargs -r docker image rm'
            in before.split("trap cleanup EXIT")[0])


def test_documented_exec_commands_use_the_running_headless_service():
    started = _configured_script().split("just docker run -t headless -d\n", 1)[1]
    block = started.split("just docker exec -T -t headless -- bash -c 'exit 7'", 1)[0]
    assert "just docker exec -T -t headless bash -lc true" in block.splitlines()
    assert (r"printf 'echo isaac-exec-i-ok\n' | just docker exec -i -t headless bash"
            ' >"$artifacts/exec-i.log"') in block.splitlines()
    assert "grep -Fx 'isaac-exec-i-ok'" in block


def test_exec_requests_a_tty():
    assert 'just docker exec -i -t headless bash -c "test -t 0 && test -t 1"' in _commands(_configured_script())


def test_exec_passes_a_dash_leading_command_after_the_separator():
    assert any(re.match(r"just docker exec (?:-T )?-t headless -- -\S+", command)
               for command in _commands(_configured_script()))


def test_stop_prune_preserves_the_other_projects_container():
    source = _script().replace("\\\n", " ")
    command = "just docker stop --prune"
    step = _command_step(_configured_script(), command)
    before = source[:source.index(step)]
    create = re.search(
        r"(?m)^[ \t]*(?:\w+=\$\()?docker (?:container )?(?:create|run)\b"
        r"(?=[^\n]*com\.docker\.compose\.project=)[^\n]*", before
    )
    assert create, "Create a decoy container before pruning"
    args = shlex.split(create[0])
    assert "--name" in args and "--label" in args
    name = args[args.index("--name") + 1]
    if name.startswith("$"):
        variable = name.lstrip("$").strip("{}")
        assert re.search(rf"""(?m)^[ \t]*{re.escape(variable)}=["']?cc-""", before)
    else:
        assert name.startswith("cc-")
    label = "com.docker.compose.project="
    projects = [arg.removeprefix(label) for flag, arg in zip(args, args[1:])
                if flag == "--label" and arg.startswith(label)]
    assert len(projects) == 1 and projects[0] not in ("", "$project", "${project}")
    target = re.escape(name)
    assert re.search(rf'(?m)^[ \t]*docker (?:container )?inspect\s+"?{target}"?(?:\s|$)', step), (
        "Inspect the same decoy after just docker stop --prune"
    )
    assert re.search(rf'(?m)^[ \t]*docker (?:container )?rm\s+(?:-f\s+)?"?{target}"?(?:\s|$)', source), (
        "Remove the named decoy during cleanup"
    )


def test_scene_without_a_headless_container_reports_the_service_is_not_running():
    source = _script().replace("\\\n", " ")
    failure = re.search(
        r'(?m)^[ \t]*if just run scene "\$usd"[^\n]*; then\n'
        r'(?P<success>.*?)^[ \t]*fi\b',
        source,
        re.DOTALL,
    )
    assert failure, "The no-container case must reject a successful scene command"
    assert re.search(r"\b(?:exit|return) [1-9][0-9]*\b", failure["success"])
    assert re.search(
        r'(?m)^[ \t]*\[\[ -z "\$\(docker ps\b'
        rf'(?=[^\n]*{re.escape(_PROJECT_LABEL)}\$project)'
        r'[^\n]*label=com\.docker\.compose\.service=headless',
        source[:failure.start()],
    ), "Verify that the headless service is absent before testing the error"
    assert re.search(
        r"(?m)^[ \t]*grep\b[^\n]*Service 'headless'[^\n]*is not running",
        source[failure.end():],
    )


@pytest.mark.parametrize(
    ("hook", "command"),
    [
        ("pre/build", "just docker build -t stream -vv"),
        ("pre/run", "just docker run -t stream -d -vv"),
        ("post/run", "just docker run -t stream -d -vv"),
        ("pre/stop", "just docker stop -vv"),
        ("post/stop", "just docker stop -vv"),
    ],
    ids=["pre-build", "pre-run", "post-run", "pre-stop", "post-stop"],
)
def test_hook_execution_is_checked_after_the_user_command(hook, command):
    source = _script().replace("\\\n", " ")
    assert command in _commands(source)
    check = rf"(?m)^[ \t]*grep\b[^\n]*\^[^\n]*\+[^\n]*script/hooks/{hook}\\?\.sh\b"
    assert re.search(check, source.split(command, 1)[1]), f"Check the execution trace for {hook}"


def test_stream_viewer_can_be_selected_by_the_project_label():
    source = _script().replace("\\\n", " ")
    assert "just docker run -t stream -d -vv" in _commands(source)
    assert "-owv" in source
    assert re.search(
        rf"(?m)^[^#\n]*docker ps\b(?=[^\n]*{re.escape(_PROJECT_LABEL)}\$project)[^\n]*name=",
        source,
    )


def test_acceptance_job_is_required_by_the_gate():
    jobs, name, _ = _job_for_script()
    assert name in jobs["gate"]["needs"]


def test_main_workflow_does_not_mention_daemon_prune():
    assert "ISAAC_CI_DAEMON_PRUNE" not in _read(".github/workflows/main.yaml")


def test_acceptance_job_runs_on_headless_changes():
    jobs, name, _ = _job_for_script()
    assert "changes" in jobs[name]["needs"]
    assert "needs.changes.outputs.headless == 'true'" in jobs[name]["if"]
    assert jobs["changes"]["outputs"]["headless"] == "${{ steps.scope.outputs.headless }}"

    spec = importlib.util.spec_from_file_location(
        "changed_groups", _ROOT / "script/ci/changed_groups.py"
    )
    scopes = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scopes)
    assert "headless" in scopes.classify(_SCRIPT)


def test_acceptance_project_agrees_with_the_job_reap_filter():
    jobs, name, entry = _job_for_script()
    source = entry + "\n" + _script()
    project = re.search(
        r'(?m)^project="(isaac-readme(?:-[a-z0-9]+)*)-'
        r'\$\{GITHUB_RUN_ID(?::\?)?\}-\$\{GITHUB_RUN_ATTEMPT(?::\?)?\}"$',
        source,
    )
    assert project, "Use a per-run isaac-readme Compose project"
    assert 'just docker setup set --local project.name "$project"' in _commands(source)
    assert jobs[name]["with"]["reap-container-filter"] == (
        f"{_PROJECT_LABEL}{project[1]}-${{{{ github.run_id }}}}-${{{{ github.run_attempt }}}}"
    )


def test_command_list_is_documented_verbatim():
    source = _script()
    commands = _commands(source)
    assert commands, f"No user commands found in {_SCRIPT}"
    section = re.search(
        r"(?ms)^## Headless just command acceptance\b.*?(?=^## |\Z)",
        _read("doc/test/TEST.md"),
    )
    assert section, "Document the acceptance commands in doc/test/TEST.md"
    assert commands == _commands(section[0])


def test_nova_carter_driver_log_is_analyzed_after_interrupt():
    source = _script().replace("\\\n", " ")
    command = 'just run scene "${readme_remote_command[3]}" --ground --driver test/fixtures/headless_value_driver.py'
    capture = next(line for line in source.splitlines() if command in line)
    assert "headless_readme_acceptance.py" in capture and "--driver-values" in capture
    assert 'value_change.py" driver "$artifacts/nova-driver.log"' in source.split(capture)[1]


def test_diagnostic_greps_run_under_an_english_locale():
    source = _script()
    export = re.search(r"(?m)^export LANG=C\.UTF-8 LC_ALL=C\.UTF-8$", source)
    assert export, "Pin the locale before any diagnostic grep"
    assert export.start() < source.index("Service 'headless'")
