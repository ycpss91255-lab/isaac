#!/usr/bin/env bats
# bats file_tags=stream
#
# Unit guard for script/runheadless-host-config.sh -- the single place
# that builds the Isaac Sim livestream Kit invocation (base #465/#440;
# replaces the kit_args that lived in the retired run_instance.sh).
#
# Exercised through RUNHEADLESS_DRYRUN=1, which prints the resolved
# command line instead of exec'ing the (absent) Kit launcher. The
# shared parser + per-host config are redirected via HOST_YAML_LIB /
# HOST_YAML_FILE so the script runs outside the container; the livestream
# port env file the post-run hook copies in (#231) via ISAAC_PORTS_ENV_FILE.
#
# Baked into /smoke_test/ next to host_yaml.sh by the devel-test stage.

bats_require_minimum_version 1.5.0

setup() {
  load "${BATS_TEST_DIRNAME}/test_helper"
  WRAP="${BATS_TEST_DIRNAME}/runheadless-host-config.sh"
  export HOST_YAML_LIB="${BATS_TEST_DIRNAME}/host_yaml.sh"
  export RUNHEADLESS_DRYRUN=1
  export HOST_YAML_FILE="/no/such/host.yaml"   # default: no public_ip
  # Default-instance case: no port env set, no port env file.
  unset ISAAC_SIGNAL_PORT ISAAC_MEDIA_PORT ISAAC_API_PORT ISAAC_STREAM_UI
  unset ISAAC_PHYSICS_ENGINE
  export ISAAC_PORTS_ENV_FILE="/no/such/livestream-ports.env"
  YAML="$(mktemp)"
  PORTS_ENV="$(mktemp)"
  rm -f "${PORTS_ENV}"   # created only by the tests that need it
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

@test "runheadless: default physics engine passes only the physx selection" {
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  setting='--/exts/isaacsim.core.simulation_manager/default_engine='
  [ "$(grep -F -- "${setting}" <<< "${output}")" = "${setting}physx" ]
  [[ "${output}" != *isaacsim.physics.newton* ]]
}

@test "runheadless: newton in the handoff selects it and enables its extension" {
  printf 'ISAAC_PHYSICS_ENGINE=newton\n' > "${PORTS_ENV}"
  export ISAAC_PORTS_ENV_FILE="${PORTS_ENV}"
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  setting='--/exts/isaacsim.core.simulation_manager/default_engine='
  [ "$(grep -F -- "${setting}" <<< "${output}")" = "${setting}newton" ]
  # The dry run emits one argv token per line.
  [[ $'\n'"${output}"$'\n' == *$'\n--enable\nisaacsim.physics.newton\n'* ]]
}

@test "runheadless: caller physx overrides newton in the handoff" {
  printf 'ISAAC_PHYSICS_ENGINE=newton\n' > "${PORTS_ENV}"
  export ISAAC_PORTS_ENV_FILE="${PORTS_ENV}" ISAAC_PHYSICS_ENGINE=physx
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  setting='--/exts/isaacsim.core.simulation_manager/default_engine='
  [ "$(grep -F -- "${setting}" <<< "${output}")" = "${setting}physx" ]
  [[ "${output}" != *isaacsim.physics.newton* ]]
}

@test "runheadless: invalid physics engine in handoff or caller aborts startup" {
  export ISAAC_PORTS_ENV_FILE="${PORTS_ENV}"
  printf 'ISAAC_PHYSICS_ENGINE=bullet\n' > "${PORTS_ENV}"
  run --separate-stderr "${WRAP}"
  [ "$status" -ne 0 ]
  grep -qw physx <<< "${stderr}"
  grep -qw newton <<< "${stderr}"

  printf 'ISAAC_PHYSICS_ENGINE=newton\n' > "${PORTS_ENV}"
  ISAAC_PHYSICS_ENGINE=bullet run --separate-stderr "${WRAP}"
  [ "$status" -ne 0 ]
  grep -qw physx <<< "${stderr}"
  grep -qw newton <<< "${stderr}"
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
  echo "${output}" | grep -qx -- '--/app/livestream/port=49200'
  echo "${output}" | grep -qx -- '--/app/livestream/fixedHostPort=48098'
  echo "${output}" | grep -qx -- '--/exts/omni.services.transport.server.http/port=8012'
}

@test "runheadless: no port env -> no port kit-args (default instance)" {
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  ! echo "${output}" | grep -q -- '--/app/livestream/port='
  ! echo "${output}" | grep -q -- '--/app/livestream/fixedHostPort='
  ! echo "${output}" | grep -q -- 'transport.server.http/port='
}

@test "runheadless: ports env file -> livestream port kit-args (#234)" {
  printf 'ISAAC_SIGNAL_PORT=49300\nISAAC_MEDIA_PORT=48099\nISAAC_API_PORT=8013\n' \
    > "${PORTS_ENV}"
  export ISAAC_PORTS_ENV_FILE="${PORTS_ENV}"
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  echo "${output}" | grep -qx -- '--/app/livestream/port=49300'
  echo "${output}" | grep -qx -- '--/app/livestream/fixedHostPort=48099'
  echo "${output}" | grep -qx -- '--/exts/omni.services.transport.server.http/port=8013'
}

@test "runheadless: absent ports env file -> no port kit-args (#234)" {
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  ! echo "${output}" | grep -q -- '--/app/livestream/port='
  ! echo "${output}" | grep -q -- '--/app/livestream/fixedHostPort='
  ! echo "${output}" | grep -q -- 'transport.server.http/port='
}

@test "runheadless: caller env wins over the ports env file (#234)" {
  printf 'ISAAC_SIGNAL_PORT=49300\nISAAC_MEDIA_PORT=48099\nISAAC_API_PORT=8013\n' \
    > "${PORTS_ENV}"
  export ISAAC_PORTS_ENV_FILE="${PORTS_ENV}"
  export ISAAC_SIGNAL_PORT=49400
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  echo "${output}" | grep -qx -- '--/app/livestream/port=49400'
  ! echo "${output}" | grep -q -- '--/app/livestream/port=49300'
  # Keys the caller did not set still come from the file.
  echo "${output}" | grep -qx -- '--/app/livestream/fixedHostPort=48099'
  echo "${output}" | grep -qx -- '--/exts/omni.services.transport.server.http/port=8013'
}

@test "runheadless: ignores unrelated keys in the ports env file (#234)" {
  printf '# generated by the post-run hook\nPATH=/wrong\nISAAC_SIGNAL_PORT=49300\n' \
    > "${PORTS_ENV}"
  export ISAAC_PORTS_ENV_FILE="${PORTS_ENV}"
  run --separate-stderr "${WRAP}"
  [ "$status" -eq 0 ]
  echo "${output}" | grep -qx -- '--/app/livestream/port=49300'
  ! echo "${output}" | grep -q -- 'fixedHostPort='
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
    # Read the environment a child would inherit just as the dry run exits.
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
