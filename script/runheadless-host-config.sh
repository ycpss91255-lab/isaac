#!/usr/bin/env bash
# runheadless-host-config.sh -- build the full Isaac Sim livestream
# invocation from container env + per-host config, then exec the Kit
# launcher.
#
# This is the single place that constructs the livestream Kit args.
# Before base #465/#440 the same args were duplicated in the retired
# host-side run_instance.sh; they now live only here and the per-instance
# values arrive as container env (compose overlay) + /etc/host.yaml.
#
#   ports          ISAAC_SIGNAL_PORT -> --/app/livestream/port
#                  ISAAC_MEDIA_PORT  -> --/app/livestream/fixedHostPort
#                  ISAAC_API_PORT    -> --/exts/omni.services.transport.server.http/port
#                  Each is omitted when unset, so Kit falls back to its
#                  own default (default-instance case). Unset keys are
#                  filled in from /etc/isaac/livestream-ports.env, the file
#                  the post-run hook writes from config/host.yaml (#231):
#                  the stream container is already idle when that hook
#                  fires and Kit is launched later by a separate `exec`,
#                  so the ports arrive as a file rather than container env.
#                  Reading it here rather than in each caller (#234) keeps
#                  CI, the documented `just docker exec -t stream
#                  /usr/local/bin/runheadless-host-config.sh` path, and any
#                  future launcher identical, with one owner of the port
#                  resolution. Caller env wins, so an explicit `-e` still
#                  overrides host.yaml; an absent file is a no-op.
#   stream picture ISAAC_STREAM_UI from env or the same file selects whether
#                  the Kit window shows the scene alone or the full interface.
#   public address network.public_ip from /etc/host.yaml (mounted by the
#                  post-run hook) sets this Kit argument when nonempty:
#                  --/exts/omni.kit.livestream.app/primaryStream/publicIp=<ip>
#                  This replaces /app/livestream/publicEndpointAddress.
#                  If network.public_ip is absent or empty, the launcher omits
#                  the argument and Isaac advertises its container IP for
#                  localhost-only WebRTC sessions.
#
# Lives in /usr/local/bin/ (COPY'd by the Dockerfile devel stage).
#
# Test seams (production defaults unchanged):
#   HOST_YAML_LIB         shared parser path (default /usr/local/lib/host_yaml.sh)
#   HOST_YAML_FILE        per-host config path (default /etc/host.yaml)
#   ISAAC_PORTS_ENV_FILE  livestream port env file (default
#                         /etc/isaac/livestream-ports.env)
#   RUNHEADLESS_DRYRUN=1  print the resolved command line instead of exec
set -euo pipefail

# Shared, validated parser (strips inline comments, rejects garbage) so
# this container-side wrapper and the host-side hook never drift (#104).
# COPY'd next to runheadless by the Dockerfile devel stage.
# shellcheck source=host_yaml.sh
. "${HOST_YAML_LIB:-/usr/local/lib/host_yaml.sh}"

PUBLIC_IP="$(resolve_public_ip "${HOST_YAML_FILE:-/etc/host.yaml}")" || exit 1

# Read only the supported settings. An explicitly empty picture selects scene.
ports_env_file="${ISAAC_PORTS_ENV_FILE:-/etc/isaac/livestream-ports.env}"
if [ -f "${ports_env_file}" ]; then
  while IFS= read -r line || [ -n "${line}" ]; do
    line="${line%$'\r'}"
    key="${line%%=*}"
    case "${line}" in
      ISAAC_STREAM_UI=*|ISAAC_PHYSICS_ENGINE=*) [[ -v ${key} ]] && continue ;;
      ISAAC_SIGNAL_PORT=*|ISAAC_MEDIA_PORT=*|ISAAC_API_PORT=*) [[ -n "${!key:-}" ]] && continue ;;
      *) continue ;;
    esac
    export "${key}=${line#*=}"
  done < "${ports_env_file}"
fi

kit_args=(
  -v
  --/app/livestream/nvcf/quitOnSessionEnded=false
)

# runheadless.sh launches Kit directly, bypassing Python's SimulationApp config.
physics_engine="${ISAAC_PHYSICS_ENGINE:-physx}"
case "${physics_engine}" in
  physx) ;;
  newton) kit_args+=(--enable isaacsim.physics.newton) ;;
  *)
    printf 'ERROR: invalid ISAAC_PHYSICS_ENGINE %s (expected physx, newton).\n' "'${physics_engine}'" >&2
    exit 1 ;;
esac
kit_args+=("--/exts/isaacsim.core.simulation_manager/default_engine=${physics_engine}")

case "${ISAAC_STREAM_UI:-}" in
  ''|scene) kit_args+=(--/app/window/hideUi=true) ;;
  ui) kit_args+=(--/app/window/hideUi=false) ;;
  *)
    printf 'ERROR: invalid ISAAC_STREAM_UI %s (expected scene, ui).\n' "'${ISAAC_STREAM_UI}'" >&2
    exit 1 ;;
esac

if [ -n "${ISAAC_SIGNAL_PORT:-}" ]; then
  kit_args+=("--/app/livestream/port=${ISAAC_SIGNAL_PORT}")
fi
if [ -n "${ISAAC_MEDIA_PORT:-}" ]; then
  kit_args+=("--/app/livestream/fixedHostPort=${ISAAC_MEDIA_PORT}")
fi
if [ -n "${ISAAC_API_PORT:-}" ]; then
  kit_args+=("--/exts/omni.services.transport.server.http/port=${ISAAC_API_PORT}")
fi
if [ -n "${PUBLIC_IP}" ]; then
  kit_args+=("--/exts/omni.kit.livestream.app/primaryStream/publicIp=${PUBLIC_IP}")
fi

if [ "${RUNHEADLESS_DRYRUN:-0}" = "1" ]; then
  printf '%s\n' "/isaac-sim/runheadless.sh" "${kit_args[@]}" "$@"
  exit 0
fi

exec /isaac-sim/runheadless.sh "${kit_args[@]}" "$@"
