#!/usr/bin/env bash
set -euo pipefail

# shellcheck source=host_yaml.sh
. "${HOST_YAML_LIB:-/usr/local/lib/host_yaml.sh}"

PUBLIC_IP="$(resolve_public_ip "${HOST_YAML_FILE:-/etc/host.yaml}")" || exit 1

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
  kit_args+=("--/exts/omni.kit.livestream.app/primaryStream/signalPort=${ISAAC_SIGNAL_PORT}")
fi
if [ -n "${ISAAC_MEDIA_PORT:-}" ]; then
  kit_args+=("--/exts/omni.kit.livestream.app/primaryStream/streamPort=${ISAAC_MEDIA_PORT}")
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
