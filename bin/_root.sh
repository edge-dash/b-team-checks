#!/usr/bin/env bash
# Resolve repo root (directory containing config/repos.json)
_script_dir() {
  cd "$(dirname "${BASH_SOURCE[1]}")" && pwd
}
bteam_root() {
  local d
  d="$(_script_dir)"
  if [[ -f "${d}/config/repos.json" ]]; then
    echo "$d"
    return 0
  fi
  if [[ -f "${d}/../config/repos.json" ]]; then
    cd "${d}/.." && pwd
    return 0
  fi
  echo "b-team-checks root not found (config/repos.json)" >&2
  return 1
}