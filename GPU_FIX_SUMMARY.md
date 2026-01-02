# GPU参数错误修复总结

## 🐛 **原始错误**

```bash
leaderboard_evaluator_yipeng.py: error: unrecognized arguments: --gpu=1
```

**原因**: `leaderboard_evaluator_yipeng.py` 没有定义 `--gpu` 参数，导致脚本无法识别该参数。

---

## ✅ **已完成的修复**

### **1. 在 `leaderboard_evaluator_yipeng.py` 中添加 `--gpu` 参数**

**文件**: `/data/zyp/carla_garage/leaderboard_evaluator_yipeng.py`

**第584-585行**:
```python
parser.add_argument('--gpu', type=str, default='0',
                    help='GPU device ID to use for Docker container (default: 0)')
```

### **2. 使用 `arguments.gpu` 替代硬编码的 GPU**

**文件**: `/data/zyp/carla_garage/leaderboard_evaluator_yipeng.py`

**第597行**:
```python
# 修改前:
'gpu': '0',  # 硬编码

# 修改后:
'gpu': arguments.gpu,  # 使用命令行参数指定的GPU
```

---

## 📊 **参数传递链**

```
collect_dataset_slurm_yipeng2.py
  ↓ 生成GPU编号 (1, 2, 3 轮询)
  ↓
bash脚本 (.sh)
  ↓ --gpu={gpu_id} (例如 --gpu=1)
  ↓
leaderboard_evaluator_yipeng.py
  ↓ arguments.gpu
  ↓
ServerManagerDocker
  ↓ docker_params['gpu']
  ↓
Docker命令: docker run --gpus device=1 ...
```

---

## 🧪 **验证结果**

### **✅ 参数解析测试**

```bash
测试1: --gpu=1  → ✅ 成功
测试2: --gpu 2  → ✅ 成功
测试3: 默认值    → ✅ GPU=0
```

### **✅ 配置检查**

| 项目 | 状态 | 详情 |
|------|------|------|
| `--gpu` 参数定义 | ✅ | 已添加到 leaderboard_evaluator_yipeng.py |
| GPU参数使用 | ✅ | 使用 `arguments.gpu` 而非硬编码 |
| GPU轮询分配 | ✅ | `available_gpus = [1, 2, 3]` |
| Bash脚本格式 | ✅ | `--gpu={gpu_id}` |

---

## 🚀 **现在可以正常运行**

### **启动命令**

```bash
cd /data/zyp/carla_garage
python collect_dataset_slurm_yipeng2.py
```

### **预期行为**

```bash
# 任务1将使用GPU 1
python leaderboard_evaluator_yipeng.py ... --gpu=1

# 任务2将使用GPU 2
python leaderboard_evaluator_yipeng.py ... --gpu=2

# 任务3将使用GPU 3
python leaderboard_evaluator_yipeng.py ... --gpu=3

# 任务4将使用GPU 1（轮询）
python leaderboard_evaluator_yipeng.py ... --gpu=1
```

### **预期输出示例**

```
启动任务 1/1800: 1044_0_Rep0
分配端口: 2500
为任务 1044_0_Rep0 分配GPU: 1
任务 1044_0_Rep0 启动成功，PID: 12345, 端口: 2500, GPU: 1

启动任务 2/1800: 1044_1_Rep0
分配端口: 2600
为任务 1044_1_Rep0 分配GPU: 2
任务 1044_1_Rep0 启动成功，PID: 12346, 端口: 2600, GPU: 2
```

---

## 🔍 **监控GPU使用**

### **实时监控**

```bash
watch -n 2 nvidia-smi
```

### **预期结果**

```
+-----------------------------------------------------------------------------+
| NVIDIA-SMI 535.xx       Driver Version: 535.xx       CUDA Version: 12.x    |
|-------------------------------+----------------------+----------------------+
|   0  RTX 3090       | 64%   20GB  | ❌ 被占用（别人使用）           |
|   1  RTX 3090       | 40%   12GB  | ✅ 运行中（你的任务1、4）        |
|   2  RTX 3090       | 40%   12GB  | ✅ 运行中（你的任务2、5）        |
|   3  RTX 3090       | 40%   12GB  | ✅ 运行中（你的任务3、6）        |
+-----------------------------------------------------------------------------+
```

---

## 📝 **修改文件清单**

| 文件 | 修改内容 | 状态 |
|------|----------|------|
| `leaderboard_evaluator_yipeng.py` | 添加 `--gpu` 参数定义 | ✅ 完成 |
| `leaderboard_evaluator_yipeng.py` | 使用 `arguments.gpu` | ✅ 完成 |
| `collect_dataset_slurm_yipeng2.py` | GPU轮询分配逻辑 | ✅ 完成（之前已修改）|
| 语法检查 | Python编译验证 | ✅ 通过 |

---

## 🎉 **修复完成！**

所有GPU相关的配置已经修复并验证。现在脚本可以：

1. ✅ 正确识别 `--gpu` 参数
2. ✅ 将GPU参数传递给Docker容器
3. ✅ 使用1、2、3号GPU（避开0号）
4. ✅ 自动轮询分配6个并行任务

**可以开始数据收集了！** 🚀

```bash
cd /data/zyp/carla_garage
python collect_dataset_slurm_yipeng2.py
```

