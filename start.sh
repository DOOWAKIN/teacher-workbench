#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
chmod +x scripts/runner.py 2>/dev/null || true
if ! command -v python3 >/dev/null 2>&1; then
  echo "未找到 python3，请先确认系统 Python 可用。" >&2
  exit 1
fi
exec python3 scripts/runner.py serve "$@"
