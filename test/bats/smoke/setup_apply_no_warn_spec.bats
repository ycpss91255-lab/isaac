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
  local GLOBIGNORE="${base}/config/config.toml:${base}/config/config.local.toml"
  source "${DEPLOY_LIB}"
  _log_info() { printf 'INFO %s\n' "$2" >> "${EVENTS}"; }
  _log_warn() { printf 'WARN %s %s\n' "$2" "${@: -1}" >> "${EVENTS}"; }
  _report_config_components "${base}"
}

@test "committed config root exception for config.toml and config.local.toml until base#3030 ships (isaac#776)" {
  [[ -f "${DEPLOY_LIB}" ]]
  _report "${ROOT}"
  run grep -q '^WARN config_files_unprovisioned' "${EVENTS}"
  [ "$status" -eq 1 ]
}

@test "config root exception still warns for another file alongside config.toml and config.local.toml until base#3030 ships (isaac#776)" {
  local fake="${BATS_TEST_TMPDIR}/repo"
  mkdir -p "${fake}/config"
  touch "${fake}/config/"{config.toml,config.local.toml}
  _report "${fake}"
  if grep -q '^WARN config_files_unprovisioned' "${EVENTS}"; then return 1; fi
  touch "${fake}/config/host.yaml.example" "${fake}/config/extra.toml"
  _report "${fake}"
  grep -Fxq 'WARN config_files_unprovisioned count=2' "${EVENTS}"
}
