#!/usr/bin/env bats
# bats file_tags=core

setup() {
  ROOT="${SETUP_TEST_ROOT:-${BATS_TEST_DIRNAME}/../../..}"
  DEPLOY_LIB="${ROOT}/.base/dist/script/docker/lib/deploy.sh"
  [[ -f "${DEPLOY_LIB}" ]] || DEPLOY_LIB="${ROOT}/.base/script/docker/lib/deploy.sh"
  EVENTS="${BATS_TEST_TMPDIR}/events"
  : > "${EVENTS}"
}

_report() {
  local base="$1"
  # shellcheck disable=SC1090
  source "${DEPLOY_LIB}"
  _log_info() { printf 'INFO %s\n' "$2" >> "${EVENTS}"; }
  _log_warn() { printf 'WARN %s\n' "$2" >> "${EVENTS}"; }
  _report_config_components "${base}"
}

@test "committed config/ has no file the config channel leaves unprovisioned (isaac#776)" {
  [[ -f "${DEPLOY_LIB}" ]]
  _report "${ROOT}"
  ! grep -q '^WARN config_files_unprovisioned' "${EVENTS}"
}

@test "the report still warns for a regular file directly under config/ (isaac#776)" {
  local fake="${BATS_TEST_TMPDIR}/repo"
  mkdir -p "${fake}/config"
  : > "${fake}/config/host.yaml.example"
  _report "${fake}"
  grep -q '^WARN config_files_unprovisioned' "${EVENTS}"
}
