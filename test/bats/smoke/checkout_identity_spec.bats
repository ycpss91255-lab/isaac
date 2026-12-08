#!/usr/bin/env bats
# bats file_tags=core

bats_require_minimum_version 1.5.0

setup() {
  load "${BATS_TEST_DIRNAME}/test_helper"
  LIB="${BATS_TEST_DIRNAME}/checkout_identity.sh"
  export ISAAC_IDENTITY_LIB="${LIB}"
  REPO="${BATS_TEST_TMPDIR}/work/isaac"
  mkdir -p "${REPO}"
  export FILE_PATH="${REPO}"
  unset ISAAC_ALLOW_SHARED_IDENTITY
}

_env_generated() {
  printf 'USER_NAME=alice\nDOCKER_HUB_USER=alice\nIMAGE_NAME=%s\nPROJECT_NAME=%s\n' \
    "$1" "$2" > "${REPO}/.env.generated"
}

_stub_just() {
  export JUST_CALL="${BATS_TEST_TMPDIR}/just-call"
  local bin="${BATS_TEST_TMPDIR}/bin"
  mkdir -p "${bin}"
  cat > "${bin}/just" <<'STUB'
#!/usr/bin/env bash
set -eu
pwd -P >> "${JUST_CALL}"
printf '%s\n' "$@" >> "${JUST_CALL}"
[[ "$#" == 2 && "$1" == setup && "$2" == slug ]]
if [[ -n "${JUST_EXIT:-}" ]]; then
  exit "${JUST_EXIT}"
fi
bash "${ISAAC_IDENTITY_LIB}" slug "$PWD" > "${JUST_CALL}.slug"
STUB
  chmod +x "${bin}/just"
  export PATH="${bin}:${PATH}"
}

@test "checkout_identity: script is baked into the test stage" {
  [ -f "${LIB}" ]
}

@test "checkout_identity: help lists commands without source comments" {
  local script="${BATS_TEST_TMPDIR}/checkout_identity.sh"
  sed '/^[[:space:]]*#/d' "${LIB}" > "${script}"
  run bash "${script}" --help
  assert_success
  assert_output --partial "checkout_identity.sh guard <build|run|stop>"
  assert_line --regexp 'checkout_identity.sh isolate .*run just setup slug'
  [[ "${lines[-1]}" == *. ]]
}

@test "checkout_identity: slug is deterministic for one path" {
  run bash "${LIB}" slug "${REPO}"
  assert_success
  local _first="${output}"
  run bash "${LIB}" slug "${REPO}"
  assert_success
  assert_output "${_first}"
}

@test "checkout_identity: two checkouts with the same basename get different slugs" {
  local _other="${BATS_TEST_TMPDIR}/elsewhere/isaac"
  mkdir -p "${_other}"
  run bash "${LIB}" slug "${REPO}"
  assert_success
  local _a="${output}"
  run bash "${LIB}" slug "${_other}"
  assert_success
  local _b="${output}"
  [ -n "${_a}" ]
  [ -n "${_b}" ]
  [ "${_a}" != "${_b}" ]
  [ "${_a}" != "isaac" ]
  [ "${_b}" != "isaac" ]
}

@test "checkout_identity: slug is a valid image name and compose project name" {
  local _odd="${BATS_TEST_TMPDIR}/My Repo__Copy (2)"
  mkdir -p "${_odd}"
  for _p in "${REPO}" "${_odd}"; do
    run bash "${LIB}" slug "${_p}"
    assert_success
    [[ "${output}" =~ ^isaac-[0-9a-f]{12}$ ]] \
      || { echo "invalid slug: '${output}'" >&2; return 1; }
  done
}

@test "checkout_identity: slug hashes the physical path including its trailing newline" {
  local alias_path="${BATS_TEST_TMPDIR}/checkout link" digest
  ln -s "${REPO}" "${alias_path}"
  digest="$(cd "${REPO}" && pwd -P | sha256sum | cut -c1-12)"
  run bash "${LIB}" slug "${alias_path}"
  assert_success
  assert_output "isaac-${digest}"
}

@test "checkout_identity: isolate runs just setup slug in the checkout root" {
  _stub_just
  local slug
  slug="$(bash "${LIB}" slug "${REPO}")"
  cd "${BATS_TEST_TMPDIR}"
  run bash "${LIB}" isolate "${REPO}"
  assert_success
  run cat "${JUST_CALL}"
  assert_success
  assert_output "$(cd "${REPO}" && pwd -P)"$'\nsetup\nslug'
  run cat "${JUST_CALL}.slug"
  assert_success
  assert_output "${slug}"
}

@test "checkout_identity: isolate leaves setup.local.toml creation to just" {
  _stub_just
  run bash "${LIB}" isolate "${REPO}"
  assert_success
  [ ! -e "${REPO}/setup.local.toml" ]
  [ ! -e "${REPO}/.setup.conf.local" ]
}

@test "checkout_identity: isolate adds no Per-checkout comment or rules to existing settings" {
  _stub_just
  local config="${REPO}/setup.local.toml"
  printf '[network]\nmode = "host"\n' > "${config}"
  cp "${config}" "${config}.before"
  run grep -E '^#.*Per-checkout' "${config}"
  assert_failure 1
  run bash "${LIB}" isolate "${REPO}"
  assert_success
  run grep -E '^#.*Per-checkout' "${config}"
  assert_failure 1
  cmp "${config}.before" "${config}"
}

@test "checkout_identity: isolate reports a missing just command" {
  local bin="${BATS_TEST_TMPDIR}/bin" tool
  mkdir -p "${bin}"
  for tool in dirname basename sha256sum cut tr; do
    ln -s "$(command -v "${tool}")" "${bin}/${tool}"
  done
  run env PATH="${bin}" /bin/bash "${LIB}" isolate "${REPO}"
  assert_failure
  assert_output --partial "just"
  [ ! -e "${REPO}/setup.local.toml" ]
}

@test "checkout_identity: isolate fails when just setup slug fails" {
  _stub_just
  JUST_EXIT=23 run bash "${LIB}" isolate "${REPO}"
  assert_failure
  [ ! -e "${REPO}/setup.local.toml" ]
}

@test "guard: following the suggested command clears build run and stop" {
  _stub_just
  _env_generated isaac alice-isaac
  cd "${REPO}"
  run bash "${LIB}" guard build "${REPO}"
  assert_failure
  assert_line --regexp '^[[:space:]]*just setup slug[[:space:]]*$'
  just setup slug
  local applied
  applied="$(cat "${JUST_CALL}.slug")"
  _env_generated "${applied}" "${applied}"
  for verb in build run stop; do
    run bash "${LIB}" guard "${verb}" "${REPO}"
    assert_success
  done
}

@test "guard: build refuses the shared isaac image tag" {
  _env_generated isaac alice-isaac
  run bash "${LIB}" guard build "${REPO}"
  assert_failure
  assert_output --partial "alice/isaac"
  assert_line --regexp '^[[:space:]]*just setup slug[[:space:]]*$'
}

@test "guard: build passes for a per-checkout image name" {
  _env_generated isaac-wt-1a2b3c alice-isaac-wt-1a2b3c
  run bash "${LIB}" guard build "${REPO}"
  assert_success
}

@test "guard: run and stop refuse the shared default project" {
  _env_generated isaac alice-isaac
  for _verb in run stop; do
    run bash "${LIB}" guard "${_verb}" "${REPO}"
    assert_failure
    assert_output --partial "alice-isaac"
    assert_line --regexp '^[[:space:]]*just setup slug[[:space:]]*$'
  done
}

@test "guard: run and stop pass for a pinned distinct project (CI) on the shared image" {
  _env_generated isaac isaac-baseline-42-1
  for _verb in run stop; do
    run bash "${LIB}" guard "${_verb}" "${REPO}"
    assert_success
  done
}

@test "guard: ISAAC_ALLOW_SHARED_IDENTITY=1 bypasses with a warning" {
  _env_generated isaac alice-isaac
  ISAAC_ALLOW_SHARED_IDENTITY=1 run bash "${LIB}" guard build "${REPO}"
  assert_success
  assert_output --partial "WARN"
}

@test "guard: no .env.generated yet -> nothing to check, passes" {
  run bash "${LIB}" guard build "${REPO}"
  assert_success
}

@test "pre hooks: build/run/stop refuse a shared checkout and pass an isolated one" {
  for _verb in build run stop; do
    local _hook="${BATS_TEST_DIRNAME}/pre_${_verb}_hook.sh"
    [ -x "${_hook}" ] || { echo "hook not baked: ${_hook}" >&2; return 1; }
    _env_generated isaac alice-isaac
    run "${_hook}"
    assert_failure
    _env_generated isaac-wt-1a2b3c alice-isaac-wt-1a2b3c
    run "${_hook}"
    assert_success
  done
}
