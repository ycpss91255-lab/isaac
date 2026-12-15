#!/usr/bin/env bats
# bats file_tags=stream

bats_require_minimum_version 1.5.0

setup() {
  load "${BATS_TEST_DIRNAME}/test_helper"
  WRAP="${BATS_TEST_DIRNAME}/runheadless-host-config.sh"
  export HOST_YAML_LIB="${BATS_TEST_DIRNAME}/host_yaml.sh"
  export RUNHEADLESS_DRYRUN=1
  export HOST_YAML_FILE="/no/such/host.yaml"
  unset ISAAC_SIGNAL_PORT ISAAC_MEDIA_PORT ISAAC_API_PORT ISAAC_STREAM_UI
  export PYTHONPATH="${SETUP_TEST_ROOT:-/checkout}/framework${PYTHONPATH:+:${PYTHONPATH}}"
  export ISAAC_CONFIG="${BATS_TEST_TMPDIR}/runtime.toml"
  printf "[physics]\nengine = 'newton'\n" > "${ISAAC_CONFIG}"
  unset ISAAC_PHYSICS_ENGINE
  export ISAAC_PORTS_ENV_FILE="/no/such/livestream-ports.env"
  YAML="$(mktemp)"
  PORTS_ENV="$(mktemp)"
  rm -f "${PORTS_ENV}"
}

teardown() {
  rm -f "${YAML}" "${PORTS_ENV}"
}

@test "runheadless: first token is the Kit launcher" {
  assert_file_exists "${WRAP}"
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  [ "$(printf '%s\n' "${lines[0]}")" = "/isaac-sim/runheadless.sh" ]
}

@test "runheadless: ISAAC_CONFIG selects Newton despite the legacy handoff" {
  printf 'ISAAC_PHYSICS_ENGINE=physx\n' > "${PORTS_ENV}"
  export ISAAC_PORTS_ENV_FILE="${PORTS_ENV}"
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  setting='--/exts/isaacsim.core.simulation_manager/default_engine='
  [ "$(grep -F -- "${setting}" <<< "${output}")" = "${setting}newton" ]
  [[ $'\n'"${output}"$'\n' == *$'\n--enable\nisaacsim.physics.newton\n'* ]]
  grep -Fxq "[config] read: ${SETUP_TEST_ROOT:-/checkout}/config/isaac/config.toml, ${ISAAC_CONFIG}" <<< "${stderr}"
}

check_physics_override() {
  export ISAAC_PHYSICS_ENGINE=newton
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

@test "runheadless: a Kit-only override inherits the shipped Newton engine" {
  printf '[kit]\nextra_args = []\n' > "${ISAAC_CONFIG}"
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  grep -Fxq -- '--/exts/isaacsim.core.simulation_manager/default_engine=newton' <<< "${output}"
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

@test "runheadless: port env -> livestream port kit-args" {
  export ISAAC_SIGNAL_PORT=49200 ISAAC_MEDIA_PORT=48098 ISAAC_API_PORT=8012
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  grep -Fxq -- '--/exts/omni.kit.livestream.app/primaryStream/signalPort=49200' <<< "${output}"
  grep -Fxq -- '--/exts/omni.kit.livestream.app/primaryStream/streamPort=48098' <<< "${output}"
  grep -Fxq -- '--/exts/omni.services.transport.server.http/port=8012' <<< "${output}"
  [[ "${output}" != *'--/app/livestream/port='* ]]
  [[ "${output}" != *'fixedHostPort'* ]]
}

@test "runheadless: no port env -> no port kit-args (default instance)" {
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  [[ "${output}" != *'--/exts/omni.kit.livestream.app/primaryStream/signalPort='* ]]
  [[ "${output}" != *'--/exts/omni.kit.livestream.app/primaryStream/streamPort='* ]]
  [[ "${output}" != *'transport.server.http/port='* ]]
}

@test "runheadless: ports env file -> livestream port kit-args (#234)" {
  printf 'ISAAC_SIGNAL_PORT=49300\nISAAC_MEDIA_PORT=48099\nISAAC_API_PORT=8013\n' \
    > "${PORTS_ENV}"
  export ISAAC_PORTS_ENV_FILE="${PORTS_ENV}"
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  grep -Fxq -- '--/exts/omni.kit.livestream.app/primaryStream/signalPort=49300' <<< "${output}"
  grep -Fxq -- '--/exts/omni.kit.livestream.app/primaryStream/streamPort=48099' <<< "${output}"
  grep -Fxq -- '--/exts/omni.services.transport.server.http/port=8013' <<< "${output}"
}

@test "runheadless: absent ports env file -> no port kit-args (#234)" {
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  [[ "${output}" != *'--/exts/omni.kit.livestream.app/primaryStream/signalPort='* ]]
  [[ "${output}" != *'--/exts/omni.kit.livestream.app/primaryStream/streamPort='* ]]
  [[ "${output}" != *'transport.server.http/port='* ]]
}

@test "runheadless: caller env wins over the ports env file (#234)" {
  printf 'ISAAC_SIGNAL_PORT=49300\nISAAC_MEDIA_PORT=48099\nISAAC_API_PORT=8013\n' \
    > "${PORTS_ENV}"
  export ISAAC_PORTS_ENV_FILE="${PORTS_ENV}"
  export ISAAC_SIGNAL_PORT=49400
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  grep -Fxq -- '--/exts/omni.kit.livestream.app/primaryStream/signalPort=49400' <<< "${output}"
  [[ "${output}" != *'--/exts/omni.kit.livestream.app/primaryStream/signalPort=49300'* ]]
  grep -Fxq -- '--/exts/omni.kit.livestream.app/primaryStream/streamPort=48099' <<< "${output}"
  grep -Fxq -- '--/exts/omni.services.transport.server.http/port=8013' <<< "${output}"
}

@test "runheadless: ignores unrelated keys in the ports env file (#234)" {
  printf '# generated by the post-run hook\nPATH=/wrong\nISAAC_SIGNAL_PORT=49300\n' \
    > "${PORTS_ENV}"
  export ISAAC_PORTS_ENV_FILE="${PORTS_ENV}"
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  grep -Fxq -- '--/exts/omni.kit.livestream.app/primaryStream/signalPort=49300' <<< "${output}"
  [[ "${output}" != *'/primaryStream/streamPort='* ]]
}

@test "runheadless: default, empty and scene stream picture -> hideUi=true" {
  for mode in unset '' scene; do
    if [ "${mode}" = unset ]; then
      unset ISAAC_STREAM_UI
    else
      export ISAAC_STREAM_UI="${mode}"
    fi
    run --separate-stderr "${WRAP}"
    [ "$status" -eq 0 ]
    grep -qx -- '--/app/window/hideUi=true' <<< "${output}"
    ! grep -qx -- '--/app/window/hideUi=false' <<< "${output}" || return 1
  done
}

@test "runheadless: ui stream picture -> hideUi=false" {
  ISAAC_STREAM_UI=ui run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  grep -qx -- '--/app/window/hideUi=false' <<< "${output}"
  ! grep -qx -- '--/app/window/hideUi=true' <<< "${output}" || return 1
}

@test "runheadless: exports the stream picture from the env file" {
  export ISAAC_PORTS_ENV_FILE="${PORTS_ENV}"
  for mode in scene ui; do
    printf 'ISAAC_STREAM_UI=%s\n' "${mode}" > "${PORTS_ENV}"
    run --separate-stderr bash -c 'trap "printenv ISAAC_STREAM_UI" EXIT; source "$1"' _ "${WRAP}"
    [ "$status" -eq 0 ]
    grep -Fxq "${mode}" <<< "${output}"
  done
}

@test "runheadless: caller stream picture overrides an invalid file value" {
  printf 'ISAAC_STREAM_UI=panels\n' > "${PORTS_ENV}"
  export ISAAC_PORTS_ENV_FILE="${PORTS_ENV}"
  for mode in scene ui ''; do
    ISAAC_STREAM_UI="${mode}" run --separate-stderr "${WRAP}"
    [ "$status" -eq 0 ]
  done
}

@test "runheadless: invalid stream picture in the file aborts startup" {
  printf 'ISAAC_STREAM_UI=panels\n' > "${PORTS_ENV}"
  export ISAAC_PORTS_ENV_FILE="${PORTS_ENV}"
  run --separate-stderr "${WRAP}"
  [ "$status" -ne 0 ]
  grep -qw scene <<< "${stderr}"
  grep -qw ui <<< "${stderr}"
}

@test "runheadless: invalid caller stream picture aborts despite a valid file" {
  printf 'ISAAC_STREAM_UI=scene\n' > "${PORTS_ENV}"
  export ISAAC_PORTS_ENV_FILE="${PORTS_ENV}" ISAAC_STREAM_UI=panels
  run --separate-stderr "${WRAP}"
  [ "$status" -ne 0 ]
  grep -qw scene <<< "${stderr}"
  grep -qw ui <<< "${stderr}"
}

@test "runheadless: host.yaml public_ip -> primaryStream/publicIp" {
  printf 'network:\n  public_ip: "127.0.0.1"\n' > "${YAML}"
  export HOST_YAML_FILE="${YAML}"
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  grep -Fxq -- '--/exts/omni.kit.livestream.app/primaryStream/publicIp=127.0.0.1' <<< "${output}"
}

@test "runheadless: host.yaml public_ip never emits the legacy endpoint setting" {
  printf 'network:\n  public_ip: "127.0.0.1"\n' > "${YAML}"
  export HOST_YAML_FILE="${YAML}"
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  [[ "${output}" != *'/app/livestream/publicEndpointAddress'* ]]
}

@test "runheadless: no host.yaml -> no public endpoint setting" {
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  [[ "${output}" != *'/exts/omni.kit.livestream.app/primaryStream/publicIp'* ]]
  [[ "${output}" != *'/app/livestream/publicEndpointAddress'* ]]
}

@test "runheadless: invalid public_ip -> rc 1 (shared parser rejects)" {
  printf 'network:\n  public_ip: "a;rm -rf /"\n' > "${YAML}"
  export HOST_YAML_FILE="${YAML}"
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 1 ]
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
