#!/usr/bin/env bats
# bats file_tags=stream

bats_require_minimum_version 1.5.0

setup() {
  load "${BATS_TEST_DIRNAME}/test_helper"
  HOOK="${BATS_TEST_DIRNAME}/post_stop_hook.sh"
  REPO="$(mktemp -d)"
  export FILE_PATH="${REPO}"
  export POST_RUN_DRYRUN=1
  unset PROJECT_NAME
  printf 'USER_NAME=alice\nIMAGE_NAME=isaac\nDOCKER_HUB_USER=alice\n' \
    > "${REPO}/.env.generated"
}

teardown() {
  rm -rf "${REPO}"
}

@test "post-stop: stops the per-stack viewer (name derived from IMAGE_NAME)" {
  run --separate-stderr "${HOOK}"
  [ "$status" -eq 0 ]
  echo "${output}" | grep -qE 'docker (stop|rm -f) .*alice-isaac-owv'
  ! echo "${output}" | grep -qE 'owv-'
}

@test "post-stop: a distinct PROJECT_NAME scopes the viewer name (owv#55, isaac#238)" {
  printf 'USER_NAME=alice\nIMAGE_NAME=isaac\nDOCKER_HUB_USER=alice\nPROJECT_NAME=alice-isaac-demo\n' \
    > "${REPO}/.env.generated"
  run --separate-stderr "${HOOK}"
  [ "$status" -eq 0 ]
  echo "${output}" | grep -qE 'docker (stop|rm -f) .*alice-isaac-owv-demo'
}
