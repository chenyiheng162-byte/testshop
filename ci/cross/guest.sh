#!/usr/bin/env bash
set -euo pipefail
cd "$HOME"
ulimit -c 0
export PYTHONDONTWRITEBYTECODE=1
exec xvfb-run -a -s '-screen 0 1600x1200x24 -nolisten tcp' bash -ec '
    openbox --sm-disable >/dev/null 2>&1 &
    exec python3 /opt/check/run.py "$@"
' guest "$@"
