#!/bin/bash
#SBATCH --job-name=garage_4cam_pretrain
#SBATCH --ntasks=1
#SBATCH --nodes=1
#SBATCH --time=7-00:00
#SBATCH --gres=gpu:4
#SBATCH --cpus-per-task=32
#SBATCH --output=/data/zyp/carla_garage/logs/pretrain_4cam_%j.out
#SBATCH --error=/data/zyp/carla_garage/logs/pretrain_4cam_%j.err
#SBATCH --partition=gpu

# IMPORTANT: Start this script from within team_code folder

# Print info about current job
scontrol show job $SLURM_JOB_ID
pwd

# Environment setup
export LD_LIBRARY_PATH=$LD_LIBRARY_PATH:/home/zyp/anaconda3/lib
export HF_ENDPOINT=https://hf-mirror.com
export SCRATCH=/data/zyp/carla_garage
export OMP_NUM_THREADS=32
export OPENBLAS_NUM_THREADS=1
export PYTHONFAULTHANDLER=1

# Auto-resume: Check if checkpoint exists
CHECKPOINT_DIR=/data/zyp/carla_garage/training_runs/garage_4cam_pretrain_001
LATEST_CHECKPOINT=$(ls -t ${CHECKPOINT_DIR}/model_*.pth 2>/dev/null | head -1)

if [ -n "$LATEST_CHECKPOINT" ]; then
    echo "=========================================="
    echo "🔄 Found existing checkpoint: $LATEST_CHECKPOINT"
    echo "📍 Resuming training from this checkpoint"
    echo "=========================================="
    LOAD_FILE_ARG="--load_file ${LATEST_CHECKPOINT}"
    CONTINUE_ARG="--continue_epoch 1"
else
    echo "=========================================="
    echo "🆕 No checkpoint found"
    echo "📍 Starting training from scratch"
    echo "=========================================="
    LOAD_FILE_ARG=""
    CONTINUE_ARG="--continue_epoch 0"
fi

# Run training with auto-resume
torchrun --nnodes=1 --nproc_per_node=4 --max_restarts=0 --rdzv_id=$SLURM_JOB_ID --rdzv_backend=c10d \
    train.py --id garage_4cam_pretrain_001 \
    $CONTINUE_ARG \
    $LOAD_FILE_ARG \
    --crop_image 1 \
    --seed 0 \
    --epochs 30 \
    --batch_size 8 \
    --lr 3e-4 \
    --setting all \
    --root_dir /data/zyp/carla_garage/dataset \
    --logdir /data/zyp/carla_garage/training_runs \
    --use_controller_input_prediction 1 \
    --use_wp_gru 0 \
    --use_discrete_command 1 \
    --use_tp 1 \
    --tp_attention 0 \
    --cpu_cores 32 \
    --num_repetitions 1 \
    --max_x 32 \
    --crop_bev_height_only_from_behind 1 \
    --lidar_resolution_height 256 \
    --dataset_cache_name dataset_cache_256 \
    --use_disk_cache 1 \
    --use_camera_pos_encoding 1 \
    --image_architecture regnety_032 \
    --lidar_architecture regnety_032 \
    --use_cosine_schedule 1 \
    --cosine_t0 2 \
    --sync_batch_norm 1 \
    --zero_redundancy_optimizer 1

