# Stage 5 独立基线真实出图报告

日期：2026-12-05（Asia/Shanghai）。插件/引擎版本：0.4.0。

按用户选择“使用原生节点默认值，先做独立基线”，完成了两轮真实模型验证。独立链路验收通过；缺失原融合工作流，所以没有完成原流程迁移、原流程效果对比，也没有证明画质提升。

## 真实环境与参数

从运行中的 ComfyUI `/object_info` 读取模型枚举、数值默认值及 COMBO 首项，未猜测模型名或套用所谓推荐参数。新建 APS 与原生静态文本两套流程，模型/LoRA/采样/VAE 参数保持相同；原生流程使用 APS 实际生成的完全相同提示词。

| 项目 | 实测配置 |
| --- | --- |
| ComfyUI / 前端 | 0.33.0 / 1.49.6 |
| Python / PyTorch | 3.12.10 / 2.13.0+cu130 |
| GPU | NVIDIA GeForce RTX 5070 Ti Laptop GPU，约 12 GB VRAM |
| Checkpoint | WAI-Nsfw-Illustrious-17.safetensors |
| LoRA | Honkai_Starrail_Style_Lora.safetensors |
| LoRA 强度 | model=1.0，clip=1.0 |
| 采样 | seed=0，20 steps，CFG=8，euler，simple，denoise=1 |
| 图像 | 512×512，batch_size=1 |
| APS 选择 | 原创蓝发旅人、披风长裤、坐姿、微笑、花园、全身构图、柔光、线稿风格 |

这是原生默认值下的验证基线，不是 Illustrious XL 最佳质量配置建议。完整正负向、字段、种子和规则摘要位于每轮的 Generation.json；没有用字符数冒充 token 数。

## 两轮实际结果

| 轮次 | 运行后端 | 文本/受保护节点 | 图像结果 |
| --- | --- | --- | --- |
| [第一轮](../workflows/validation_45a65a22b5/Result.json) | 沿用 SageAttention，动态 VRAM | 两条流程完全一致 | 像素不同；RGB 平均绝对差约 12.59 / 13.04 / 14.03 |
| [受控复测](../workflows/validation_fb6b1dd852/Result.json) | deterministic + PyTorch attention + 禁用动态 VRAM | 两条流程完全一致 | 逐像素相等；RGB 平均绝对差 0 / 0 / 0 |

两轮中 APS 与原生流程都实际执行了正负向 CLIP 编码和 KSampler，采样节点没有命中缓存。第一轮原生流程复用了加载器和空 latent，第二轮记录的缓存列表为空。结果不是复制同一张图片或复用采样缓存来获得相等。

[综合证据、参数与 22 个产物摘要](evidence/STAGE5_INTEGRATION.json) 可用于核对本轮交付；历史阶段证据保留对应当时版本，不要求与当前全部源码逐字相同。

受控开关只用于新建的测试进程，未修改现有 8188 服务设置。多个后端因素一并变化，所以不能把首轮差异单独归因于 SageAttention 或动态 VRAM；本轮仅确认受控组合下链路输出一致。不承诺所有机器/后端都逐像素复现。

第一轮 APS/原生分别约 29.89s/3.05s；受控轮约 39.75s/17.36s。包含模型加载、缓存和预热差异，不能作为 APS 节点性能开销对比。

## 图像检查与产物

已直接查看首轮两张图和受控 APS 图。蓝发、披风、长裤/靴子、坐姿、手放膝部、花园石路和全身构图均有响应；背景呈强逆光，笑容偏夸张，眼睛/手部细节与“柔和微笑”的精细控制仍需更高分辨率和更多样本评估。单个用例不能证明所有人物、服装或姿势都可靠，更不能证明比原融合流程更好。

受控实测产物：

- [APS 图片](../workflows/validation_fb6b1dd852/images/aps_00001_.png) / [原生图片](../workflows/validation_fb6b1dd852/images/native_00001_.png)
- [APS 画布工作流](../workflows/validation_fb6b1dd852/APS_Workflow.json) / [原生画布工作流](../workflows/validation_fb6b1dd852/Native_Workflow.json)
- [APS API 图](../workflows/validation_fb6b1dd852/APS_API.json) / [原生 API 图](../workflows/validation_fb6b1dd852/Native_API.json)
- [真实参数](../workflows/validation_fb6b1dd852/Parameters.json)、[执行与像素结果](../workflows/validation_fb6b1dd852/Result.json)

PNG 包含实际 API 图与画布工作流元数据，两张图文件 hash 不同是正常现象，因为元数据不同；像素一致性使用解码后的 RGB 对比。画布文件尚未在真实浏览器中导入验收，当前 UI 通道仍不可用。

## 工程验证与复跑

新增原生默认值读取、模型枚举校验、受保护节点相等、STRING 转换端口及互反连线等五项测试；两个 Python 环境均为 125 tests，OK。原核心算法未修改。

```powershell
& 'E:\comfyui\ComfyUI_windows_portable_nvidia_cu126\ComfyUI_windows_portable\python_embeded\python.exe' -s tools/validate_image_workflow.py --comfy-root 'E:\comfyui\ComfyUI_windows_portable_nvidia_cu126\ComfyUI_windows_portable\ComfyUI' --checkpoint 'WAI-Nsfw-Illustrious-17.safetensors' --lora 'Honkai_Starrail_Style_Lora.safetensors' --backend controlled --run
```

不带 --run 只准备 JSON，不加载模型。执行前要求原服务队列为空、没有其持有的模型显存；原服务变忙时停止自己的验证。每轮隔离用户/输入/输出/临时目录，使用内存数据库，结束后关闭其创建的进程。工具使用 ComfyUI 自带的 Pillow 检查 PNG，不给插件新增运行依赖，不下载或打包模型。

日志分别位于 `.runtime/stage5_45a65a22b5/server.log` 与 `.runtime/stage5_fb6b1dd852/server.log`。未检出执行错误、OOM 或未加载 LoRA key；受控轮有关闭动态 VRAM 参数的提示警告，已按测试意图记录。原服务 PID 21320 保持运行，队列为空。

## 剩余验收

1. 原 HSR_Illustrious_Wardrobe_V6_Fused JSON 仍缺失，无法确认旧节点实际连接、迁移或对比其效果。
2. 实际浏览器侧栏、文件导入导出、画布导入/保存重载等 UI 验收仍待补齐。
3. 原生默认值的单例图像只验证可运行与一致性；更多角色/动作、参数调优和主观质量评估未完成。
4. Stage 6 独立安装包与干净环境安装验收尚未执行。当前不能声称 V1.0 最终验收全部通过。
