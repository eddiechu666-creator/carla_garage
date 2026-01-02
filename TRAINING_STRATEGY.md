# 🚗 CARLA Garage 训练策略指南

## 📊 输出表示方法对比

| 参数配置 | 适用模型 | 输出内容 | 使用场景 |
|---------|---------|---------|---------|
| `use_controller_input_prediction=1`<br>`use_wp_gru=0` | TransFuser<br>AIM<br>BevEncoder | 目标速度分类<br>路径回归<br>检查点预测 | ✅ **推荐**<br>正常驾驶任务 |
| `use_controller_input_prediction=0`<br>`use_wp_gru=1` | PlanT | GRU自回归<br>航路点序列 | 🔬 研究导向<br>需要GT boxes |
| `use_controller_input_prediction=0`<br>`use_wp_gru=0` | 所有模型 | 最简单输出 | 🏃 预训练阶段<br>只学特征 |

---

## 🎯 推荐的训练流程

### **阶段1：预训练（30 epochs）**

**目的：** 学习良好的视觉-LiDAR融合特征表示

**配置：**
```bash
# slurm_train.sh
sbatch slurm_train.sh

# 关键参数：
--use_controller_input_prediction 0  # 不预测控制器输入（简化任务）
--use_wp_gru 0                       # 不使用GRU（简化任务）
--continue_epoch 0                   # 从头训练
--epochs 30                          # 预训练30个epoch
--batch_size 8                       # 4卡 × 8 = 32总batch
--lr 3e-4                            # 较大学习率
--use_cosine_schedule 1              # 余弦退火
--cosine_t0 2                        # 2 epoch一个周期
```

**预期输出：**
- `/data/zyp/carla_garage/training_runs/garage_4cam_pretrain_001/model_0029.pth`
- 学到了4相机+LiDAR的特征融合能力

---

### **阶段2：微调/正式训练（20-50 epochs）**

**目的：** 在预训练基础上，学习精细的驾驶策略

**配置：**
```bash
# 修改 slurm_train.sh 或创建 slurm_finetune.sh

# 关键参数：
--use_controller_input_prediction 1  # ✅ 启用控制器输入预测
--use_wp_gru 0                       # ❌ 保持关闭
--continue_epoch 1                   # 加载预训练模型
--load_file /data/zyp/carla_garage/training_runs/garage_4cam_pretrain_001/model_0029.pth
--epochs 50                          # 微调50个epoch（总epoch=80）
--batch_size 6                       # 可以适当减小（因为模型更复杂了）
--lr 1e-4                            # 较小学习率（微调）
--use_cosine_schedule 0              # 使用线性schedule
--schedule_reduce_epoch_01 40        # 第40 epoch减小学习率
--schedule_reduce_epoch_02 60        # 第60 epoch再次减小
```

**预期输出：**
- `/data/zyp/carla_garage/training_runs/garage_4cam_finetune_001/model_best.pth`
- 具备完整驾驶能力

---

## 🔄 与你的测试配置对比

### **你成功的测试配置（shell_train.sh）**
```bash
--use_controller_input_prediction 1 --use_wp_gru 0
```

### **你的预训练配置（slurm_train.sh）**
```bash
--use_controller_input_prediction 0 --use_wp_gru 0
```

### **差异原因：**
- **预训练**：先学特征表示（简单输出）
- **微调**：再学精细控制（复杂输出）

这是标准的**两阶段训练策略**！

---

## ❓ 常见问题

### **Q1: 预训练必须用 `use_controller_input_prediction=0` 吗？**

**A:** 不是必须，但推荐：
- ✅ **推荐**：`0`（预训练）→ `1`（微调）
  - 预训练专注学特征，收敛更快
  - 微调学精细控制，效果更好
  
- ⚠️ **可选**：从头到尾都用 `1`
  - 一步到位，省去微调步骤
  - 但可能收敛较慢，需要更多epoch

### **Q2: 什么时候启用 `use_wp_gru=1`？**

**A:** **建议永远不启用**（除非你在用PlanT模型）

- `use_controller_input_prediction=1` 和 `use_wp_gru=1` 是两种**互斥**的输出表示
- 你的测试已经证明 `use_controller_input_prediction=1` 有效
- `use_wp_gru=1` 是PlanT模型的特殊配置，不适用于TransFuser

### **Q3: 预训练结束后需要改什么参数？**

**A:** 微调时需要修改：

```bash
# 从这个（预训练）
--use_controller_input_prediction 0 \
--use_wp_gru 0 \
--continue_epoch 0 \
--epochs 30 \
--lr 3e-4

# 改成这个（微调）
--use_controller_input_prediction 1 \  # ✅ 改成1
--use_wp_gru 0 \                       # ❌ 保持0
--continue_epoch 1 \                   # ✅ 改成1
--load_file /path/to/model_0029.pth \  # ✅ 加载预训练模型
--epochs 50 \                          # ✅ 总epoch数
--lr 1e-4                              # ✅ 更小的学习率
```

### **Q4: 可以跳过预训练，直接正式训练吗？**

**A:** 可以！就像你的测试脚本一样：

```bash
# shell_train.sh（一步到位）
--use_controller_input_prediction 1 \
--use_wp_gru 0 \
--continue_epoch 0 \  # 从头训练
--epochs 100          # 训练更多epoch
```

但**两阶段训练通常效果更好**：
- ✅ 预训练快速建立特征表示
- ✅ 微调专注于驾驶策略
- ✅ 总训练时间可能更短

---

## 🎓 理论基础

### **为什么要两阶段训练？**

1. **预训练阶段（简单任务）**：
   - 学习4相机+LiDAR的多模态融合
   - 学习语义分割、深度估计等辅助任务
   - 学习BEV特征表示
   - **不需要**学习复杂的控制策略

2. **微调阶段（完整任务）**：
   - 在预训练的特征基础上
   - 学习目标速度分类
   - 学习路径回归
   - 学习检查点预测
   - 学习完整的端到端驾驶

### **类比：**
- **预训练** = 学会看懂路况（视觉理解）
- **微调** = 学会开车（控制策略）

---

## 📝 快速参考

| 训练阶段 | `use_controller_input_prediction` | `use_wp_gru` | `continue_epoch` | 学习率 | Epochs |
|---------|-----------------------------------|--------------|------------------|--------|--------|
| 预训练 | 0 | 0 | 0 | 3e-4 | 30 |
| 微调 | 1 | 0 | 1 + `--load_file` | 1e-4 | 50 |
| 一步到位 | 1 | 0 | 0 | 3e-4 → 1e-4 | 100+ |

---

## 🚀 下一步

1. ✅ 运行预训练：`sbatch slurm_train.sh`
2. ⏳ 等待30 epochs（~7天）
3. 📝 修改配置为微调模式
4. ✅ 运行微调：`sbatch slurm_finetune.sh`
5. 🎯 评估模型：`bash run_evaluation.sh`

---

**最后建议：保持 `use_wp_gru=0`，专注于 `use_controller_input_prediction` 的训练策略！**

