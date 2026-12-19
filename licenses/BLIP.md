# BLIP 图文匹配模型 · 来源和使用说明

- 发布者：Salesforce，Junnan Li 等，2022。[模型卡](../models/blip/README.md) · [原始论文](https://arxiv.org/abs/2201.12086)。
- 模型：[Salesforce/blip-itm-base-coco，锁定仓库版本](https://huggingface.co/Salesforce/blip-itm-base-coco/tree/bed8ad38cb2d04a5a4bdf2d071b3c3c0a4aa724c)。模型卡声明 BSD-3-Clause。[原始许可](https://github.com/salesforce/BLIP/blob/main/LICENSE.txt) · [本地版权声明、条件与免责条款](BLIP-BSD-3-Clause.txt)，分发时应随附。
- 本地目录：`models/blip`。包含未改动的 PyTorch 权重、配置、图片预处理说明、BERT 分词器、词表和 README。下载时使用 hf-mirror.com 与 [ModelScope 同名模型](https://modelscope.cn/models/Salesforce/blip-itm-base-coco) 镜像；最终文件按上游指纹核验。
- [官方 PyTorch 权重文件](https://huggingface.co/Salesforce/blip-itm-base-coco/blob/bed8ad38cb2d04a5a4bdf2d071b3c3c0a4aa724c/pytorch_model.bin)：895,139,697 字节，SHA-256 为 `017fb3e7f4e125f13a8a4717f1402dbe0d0bb877474b4a203db13a4447b0227f`。该快照没有官方 safetensors 文件；本地使用 `weights_only=True`、`local_files_only=True` 加载。模型未在本地训练或微调。
- 完整性：项目根目录执行 `runtime\python.exe -B tools\model_files.py`，仅在本地按固定 SHA-256 校验三套模型共 20 个文件。如需联网恢复缺失或不匹配的权重，可显式加 `--download`；需镜像时另加 `--mirror`。正常使用无须联网。
- 用途：英文图文对的匹配度复核。输入本机图片和文本，输出每对的两类原始分数，用于辅助候选排序。该数值不是校准后的正确率，不能证明某人身份。对遮挡、小目标、颜色、多个物品归属等可能误判，应由人工核实。模型卡的在线示例不参与实际推理。
