#!/bin/bash

# 评估训练好的模型脚本
# 使用方法: bash evaluate_model.sh

# 设置HuggingFace镜像（解决下载问题）
export HF_ENDPOINT=https://hf-mirror.com

# 设置CARLA路径
export CARLA_ROOT=/data/zyp/carla_garage/carla
export PYTHONPATH=$PYTHONPATH:${CARLA_ROOT}/PythonAPI/carla
export PYTHONPATH=$PYTHONPATH:/data/zyp/carla_garage/leaderboard
export PYTHONPATH=$PYTHONPATH:/data/zyp/carla_garage/scenario_runner

# 设置其他环境变量
export SCENARIO_RUNNER_ROOT=/data/zyp/carla_garage/scenario_runner
export LEADERBOARD_ROOT=/data/zyp/carla_garage/leaderboard
export CHALLENGE_TRACK_CODENAME=SENSORS

# 清理Python缓存（避免旧代码问题）
cd /data/zyp/carla_garage/team_code
find . -type d -name "__pycache__" -exec rm -r {} + 2>/dev/null
find . -name "*.pyc" -delete 2>/dev/null

# 默认参数
MODEL_DIR=${1:-/data/zyp/carla_garage/training_runs/train_id_001}
ROUTES=${2:-/data/zyp/carla_garage/leaderboard/data/debug.xml}
RESULTS_DIR=${3:-/data/zyp/carla_garage/results}
PORT=${4:-2000}

# 创建结果目录
mkdir -p ${RESULTS_DIR}

echo "=========================================="
echo "模型评估脚本"
echo "=========================================="
echo "模型目录: ${MODEL_DIR}"
echo "测试路线: ${ROUTES}"
echo "结果保存: ${RESULTS_DIR}"
echo "CARLA端口: ${PORT}"
echo "=========================================="

# 检查模型文件是否存在
if [ ! -f "${MODEL_DIR}/model_0000.pth" ]; then
    echo "❌ 错误: 找不到模型文件 ${MODEL_DIR}/model_0000.pth"
    echo "请先完成训练，确保模型文件存在！"
    exit 1
fi

if [ ! -f "${MODEL_DIR}/config.json" ]; then
    echo "❌ 错误: 找不到配置文件 ${MODEL_DIR}/config.json"
    exit 1
fi

# 运行评估
cd /data/zyp/carla_garage

python leaderboard/leaderboard/leaderboard_evaluator_local.py \
    --routes=${ROUTES} \
    --agent=team_code/sensor_agent.py \
    --agent-config=${MODEL_DIR} \
    --checkpoint=${RESULTS_DIR}/result.json \
    --port=${PORT} \
    --traffic-manager-port=8000 \
    --debug=0

echo ""
echo "=========================================="
echo "评估完成！"
echo "结果保存在: ${RESULTS_DIR}/result.json"
echo "=========================================="

