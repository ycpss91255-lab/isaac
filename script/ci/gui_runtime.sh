#!/usr/bin/env bash
# Run the GUI functional test with a private X server and disposable Kit state.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
run_id="cc-gui-${GITHUB_RUN_ID:-local}-${GITHUB_RUN_ATTEMPT:-$$}"
cleanup_images() {
  docker rmi "${run_id}:test" "${run_id}:gui" || true
}
trap cleanup_images EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

docker build --target gui --tag "${run_id}:gui" .
docker build --build-arg "GUI_IMAGE=${run_id}:gui" --tag "${run_id}:test" \
  test/gui

docker run --rm --init --name "${run_id}" --gpus all --shm-size=2g \
  --label "com.docker.compose.project=${run_id}" \
  --tmpfs /isaac-sim/kit/logs:mode=1777 --tmpfs /var/cache/hub:mode=1777 \
  -e ACCEPT_EULA=Y -e PRIVACY_CONSENT=Y -e NVIDIA_DRIVER_CAPABILITIES=all \
  -e GUI_TEST_MENU -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/tests \
  -v "${PWD}/test:/tests:ro" --entrypoint xvfb-run "${run_id}:test" \
  -a -s '-screen 0 1920x1080x24 +extension GLX +render -noreset' \
  /usr/bin/python3 -m pytest -p group_markers -p no:cacheprovider -m gui -qs \
  /tests/gui/test_gui_runtime.py
