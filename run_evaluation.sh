#!/bin/bash

# 设置HuggingFace镜像（国内访问）
export HF_ENDPOINT=https://hf-mirror.com

# 运行评估
python3 leaderboard_evaluator_yipeng.py \
  --agent-config /data/zyp/carla_garage/training_runs/train_id_001 \
  --agent /data/zyp/carla_garage/team_code/sensor_agent.py \
  --routes /data/zyp/carla_garage/leaderboard/data/debug.xml \
  --checkpoint /data/zyp/carla_garage/results/test/debug.json \
  --docker carlayipeng:0.9.15 \
  --resume 1

