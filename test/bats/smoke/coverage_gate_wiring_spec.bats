#!/usr/bin/env bats
# bats file_tags=core

bats_require_minimum_version 1.5.0

setup() {
  mkdir -p "${BATS_TEST_TMPDIR}/test" "${BATS_TEST_TMPDIR}/bin"
  script="${BATS_TEST_TMPDIR}/test/assert_pytest_baseline.sh"
  source_script="${BATS_TEST_DIRNAME}/assert_pytest_baseline.sh"
  [[ -f "${source_script}" ]] || source_script="${BATS_TEST_DIRNAME}/../../assert_pytest_baseline.sh"
  cp "${source_script}" "${script}"
  {
    echo 'HOSTED_UNIT_BASELINE = 1'
    for group in CORE GUI STREAM HEADLESS DOCS; do
      echo "HOSTED_UNIT_BASELINE_${group} = 0"
    done
  } > "${BATS_TEST_TMPDIR}/test/pytest-baseline.txt"
  export DOCKER_LOG="${BATS_TEST_TMPDIR}/hosted-body"
  cat > "${BATS_TEST_TMPDIR}/bin/docker" <<'STUB'
#!/usr/bin/env bash
body="${@: -1}"
if [[ "${body}" == *--collect-only* ]]; then
  printf 'total 1\ncore 1\ngui 0\nstream 0\nheadless 0\ndocs 0\n'
else
  printf '%s\n' "${body}" > "${DOCKER_LOG}"
fi
STUB
  chmod +x "${BATS_TEST_TMPDIR}/bin/docker"
  export PATH="${BATS_TEST_TMPDIR}/bin:${PATH}"
}

has_threshold() {
  grep -Eq -- '(^|[[:space:]])--cov-fail-under=80([[:space:]]|$)' "${DOCKER_LOG}"
}

@test "hosted pytest measures CI scripts and enforces 80 percent coverage" {
  run bash "${script}"
  [ "${status}" -eq 0 ]
  grep -Eq -- '(^|[[:space:]])--cov=/w/script/ci([[:space:]]|$)' "${DOCKER_LOG}"
  has_threshold
}

@test "threshold detector rejects a script without --cov-fail-under" {
  sed -i 's/--cov-fail-under=80//g' "${script}"
  run bash "${script}"
  [ "${status}" -eq 0 ]
  grep -Eq -- '(^|[[:space:]])--cov=/w/script/ci([[:space:]]|$)' "${DOCKER_LOG}"
  run has_threshold
  [ "${status}" -eq 1 ]
}

@test "group probe can disable hosted coverage" {
  run env HOSTED_COVERAGE=off bash "${script}" --group core
  [ "${status}" -eq 0 ]
  run grep -E -- '--cov-fail-under|--cov=' "${DOCKER_LOG}"
  [ "${status}" -eq 1 ]
}

@test "full hosted run rejects disabled coverage before invoking docker" {
  run env HOSTED_COVERAGE=off bash "${script}"
  [ "${status}" -eq 2 ]
  [[ "${output}" == *"error: HOSTED_COVERAGE=off is only for --group probe runs"* ]]
  [ ! -e "${DOCKER_LOG}" ]
}

@test "hosted core probe disables coverage" {
  local probe="${BATS_TEST_DIRNAME}/check_hosted_core.sh"
  [[ -f "${probe}" ]] || probe="${BATS_TEST_DIRNAME}/../../check_hosted_core.sh"
  if [[ ! -f "${probe}" && -n "${SETUP_TEST_ROOT:-}" ]]; then
    probe="${SETUP_TEST_ROOT}/test/check_hosted_core.sh"
  fi
  grep -Eq '^[[:space:]]*(env|export)[[:space:]]+HOSTED_COVERAGE=off([[:space:]]|$)' "${probe}"
}

@test "only the probe and baseline scripts mention HOSTED_COVERAGE" {
  cd "${SETUP_TEST_ROOT:-${BATS_TEST_DIRNAME}/../../..}" || return 1
  local -a paths=(.github/ script/ justfile*)
  local file
  for file in test/*.sh; do
    case "${file}" in
      test/check_hosted_core.sh|test/assert_pytest_baseline.sh) ;;
      *) paths+=("${file}") ;;
    esac
  done
  run grep -rl -- 'HOSTED_COVERAGE' "${paths[@]}"
  [ "${status}" -eq 1 ]
}
