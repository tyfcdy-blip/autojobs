#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
export PYTHONIOENCODING=utf-8
if ! command -v python3 >/dev/null 2>&1 || ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,6) else 2)'; then
  printf '%s\n' '升级引导需要Python3.6或以上；不安装或替换系统Python。' >&2
  exit 2
fi
exec python3 -B upgrade_server.py "$@"
