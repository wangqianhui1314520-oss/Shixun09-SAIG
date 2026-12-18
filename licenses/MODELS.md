# 视寻 AI · 模型文件与授权

使用三套基础预训练模型和两套按需复核模型，未在本地训练或微调。前两套是 safetensors，第三套是固定散列的 PyTorch 权重。许可证原文见 [Apache-2.0.txt](Apache-2.0.txt) 和 [BLIP-BSD-3-Clause.txt](BLIP-BSD-3-Clause.txt)。

| 模型 | 作者 / 发布者 | 本地目录 | 模型卡许可证 |
|---|---|---|---|
| [SigLIP 2 Base Patch 16 224](https://huggingface.co/google/siglip2-base-patch16-224/tree/75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2) | Google；Tschannen 等 | [models/siglip2](../models/siglip2/README.md) | Apache-2.0 |
| [RT-DETR R18vd](https://huggingface.co/PekingU/rtdetr_r18vd/tree/ac77a11ff0170a41b771c03264987f8ce2b0d753) | PekingU；Zhao 等 | [models/rtdetr](../models/rtdetr/README.md) | Apache-2.0 |
| [BLIP-ITM Base COCO](BLIP.md) | Salesforce；Li 等 | [models/blip](../models/blip/README.md) | BSD-3-Clause |

- 论文：[SigLIP 2](https://arxiv.org/abs/2502.14786)；[DETRs Beat YOLOs on Real-time Object Detection](https://arxiv.org/abs/2304.08069)。
- 首次准备：使用公开仓库的 hf-mirror.com 镜像；SigLIP 2 权重也从 [ModelScope 同名模型](https://modelscope.cn/models/google/siglip2-base-patch16-224) 获取，按源仓库 LFS SHA-256 校验完整文件。
- 可选复核：[Grounding DINO Tiny ONNX](../vision/licenses/Grounding-DINO-NOTICE.txt)（IDEA Research，onnx-community 转换）与 [Qwen3-VL-4B-Instruct Q4_K_M](../vision/licenses/NOTICE.txt)（Qwen 团队）均为 [Apache-2.0](../vision/licenses/Qwen-Apache-2.0.txt)；推理组件 [llama.cpp](../vision/licenses/llama-MIT.txt) 为 MIT。原始来源声明中其他项目的样本、下载命令与测试数据不属于本次交付。
- 文件完整性：在项目根目录执行 `.\环境自检.cmd --full`，对照 [模型清单](../tools/weights.sha256) 只读核验全部 29 项，不联网。若文件缺失，请用完整离线包恢复。前端许可见 [frontend-licenses.txt](../web/dist/frontend-licenses.txt)。
- 内置模型卡是上游资料，含示范 URL 和示例代码；应用仅从本地加载模型，运行时不会执行模型卡中的示例。
- 内部实现使用 Hugging Face Transformers（Apache-2.0，Copyright 2018- The Hugging Face team），按图文相似度排序，分数不等于命中概率。
- RT-DETR 在单图提取人物区域，或在明确指定物件数量时估计可见数量。整图和区域独立编码，不进行人物跨图关联。可能混淆相邻物品、漏检遮挡或过小目标。遮挡、否定句、复杂空间关系需人工核对。
