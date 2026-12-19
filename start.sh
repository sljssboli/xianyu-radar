#!/usr/bin/env sh
# 源码方式启动（需已执行 pip install -r requirements.txt）
cd "$(dirname "$0")" || exit 1
exec python3 run.py "$@"
