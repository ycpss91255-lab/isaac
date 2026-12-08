#!/usr/bin/env bats
# bats file_tags=core

bats_require_minimum_version 1.5.0

setup() {
  case "${BATS_TEST_DIRNAME%/}" in
    smoke_test|*/smoke_test) cd /lint ;;
    *) cd "${BATS_TEST_DIRNAME}/../../.." ;;
  esac
  local file
  for file in CONTRIBUTING.md .github/pull_request_template.md; do
    [[ -f "${file}" ]] || { echo "Missing required file: ${PWD}/${file}" >&2; return 1; }
  done
}

@test "PR template has an unchecked GUI screenshot item" {
  local template=.github/pull_request_template.md
  grep -E '^[[:blank:]]*- \[ \][[:blank:]]+' "${template}" |
    grep -i 'GUI' | grep -Ei '截圖|screenshot'
}

@test "contributor guide requires visual evidence for GUI PRs" {
  # Keep wrapped Markdown together so an unrelated screenshot elsewhere
  # in the guide cannot satisfy the GUI review rule.
  awk -v RS='' '{ gsub(/\n/, " "); print }' CONTRIBUTING.md |
    grep -i 'GUI' | grep -Ei '截圖|screenshot' |
    grep -Ei 'PR|pull request|merge|合併' |
    grep -Ei 'must|requir|before merg|必須|須|需|才能|合併前'
  grep -Ei '指令|命令|command' CONTRIBUTING.md
  grep -Ei 'Isaac Sim' CONTRIBUTING.md
  grep -Ei '場景|scene' CONTRIBUTING.md
}

@test "contributor guide points to the GUI runtime command and its instructions" {
  grep -F './script/ci/gui_runtime.sh' CONTRIBUTING.md
  grep -F '(doc/test/TEST.md#gui-runtime-428)' CONTRIBUTING.md
}

@test "GUI evidence instructions request GPU and driver details and omit personal identifiers" {
  local file
  for file in CONTRIBUTING.md .github/pull_request_template.md; do
    grep -Fi 'GPU' "${file}"
    grep -Ei '驅動|driver' "${file}"
  done
  run grep -Ei '/home/[a-z_][a-z0-9_-]*|[[:alnum:]_.%+-]+@[[:alnum:].-]+\.[[:alpha:]]{2,}' CONTRIBUTING.md .github/pull_request_template.md
  [ "${status}" -eq 1 ]
}
