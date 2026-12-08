#!/usr/bin/env bats
# bats file_tags=core

bats_require_minimum_version 1.5.0

setup() {
  baseline="${BATS_TEST_TMPDIR}/test"
  mkdir -p "${baseline}" "${BATS_TEST_TMPDIR}/script"
  cp "${BATS_TEST_DIRNAME}/assert_pytest_baseline.sh" "${baseline}/"

  echo 'GPU_INTEGRATION_BASELINE = 3' > "${baseline}/pytest-baseline.txt"

  cat > "${BATS_TEST_TMPDIR}/script/run.sh" <<'STUB'
#!/usr/bin/env bash
if [[ -n "${GPU_TEST_REPORT:-}" ]]; then
  echo "${GPU_TEST_REPORT}" > "${BATS_TEST_TMPDIR}/test/.gpu-pytest-report.xml"
fi
STUB
  chmod +x "${BATS_TEST_TMPDIR}/script/run.sh"
}

@test "GPU baseline requires a container JUnit report" {
  run env -u GPU_TEST_REPORT "${baseline}/assert_pytest_baseline.sh" --gpu
  [ "$status" -eq 1 ]
  [[ "$output" == *"no JUnit report"* ]]
}

@test "GPU baseline requires at least one passing test" {
  run env GPU_TEST_REPORT='<testsuite tests="3" skipped="3"/>' \
    "${baseline}/assert_pytest_baseline.sh" --gpu
  [ "$status" -eq 1 ]
  [[ "$output" == *"0 passing tests"* ]]
}

@test "GPU baseline enforces the in-container collection floor" {
  run env GPU_TEST_REPORT='<testsuite tests="2"/>' \
    "${baseline}/assert_pytest_baseline.sh" --gpu
  [ "$status" -eq 1 ]
  [[ "$output" == *"collected 2 < baseline"* ]]
}

@test "GPU baseline accepts a partially skipped suite at its collection floor" {
  run env GPU_TEST_REPORT='<testsuites><testsuite tests="3" skipped="1"/></testsuites>' \
    "${baseline}/assert_pytest_baseline.sh" --gpu
  [ "$status" -eq 0 ]
  [[ "$output" == *"collected=3 passed=2 "* ]]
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
