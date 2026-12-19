# 视寻 AI · 模型文件与授权

三套模型均为预训练模型，未微调。清单仅列本地推理所需的模型、配置、分词器和原始模型卡。权重未修改；前两套是 safetensors，第三套是固定散列的 PyTorch 权重。许可证原文见 [Apache-2.0.txt](Apache-2.0.txt) 和 [BLIP-BSD-3-Clause.txt](BLIP-BSD-3-Clause.txt)。

| 模型 | 作者 / 发布者 | 本地目录 | 模型卡许可证 |
|---|---|---|---|
| [SigLIP 2 Base Patch 16 224](https://huggingface.co/google/siglip2-base-patch16-224/tree/75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2) | Google；Tschannen 等 | [models/siglip2](../models/siglip2/README.md) | Apache-2.0 |
| [RT-DETR R18vd](https://huggingface.co/PekingU/rtdetr_r18vd/tree/ac77a11ff0170a41b771c03264987f8ce2b0d753) | PekingU；Zhao 等 | [models/rtdetr](../models/rtdetr/README.md) | Apache-2.0 |
| [BLIP-ITM Base COCO](BLIP.md) | Salesforce；Li 等 | [models/blip](../models/blip/README.md) | BSD-3-Clause |

- 论文：[SigLIP 2](https://arxiv.org/abs/2502.14786)；[DETRs Beat YOLOs on Real-time Object Detection](https://arxiv.org/abs/2304.08069)。
- 首次准备：使用公开仓库的 hf-mirror.com 镜像；SigLIP 2 权重也从 [ModelScope 同名模型](https://modelscope.cn/models/google/siglip2-base-patch16-224) 获取，按源仓库 LFS SHA-256 校验完整文件。
- 文件完整性：在项目根目录执行 `runtime\python.exe tools\model_files.py`。默认只校验，不联网。所有文件的固定 SHA-256 和上游提交号均写在该脚本。
- 仅在明确需要联网补齐或修复模型文件时，为上述命令添加 `--download`，如使用镜像则再加 `--mirror`。应用本身不执行修复脚本。
- 内置模型卡是上游资料，含示范 URL 和示例代码；应用仅从本地加载模型，运行时不会执行模型卡中的示例。
- 内部实现使用 Hugging Face Transformers（Apache-2.0，Copyright 2018- The Hugging Face team），按图文相似度排序，分数不等于命中概率。
- RT-DETR 仅用于当前图片的 person 区域提取。整图和区域独立编码；同一描述的多个属性在同一特征行评分，不跨图片关联。可能混淆相邻物品、漏检遮挡或过小目标。遮挡、否定句、复杂空间关系需人工核对。
