#!/bin/bash
#SBATCH --job-name=garage_4cam_pretrain
#SBATCH --ntasks=1
#SBATCH --nodes=1
#SBATCH --time=7-00:00
#SBATCH --gres=gpu:4
#SBATCH --cpus-per-task=32
#SBATCH --output=/data/zyp/carla_garage/logs/pretrain_4cam_%j.out  # File to which STDOUT will be written
#SBATCH --error=/data/zyp/carla_garage/logs/pretrain_4cam_%j.err   # File to which STDERR will be written
#SBATCH --partition=gpu

# IMPORTANT: Start this script from within team_code folder, otherwise it will not work

# print info about current job
scontrol show job $SLURM_JOB_ID

pwd

# CARLA paths commented out for offline training with Python 3.10
# The .egg file is compiled for Python 3.7 and will cause SIGSEGV on Python 3.10
# For offline training, we use dummy carla classes defined in config.py and transfuser_utils.py
# export CARLA_ROOT=/data/zyp/carla_garage/carla
# export PYTHONPATH="${CARLA_ROOT}/PythonAPI/carla/":${PYTHONPATH}

export LD_LIBRARY_PATH=$LD_LIBRARY_PATH:/home/zyp/anaconda3/lib

# Use HuggingFace mirror for model download
export HF_ENDPOINT=https://hf-mirror.com

# Put dataset cache in /data which has more space
export SCRATCH=/data/zyp/carla_garage

export OMP_NUM_THREADS=32  # Limits pytorch to spawn at most num cpus cores threads
export OPENBLAS_NUM_THREADS=1  # Shuts off numpy multithreading, to avoid threads spawning other threads.

# Enable Python fault handler for better crash debugging
export PYTHONFAULTHANDLER=1

torchrun --nnodes=1 --nproc_per_node=4 --max_restarts=0 --rdzv_id=$SLURM_JOB_ID --rdzv_backend=c10d \
    train.py --id Midfusion_pretrain_001 \
    --crop_image 1 \
    --seed 0 \
    --epochs 10 \
    --batch_size 8 \
    --lr 3e-4 \
    --setting all \
    --root_dir /data/zyp/carla_garage/dataset \
    --logdir /data/zyp/carla_garage/training_runs \
    --use_controller_input_prediction 0 \
    --use_wp_gru 0 \
    --use_discrete_command 1 \
    --use_tp 1 \
    --tp_attention 0 \
    --continue_epoch 0 \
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
    --sync_batch_norm 0 \
    --zero_redundancy_optimizer 1 \
    --use_amp 1