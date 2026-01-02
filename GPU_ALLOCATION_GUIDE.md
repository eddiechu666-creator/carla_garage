# GPU 分配配置指南

## 📊 当前GPU状态

```
GPU 0: 64%使用率, 20GB显存 - ❌ 被占用（别人使用）
GPU 1:  0%使用率,  3GB显存 - ✅ 可用
GPU 2:  0%使用率,  3GB显存 - ✅ 可用
GPU 3:  0%使用率, 18MB显存 - ✅ 可用
```

---

## ✅ 已完成的修改

### **1. 脚本修改**

| 文件 | 修改内容 | 说明 |
|------|----------|------|
| `collect_dataset_slurm_yipeng2.py` | 添加GPU分配逻辑 | 使用1、2、3号GPU轮询分配 |
| `make_docker_command()` | 添加`gpu_id`参数 | 传递GPU编号到Docker命令 |
| 任务管理 | 添加`gpu_assignment`字典 | 跟踪每个任务使用的GPU |

### **2. GPU轮询分配策略**

```python
available_gpus = [1, 2, 3]  # 避开0号GPU

# 6个并行任务的分配结果：
任务1 -> GPU 1
任务2 -> GPU 2
任务3 -> GPU 3
任务4 -> GPU 1  # 循环重复
任务5 -> GPU 2
任务6 -> GPU 3
```

### **3. Docker命令更新**

每个任务启动时会自动添加：

```bash
python leaderboard_evaluator_yipeng.py \
    --gpu=1  # 或 2、3，根据轮询结果
    ...
```

Docker容器会使用：

```bash
docker run --gpus device=1 ...  # 或 device=2、device=3
```

---

## 🚀 启动数据收集

### **方法1：直接运行**

```bash
cd /data/zyp/carla_garage
python collect_dataset_slurm_yipeng2.py
```

### **方法2：在tmux中运行（推荐）**

```bash
tmux new -s town13_data
cd /data/zyp/carla_garage
python collect_dataset_slurm_yipeng2.py
# Ctrl+B D 退出
```

---

## 📋 验证GPU分配

### **查看当前GPU使用情况**

```bash
nvidia-smi
```

### **查看任务GPU分配（运行中）**

脚本输出会显示：

```
为任务 1044_0_Rep0 分配GPU: 1
任务 1044_0_Rep0 启动成功，PID: 12345, 端口: 2500, GPU: 1

为任务 1045_0_Rep0 分配GPU: 2
任务 1045_0_Rep0 启动成功，PID: 12346, 端口: 2600, GPU: 2

为任务 1073_0_Rep0 分配GPU: 3
任务 1073_0_Rep0 启动成功，PID: 12347, 端口: 2700, GPU: 3
```

### **监控Docker容器GPU使用**

```bash
# 查看所有Docker容器
docker ps --format "table {{.Names}}\t{{.Image}}\t{{.Status}}"

# 查看特定容器的GPU（在容器内）
docker exec carla_data_gen_1044_0_Rep0 nvidia-smi
```

---

## ⚙️ 修改GPU配置

如果需要使用不同的GPU组合，修改脚本中的这一行：

```python
# 在 collect_dataset_slurm_yipeng2.py 第399行附近
available_gpus = [1, 2, 3]  # 修改为你想要的GPU编号
```

**示例配置：**

```python
# 只使用GPU 2和3
available_gpus = [2, 3]

# 使用所有4个GPU
available_gpus = [0, 1, 2, 3]

# 只使用GPU 1
available_gpus = [1]
```

---

## 🔍 故障排查

### **问题1：GPU仍被分配到0号卡**

**检查：**
```bash
grep "available_gpus" collect_dataset_slurm_yipeng2.py
```

**应该显示：**
```python
available_gpus = [1, 2, 3]  # 可用GPU列表
```

### **问题2：Docker无法访问GPU**

**检查Docker GPU支持：**
```bash
docker run --rm --gpus device=1 nvidia/cuda:11.0-base nvidia-smi
```

**如果失败，安装nvidia-docker2：**
```bash
sudo apt-get install nvidia-docker2
sudo systemctl restart docker
```

### **问题3：任务启动但GPU未使用**

**检查CARLA容器内GPU：**
```bash
docker exec -it carla_data_gen_XXX_Rep0 nvidia-smi
```

---

## 📊 性能预期

### **6个并行任务 × 3个GPU**

```
GPU 1: 2个任务（任务1, 任务4）
GPU 2: 2个任务（任务2, 任务5）
GPU 3: 2个任务（任务3, 任务6）

每个GPU负载: ~40-60%
每个GPU显存: ~12-16GB（取决于CARLA渲染质量）
```

### **预计完成时间**

```
总任务数: 1800个
并行度:   6个
每任务:   30-60分钟
总时间:   ~9-10天
```

---

## ✅ 确认清单

- [x] GPU 0 被占用（跳过）
- [x] GPU 1、2、3 空闲（使用）
- [x] 脚本已修改为使用1、2、3号GPU
- [x] GPU轮询分配逻辑已实现
- [x] 任务启动时会显示分配的GPU
- [x] 任务完成/失败时会释放GPU记录

---

## 🎯 开始数据收集

```bash
cd /data/zyp/carla_garage
python collect_dataset_slurm_yipeng2.py
```

**预计输出：**

```
=== 迭代检查 #1 ===
启动任务 1/1800: 1044_0_Rep0
分配端口: 2500
为任务 1044_0_Rep0 分配GPU: 1
任务 1044_0_Rep0 启动成功，PID: 12345, 端口: 2500, GPU: 1

启动任务 2/1800: 1044_1_Rep0
分配端口: 2600
为任务 1044_1_Rep0 分配GPU: 2
任务 1044_1_Rep0 启动成功，PID: 12346, 端口: 2600, GPU: 2
...
```

**查看GPU使用：**

```bash
watch -n 2 nvidia-smi
```

应该看到GPU 1、2、3的使用率上升，而GPU 0保持原状。

---

## 🎉 完成！

所有配置已完成，可以安全启动数据收集了！

