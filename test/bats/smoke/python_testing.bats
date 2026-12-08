#!/usr/bin/env bats
# bats file_tags=core

setup() {
  load "${BATS_TEST_DIRNAME}/test_helper"
}

@test "pytest installed in devel-test stage" {
  assert_cmd_installed /isaac-sim/python.sh
  run /isaac-sim/python.sh -m pytest --version
  assert_success
}

@test "pyyaml installed in devel-test stage" {
  run /isaac-sim/python.sh -c "import yaml; print(yaml.__version__)"
  assert_success
}

@test "pytest-cov installed in devel-test stage" {
  run /isaac-sim/python.sh -m pytest --help
  assert_success
  assert_output --partial "--cov"
}
