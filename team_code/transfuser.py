"""
Implements the TransFuser vision backbone.
"""

import math
import torch
from torch import nn
import torch.nn.functional as F
import timm
from video_swin_transformer import SwinTransformer3D
import transfuser_utils as t_u
from video_resnet import VideoResNet
import copy


class TransfuserBackbone(nn.Module):
  """
    Multi-scale Fusion Transformer for image + LiDAR feature fusion
    """

  def __init__(self, config):
    super().__init__()
    self.config = config

    # Adjust input channels for multi-camera concatenation
    in_channels = 3  # Default RGB
    use_multi_camera_concat = hasattr(config, 'use_multi_camera_concat') and config.use_multi_camera_concat
    if use_multi_camera_concat:
      in_channels = 12  # 4 cameras × 3 RGB channels

    # When using multi-camera concat with 12 channels, we need special handling for pretrained weights
    # Note: timm will automatically modify the first layer, but pretrained weights won't work directly
    # We create without pretrained first, then manually initialize from pretrained 3-channel model
    if use_multi_camera_concat:
      # Create 12-channel model without pretrained (since input channels changed)
      self.image_encoder = timm.create_model(config.image_architecture, pretrained=False, features_only=True, in_chans=in_channels)
      # Get pretrained 3-channel model to extract weights
      pretrained_model = timm.create_model(config.image_architecture, pretrained=True, features_only=True, in_chans=3)
      # Intelligently initialize first layer and copy remaining layers
      self._init_first_layer_from_pretrained(pretrained_model, self.image_encoder)
      self._copy_remaining_layers(pretrained_model, self.image_encoder)
      # Clean up pretrained model
      del pretrained_model
    else:
      # Standard 3-channel input, can use pretrained weights directly
      self.image_encoder = timm.create_model(config.image_architecture, pretrained=True, features_only=True, in_chans=in_channels)

    self.lidar_video = False
    if config.lidar_architecture in ('video_resnet18', 'video_swin_tiny'):
      self.lidar_video = True

    if config.use_ground_plane:
      in_channels = 2 * config.lidar_seq_len
    else:
      in_channels = config.lidar_seq_len

    self.avgpool_img = nn.AdaptiveAvgPool2d((self.config.img_vert_anchors, self.config.img_horz_anchors))

    if config.lidar_architecture == 'video_resnet18':
      self.lidar_encoder = VideoResNet(in_channels=1 + int(config.use_ground_plane), pretrained=False)
      self.global_pool_lidar = nn.AdaptiveAvgPool3d(output_size=1)
      self.avgpool_lidar = nn.AdaptiveAvgPool3d((None, self.config.lidar_vert_anchors, self.config.lidar_horz_anchors))
      lidar_time_frames = [config.lidar_seq_len, 3, 2, 1]

    elif config.lidar_architecture == 'video_swin_tiny':
      self.lidar_encoder = SwinTransformer3D(pretrained=False,
                                             pretrained2d=False,
                                             in_chans=1 + int(config.use_ground_plane))
      self.global_pool_lidar = nn.AdaptiveAvgPool3d(output_size=1)
      self.avgpool_lidar = nn.AdaptiveAvgPool3d((None, self.config.lidar_vert_anchors, self.config.lidar_horz_anchors))
      lidar_time_frames = [3, 3, 3, 3]
    else:
      self.lidar_encoder = timm.create_model(config.lidar_architecture,
                                             pretrained=False,
                                             in_chans=in_channels,
                                             features_only=True)
      self.global_pool_lidar = nn.AdaptiveAvgPool2d(output_size=1)
      self.avgpool_lidar = nn.AdaptiveAvgPool2d((self.config.lidar_vert_anchors, self.config.lidar_horz_anchors))
      lidar_time_frames = [1, 1, 1, 1]

    self.global_pool_img = nn.AdaptiveAvgPool2d(output_size=1)
    start_index = 0
    # Some networks have a stem layer
    if len(self.image_encoder.return_layers) > 4:
      start_index += 1
    self.transformers = nn.ModuleList([
        GPT(n_embd=self.image_encoder.feature_info.info[start_index + i]['num_chs'],
            config=config,
            lidar_video=self.lidar_video,
            lidar_time_frames=lidar_time_frames[i]) for i in range(4)
    ])

    if self.lidar_video:
      self.lidar_channel_to_img = nn.ModuleList([
          nn.Conv3d(self.lidar_encoder.feature_info.info[start_index + i]['num_chs'],
                    self.image_encoder.feature_info.info[start_index + i]['num_chs'],
                    kernel_size=1) for i in range(4)
      ])
      self.img_channel_to_lidar = nn.ModuleList([
          nn.Conv3d(self.image_encoder.feature_info.info[start_index + i]['num_chs'],
                    self.lidar_encoder.feature_info.info[start_index + i]['num_chs'],
                    kernel_size=1) for i in range(4)
      ])

    else:
      self.lidar_channel_to_img = nn.ModuleList([
          nn.Conv2d(self.lidar_encoder.feature_info.info[start_index + i]['num_chs'],
                    self.image_encoder.feature_info.info[start_index + i]['num_chs'],
                    kernel_size=1) for i in range(4)
      ])
      self.img_channel_to_lidar = nn.ModuleList([
          nn.Conv2d(self.image_encoder.feature_info.info[start_index + i]['num_chs'],
                    self.lidar_encoder.feature_info.info[start_index + i]['num_chs'],
                    kernel_size=1) for i in range(4)
      ])

    self.num_image_features = self.image_encoder.feature_info.info[start_index + 3]['num_chs']
    # Typical encoders down-sample by a factor of 32
    self.perspective_upsample_factor = self.image_encoder.feature_info.info[
        start_index + 3]['reduction'] // self.config.perspective_downsample_factor

    # Camera Positional Encoding: Add learnable positional embeddings for each camera
    # This helps the model distinguish which camera (front/left/right/rear) each feature comes from
    self.use_camera_pos_encoding = getattr(config, 'use_camera_pos_encoding', False)
    if self.use_camera_pos_encoding and config.camera_360_count > 1:
      # Create learnable positional embeddings for each camera
      # Shape: (num_cameras, channels, height, width)
      # Will be broadcast and added to input images before backbone processing
      camera_pos_init_std = getattr(config, 'camera_pos_encoding_init_std', 0.02)
      
      # For multi-camera concat mode, positional encoding is added before concatenation
      if use_multi_camera_concat:
        # Each camera gets 3-channel positional encoding (will be added before concat)
        self.camera_pos_embeds = nn.ParameterList([
            nn.Parameter(torch.zeros(1, 3, config.cropped_height, config.cropped_width))
            for _ in range(config.camera_360_count)
        ])
      else:
        # For separate processing mode, also use 3-channel positional encoding
        self.camera_pos_embeds = nn.ParameterList([
            nn.Parameter(torch.zeros(1, 3, config.cropped_height, config.cropped_width))
            for _ in range(config.camera_360_count)
        ])
      
      # Initialize with small random values
      for embed in self.camera_pos_embeds:
        nn.init.trunc_normal_(embed, std=camera_pos_init_std)
      
      print(f"✅ Camera Positional Encoding enabled for {config.camera_360_count} cameras "
            f"with shape (1, 3, {config.cropped_height}, {config.cropped_width})")

    if self.config.transformer_decoder_join:
      self.num_features = self.lidar_encoder.feature_info.info[start_index + 3]['num_chs']
    else:
      if self.config.add_features:
        self.lidar_to_img_features_end = nn.Linear(self.lidar_encoder.feature_info.info[start_index + 3]['num_chs'],
                                                   self.image_encoder.feature_info.info[start_index + 3]['num_chs'])
        # Number of features the encoder produces.
        self.num_features = self.image_encoder.feature_info.info[start_index + 3]['num_chs']
      else:
        # Number of features the encoder produces.
        self.num_features = self.image_encoder.feature_info.info[start_index + 3]['num_chs'] + \
                            self.lidar_encoder.feature_info.info[start_index + 3]['num_chs']

    # FPN fusion
    channel = self.config.bev_features_chanels
    self.relu = nn.ReLU(inplace=True)
    # top down
    if self.config.detect_boxes or self.config.use_bev_semantic:
      self.upsample = nn.Upsample(scale_factor=self.config.bev_upsample_factor, mode='bilinear', align_corners=False)
      self.upsample2 = nn.Upsample(size=(self.config.lidar_resolution_height // self.config.bev_down_sample_factor,
                                         self.config.lidar_resolution_width // self.config.bev_down_sample_factor),
                                   mode='bilinear',
                                   align_corners=False)

      self.up_conv5 = nn.Conv2d(channel, channel, (3, 3), padding=1)
      self.up_conv4 = nn.Conv2d(channel, channel, (3, 3), padding=1)

      # lateral
      self.c5_conv = nn.Conv2d(self.lidar_encoder.feature_info.info[start_index + 3]['num_chs'], channel, (1, 1))

  def _init_first_layer_from_pretrained(self, pretrained_model, target_model):
    """
    Initialize the first layer of target_model from pretrained_model when input channels change.
    Strategy: Copy the 3-channel pretrained weights 4 times (for 4 cameras) and normalize by 4.
    
    This ensures that the output magnitude remains similar to the pretrained model,
    while allowing the model to learn to fuse information from 4 cameras.
    
    Note: First layer might be named differently in different architectures:
    - ResNet: conv1 (or stem.0)
    - EfficientNet: conv_stem
    - Vision Transformer: patch_embed.proj
    """
    # Find the first convolutional layer in both models by searching for layers with matching patterns
    first_layer_pretrained = None
    first_layer_target = None
    first_layer_path = None
    
    # Search for first Conv2d/Conv3d with 3 input channels in pretrained model
    for name, module in pretrained_model.named_modules():
      if isinstance(module, (nn.Conv2d, nn.Conv3d)) and module.in_channels == 3:
        first_layer_pretrained = module
        first_layer_path = name
        break
    
    if first_layer_pretrained is None:
      print("Warning: Could not find first layer (3 input channels) in pretrained model, using default initialization")
      return
    
    # Find corresponding layer in target model (same path, but with 12 input channels)
    # First try to find by path name
    try:
      target_module = target_model
      for attr in first_layer_path.split('.'):
        target_module = getattr(target_module, attr)
      if isinstance(target_module, (nn.Conv2d, nn.Conv3d)) and target_module.in_channels == 12:
        first_layer_target = target_module
    except AttributeError:
      pass
    
    # If not found by path, search for first Conv with 12 input channels
    if first_layer_target is None:
      for name, module in target_model.named_modules():
        if isinstance(module, (nn.Conv2d, nn.Conv3d)) and module.in_channels == 12:
          first_layer_target = module
          break
    
    if first_layer_target is None:
      print("Warning: Could not find first layer (12 input channels) in target model, using default initialization")
      return
    
    # Verify dimensions match (except input channels)
    if (first_layer_target.out_channels != first_layer_pretrained.out_channels or
        first_layer_target.kernel_size != first_layer_pretrained.kernel_size or
        first_layer_target.stride != first_layer_pretrained.stride or
        first_layer_target.padding != first_layer_pretrained.padding):
      print("Warning: First layer dimensions don't match (except input channels), using default initialization")
      return
    
    # Initialize: Copy pretrained weights 4 times and normalize by 4
    # This keeps the output magnitude similar to the original pretrained model
    with torch.no_grad():
      if isinstance(first_layer_target, nn.Conv2d) and isinstance(first_layer_pretrained, nn.Conv2d):
        # Shape: (out_channels, in_channels, kernel_h, kernel_w)
        # Copy 3-channel weights 4 times to get 12 channels
        pretrained_weight = first_layer_pretrained.weight.data  # (out_channels, 3, H, W)
        new_weight = pretrained_weight.repeat(1, 4, 1, 1)  # (out_channels, 12, H, W)
        # Normalize by 4 to maintain similar output magnitude
        new_weight = new_weight / 4.0
        first_layer_target.weight.data = new_weight
        
        # Copy bias if exists
        if first_layer_target.bias is not None and first_layer_pretrained.bias is not None:
          first_layer_target.bias.data = first_layer_pretrained.bias.data.clone()
      elif isinstance(first_layer_target, nn.Conv3d) and isinstance(first_layer_pretrained, nn.Conv3d):
        # Similar for 3D conv
        pretrained_weight = first_layer_pretrained.weight.data  # (out_channels, 3, D, H, W)
        new_weight = pretrained_weight.repeat(1, 4, 1, 1, 1)  # (out_channels, 12, D, H, W)
        new_weight = new_weight / 4.0
        first_layer_target.weight.data = new_weight
        if first_layer_target.bias is not None and first_layer_pretrained.bias is not None:
          first_layer_target.bias.data = first_layer_pretrained.bias.data.clone()

  def _copy_remaining_layers(self, pretrained_model, target_model):
    """
    Copy weights from pretrained_model to target_model for all layers except the first layer.
    """
    pretrained_dict = pretrained_model.state_dict()
    target_dict = target_model.state_dict()
    
    # Filter out first layer weights
    filtered_dict = {}
    for k, v in pretrained_dict.items():
      # Skip first layer (usually conv1, conv_stem, etc.)
      if any(name in k for name in ['conv1', 'conv_stem', 'stem.0', 'patch_embed.proj']):
        continue
      if k in target_dict and target_dict[k].shape == v.shape:
        filtered_dict[k] = v
    
    # Update target model
    target_dict.update(filtered_dict)
    target_model.load_state_dict(target_dict, strict=False)

  def top_down(self, x):

    p5 = self.relu(self.c5_conv(x))
    p4 = self.relu(self.up_conv5(self.upsample(p5)))
    p3 = self.relu(self.up_conv4(self.upsample2(p4)))

    return p3

  def forward(self, image, lidar):
    '''
        Image + LiDAR feature fusion using transformers
        Args:
            image_list (list): list of input images
            lidar_list (list): list of input LiDAR BEV
        '''
    # Add camera positional encoding before processing
    # This helps the model distinguish which camera each feature comes from
    if self.use_camera_pos_encoding:
      image_with_pos = []
      for cam_idx, img in enumerate(image):
        # Add learnable positional encoding for this camera
        # The positional encoding is broadcast to match batch size
        img_with_pos = img + self.camera_pos_embeds[cam_idx].expand(img.shape[0], -1, -1, -1)
        image_with_pos.append(img_with_pos)
      image = image_with_pos
    
    # Process each camera view separately
    if self.config.normalize_imagenet:
      image_features_list = [t_u.normalize_imagenet(img) for img in image]
    else:
      image_features_list = image

    if self.lidar_video:
      batch_size = lidar.shape[0]
      lidar_features = lidar.view(batch_size, -1, self.config.lidar_seq_len, self.config.lidar_resolution_height,
                                  self.config.lidar_resolution_width)
    else:
      lidar_features = lidar

    # Create separate iterators for each camera view
    image_layers_list = [iter(self.image_encoder.items()) for _ in image_features_list]

    # Process stem layer for each camera view (if present)
    if len(self.image_encoder.return_layers) > 4:
      new_image_features = []
      for layers, img_feat in zip(image_layers_list, image_features_list):
        img_feat = self.forward_layer_block(layers, self.image_encoder.return_layers, img_feat)
        new_image_features.append(img_feat)
      image_features_list = new_image_features

    # Process LiDAR stem layer
    lidar_layers = iter(self.lidar_encoder.items())
    if len(self.lidar_encoder.return_layers) > 4:
      lidar_features = self.forward_layer_block(lidar_layers, self.lidar_encoder.return_layers, lidar_features)

    # Loop through the 4 blocks of the network, processing all cameras at each layer
    for i in range(4):
      # Process this layer for each camera view
      new_image_features = []
      for layers, img_feat in zip(image_layers_list, image_features_list):
        img_feat = self.forward_layer_block(layers, self.image_encoder.return_layers, img_feat)
        new_image_features.append(img_feat)
      image_features_list = new_image_features
      
      # Average features from all camera views at this layer for fusion
      image_features = torch.mean(torch.stack(image_features_list), dim=0)
      
      # Process LiDAR at this layer
      lidar_features = self.forward_layer_block(lidar_layers, self.lidar_encoder.return_layers, lidar_features)

      # Fuse averaged image and lidar features at this layer
      image_features, lidar_features = self.fuse_features(image_features, lidar_features, i)
    
    # Keep individual camera features for auxiliary tasks (from the last layer)
    image_feature_grids = image_features_list

    if self.config.detect_boxes or self.config.use_bev_semantic:
      # Average together any remaining temporal channels
      if self.lidar_video:
        lidar_features = torch.mean(lidar_features, dim=2)
      x4 = lidar_features

    image_feature_grid = None
    if self.config.use_semantic or self.config.use_depth:
      image_feature_grid = image_features

    if self.config.transformer_decoder_join:
      fused_features = lidar_features
    else:
      image_features = self.global_pool_img(image_features)
      image_features = torch.flatten(image_features, 1)
      lidar_features = self.global_pool_lidar(lidar_features)
      lidar_features = torch.flatten(lidar_features, 1)

      if self.config.add_features:
        lidar_features = self.lidar_to_img_features_end(lidar_features)
        fused_features = image_features + lidar_features
      else:
        fused_features = torch.cat((image_features, lidar_features), dim=1)

    if self.config.detect_boxes or self.config.use_bev_semantic:
      features = self.top_down(x4)
    else:
      features = None

    return features, fused_features, image_feature_grids

  def forward_layer_block(self, layers, return_layers, features):
    """
    Run one forward pass to a block of layers from a TIMM neural network and returns the result.
    Advances the whole network by just one block
    :param layers: Iterator starting at the current layer block
    :param return_layers: TIMM dictionary describing at which intermediate layers features are returned.
    :param features: Input features
    :return: Processed features
    """
    for name, module in layers:
      features = module(features)
      if name in return_layers:
        break
    return features

  def fuse_features(self, image_features, lidar_features, layer_idx):
    """
    Perform a TransFuser feature fusion block using a Transformer module.
    :param image_features: Features from the image branch
    :param lidar_features: Features from the LiDAR branch
    :param layer_idx: Transformer layer index.
    :return: image_features and lidar_features with added features from the other branch.
    """
    image_embd_layer = self.avgpool_img(image_features)
    lidar_embd_layer = self.avgpool_lidar(lidar_features)

    lidar_embd_layer = self.lidar_channel_to_img[layer_idx](lidar_embd_layer)

    image_features_layer, lidar_features_layer = self.transformers[layer_idx](image_embd_layer, lidar_embd_layer)

    lidar_features_layer = self.img_channel_to_lidar[layer_idx](lidar_features_layer)

    image_features_layer = F.interpolate(image_features_layer,
                                         size=(image_features.shape[2], image_features.shape[3]),
                                         mode='bilinear',
                                         align_corners=False)
    if self.lidar_video:
      lidar_features_layer = F.interpolate(lidar_features_layer,
                                           size=(lidar_features.shape[2], lidar_features.shape[3],
                                                 lidar_features.shape[4]),
                                           mode='trilinear',
                                           align_corners=False)
    else:
      lidar_features_layer = F.interpolate(lidar_features_layer,
                                           size=(lidar_features.shape[2], lidar_features.shape[3]),
                                           mode='bilinear',
                                           align_corners=False)
    image_features = image_features + image_features_layer
    lidar_features = lidar_features + lidar_features_layer

    return image_features, lidar_features


class GPT(nn.Module):
  """  the full GPT language backbone, with a context size of block_size """

  def __init__(self, n_embd, config, lidar_video, lidar_time_frames):
    super().__init__()
    self.n_embd = n_embd
    # We currently only support seq len 1
    self.seq_len = 1
    self.lidar_video = lidar_video
    self.lidar_seq_len = config.lidar_seq_len
    self.config = config
    self.lidar_time_frames = lidar_time_frames

    # positional embedding parameter (learnable), image + lidar
    self.pos_emb = nn.Parameter(
        torch.zeros(
            1, self.seq_len * self.config.img_vert_anchors * self.config.img_horz_anchors +
            lidar_time_frames * self.config.lidar_vert_anchors * self.config.lidar_horz_anchors, self.n_embd))

    self.drop = nn.Dropout(config.embd_pdrop)

    # transformer
    self.blocks = nn.Sequential(*[
        Block(n_embd, config.n_head, config.block_exp, config.attn_pdrop, config.resid_pdrop)
        for layer in range(config.n_layer)
    ])

    # decoder head
    self.ln_f = nn.LayerNorm(n_embd)

    self.apply(self._init_weights)

  def _init_weights(self, module):
    if isinstance(module, nn.Linear):
      module.weight.data.normal_(mean=self.config.gpt_linear_layer_init_mean, std=self.config.gpt_linear_layer_init_std)
      if module.bias is not None:
        module.bias.data.zero_()
    elif isinstance(module, nn.LayerNorm):
      module.bias.data.zero_()
      module.weight.data.fill_(self.config.gpt_layer_norm_init_weight)

  def forward(self, image_tensor, lidar_tensor):
    """
        Args:
            image_tensor (tensor): B*4*seq_len, C, H, W
            lidar_tensor (tensor): B*seq_len, C, H, W
        """

    bz = lidar_tensor.shape[0]
    if self.lidar_video:
      lidar_h, lidar_w = lidar_tensor.shape[3:5]
    else:
      lidar_h, lidar_w = lidar_tensor.shape[2:4]

    img_h, img_w = image_tensor.shape[2:4]

    assert self.seq_len == 1
    image_tensor = image_tensor.permute(0, 2, 3, 1).contiguous().view(bz, -1, self.n_embd)
    if self.lidar_video:
      lidar_tensor = lidar_tensor.permute(0, 2, 3, 4, 1).contiguous().view(bz, -1, self.n_embd)
    else:
      lidar_tensor = lidar_tensor.permute(0, 2, 3, 1).contiguous().view(bz, -1, self.n_embd)

    token_embeddings = torch.cat((image_tensor, lidar_tensor), dim=1)

    x = self.drop(self.pos_emb + token_embeddings)
    x = self.blocks(x)  # (B, an * T, C)
    x = self.ln_f(x)  # (B, an * T, C)

    image_tensor_out = x[:, :self.seq_len * self.config.img_vert_anchors * self.config.img_horz_anchors, :].view(
        bz * self.seq_len, img_h, img_w, -1).permute(0, 3, 1, 2).contiguous()
    if self.lidar_video:
      lidar_tensor_out = x[:, self.seq_len * self.config.img_vert_anchors * self.config.img_horz_anchors:, :].view(
          bz, self.lidar_time_frames, lidar_h, lidar_w, -1).permute(0, 4, 1, 2, 3).contiguous()

    else:
      lidar_tensor_out = x[:, self.seq_len * self.config.img_vert_anchors * self.config.img_horz_anchors:, :].view(
          bz, lidar_h, lidar_w, -1).permute(0, 3, 1, 2).contiguous()

    return image_tensor_out, lidar_tensor_out


class SelfAttention(nn.Module):
  """
    A vanilla multi-head masked self-attention layer with a projection at the
    end.
    """

  def __init__(self, n_embd, n_head, attn_pdrop, resid_pdrop):
    super().__init__()
    assert n_embd % n_head == 0
    # key, query, value projections for all heads
    self.key = nn.Linear(n_embd, n_embd)
    self.query = nn.Linear(n_embd, n_embd)
    self.value = nn.Linear(n_embd, n_embd)
    # regularization
    self.dropout = attn_pdrop
    self.resid_drop = nn.Dropout(resid_pdrop)
    # output projection
    self.proj = nn.Linear(n_embd, n_embd)
    self.n_head = n_head

  def forward(self, x):
    b, t, c = x.size()

    # calculate query, key, values for all heads in batch and move head
    # forward to be the batch dim
    k = self.key(x).view(b, t, self.n_head, c // self.n_head).transpose(1, 2)  # (b, nh, t, hs)
    q = self.query(x).view(b, t, self.n_head, c // self.n_head).transpose(1, 2)  # (b, nh, t, hs)
    v = self.value(x).view(b, t, self.n_head, c // self.n_head).transpose(1, 2)  # (b, nh, t, hs)

    # self-attend: (b, nh, t, hs) x (b, nh, hs, t) -> (b, nh, t, t)
    # efficient attention using Flash Attention CUDA kernels
    y = torch.nn.functional.scaled_dot_product_attention(q,
                                                         k,
                                                         v,
                                                         attn_mask=None,
                                                         dropout_p=self.dropout if self.training else 0,
                                                         is_causal=False)

    y = y.transpose(1, 2).contiguous().view(b, t, c)  # re-assemble all head outputs side by side

    # output projection
    y = self.resid_drop(self.proj(y))
    return y


class Block(nn.Module):
  """ an unassuming Transformer block """

  def __init__(self, n_embd, n_head, block_exp, attn_pdrop, resid_pdrop):
    super().__init__()
    self.ln1 = nn.LayerNorm(n_embd)
    self.ln2 = nn.LayerNorm(n_embd)
    self.attn = SelfAttention(n_embd, n_head, attn_pdrop, resid_pdrop)
    self.mlp = nn.Sequential(
        nn.Linear(n_embd, block_exp * n_embd),
        nn.ReLU(True),  # changed from GELU
        nn.Linear(block_exp * n_embd, n_embd),
        nn.Dropout(resid_pdrop),
    )

  def forward(self, x):
    x = x + self.attn(self.ln1(x))
    x = x + self.mlp(self.ln2(x))

    return x


class MultiheadAttentionWithAttention(nn.Module):
  """
    MultiheadAttention that also return attention weights
    """

  def __init__(self, n_embd, n_head, pdrop):
    super().__init__()
    assert n_embd % n_head == 0
    # key, query, value projections for all heads
    self.key = nn.Linear(n_embd, n_embd)
    self.query = nn.Linear(n_embd, n_embd)
    self.value = nn.Linear(n_embd, n_embd)
    # regularization
    self.dropout = pdrop
    self.resid_drop = nn.Dropout(pdrop)
    # output projection
    self.proj = nn.Linear(n_embd, n_embd)
    self.n_head = n_head

  def forward(self, q_in, k_in, v_in):
    b, t, c = q_in.size()
    _, t_mem, _ = k_in.size()

    # calculate query, key, values for all heads in batch and move head
    # forward to be the batch dim
    q = self.query(q_in).view(b, t, self.n_head, c // self.n_head).transpose(1, 2)  # (b, nh, t, hs)
    k = self.key(k_in).view(b, t_mem, self.n_head, c // self.n_head).transpose(1, 2)  # (b, nh, t, hs)
    v = self.value(v_in).view(b, t_mem, self.n_head, c // self.n_head).transpose(1, 2)  # (b, nh, t, hs)

    # self-attend: (b, nh, t, hs) x (b, nh, hs, t) -> (b, nh, t, t)
    att = (q @ k.transpose(-2, -1).contiguous()) * (1.0 / math.sqrt(k.size(-1)))

    # causal self-attention; Self-attend: (B, nh, T, hs) x (B, nh, hs, T) -> (B, nh, T, T)
    # efficient attention using Flash Attention CUDA kernels
    y = torch.nn.functional.scaled_dot_product_attention(q,
                                                         k,
                                                         v,
                                                         attn_mask=None,
                                                         dropout_p=self.dropout if self.training else 0,
                                                         is_causal=False)

    y = y.transpose(1, 2).contiguous().view(b, t, c)  # re-assemble all head outputs side by side

    # output projection
    y = self.resid_drop(self.proj(y))
    attention = torch.mean(att, dim=1)  # Average attention over heads
    return y, attention


class TransformerDecoderLayerWithAttention(nn.Module):
  """ A Transformer decoder that returns the attentions."""

  def __init__(self, d_model, nhead, dim_feedforward=2048, dropout=0.1, activation=F.relu, layer_norm_eps=1e-5):
    super().__init__()
    self.self_attn = MultiheadAttentionWithAttention(d_model, nhead, dropout)
    self.multihead_attn = MultiheadAttentionWithAttention(d_model, nhead, dropout)
    self.linear1 = nn.Linear(d_model, dim_feedforward)
    self.dropout = nn.Dropout(dropout)
    self.linear2 = nn.Linear(dim_feedforward, d_model)

    self.norm1 = nn.LayerNorm(d_model, eps=layer_norm_eps)
    self.norm2 = nn.LayerNorm(d_model, eps=layer_norm_eps)
    self.norm3 = nn.LayerNorm(d_model, eps=layer_norm_eps)
    self.dropout1 = nn.Dropout(dropout)
    self.dropout2 = nn.Dropout(dropout)
    self.dropout3 = nn.Dropout(dropout)

    self.activation = activation

  def forward(self, tgt, memory):
    x = tgt
    tmp, _ = self.self_attn(x, x, x)
    x = self.norm1(x + self.dropout1(tmp))
    tmp, attention = self.multihead_attn(x, memory, memory)
    x = self.norm2(x + self.dropout2(tmp))
    tmp = self.linear2(self.dropout(self.activation(self.linear1(x))))
    x = self.norm3(x + self.dropout3(tmp))

    return x, attention


class TransformerDecoderWithAttention(nn.Module):
  """ A Transformer decoder that returns the attentions."""

  def __init__(self, layers, num_layers, norm=None):
    super().__init__()
    self.layers = nn.ModuleList([copy.deepcopy(layers) for i in range(num_layers)])
    self.num_layers = num_layers
    self.norm = norm

  def forward(self, queries, memory):
    output = queries
    attentions = []
    for mod in self.layers:
      output, attention = mod(output, memory)
      attentions.append(attention)

    if self.norm is not None:
      output = self.norm(output)

    avg_attention = torch.mean(torch.stack(attentions), dim=0)
    return output, avg_attention
