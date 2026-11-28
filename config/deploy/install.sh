#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if ! command -v python3 >/dev/null 2>&1; then
  printf '%s\n' '需要服务器安装 Python 3.9 或以上版本；仅使用标准库，无需 pip。当前未执行任何部署操作。' >&2
  exit 2
fi
if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,9) else 2)'; then
  printf '%s\n' '当前 Python 版本低于3.9，未执行部署操作。' >&2
  exit 2
fi
exec python3 -B install_server.py "$@"
