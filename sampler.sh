#!/usr/bin/env bash
# usage: sampler.sh OUT_DIR   (runs until killed). Writes compute.csv and total.csv, 1 Hz.
out=$1; mkdir -p "$out"
echo "ts,pid,used_mib,container,project" > "$out/compute.csv"
echo "ts,total_used_mib" > "$out/total.csv"
declare -A cmap
resolve() { # pid -> "name,project"
  local pid=$1 cid
  cid=$(grep -oE '[0-9a-f]{64}' /proc/$pid/cgroup 2>/dev/null | head -1)
  if [[ -z $cid ]]; then echo "host,"; return; fi
  if [[ -z ${cmap[$cid]:-} ]]; then
    cmap[$cid]=$(docker inspect -f '{{.Name}},{{index .Config.Labels "com.docker.compose.project"}}' "$cid" 2>/dev/null | sed 's|^/||')
    [[ -n ${cmap[$cid]} ]] || cmap[$cid]="gone-${cid:0:12},"
  fi
  echo "${cmap[$cid]}"
}
while :; do
  ts=$(date +%s)
  echo "$ts,$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1 | tr -d ' ')" >> "$out/total.csv"
  nvidia-smi --query-compute-apps=pid,used_memory --format=csv,noheader,nounits 2>/dev/null | while IFS=', ' read -r pid mem; do
    [[ -n $pid ]] || continue
    echo "$ts,$pid,$mem,$(resolve "$pid")"
  done >> "$out/compute.csv"
  sleep 1
done
