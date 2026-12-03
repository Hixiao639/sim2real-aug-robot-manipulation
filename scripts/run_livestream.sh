#!/bin/bash
# 擎仓项目 Isaac Sim 6.2 双场景 WebRTC 轮播启动脚本
# 用法：
#   bash scripts/run_livestream.sh                 # 前台运行，Ctrl-C 结束
#   setsid nohup bash scripts/run_livestream.sh &  # 后台常驻
# 可用环境变量覆盖端口：SIGNAL_PORT / STREAM_PORT / LOG
set -euo pipefail

export OMNI_KIT_ACCEPT_EULA=YES
export LD_PRELOAD=/lib/aarch64-linux-gnu/libgomp.so.1
export VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/nvidia_icd.json

SIGNAL_PORT="${SIGNAL_PORT:-49100}"
STREAM_PORT="${STREAM_PORT:-47998}"
LOG="${LOG:-$HOME/logs/isaac_stream.log}"

mkdir -p "$(dirname "$LOG")"
echo "[livestream] host=$(hostname) signal=${SIGNAL_PORT}/tcp stream=${STREAM_PORT}/udp log=${LOG}"

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

exec "$HOME/isaacsim/python.sh" \
  "$PROJECT_ROOT/sim_isaac/stream_project_scenes.py" \
  --/exts/omni.kit.livestream.app/primaryStream.signalPort="${SIGNAL_PORT}" \
  --/exts/omni.kit.livestream.app/primaryStream.streamPort="${STREAM_PORT}" \
  "$@" >>"$LOG" 2>&1
