#!/usr/bin/env bats
# bats file_tags=core

bats_require_minimum_version 1.5.0

setup() {
  baseline="${BATS_TEST_TMPDIR}/test"
  mkdir -p "${baseline}" "${BATS_TEST_TMPDIR}/script"
  cp "${BATS_TEST_DIRNAME}/assert_pytest_baseline.sh" "${baseline}/"

  echo 'GPU_INTEGRATION_BASELINE = 3' > "${baseline}/pytest-baseline.txt"
  echo 'GPU_PERF_BASELINE = 2' >> "${baseline}/pytest-baseline.txt"
  unset GPU_PYTEST_MARK_EXPR

  cat > "${BATS_TEST_TMPDIR}/script/run.sh" <<'STUB'
#!/usr/bin/env bash
while [[ $# -gt 0 && "$1" != pytest ]]; do shift; done
[[ "$1" == pytest ]] || exit 2
shift
printf '%s\n' "$@" > "${BATS_TEST_TMPDIR}/pytest-args"
if [[ -n "${GPU_TEST_REPORT:-}" ]]; then
  cd "${BATS_TEST_TMPDIR}" || exit 1
  for arg in "$@"; do
    if [[ "${arg}" == --junitxml=* ]]; then
      echo "${GPU_TEST_REPORT}" > "${arg#--junitxml=}"
    fi
  done
fi
STUB
  chmod +x "${BATS_TEST_TMPDIR}/script/run.sh"
}

@test "GPU baseline requires a container JUnit report" {
  echo '<testsuite tests="3"/>' > "${baseline}/alt.xml"
  run env -u GPU_TEST_REPORT GPU_JUNIT_PATH=test/alt.xml "${baseline}/assert_pytest_baseline.sh" --gpu
  [ "$status" -eq 1 ]
  [[ "$output" == *"no JUnit report"* ]]
  [ ! -e "${baseline}/alt.xml" ]
}

@test "GPU baseline requires at least one passing test" {
  run env GPU_TEST_REPORT='<testsuite tests="3" skipped="3"/>' \
    "${baseline}/assert_pytest_baseline.sh" --gpu
  [ "$status" -eq 1 ]
  [[ "$output" == *"0 passing tests"* ]]
}

@test "GPU baseline enforces the in-container collection floor" {
  run env GPU_TEST_REPORT='<testsuite tests="4"/>' \
    "${baseline}/assert_pytest_baseline.sh" --gpu
  [ "$status" -eq 1 ]
  [[ "$output" == *"collected 4 < baseline"* ]]
  ! grep -Fxq -- '-m' "${BATS_TEST_TMPDIR}/pytest-args"
}

@test "functional GPU pytest forwards not perf as one argument and enforces its floor" {
  export GPU_PYTEST_MARK_EXPR='not perf'
  run env GPU_TEST_REPORT='<testsuite tests="2"/>' "${baseline}/assert_pytest_baseline.sh" --gpu
  [ "$status" -eq 1 ]
  [[ "$output" == *"collected 2 < baseline"* ]]
  run env GPU_TEST_REPORT='<testsuite tests="3"/>' "${baseline}/assert_pytest_baseline.sh" --gpu
  [ "$status" -eq 0 ]
  [ "$(grep -A1 -Fx -- '-m' "${BATS_TEST_TMPDIR}/pytest-args")" = $'-m\nnot perf' ]
}

@test "perf GPU pytest forwards its marker and enforces its own floor" {
  export GPU_PYTEST_MARK_EXPR=perf
  run env GPU_TEST_REPORT='<testsuite tests="1"/>' "${baseline}/assert_pytest_baseline.sh" --gpu
  [ "$status" -eq 1 ]
  [[ "$output" == *"collected 1 < baseline"* ]]
  run env GPU_TEST_REPORT='<testsuite tests="2"/>' "${baseline}/assert_pytest_baseline.sh" --gpu
  [ "$status" -eq 0 ]
  [ "$(grep -A1 -Fx -- '-m' "${BATS_TEST_TMPDIR}/pytest-args")" = $'-m\nperf' ]
}

@test "GPU baseline accepts a partially skipped suite at its collection floor" {
  run env GPU_JUNIT_PATH=test/alt.xml GPU_TEST_REPORT='<testsuites><testsuite tests="5" skipped="1"/></testsuites>' \
    "${baseline}/assert_pytest_baseline.sh" --gpu
  [ "$status" -eq 0 ]
  [ -f "${baseline}/alt.xml" ]
  [[ "$output" == *"collected=5 passed=4 "* ]]
}

@test "GPU baseline rejects an absolute JUnit path" {
  run env GPU_JUNIT_PATH="${baseline}/alt.xml" GPU_TEST_REPORT='<testsuite tests="3"/>' \
    "${baseline}/assert_pytest_baseline.sh" --gpu
  [ "$status" -eq 2 ]
  [[ "$output" == *"GPU_JUNIT_PATH"*"relative"* ]]
  [ ! -e "${baseline}/alt.xml" ]
}

@test "GPU baseline rejects test failures even when other tests pass" {
  run env GPU_TEST_REPORT='<testsuites>
    <testsuite tests="57" skipped="2"><testsuite tests="56" skipped="2"/></testsuite>
    <testsuite tests="1" failures="1"/>
  </testsuites>' \
    "${baseline}/assert_pytest_baseline.sh" --gpu
  [ "$status" -eq 1 ]
  [[ "$output" == *"collected=58 passed=55 "*"skipped=2 failures=1 errors=0"* ]]
  [[ "$output" == *"has failures/errors"* ]]
}

@test "GPU baseline rejects test errors even when other tests pass" {
  run env GPU_TEST_REPORT='<testsuite tests="3" errors="1"/>' \
    "${baseline}/assert_pytest_baseline.sh" --gpu
  [ "$status" -eq 1 ]
  [[ "$output" == *"has failures/errors"* ]]
}
