#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
# 旧系统 LANG=C 可能使用 ASCII 输出；仅限定本引导进程及其子进程。
export PYTHONIOENCODING=utf-8
if ! command -v python3 >/dev/null 2>&1 || ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,6) else 2)'; then
  printf '%s\n' '容器安装引导需要 Python 3.6 或以上版本，仅使用标准库。未修改系统环境。' >&2
  exit 2
fi
exec python3 -B install_container.py "$@"
