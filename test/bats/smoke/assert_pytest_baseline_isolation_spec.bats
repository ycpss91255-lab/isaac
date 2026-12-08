#!/usr/bin/env bats
# bats file_tags=core

bats_require_minimum_version 1.5.0

setup() {
  FAKE="$(mktemp -d)"
  mkdir -p "${FAKE}/test" "${FAKE}/script"

  cp "${BATS_TEST_DIRNAME}/assert_pytest_baseline.sh" \
    "${FAKE}/test/assert_pytest_baseline.sh"
  chmod +x "${FAKE}/test/assert_pytest_baseline.sh"

  cat > "${FAKE}/.env.generated" <<'ENV'
USER_NAME=alice
IMAGE_NAME=isaac
DOCKER_HUB_USER=alice
PROJECT_NAME=alice-isaac
ENV

  echo 'GPU_INTEGRATION_BASELINE = 1' > "${FAKE}/test/pytest-baseline.txt"

  export RUN_ARGS_FILE="${FAKE}/run-args.txt"
  cat > "${FAKE}/script/run.sh" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$@" > "${RUN_ARGS_FILE:?}"
exit 0
STUB
  chmod +x "${FAKE}/script/run.sh"
}

teardown() {
  rm -rf "${FAKE}"
}

@test "assert_pytest_baseline --gpu isolates the GPU pytest run in its own compose project (PROJECT_NAME, owv#55)" {
  export BASELINE_PROJECT=isaac-baseline-run42
  run "${FAKE}/test/assert_pytest_baseline.sh" --gpu

  [ -f "${RUN_ARGS_FILE}" ]

  grep -qx -- '-t' "${RUN_ARGS_FILE}"
  grep -qx -- 'test' "${RUN_ARGS_FILE}"

  run grep -qx -- '--instance' "${RUN_ARGS_FILE}"
  [ "$status" -ne 0 ]

  grep -qE '^PROJECT_NAME=isaac-baseline-run42$' "${FAKE}/.env.generated"
}

@test "assert_pytest_baseline --gpu defaults the baseline project to <derived>-baseline when BASELINE_PROJECT is unset (owv#55)" {
  unset BASELINE_PROJECT
  run "${FAKE}/test/assert_pytest_baseline.sh" --gpu

  [ -f "${RUN_ARGS_FILE}" ]
  grep -qE '^PROJECT_NAME=alice-isaac-baseline$' "${FAKE}/.env.generated"
}
