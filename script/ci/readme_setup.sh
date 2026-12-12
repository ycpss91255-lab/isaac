#!/usr/bin/env bash
set -euo pipefail

scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
# Run the commands from the README against a checkout without local overrides.
mkdir "$scratch/checkout" "$scratch/wget-path"
git archive HEAD | tar -x -C "$scratch/checkout"
cd "$scratch/checkout"

# The upstream installer prefers curl when both clients are on PATH.
for tool in bash wget mkdir mktemp cut uname tar gzip cp chmod dirname sed rm; do
  ln -s "$(command -v "$tool")" "$scratch/wget-path/$tool"
done

version=$(./.base/dist/script/base/just-version.sh)
for client in curl wget; do
  install=$(sed -n "/^${client} .*https:\/\/just\.systems\/install\.sh/p" README.md)
  [[ -n "$install" ]]
  client_path=$PATH
  if [[ "$client" == wget ]]; then
    client_path="$scratch/wget-path"
  fi
  mkdir "$scratch/$client-home"
  HOME="$scratch/$client-home" PATH="$client_path" bash -e -o pipefail -c "$install"
  [[ "$("$scratch/$client-home/.local/bin/just" --version)" == "just $version" ]]
done

export HOME="$scratch/curl-home"
export PATH="$HOME/.local/bin:$PATH"
just setup slug
just docker setup apply
project=$(./script/checkout_identity.sh slug .)
docker compose --env-file .env.generated --profile headless config --format json |
  jq -e --arg project "$project" '.name == $project and .services.headless.build.target == "headless"'
