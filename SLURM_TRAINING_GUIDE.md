# SLURM训练脚本使用指南

## 📋 修改总览

根据成功的 `shell_train.sh` 配置，已将 `slurm_train.sh` 适配到你的环境。

### 主要修改内容

| 项目 | 旧值（原模板） | 新值（你的环境） |
|------|---------------|-----------------|
| **作业名称** | tf_010_0 | garage_4cam_pretrain |
| **训练时长** | 3天 | 7天（预训练需要更长时间） |
| **日志路径** | /mnt/lustre/.../logs/ | /data/zyp/carla_garage/logs/ |
| **分区** | a100-galvani | gpu（根据你的集群调整） |
| **数据集路径** | /mnt/lustre/... | /data/zyp/carla_garage/dataset |
| **输出路径** | /mnt/lustre/... | /data/zyp/carla_garage/training_runs |
| **Python环境** | miniconda3 | anaconda3（你的环境） |

---

## 🔧 关键配置说明

### 1. 环境配置（已设置）

```bash
# ✅ CARLA路径已注释（Python 3.10兼容性）
# ✅ HF镜像已设置（国内网络）
export HF_ENDPOINT=https://hf-mirror.com

# ✅ 缓存位置已设置
export SCRATCH=/data/zyp/carla_garage

# ✅ Python调试已启用
export PYTHONFAULTHANDLER=1
```

### 2. 训练参数（预训练优化）

#### **基础参数：**
```bash
--id garage_4cam_pretrain_001  # 任务ID
--epochs 30                     # 预训练推荐30 epochs
--batch_size 8                  # 4 GPUs × 8 = 32 总batch size
--lr 3e-4                       # 学习率（预训练标准）
--seed 0                        # 随机种子
```

#### **数据集参数（匹配你的数据）：**
```bash
--max_x 32                          # BEV范围（你的数据集）
--lidar_resolution_height 256       # LiDAR分辨率（你的数据集）
--dataset_cache_name dataset_cache_256
--use_disk_cache 1                  # 启用磁盘缓存
```

#### **4摄像头新功能：**
```bash
--use_camera_pos_encoding 1  # ✅ 启用Camera Positional Encoding
```

#### **预训练特有参数：**
```bash
--continue_epoch 0           # 从头训练（预训练）
--use_cosine_schedule 1      # 使用余弦学习率调度
--cosine_t0 2                # 余弦调度周期
--sync_batch_norm 1          # 多GPU同步BatchNorm
--zero_redundancy_optimizer 1 # ZeRO优化器节省显存
```

---

## 🚀 使用方法

### **方法1：提交SLURM作业（推荐）**

```bash
# 1. 进入team_code目录
cd /data/zyp/carla_garage/team_code

# 2. 创建日志目录
mkdir -p /data/zyp/carla_garage/logs

# 3. 提交作业
sbatch slurm_train.sh
```

### **方法2：直接运行（调试用）**

如果你的服务器没有SLURM，可以直接运行训练命令：

```bash
cd /data/zyp/carla_garage/team_code

# 设置环境变量
export HF_ENDPOINT=https://hf-mirror.com
export SCRATCH=/data/zyp/carla_garage
export PYTHONFAULTHANDLER=1
export OMP_NUM_THREADS=32
export OPENBLAS_NUM_THREADS=1

# 运行训练（4 GPUs）
torchrun --nnodes=1 --nproc_per_node=4 --max_restarts=0 \
    train.py --id garage_4cam_pretrain_001 \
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
    --sync_batch_norm 1 \
    --zero_redundancy_optimizer 1
```

---

## 📊 关键参数调优建议

### **如果显存不足（OOM）：**

减小batch size：
```bash
--batch_size 6  # 或者 4
```

或启用混合精度训练：
```bash
--use_amp 1  # 添加这个参数
```

### **如果训练太慢：**

增加batch size（如果显存允许）：
```bash
--batch_size 10  # 或者 12
```

减少workers：
```bash
--cpu_cores 16  # 减少一半
```

### **预训练 vs 微调：**

| 场景 | epochs | lr | batch_size | continue_epoch |
|------|--------|----|-----------|----|
| **预训练**（从头训练） | 30-40 | 3e-4 | 8 | 0 |
| **微调**（加载预训练权重） | 10-20 | 1e-4 | 4 | 0 |
| **继续训练**（断点续训） | +10 | 1e-4 | 8 | 1 |

---

## 🔍 监控训练进度

### **1. 查看SLURM作业状态**

```bash
# 查看你的作业
squeue -u $USER

# 查看作业详情
scontrol show job <JOB_ID>

# 取消作业
scancel <JOB_ID>
```

### **2. 查看训练日志**

```bash
# 实时查看输出
tail -f /data/zyp/carla_garage/logs/pretrain_4cam_<JOB_ID>.out

# 查看错误
tail -f /data/zyp/carla_garage/logs/pretrain_4cam_<JOB_ID>.err
```

### **3. TensorBoard监控**

```bash
cd /data/zyp/carla_garage/training_runs
tensorboard --logdir=. --port=6006
```

---

## ⚙️ 需要调整的SLURM参数

根据你的集群配置，可能需要修改：

### **分区名称：**
```bash
#SBATCH --partition=gpu  # 改成你的GPU分区名
```

查看可用分区：
```bash
sinfo
```

### **GPU数量：**
```bash
#SBATCH --gres=gpu:4  # 如果只有2个GPU，改成 gpu:2
```

然后对应修改：
```bash
torchrun --nproc_per_node=2  # GPU数量要匹配
--batch_size 4               # 相应减少batch size
```

### **时间限制：**
```bash
#SBATCH --time=7-00:00  # 7天，根据需要调整
```

---

## 📈 预期训练时间

基于你的数据集（188,780个样本）：

| GPU配置 | Batch Size | 每个Epoch | 30 Epochs | 总时间（估计） |
|---------|-----------|----------|----------|--------------|
| 4x 3090 | 8 | ~2.5小时 | ~75小时 | **3-4天** |
| 4x A100 | 8 | ~1.5小时 | ~45小时 | **2天** |
| 2x 3090 | 4 | ~5小时 | ~150小时 | **6-7天** |

*实际时间取决于硬件和网络I/O性能*

---

## 🎯 训练完成后

训练完成后，检查输出：

```bash
ls -lh /data/zyp/carla_garage/training_runs/garage_4cam_pretrain_001/
```

应该看到：
- `model_0029.pth` - 最后一个epoch的模型
- `config.json` - 完整配置
- `args.txt` - 训练参数
- `events.out.tfevents.*` - TensorBoard日志

---

## ❓ 常见问题

### **Q: 如何从断点继续训练？**

修改参数：
```bash
--continue_epoch 1
--load_file /data/zyp/carla_garage/training_runs/garage_4cam_pretrain_001/model_0029.pth
```

### **Q: 如何使用多个种子训练？**

修改：
```bash
--id garage_4cam_pretrain_001  # 第一个
--seed 0

# 第二次训练
--id garage_4cam_pretrain_002
--seed 1

# 第三次训练
--id garage_4cam_pretrain_003
--seed 2
```

### **Q: 如何禁用Camera Positional Encoding？**

如果想对比实验：
```bash
--use_camera_pos_encoding 0
```

---

## 📚 参考文档

- [CAMERA_POSITIONAL_ENCODING.md](../CAMERA_POSITIONAL_ENCODING.md) - Camera位置编码详解
- [SHELL_TRAIN_EXPLANATION.md](../SHELL_TRAIN_EXPLANATION.md) - 训练参数说明
- [BACKBONE_ARCHITECTURE.md](../BACKBONE_ARCHITECTURE.md) - 模型架构说明

---

**祝训练顺利！** 🚀

有问题随时问我！

