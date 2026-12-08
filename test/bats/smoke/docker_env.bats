#!/usr/bin/env bats
# bats file_tags=core

setup() {
  load "${BATS_TEST_DIRNAME}/test_helper"
}

@test "entrypoint.sh is installed and executable" {
  assert_file_exists /entrypoint.sh
  assert [ -x /entrypoint.sh ]
}

@test "base entrypoint, logging, and watchdog scripts are installed and executable" {
  local path
  for path in /usr/local/lib/base/{entrypoint,logging,watchdog}.sh; do
    assert_file_exists "$path"
    assert [ -x "$path" ]
  done
}

@test "bash is available on PATH" {
  assert_cmd_installed bash
}

@test "NVIDIA's full streaming Kit experience is present and readable" {
  local experience=/isaac-sim/apps/isaacsim.exp.full.streaming.kit
  assert_file_exists "$experience"
  test -r "$experience"
}

@test "devel stage drops the NGC Kit healthcheck (idle containers are not 'unhealthy')" {
  run awk '/^FROM .* AS devel$/{p=1; next} /^FROM /{p=0} p && /^HEALTHCHECK NONE/{found=1} END{exit !found}' /lint/Dockerfile
  assert_success
}
