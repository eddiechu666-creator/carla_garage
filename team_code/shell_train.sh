#!/bin/bash

# CARLA paths commented out for offline training with Python 3.10
# The .egg file is compiled for Python 3.7 and will cause SIGSEGV on Python 3.10
# For offline training, we use dummy carla classes defined in config.py and transfuser_utils.py
# export CARLA_ROOT=/data/zyp/carla_garage/carla
# export PYTHONPATH=$PYTHONPATH:${CARLA_ROOT}/PythonAPI
# export PYTHONPATH=$PYTHONPATH:${CARLA_ROOT}/PythonAPI/carla
# export PYTHONPATH=$PYTHONPATH:${CARLA_ROOT}/PythonAPI/carla/dist/carla-0.9.15-py3.7-linux-x86_64.egg
# export PYTHONPATH="${CARLA_ROOT}/PythonAPI/carla/":${PYTHONPATH}
export LD_LIBRARY_PATH=$LD_LIBRARY_PATH:/home/zyp/anaconda3/lib

# Use HuggingFace mirror for model download
export HF_ENDPOINT=https://hf-mirror.com

# Put dataset cache in /data which has more space
export SCRATCH=/data/zyp/carla_garage

export OMP_NUM_THREADS=8  # Limits pytorch to spawn at most num cpus cores threads
export OPENBLAS_NUM_THREADS=1  # Shuts off numpy multithreading, to avoid threads spawning other threads.
#torchrun --nnodes=1 --nproc_per_node=1 --max_restarts=1 --rdzv_id=42353467 --rdzv_backend=c10d train.py --id train_id_000 --batch_size 8 --setting all --root_dir ~/code/leaderboard2_human_data/database/training_v0_2023_11_23 --logdir ~/code/leaderboard2_human_data/training_runs/debug --use_controller_input_prediction 1 --use_wp_gru 1 --use_discrete_command 1 --use_tp 1 --continue_epoch 1 --cpu_cores 8 --num_repetitions 1
# Enable Python fault handler for better crash debugging
PYTHONFAULTHANDLER=1 /home/zyp/anaconda3/envs/garage_2/bin/python -X faulthandler train.py --id train_id_001 --crop_image 1 --seed 2 --epochs 1 --batch_size 4 --lr 1.875e-4 --setting all \
    --root_dir /data/zyp/carla_garage/dataset \
    --logdir /data/zyp/carla_garage/training_runs \
    --use_controller_input_prediction 1 --use_wp_gru 0 --use_discrete_command 1 --use_tp 1 --tp_attention 0 --continue_epoch 1 --cpu_cores 8 --num_repetitions 1 \
    --max_x 32 --crop_bev_height_only_from_behind 1 --lidar_resolution_height 256 --dataset_cache_name dataset_cache_256 --use_disk_cache 1

# /home/geiger/gwb791/code/leaderboard2_human_data/database/training_v3_oldtowns_2024_04_10
#--root_dir /home/geiger/gwb791/code/leaderboard2_human_data/database/training_v3_oldtowns_2024_04_10 /mnt/qb/work/geiger/gwb438/leaderboard2_human_data/database/expert_v3_dataset_2024_04_10 \ 
