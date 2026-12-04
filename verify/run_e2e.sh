#!/usr/bin/env bash
# FN-902 到账核验修复的端到端演练：自动起一个临时后端（独立 sqlite），
# 运行 verify_fn902.py 的全部不变量断言，结束后清理进程与临时库。
# 用法：bash verify/run_e2e.sh [PORT]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${1:-${PORT:-8019}}"
DB="$(mktemp -t wb-fn902-XXXXXX.sqlite3)"
LOG="/tmp/fn902-e2e-server-${PORT}.log"
SERVER_PID=""

cleanup() {
  if [ -n "$SERVER_PID" ] && kill -0 "$SERVER_PID" 2>/dev/null; then
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
  rm -f "$DB"
}
trap cleanup EXIT

cd "$ROOT/backend"
if [ -x ".venv/bin/python" ]; then
  PY=".venv/bin/python"
else
  PY="python3"
fi

echo ">> 启动后端：$PY -m uvicorn app.main:app --port $PORT（临时库 $DB）"
WORKBENCH_DB="$DB" "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" >"$LOG" 2>&1 &
SERVER_PID=$!

for _ in $(seq 1 60); do
  if curl -sf "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then
    break
  fi
  if ! kill -0 "$SERVER_PID" 2>/dev/null; then
    echo "后端启动失败，日志末尾：" >&2
    tail -40 "$LOG" >&2
    exit 1
  fi
  sleep 0.5
done

python3 "$ROOT/verify/verify_fn902.py" "http://127.0.0.1:${PORT}"
