"""Pretrained BLIP image-text matching. In-memory token cache, not a training set."""
from collections import OrderedDict
from hashlib import sha256, file_digest
from pathlib import Path

import numpy as np
from PIL import Image

# Only load a pinned tensor-only checkpoint, never a user-supplied pickle.
CHECKPOINT = "017fb3e7f4e125f13a8a4717f1402dbe0d0bb877474b4a203db13a4447b0227f"


class Verifier:
    def __init__(self, path: Path, runtime):
        from transformers import BlipForImageTextRetrieval, BlipProcessor
        weights = path / "pytorch_model.bin"
        if not weights.is_file():
            raise RuntimeError("缺少 BLIP 图文核验模型，请检查完整离线包。")
        with weights.open("rb") as file:
            if file_digest(file, sha256).hexdigest() != CHECKPOINT:
                raise RuntimeError("BLIP 权重校验失败，请恢复离线包中的原始模型。")
        self.device, self.dtype, self.torch = runtime.device, runtime.dtype, runtime.torch
        self.processor = BlipProcessor.from_pretrained(path, local_files_only=True, use_fast=False)
        self.model = BlipForImageTextRetrieval.from_pretrained(
            path, local_files_only=True, use_safetensors=False, weights_only=True, dtype=self.dtype
        ).eval().to(self.device)
        self.cache = OrderedDict()

    def _image(self, view):
        path, rect = view
        with Image.open(path) as im:
            if rect:
                im = im.crop(tuple(round(x*y) for x, y in zip(rect, im.size*2)))
            return im.convert("RGB")

    def _vision(self, views):
        # A thumbnail's path contains its content hash. A crop is part of its key.
        missing = list(dict.fromkeys(view for view in views if view not in self.cache))
        for i in range(0, len(missing), 4):
            batch = missing[i:i+4]
            pixels = self.processor.image_processor(
                images=[self._image(v) for v in batch], return_tensors="pt"
            ).pixel_values.to(self.device, self.dtype)
            tokens = self.model.vision_model(pixel_values=pixels).last_hidden_state
            for view, feature in zip(batch, tokens):
                self.cache[view] = feature.clone()
        features = [self.cache[v] for v in views]
        for view in views:
            self.cache.move_to_end(view)
        while len(self.cache) > 56:
            self.cache.popitem(last=False)
        return features

    def compare(self, views, captions):
        """Return the ITM yes/no logit difference per image and prompt, not a probability."""
        torch = self.torch
        with torch.inference_mode():
            features = self._vision(views)
            pairs = [(f, text) for f in features for text in captions]
            margins = []
            for i in range(0, len(pairs), 8):
                batch = pairs[i:i+8]
                vision = torch.stack([feat for feat, _ in batch])
                tokens = self.processor.tokenizer(
                    [text for _, text in batch], padding=True, truncation=True,
                    max_length=64, return_tensors="pt"
                ).to(self.device)
                encoded = self.model.text_encoder(
                    input_ids=tokens.input_ids, attention_mask=tokens.attention_mask,
                    encoder_hidden_states=vision,
                    encoder_attention_mask=torch.ones(vision.shape[:2], dtype=torch.long, device=self.device)
                ).last_hidden_state
                logits = self.model.itm_head(encoded[:, 0, :]).float()
                margins.extend((logits[:, 1]-logits[:, 0]).cpu().tolist())
        return np.array(margins).reshape(len(views), len(captions))
