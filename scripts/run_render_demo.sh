#!/bin/bash
# Isaac Sim 渲染 demo 启动脚本（在 spark-2fa8 的计算节点上跑）
set -euo pipefail

export OMNI_KIT_ACCEPT_EULA=YES
export LD_PRELOAD=/lib/aarch64-linux-gnu/libgomp.so.1
export VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/nvidia_icd.json

export NUM_FRAMES="${NUM_FRAMES:-72}"
export OUT_DIR="${OUT_DIR:-/home/qzong/experiments/render_demo}"

mkdir -p "$OUT_DIR"
echo "[run] host=$(hostname) out=$OUT_DIR frames=$NUM_FRAMES"

/home/qzong/isaacsim/python.sh /home/qzong/projects/kinchaku-sim/sim/isaac_render_demo.py
