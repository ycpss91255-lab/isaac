#!/usr/bin/env bats
# bats file_tags=core

@test "default setup apply emits no WARN except lifecycle_restart_invalid for empty restart (base#2137/#2148)" {
  local source_root="${SETUP_TEST_ROOT:-${BATS_TEST_DIRNAME}/../../..}"
  local repo="${BATS_TEST_TMPDIR}/isaac"
  mkdir -p "${repo}"
  cp -R "${source_root}"/{.base,script,config,Dockerfile,setup.toml} "${repo}/"
  rm -f "${repo}/config/host.yaml"
  cd "${repo}"

  run env LOG_FORMAT=text NO_COLOR=1 ./script/setup.sh apply --lang en --output "${BATS_TEST_TMPDIR}/out"
  printf '%s\n' "${output}"
  [[ "${status}" -eq 0 ]]
  [[ -s "${BATS_TEST_TMPDIR}/out/compose.yaml" ]]
  [[ "${output}" != *config_files_unprovisioned* && "${output}" != *'directly under'* ]]

  local known_base_false_positive_2137='[setup] WARN : setup.toml:[lifecycle] restart is invalid (not one of no/always/unless-stopped/on-failure/on-failure:N), so the restart field is omitted (restart=)'
  local line seen_restart=0
  for line in "${lines[@]}"; do
    [[ "${line}" == *WARN* ]] || continue
    [[ "${line#* }" == "${known_base_false_positive_2137}" && "${seen_restart}" -eq 0 ]]
    seen_restart=1
  done
}
