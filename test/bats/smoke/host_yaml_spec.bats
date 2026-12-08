#!/usr/bin/env bats
# bats file_tags=stream

bats_require_minimum_version 1.5.0

setup() {
  load "${BATS_TEST_DIRNAME}/test_helper"
  # shellcheck source=/dev/null
  source "${BATS_TEST_DIRNAME}/host_yaml.sh"
  YAML="$(mktemp)"
}

teardown() {
  rm -f "${YAML}"
}

@test "host_yaml: clean quoted value" {
  printf 'network:\n  public_ip: "127.0.0.1"\n' > "${YAML}"
  run --separate-stderr resolve_public_ip "${YAML}"
  [ "$status" -eq 0 ]
  [ "${output}" = "127.0.0.1" ]
}

@test "host_yaml: strips a trailing inline comment (#104)" {
  for suffix in '  # host IP' '# host IP'; do
    printf 'network:\n  public_ip: "127.0.0.1"%s\n' "${suffix}" > "${YAML}"
    run --separate-stderr resolve_public_ip "${YAML}"
    [ "$status" -eq 0 ]
    [ "${output}" = "127.0.0.1" ]
  done
}

@test "host_yaml: trims whitespace on an unquoted value" {
  printf 'network:\n  public_ip:   127.0.0.1   \n' > "${YAML}"
  run --separate-stderr resolve_public_ip "${YAML}"
  [ "${output}" = "127.0.0.1" ]
}

@test "host_yaml: accepts a hostname" {
  printf "network:\n  public_ip: 'stream.example'\n" > "${YAML}"
  run --separate-stderr resolve_public_ip "${YAML}"
  [ "$status" -eq 0 ]
  [ "${output}" = "stream.example" ]
}

@test "host_yaml: absent file -> empty, rc 0" {
  run --separate-stderr resolve_public_ip "/no/such/host.yaml"
  [ "$status" -eq 0 ]
  [ -z "${output}" ]
}

@test "host_yaml: key absent -> empty, no warning" {
  printf 'other:\n  public_ip: ""\nnetwork:\n  other: 1\n' > "${YAML}"
  run --separate-stderr resolve_public_ip "${YAML}"
  [ "$status" -eq 0 ]
  [ -z "${output}" ]
  [ -z "${stderr}" ]
}

@test "host_yaml: key present but empty -> empty value + warning (#104)" {
  printf 'network:\n  public_ip: ""\n' > "${YAML}"
  run --separate-stderr resolve_public_ip "${YAML}"
  [ "$status" -eq 0 ]
  [ -z "${output}" ]
  [[ "${stderr}" == *WARN* ]]
}

@test "host_yaml: invalid value (metacharacters) -> rc 1 + error (#104)" {
  printf 'network:\n  public_ip: "a;rm -rf /"\n' > "${YAML}"
  run --separate-stderr resolve_public_ip "${YAML}"
  [ "$status" -eq 1 ]
  [[ "${stderr}" == *ERROR* ]]
}


@test "host_yaml: resolve_port reads a numeric livestream port" {
  cat > "${YAML}" <<'YAML'
other:
  signal: 1000
  public_ip: first.example
network:
  public_ip: "right.example"
livestream:
  signal: 2000
  ports:
    signal: 49200
YAML
  run --separate-stderr resolve_port "${YAML}" signal
  [ "$status" -eq 0 ]
  [ "${output}" = "49200" ]
  run --separate-stderr resolve_public_ip "${YAML}"
  [ "$status" -eq 0 ]
  [ "${output}" = "right.example" ]
}

@test "host_yaml: resolve_port resolves each of signal/media/serve/api" {
  printf 'livestream:\n  ports:\n    signal: 49200\n    media: 47998\n    serve: 5273\n    api: 8111\n' \
    > "${YAML}"
  run --separate-stderr resolve_port "${YAML}" media
  [ "${output}" = "47998" ]
  run --separate-stderr resolve_port "${YAML}" serve
  [ "${output}" = "5273" ]
  run --separate-stderr resolve_port "${YAML}" api
  [ "${output}" = "8111" ]
}

@test "host_yaml: resolve_port strips a trailing inline comment" {
  printf 'livestream:\n  ports:\n    signal: 49200  # override\n' > "${YAML}"
  run --separate-stderr resolve_port "${YAML}" signal
  [ "${output}" = "49200" ]
}

@test "host_yaml: resolve_port absent key -> empty, rc 0, no warning" {
  printf 'network:\n  public_ip: "127.0.0.1"\n' > "${YAML}"
  run --separate-stderr resolve_port "${YAML}" signal
  [ "$status" -eq 0 ]
  [ -z "${output}" ]
  [ -z "${stderr}" ]
}

@test "host_yaml: resolve_port present-but-empty -> empty, rc 0 (omit => default)" {
  printf 'livestream:\n  ports:\n    media:\n' > "${YAML}"
  run --separate-stderr resolve_port "${YAML}" media
  [ "$status" -eq 0 ]
  [ -z "${output}" ]
}

@test "host_yaml: resolve_port absent file -> empty, rc 0" {
  run --separate-stderr resolve_port "/no/such/host.yaml" signal
  [ "$status" -eq 0 ]
  [ -z "${output}" ]
}

@test "host_yaml: resolve_port non-numeric -> rc 1 + error" {
  printf 'livestream:\n  ports:\n    signal: abc\n' > "${YAML}"
  run --separate-stderr resolve_port "${YAML}" signal
  [ "$status" -eq 1 ]
  [[ "${stderr}" == *ERROR* ]]
}

@test "host_yaml: resolve_port out-of-range -> rc 1 + error" {
  for port in 1234567890123456789012345 00080 0 65536 99999; do
    printf 'livestream:\n  ports:\n    signal: %s\n' "${port}" > "${YAML}"
    run --separate-stderr resolve_port "${YAML}" signal
    [ "$status" -eq 1 ]
    [[ "${stderr}" == *"invalid signal port"* ]]
    [[ "${stderr}" != *"integer expression expected"* ]]
  done
  for port in 1 65535; do
    printf 'livestream:\n  ports:\n    signal: %s\n' "${port}" > "${YAML}"
    run --separate-stderr resolve_port "${YAML}" signal
    [ "$status" -eq 0 ]
    [ "${output}" = "${port}" ]
  done
}

@test "host_yaml: resolve_stream_ui accepts scene and ui" {
  for mode in scene ui; do
    printf 'livestream:\n  ui: "%s"  # streamed picture\n' "${mode}" > "${YAML}"
    run --separate-stderr resolve_stream_ui "${YAML}"
    [ "$status" -eq 0 ]
    [ "${output}" = "${mode}" ]
  done
}

@test "host_yaml: resolve_stream_ui returns empty for a missing file" {
  run --separate-stderr resolve_stream_ui "${BATS_TEST_TMPDIR}/missing.yaml"
  [ "$status" -eq 0 ]
  [ -z "${output}" ]
}

@test "host_yaml: resolve_stream_ui ignores ui outside livestream" {
  printf 'network:\n  ui: ui\nlivestream:\n  ports:\n    signal: 49200\n' > "${YAML}"
  run --separate-stderr resolve_stream_ui "${YAML}"
  [ "$status" -eq 0 ]
  [ -z "${output}" ]
}

@test "host_yaml: resolve_stream_ui returns empty for a blank value" {
  printf 'livestream:\n  ui:  # use the default\n' > "${YAML}"
  run --separate-stderr resolve_stream_ui "${YAML}"
  [ "$status" -eq 0 ]
  [ -z "${output}" ]
}

@test "host_yaml: resolve_stream_ui rejects unknown values and lists both modes" {
  printf 'livestream:\n  ui: panels\n' > "${YAML}"
  run --separate-stderr resolve_stream_ui "${YAML}"
  [ "$status" -eq 1 ]
  [ -z "${output}" ]
  [[ "${stderr}" == *ERROR* ]]
  grep -qw scene <<< "${stderr}"
  grep -qw ui <<< "${stderr}"
}

@test "host_yaml: resolves both top-level physics engines" {
  for engine in physx newton; do
    printf 'livestream:\n  ui: scene\nphysics_engine: "%s"  # Kit backend\n' "${engine}" > "${YAML}"
    run --separate-stderr resolve_physics_engine "${YAML}"
    [ "$status" -eq 0 ]
    [ "${output}" = "${engine}" ]
  done
}

@test "host_yaml: missing or blank top-level physics engine resolves to empty" {
  run --separate-stderr resolve_physics_engine "${BATS_TEST_TMPDIR}/missing.yaml"
  [ "$status" -eq 0 ]
  [ -z "${output}" ]
  for config in 'livestream:\n  physics_engine: newton' 'physics_engine:  # default'; do
    printf '%b\n' "${config}" > "${YAML}"
    run --separate-stderr resolve_physics_engine "${YAML}"
    [ "$status" -eq 0 ]
    [ -z "${output}" ]
  done
}

@test "host_yaml: invalid physics engine returns rc 1 and names both choices" {
  printf 'physics_engine: bullet\n' > "${YAML}"
  run --separate-stderr resolve_physics_engine "${YAML}"
  [ "$status" -eq 1 ]
  grep -qw physx <<< "${stderr}"
  grep -qw newton <<< "${stderr}"
}
