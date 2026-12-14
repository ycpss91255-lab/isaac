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

@test "removing the coverage threshold from the hosted script breaks the wiring check" {
  sed -i 's/--cov-fail-under=80//g' "${script}"
  run bash "${script}"
  [ "${status}" -eq 0 ]
  grep -Eq -- '(^|[[:space:]])--cov=/w/script/ci([[:space:]]|$)' "${DOCKER_LOG}"
  run has_threshold
  [ "${status}" -eq 1 ]
}
