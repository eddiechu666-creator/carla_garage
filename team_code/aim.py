"""
Implements the AIM vision backbone.
"""
import torch
from torch import nn
import timm
import transfuser_utils as t_u


class AIMBackbone(nn.Module):
  """
    Processes an image with an ImageNet architecture and returns features (grid).
    """

  def __init__(self, config):
    super().__init__()
    self.config = config

    self.image_encoder = timm.create_model(config.image_architecture, pretrained=True, features_only=True)

    self.global_pool_img = nn.AdaptiveAvgPool2d(output_size=1)
    start_index = 0
    # Some networks have a stem layer
    if len(self.image_encoder.return_layers) > 4:
      start_index += 1

    self.num_image_features = self.image_encoder.feature_info.info[start_index + 3]['num_chs']
    self.num_features = self.image_encoder.feature_info.info[start_index + 3]['num_chs']

    # Camera Positional Encoding: Add learnable positional embeddings for each camera
    self.use_camera_pos_encoding = getattr(config, 'use_camera_pos_encoding', False)
    if self.use_camera_pos_encoding and config.camera_360_count > 1:
      camera_pos_init_std = getattr(config, 'camera_pos_encoding_init_std', 0.02)
      
      # Create learnable positional embeddings for each camera (3-channel RGB)
      self.camera_pos_embeds = nn.ParameterList([
          nn.Parameter(torch.zeros(1, 3, config.cropped_height, config.cropped_width))
          for _ in range(config.camera_360_count)
      ])
      
      # Initialize with small random values
      for embed in self.camera_pos_embeds:
        nn.init.trunc_normal_(embed, std=camera_pos_init_std)
      
      print(f"✅ [AIM] Camera Positional Encoding enabled for {config.camera_360_count} cameras")

  def forward(self, image_list):
    """standard forward pass"""
    # Add camera positional encoding before processing
    if self.use_camera_pos_encoding:
      image_with_pos = []
      for cam_idx, img in enumerate(image_list):
        img_with_pos = img + self.camera_pos_embeds[cam_idx].expand(img.shape[0], -1, -1, -1)
        image_with_pos.append(img_with_pos)
      image_list = image_with_pos
    
    # Process each camera view through the image encoder to get features for auxiliary tasks
    image_feature_grids = []
    for image in image_list:
    if self.config.normalize_imagenet:
      image_features = t_u.normalize_imagenet(image)
    else:
      image_features = image

    # Generate an iterator for all the layers in the network that one can loop through.
    image_layers = iter(self.image_encoder.items())

    # Stem layer.
    # In some architectures the stem is not a return layer, so we need to skip it.
    if len(self.image_encoder.return_layers) > 4:
      image_features = self.forward_layer_block(image_layers, self.image_encoder.return_layers, image_features)

    # Loop through the 4 blocks of the network.
    for _ in range(4):
      image_features = self.forward_layer_block(image_layers, self.image_encoder.return_layers, image_features)

      image_feature_grids.append(image_features)

    # Average features from all camera views for fusion
    image_features = torch.mean(torch.stack(image_feature_grids), dim=0)

    image_feature_grid = None
    if self.config.use_semantic or self.config.use_depth:
      # Return all camera view features for auxiliary tasks
      image_feature_grid = image_feature_grids

    if self.config.transformer_decoder_join:
      fused_features = image_features
    else:
      image_features = self.global_pool_img(image_features)
      fused_features = torch.flatten(image_features, 1)

    return fused_features, image_feature_grid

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
