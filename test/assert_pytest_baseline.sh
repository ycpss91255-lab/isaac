#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BASELINE_FILE="${REPO_ROOT}/test/pytest-baseline.txt"
PY_IMAGE="${PY_IMAGE:-python:3.12}"

ALL_GROUPS="core gui stream headless docs"
MODE="hosted"
GROUP=""
BADGE_VERSION=""
while (( $# > 0 )); do
  case "$1" in
    --gpu) MODE="gpu" ;;
    --coverage-badge)
      if [[ -z "${2:-}" || "$2" == -* ]]; then
        echo "error: --coverage-badge needs a release version" >&2
        exit 2
      fi
      BADGE_VERSION="$2"
      shift
      ;;
    --group)
      if [[ -z "${2:-}" ]]; then
        echo "error: --group needs a value (one of: ${ALL_GROUPS})" >&2
        exit 2
      fi
      GROUP="$2"
      shift
      ;;
    *)
      echo "usage: $0 [--gpu | --group <${ALL_GROUPS// /|}> | --coverage-badge VERSION]" >&2
      exit 2
      ;;
  esac
  shift
done
case "${HOSTED_COVERAGE:-}" in
  "") ;;
  off)
    if [[ -z "${GROUP}" ]]; then
      echo "error: HOSTED_COVERAGE=off is only for --group probe runs" >&2
      exit 2
    fi
    ;;
  *)
    echo "error: HOSTED_COVERAGE must be empty or off" >&2
    exit 2
    ;;
esac
if [[ -n "${BADGE_VERSION}" && ( -n "${GROUP}" || "${MODE}" == "gpu" ) ]]; then
  echo "error: --coverage-badge requires the full hosted suite" >&2
  exit 2
fi
if [[ -n "${GROUP}" ]]; then
  if [[ "${MODE}" == "gpu" ]]; then
    echo "error: --group cannot be combined with --gpu" >&2
    exit 2
  fi
  if [[ " ${ALL_GROUPS} " != *" ${GROUP} "* ]]; then
    echo "error: unknown group '${GROUP}' (one of: ${ALL_GROUPS})" >&2
    exit 2
  fi
fi

if [[ ! -f "${BASELINE_FILE}" ]]; then
  echo "error: baseline file not found: ${BASELINE_FILE}" >&2
  exit 1
fi

_baseline_val() {
  local key="$1"
  grep -E "^[[:space:]]*${key}[[:space:]]*=" "${BASELINE_FILE}" \
    | head -1 | sed -E 's/.*=[[:space:]]*([0-9]+).*/\1/'
}

if [[ "${MODE}" == "gpu" ]]; then
  mark_expr="${GPU_PYTEST_MARK_EXPR:-}"
  mark_args=()
  if [[ -n "${mark_expr}" ]]; then
    mark_args=(-m "${mark_expr}")
  fi
  case "${mark_expr}" in
    "")   baseline_keys=(GPU_INTEGRATION_BASELINE GPU_PERF_BASELINE) ;;
    perf) baseline_keys=(GPU_PERF_BASELINE) ;;
    *)    baseline_keys=(GPU_INTEGRATION_BASELINE) ;;
  esac
  gpu_baseline=0
  for key in "${baseline_keys[@]}"; do
    floor="$(_baseline_val "${key}" || true)"
    if [[ -z "${floor}" ]]; then
      echo "error: ${key} not found in ${BASELINE_FILE}" >&2
      exit 1
    fi
    gpu_baseline=$((gpu_baseline + floor))
  done
  echo "gpu-integration baseline = ${gpu_baseline}"

  GPU_PYTEST="${GPU_PYTEST_PATH:-test/integration/}"
  GPU_JUNIT="${GPU_JUNIT_PATH:-test/.gpu-pytest-report.xml}"
  if [[ "${GPU_JUNIT}" == /* ]]; then
    echo "error: GPU_JUNIT_PATH must be relative to the repository root" >&2
    exit 2
  fi
  GPU_REPORT="${REPO_ROOT}/${GPU_JUNIT}"
  rm -f "${GPU_REPORT}"
  env_file="${REPO_ROOT}/.env.generated"
  if [[ -f "${env_file}" ]] && project_line="$(grep -m1 '^PROJECT_NAME=' "${env_file}")"; then
    original_project="${project_line#PROJECT_NAME=}"
    baseline_project="${BASELINE_PROJECT:-${original_project:-isaac}-baseline}"
    set_project_name() {
      local replacement
      replacement="$(printf '%s' "$1" | sed 's/[\\&|]/\\&/g')"
      sed -i "s|^PROJECT_NAME=.*|PROJECT_NAME=${replacement}|" "${env_file}"
    }
    trap 'set_project_name "${original_project}"' EXIT
    set_project_name "${baseline_project}"
  fi
  "${REPO_ROOT}/script/run.sh" -t test -- \
    env PYTHONDONTWRITEBYTECODE=1 PYTHONPYCACHEPREFIX=/tmp/gpu-pycache \
    /isaac-sim/python.sh -m pytest \
    "${GPU_PYTEST}" "${mark_args[@]}" \
    -p no:cacheprovider \
    --junitxml="${GPU_JUNIT}"

  if [[ ! -f "${GPU_REPORT}" ]]; then
    echo "error: GPU pytest produced no JUnit report (${GPU_REPORT}); " \
      "GPU job did not run -- not green" >&2
    exit 1
  fi

  read -r total failures errors skipped < <(
    python3 - "${GPU_REPORT}" <<'PY'
import sys
import xml.etree.ElementTree as ET

root = ET.parse(sys.argv[1]).getroot()
suites = list(root.iter("testsuite"))

def total(field):
    counts = {}
    for suite in reversed(suites):
        nested = sum(counts.pop(child, 0) for child in suite.iterfind(".//testsuite"))
        counts[suite] = max(int(suite.get(field, 0)), nested)
    return sum(counts.values())

print(*(total(field) for field in ("tests", "failures", "errors", "skipped")))
PY
  )
  passed=$(( total - failures - errors - skipped ))
  echo "in-container gpu-integration: collected=${total} passed=${passed} " \
    "skipped=${skipped} failures=${failures} errors=${errors}"

  if (( failures > 0 || errors > 0 )); then
    echo "error: GPU integration suite has failures/errors -- not green" >&2
    exit 1
  fi
  if (( passed < 1 )); then
    echo "error: GPU integration suite ran 0 passing tests (all skipped/" \
      "collected-only) -- a skipped GPU job does NOT count as green" >&2
    exit 1
  fi
  if (( total < gpu_baseline )); then
    echo "error: gpu-integration collected ${total} < baseline " \
      "${gpu_baseline} (ratchet violation)" >&2
    exit 1
  fi

  echo "OK: gpu-integration ${total} >= ${gpu_baseline}, ${passed} passed"
  exit 0
fi

baseline="$(_baseline_val HOSTED_UNIT_BASELINE)"
if [[ -z "${baseline}" ]]; then
  echo "error: HOSTED_UNIT_BASELINE not found in ${BASELINE_FILE}" >&2
  exit 1
fi
echo "hosted-unit baseline = ${baseline}"

RUN_AS="$(id -u):$(id -g)"
PYTEST_SELECT=""
PYTEST_COV="--cov=isaac_devkit --cov=/w/script/ci --cov-report=term-missing --cov-fail-under=80"
if [[ -n "${GROUP}" ]]; then
  PYTEST_SELECT="-m ${GROUP}"
  if [[ "${GROUP}" != "core" || "${HOSTED_COVERAGE:-}" == "off" ]]; then
    PYTEST_COV=""
  fi
fi
badge_env=()
if [[ -n "${BADGE_VERSION}" ]]; then
  badge_env=(-e COVERAGE_FILE=/tmp/.coverage)
  mkdir -p "${REPO_ROOT}/coverage"
  badge_dir="$(mktemp -d "${REPO_ROOT}/coverage/badge.XXXXXXXX")"
  trap 'rm -f -- "${badge_dir}/report.json" "${badge_dir}/coverage.svg"; rmdir -- "${badge_dir}"' EXIT
  PYTEST_COV+=" --cov-report=json:/w/coverage/${badge_dir##*/}/report.json"
fi
git_mount_args=()
if [[ -e "${REPO_ROOT}/.git" ]]; then
  mount_output="$("${REPO_ROOT}/script/ci/git_common_mount.sh" "${REPO_ROOT}")"
  if [[ -n "${mount_output}" ]]; then
    git_mount_args=("${mount_output%% *}" "${mount_output#* }")
  fi
fi
docker run --rm --user "${RUN_AS}" -e HOME=/tmp -e FORBIDDEN_NAMES -e GROUP="${GROUP}" \
  "${badge_env[@]}" "${git_mount_args[@]}" -v "${REPO_ROOT}":/w -w /w "${PY_IMAGE}" sh -c \
  'set -eu
  just_version="$(/w/.base/dist/script/base/just-version.sh)"
  pip install --quiet --user pyyaml pytest pytest-cov numpy usd-core "rust-just==${just_version}"
  export PATH="$HOME/.local/bin:$PATH"
  cd framework
  case "${GROUP}" in
    core|headless) set -- --junitxml=/tmp/hosted-junit.xml -rA ;;
  esac
  rc=0
  python -m pytest ../test/unit/pytest/ '"${PYTEST_SELECT}"' \
    -p no:cacheprovider "$@" '"${PYTEST_COV}"' || rc=$?
  if [ "$#" -gt 0 ]; then
    python - <<"PY"
import os
import sys
import xml.etree.ElementTree as ET

report = ET.parse("/tmp/hosted-junit.xml")
if any(int(suite.attrib["skipped"]) > 0 for suite in report.iter("testsuite")):
    sys.exit(os.environ["GROUP"] + " group has skipped tests (a skipped test is not a pass)")
PY
  fi
  [ "${rc}" -eq 0 ] || { [ -n "${GROUP}" ] && [ "${rc}" -eq 5 ]; } || exit "${rc}"
'

GROUPS_LIST="${GROUP:-${ALL_GROUPS}}"
counts="$(
  docker run --rm --user "${RUN_AS}" -e HOME=/tmp -e FORBIDDEN_NAMES \
    "${git_mount_args[@]}" -v "${REPO_ROOT}":/w -w /w "${PY_IMAGE}" sh -c \
    'set -eu
    pip install --quiet --user pyyaml pytest numpy usd-core >/dev/null
    total="$(python -m pytest test/unit/pytest/ --collect-only -q -p no:cacheprovider \
      2>/dev/null | grep -c "::" || true)"
    echo "total ${total}"
    for g in '"${GROUPS_LIST}"'; do
      n="$(python -m pytest test/unit/pytest/ --collect-only -q -m "${g}" \
        -p no:cacheprovider 2>/dev/null | grep -c "::" || true)"
      echo "${g} ${n}"
    done
  '
)"
collected="$(awk '$1 == "total" {print $2}' <<<"${counts}")"
echo "hosted-unit collected = ${collected}"

if [[ -z "${GROUP}" ]] && (( collected < baseline )); then
  echo "error: hosted-unit collected ${collected} < baseline ${baseline}" \
    "(ratchet violation)" >&2
  exit 1
fi

group_sum=0
for g in ${GROUPS_LIST}; do
  key="HOSTED_UNIT_BASELINE_${g^^}"
  floor="$(_baseline_val "${key}")"
  if [[ -z "${floor}" ]]; then
    echo "error: ${key} not found in ${BASELINE_FILE}" >&2
    exit 1
  fi
  n="$(awk -v g="${g}" '$1 == g {print $2}' <<<"${counts}")"
  echo "hosted-unit group ${g}: collected ${n} >= floor ${floor}"
  if (( n < floor )); then
    echo "error: group ${g} collected ${n} < baseline ${floor}" \
      "(ratchet violation)" >&2
    exit 1
  fi
  group_sum=$(( group_sum + n ))
done
if [[ -n "${GROUP}" ]]; then
  echo "OK: hosted-unit group ${GROUP} >= its floor, all green"
  exit 0
fi
if (( group_sum != collected )); then
  echo "error: groups sum to ${group_sum} but ${collected} tests collected;" \
    "some test has no group (set pytestmark = pytest.mark.<group>)" >&2
  exit 1
fi
if [[ -n "${BADGE_VERSION}" ]]; then
  python3 "${REPO_ROOT}/script/ci/coverage_badge.py" "${badge_dir}/report.json" \
    "${BADGE_VERSION}" "${badge_dir}/coverage.svg"
  mkdir -p "${REPO_ROOT}/doc/badge"
  mv -f -- "${badge_dir}/coverage.svg" "${REPO_ROOT}/doc/badge/coverage.svg"
fi
echo "OK: hosted-unit ${collected} >= baseline ${baseline}, every group >= its floor, all green, coverage >= 80%"
