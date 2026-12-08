#!/usr/bin/env bats
# bats file_tags=core

setup() {
  load "${BATS_TEST_DIRNAME}/test_helper"
}

@test "isaac-sim launchers exist and are executable" {
  test -x /isaac-sim/runheadless.sh
  test -x /isaac-sim/runapp.sh
}

@test "isaac-sim ships Python 3.12 in /isaac-sim/kit/python/bin/python3" {
  test -x /isaac-sim/kit/python/bin/python3
  run /isaac-sim/kit/python/bin/python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")'
  assert_success
  assert_output "3.12"
}

@test "runtime user has a nonzero UID" {
  [[ "$(id -u)" -ne 0 ]]
}

@test "runtime user has the base GID and can access Isaac Sim directories" {
  grep -qw "$(cat /etc/isaac/base-gid)" <<< "$(id -G)"
  ls /isaac-sim >/dev/null
  for dir in /isaac-sim/kit/data /isaac-sim/kit/cache /isaac-sim/_testoutput; do
    test -d "${dir}"
    test -w "${dir}"
  done
}

@test "HOME is writable" {
  test -w "${HOME}"
}

@test "optional training and URDF packages are absent from standalone Sim Python" {
  for module in isaaclab torch xa"cro"; do
    run /isaac-sim/python.sh -c '
from importlib import import_module
from sys import argv

try:
    import_module(argv[1])
except ModuleNotFoundError as error:
    if error.name != argv[1]:
        raise
    print(f"ModuleNotFoundError: {error}")
else:
    raise SystemExit(f"{argv[1]} unexpectedly imports")
' "${module}"
    assert_success
    assert_output "ModuleNotFoundError: No module named '${module}'"
  done
}

@test "no pip_prebundle package lost its __init__.py (isaac#288)" {
  run find /isaac-sim -xtype l -name '__init__.py' -path '*pip_prebundle*'
  assert_success
  assert_output ""
}
