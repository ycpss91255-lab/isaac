#!/usr/bin/env bats
# bats file_tags=stream

bats_require_minimum_version 1.5.0

setup() {
  load "${BATS_TEST_DIRNAME}/test_helper"
  WRAP="${BATS_TEST_DIRNAME}/runheadless-host-config.sh"
  export RUNHEADLESS_DRYRUN=1
  export PYTHONPATH="${SETUP_TEST_ROOT:-/checkout}/framework"
  mkdir -p "${BATS_TEST_TMPDIR}/bin"
  cat > "${BATS_TEST_TMPDIR}/bin/ip" <<'SH'
#!/bin/sh
subnet=192.0.2
gateway="${subnet}.1"
source_ip="${subnet}.2"
echo "default via ${gateway} dev eth0 src ${source_ip}"
SH
  chmod +x "${BATS_TEST_TMPDIR}/bin/ip"
  export PATH="${BATS_TEST_TMPDIR}/bin:${PATH}"
  export ISAAC_CONFIG="${BATS_TEST_TMPDIR}/runtime.toml"
  printf '[stream]\npublic_ip="localhost"\n[physics]\nengine="newton"\n' > "${ISAAC_CONFIG}"
}

@test "runheadless: first token is the Kit launcher" {
  assert_file_exists "${WRAP}"
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  [ "$(printf '%s\n' "${lines[0]}")" = "/isaac-sim/runheadless.sh" ]
}

@test "runheadless: ISAAC_CONFIG selects Newton" {
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  setting='--/exts/isaacsim.core.simulation_manager/default_engine='
  [ "$(grep -F -- "${setting}" <<< "${output}")" = "${setting}newton" ]
  [[ $'\n'"${output}"$'\n' == *$'\n--enable\nisaacsim.physics.newton\n'* ]]
  grep -Fxq "[config] read: ${SETUP_TEST_ROOT:-/checkout}/config/config.toml, ${ISAAC_CONFIG}" <<< "${stderr}"
}

check_physics_override() {
  run --separate-stderr "${WRAP}" 'scene file.usd' "$@" --verbose
  [ "$status" -eq 0 ]
  setting='--/exts/isaacsim.core.simulation_manager/default_engine='
  [ "$(grep -F -- "${setting}" <<< "${output}")" = "${setting}physx" ]
  [[ "${output}" != *isaacsim.physics.newton* ]]
  [[ "${output}" != *--config* && "${output}" != *"${override}"* ]]
  [[ "${lines[-2]}" == 'scene file.usd' && "${lines[-1]}" == --verbose ]]
}

@test "runheadless: --config file selects PhysX and forwards only Kit arguments" {
  override="${BATS_TEST_TMPDIR}/my config.toml"
  printf '[physics]\nengine = "physx"\n' > "${override}"
  check_physics_override --config "${override}"
}

@test "runheadless: --config=file selects PhysX and forwards only Kit arguments" {
  override="${BATS_TEST_TMPDIR}/my config.toml"
  printf '[physics]\nengine = "physx"\n' > "${override}"
  check_physics_override "--config=${override}"
}

@test "runheadless: missing explicit override aborts before Kit" {
  missing="${BATS_TEST_TMPDIR}/missing.toml"
  run --separate-stderr "${WRAP}" --config "${missing}"
  [ "$status" -ne 0 ]
  [[ "${stderr}" == *"${missing}"* ]]
  [ -z "${output}" ]
}

@test "runheadless: a Kit-only override inherits the shipped PhysX engine" {
  printf '[kit]\nextra_args = []\n' > "${ISAAC_CONFIG}"
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  grep -Fxq -- '--/exts/isaacsim.core.simulation_manager/default_engine=physx' <<< "${output}"
  [[ "${output}" != *isaacsim.physics.newton* ]]
}

@test "runheadless: invalid configured engine aborts before Kit" {
  printf '[physics]\nengine = "bullet"\n' > "${ISAAC_CONFIG}"
  run --separate-stderr "${WRAP}"
  [ "$status" -ne 0 ]
  [[ "${stderr}" == *physics.engine* ]]
  [ -z "${output}" ]
}

@test "runheadless: always emits -v + quitOnSessionEnded=false" {
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  echo "${output}" | grep -qx -- '-v'
  echo "${output}" | grep -qx -- '--/app/livestream/nvcf/quitOnSessionEnded=false'
}

@test "runheadless: stream TOML configures the Kit endpoint and UI" {
  printf '[stream]\npublic_ip="sim.local"\nui="scene"\nsignal_port=49222\nmedia_port=48111\n' > "${ISAAC_CONFIG}"
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  for arg in publicIp=sim.local signalPort=49222 streamPort=48111; do
    grep -Fxq -- "--/exts/omni.kit.livestream.app/primaryStream/${arg}" <<< "${output}"
  done
  grep -Fxq -- '--/app/window/hideUi=true' <<< "${output}"
  [[ "${output}" != *'transport.server.http/port='* ]]
}

@test "runheadless: forwards extra args after the built kit-args" {
  run --separate-stderr "${WRAP}" /work/scene.usd --extra-flag
  [ "$status" -eq 0 ]
  echo "${output}" | grep -qx -- '/work/scene.usd'
  echo "${output}" | grep -qx -- '--extra-flag'
}

@test "runheadless: configured Kit arguments retain token boundaries" {
  printf '[kit]\nextra_args = ["--/app/name=Two words", "--enable", "company.extension"]\n' > "${ISAAC_CONFIG}"
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  [[ $'\n'"${output}"$'\n' == *$'\n--/app/name=Two words\n--enable\ncompany.extension\n'* ]]
}
