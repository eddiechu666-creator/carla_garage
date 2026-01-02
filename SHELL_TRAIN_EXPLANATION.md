# shell_train.sh 脚本命令详解

## 第一部分：Shebang和基础设置

```bash
#!/bin/bash
```
- **作用**：指定脚本使用bash解释器执行

---

## 第二部分：环境变量设置（CARLA相关）

```bash
export CARLA_ROOT=~/software/CARLA_Leaderboard_20
```
- **作用**：设置CARLA模拟器的根目录路径
- **说明**：`~`表示用户主目录，这里指向CARLA的安装位置

```bash
export PYTHONPATH=$PYTHONPATH:${CARLA_ROOT}/PythonAPI
export PYTHONPATH=$PYTHONPATH:${CARLA_ROOT}/PythonAPI/carla
export PYTHONPATH=$PYTHONPATH:${CARLA_ROOT}/PythonAPI/carla/dist/carla-0.9.14-py3.7-linux-x86_64.egg
export PYTHONPATH="${CARLA_ROOT}/PythonAPI/carla/":${PYTHONPATH}
```
- **作用**：将CARLA的Python API路径添加到PYTHONPATH环境变量中
- **说明**：这样Python才能找到并导入CARLA相关的模块
- **注意**：第7行和第4行有些重复，但不会出错

```bash
export LD_LIBRARY_PATH=$LD_LIBRARY_PATH:~/software/anaconda3/lib
```
- **作用**：将anaconda的lib目录添加到动态链接库搜索路径
- **说明**：确保系统能找到anaconda安装的共享库文件（.so文件）

---

## 第三部分：多线程控制

```bash
export OMP_NUM_THREADS=8
```
- **作用**：限制OpenMP（PyTorch等库使用的多线程库）最多使用8个CPU核心线程
- **说明**：防止线程过多导致资源竞争，影响性能

```bash
export OPENBLAS_NUM_THREADS=1
```
- **作用**：关闭numpy的多线程，避免线程产生更多线程
- **说明**：防止线程爆炸问题，保持训练稳定性

---

## 第四部分：训练命令

### torchrun 命令（分布式训练启动器）

```bash
torchrun --nnodes=1 --nproc_per_node=1 --max_restarts=1 --rdzv_id=$SLURM_JOB_ID --rdzv_backend=c10d
```

**参数说明**：
- `--nnodes=1`：使用1个节点（单机训练）
- `--nproc_per_node=1`：每个节点使用1个GPU/进程（单GPU训练）
- `--max_restarts=1`：最多重启1次（如果训练失败）
- `--rdzv_id=$SLURM_JOB_ID`：使用SLURM作业ID作为rendezvous ID（用于多进程协调）
- `--rdzv_backend=c10d`：使用c10d作为rendezvous后端（PyTorch的分布式后端）

### train.py 参数详解

#### 基本训练参数

```bash
--id train_id_012
```
- **作用**：实验的唯一标识符
- **说明**：用于区分不同的训练实验，会作为日志目录的子目录名

```bash
--crop_image 1
```
- **作用**：是否裁剪图像
- **说明**：1=启用，会裁剪掉图像底部和两侧的部分

```bash
--use_new_target_speeds 1
```
- **作用**：是否使用新的目标速度定义
- **说明**：1=启用新版本的目标速度设置

```bash
--seed 2
```
- **作用**：随机种子
- **说明**：用于保证训练的可重复性（注意：PyTorch的某些操作仍然不是完全确定性的）

```bash
--epochs 1
```
- **作用**：训练的总轮数
- **说明**：这里设置为1，只是测试，正常训练应该设置更多（如30-100）

```bash
--batch_size 5
```
- **作用**：每个GPU的批次大小
- **说明**：如果使用多GPU，实际批次大小 = batch_size × GPU数量

```bash
--lr 1.875e-4
```
- **作用**：学习率（learning rate）
- **说明**：0.0001875，控制模型参数更新的步长

```bash
--setting all
```
- **作用**：训练设置
- **说明**：`all`=使用所有城镇的数据，不划分验证集

#### 数据相关参数

```bash
--root_dir /data/zyp/carla_garage/dataset
```
- **作用**：训练数据的根目录
- **说明**：包含所有场景文件夹的目录

```bash
--logdir /data/zyp/carla_garage/training_runs
```
- **作用**：日志和模型保存目录
- **说明**：训练过程中生成的所有文件（模型、日志、配置等）都会保存在这里

```bash
--cpu_cores 8
```
- **作用**：可用的CPU核心数
- **说明**：用于数据加载的worker数量计算

```bash
--num_repetitions 1
```
- **作用**：使用数据集的重复次数
- **说明**：数据集通常有多次重复采集的相同路线，这里只使用第1次（Repetition0）

```bash
--dataset_cache_name dataset_cache_384
```
- **作用**：数据集缓存的名称
- **说明**：用于数据预加载和缓存，加速训练

#### 模型架构参数

```bash
--use_controller_input_prediction 1
```
- **作用**：是否使用控制器输入预测
- **说明**：1=启用，模型会预测转向角和速度，而不是直接预测waypoints

```bash
--use_wp_gru 0
```
- **作用**：是否使用waypoint GRU
- **说明**：0=禁用，使用其他方式预测路径点

```bash
--use_discrete_command 1
```
- **作用**：是否使用离散命令（如左转、右转、直行、变道）
- **说明**：1=启用，作为模型的额外输入

```bash
--use_tp 1
```
- **作用**：是否使用目标点（target point）
- **说明**：1=启用，将目标点作为模型输入

```bash
--tp_attention 0
```
- **作用**：是否在target point上使用attention机制
- **说明**：0=禁用

```bash
--continue_epoch 1
```
- **作用**：是否从加载的模型的epoch继续训练
- **说明**：1=从加载的epoch继续，0=从epoch 0重新开始

#### LiDAR和BEV相关参数

```bash
--max_x 64
```
- **作用**：LiDAR BEV的最大x范围（米）
- **说明**：BEV（鸟瞰图）的x方向范围，64米

```bash
--crop_bev_height_only_from_behind 1
```
- **作用**：是否只从后方裁剪BEV高度
- **说明**：1=启用，只裁剪车辆后方的BEV高度

```bash
--lidar_resolution_height 384
```
- **作用**：LiDAR BEV的高度分辨率（像素）
- **说明**：BEV图像的高度尺寸

---

## 注释行说明

```bash
#torchrun ... (第12行)
```
- **作用**：被注释掉的旧训练命令
- **说明**：保留作为参考，不会执行

```bash
# /home/geiger/... (第20-21行)
```
- **作用**：注释掉的旧数据路径
- **说明**：保留作为参考

---

## 完整命令流程总结

1. **环境准备**：设置CARLA和Python环境变量
2. **线程控制**：限制多线程使用，避免资源竞争
3. **启动训练**：使用torchrun启动分布式训练（单GPU）
4. **数据加载**：从指定目录加载训练数据
5. **模型训练**：按照指定参数训练模型
6. **结果保存**：将模型、日志保存到指定目录

---

## 注意事项

1. **CARLA_ROOT路径**：确保`~/software/CARLA_Leaderboard_20`路径存在且正确
2. **SLURM环境**：`$SLURM_JOB_ID`只在SLURM作业管理系统中有效，本地运行可能需要手动指定
3. **GPU要求**：脚本假设有GPU可用，如果没有GPU需要修改torchrun参数
4. **epochs=1**：当前只训练1个epoch，适合测试，正式训练应该增加

