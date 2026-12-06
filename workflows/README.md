# 工作流与后续验收

按用户要求在当前项目中新建本目录，存放独立 APS 工作流与验收记录。

原始 `HSR_Illustrious_Wardrobe_V6_Fused` JSON 尚未提供；创建本目录不等于已获得原工作流，不能据此推断模型、LoRA、节点或采样参数。

目前可参考 `../examples/APS_Illustrious_Minimal.json` 的原生 STRING/CLIP 连线模板。后续迁移只写本目录中的新文件，不修改原始工作流。

## 已完成的独立出图测试

用户选择“使用原生节点默认值，先做独立基线”。以下均为新建测试流程，不是原融合工作流的迁移副本。

| 目录 | 后端与结果 |
| --- | --- |
| [validation_45a65a22b5](validation_45a65a22b5/Result.json) | SageAttention + 动态 VRAM；文本相等，图像像素不同 |
| [validation_fb6b1dd852](validation_fb6b1dd852/Result.json) | 确定性 PyTorch 注意力 + 禁用动态 VRAM；文本与图像像素均相等 |

推荐查看受控复测的产物：

- [APS 画布工作流](validation_fb6b1dd852/APS_Workflow.json)
- [原生静态文本画布工作流](validation_fb6b1dd852/Native_Workflow.json)
- [APS API 图](validation_fb6b1dd852/APS_API.json)
- [原生 API 图](validation_fb6b1dd852/Native_API.json)
- [实测图片](validation_fb6b1dd852/images/aps_00001_.png)
- [真实参数](validation_fb6b1dd852/Parameters.json)

每个目录另有 Generation.json、执行历史和 Result.json，PNG 也嵌入了工作流。画布工作流需要先安装 APS 才能使用；独立出图测试时 8188 实例尚未部署插件，后续用户已安装 rc2 并完成[面板手工验收](../docs/MANUAL_ACCEPTANCE.md)。相关模型文件不包含在本项目内，需用户本机已有同名模型。
