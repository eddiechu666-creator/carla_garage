# Backbone架构说明

## 一、框架基础

### 1. 使用的框架
- **TIMM (PyTorch Image Models)**: 使用`timm.create_model()`创建预训练的ImageNet模型作为图像编码器
- 支持的模型架构包括：ResNet、EfficientNet等（通过`config.image_architecture`配置）

### 2. Backbone类型
代码中有三种backbone选项：
- **TransFuser** (`transfuser.py`): 图像+LiDAR多模态融合
- **AIM** (`aim.py`): 纯图像处理
- **BevEncoder** (`bev_encoder.py`): BEV空间下的图像+LiDAR融合

---

## 二、输入格式

### 当前实现（4相机模式）
```python
# model.py中的调用
if self.config.backbone == 'transFuser':
    bev_feature_grid, fused_features, image_feature_grid = self.backbone(
        [rgb_front, rgb_left, rgb_right, rgb_back],  # 图像列表: List[Tensor]
        lidar_bev  # LiDAR BEV: Tensor
    )
```

#### 输入详细说明：

**1. 图像输入 (image_list)**
- **类型**: `List[torch.Tensor]` 或单个 `torch.Tensor`
- **当前**: 4个独立的RGB图像 `[rgb_front, rgb_left, rgb_right, rgb_back]`
- **形状**: 每个图像 `(batch_size, 3, height, width)`
- **处理方式**: 
  - 每个相机图像分别通过`image_encoder`提取特征
  - 然后将特征平均：`torch.mean(torch.stack(image_feature_grids), dim=0)`

**2. LiDAR输入 (lidar)**
- **类型**: `torch.Tensor`
- **形状**: 
  - 普通模式: `(batch_size, lidar_seq_len, lidar_resolution_height, lidar_resolution_width)`
  - Video模式: `(batch_size, channels, lidar_seq_len, H, W)`
- **仅在**: TransFuser和BevEncoder中使用

---

## 三、输出格式

### TransFuserBackbone输出
```python
return features, fused_features, image_feature_grids
```

1. **features** (bev_feature_grid)
   - **类型**: `torch.Tensor` 或 `None`
   - **形状**: `(batch_size, bev_features_chanels, H, W)` (当启用检测或BEV语义分割时)
   - **用途**: 用于目标检测、BEV语义分割等任务
   - **来源**: 通过FPN的top-down路径处理LiDAR特征得到

2. **fused_features**
   - **类型**: `torch.Tensor`
   - **形状**:
     - `transformer_decoder_join=True`: `(batch_size, lidar_features_channels, H, W)`
     - `transformer_decoder_join=False`: `(batch_size, flattened_features)`
   - **用途**: 用于后续的路径规划、速度预测等任务
   - **来源**: 图像和LiDAR特征经过Transformer融合后的结果

3. **image_feature_grids**
   - **类型**: `List[torch.Tensor]` 或 `None`
   - **形状**: 每个元素 `(batch_size, num_image_features, H, W)`
   - **用途**: 用于辅助监督任务（语义分割、深度估计）
   - **内容**: 4个相机各自的特征图列表

### AIMBackbone输出
```python
return fused_features, image_feature_grid
```

1. **fused_features**
   - **类型**: `torch.Tensor`
   - **形状**:
     - `transformer_decoder_join=True`: 特征网格
     - `transformer_decoder_join=False`: `(batch_size, num_features)` (全局池化后展平)
   - **用途**: 用于后续任务
   - **来源**: 4个相机特征平均后的结果

2. **image_feature_grid**
   - **类型**: `List[torch.Tensor]` 或 `None`
   - **形状**: 4个相机各自的特征图
   - **用途**: 辅助监督任务

### BevEncoder输出
```python
return features, fused_bev_features, image_feature_grids
```

1. **features**
   - **类型**: `torch.Tensor` 或 `None`
   - **形状**: `(batch_size, bev_features_chanels, H, W)`
   - **用途**: 目标检测、BEV语义分割

2. **fused_bev_features**
   - **类型**: `torch.Tensor`
   - **形状**: 类似TransFuser的fused_features
   - **来源**: BEV空间下的图像和LiDAR特征融合

3. **image_feature_grids**
   - **类型**: `List[torch.Tensor]`
   - **用途**: 辅助监督任务

---

## 四、内部处理流程

### TransFuser处理流程：
```
图像列表 [img1, img2, img3, img4]
    ↓ (分别通过image_encoder提取特征)
特征列表 [feat1, feat2, feat3, feat4]
    ↓ (平均特征)
平均图像特征
    ↓ (与LiDAR特征一起)
    ↓ (通过4个Transformer层逐层融合)
融合后的图像特征 + 融合后的LiDAR特征
    ↓ (根据配置选择输出格式)
输出: features, fused_features, image_feature_grids
```

### 关键组件：
1. **image_encoder**: TIMM模型，提取图像特征
2. **lidar_encoder**: TIMM模型或Video模型，提取LiDAR特征
3. **transformers**: 4个GPT模块，用于图像和LiDAR特征的多尺度融合
4. **fuse_features**: Transformer融合函数，使用注意力机制交换信息

---

## 五、关于拼接方案的问题

### 当前方案 vs 拼接方案

**当前方案（平均特征）**：
- 输入：4个独立的3通道图像
- 处理：分别提取特征后平均
- 优点：保留了各相机的独立性，可以用于辅助任务
- 缺点：简单平均可能丢失空间关系

**拼接方案（修改输入通道）**：
- 输入：1个12通道图像（4个相机拼接）
- 处理：直接通过修改输入层的backbone处理
- 优点：backbone可以学习相机间的空间关系
- 缺点：需要修改backbone的输入层，不能直接使用预训练权重

### 是否能与LiDAR融合？

**答案：可以！** 

拼接方案仍然可以与LiDAR进行多模态融合，因为：
1. TransFuser的融合机制在backbone之后
2. 拼接后的图像经过image_encoder后得到融合特征
3. 这个融合特征仍然可以与LiDAR特征通过Transformer融合
4. 融合逻辑不变，只是图像特征提取方式改变

**需要注意的是**：
- 12通道的输入层需要使用随机初始化（不能直接用ImageNet预训练权重）
- 或者只对第一层权重进行特殊初始化（将3通道预训练权重复制4次后归一化）

