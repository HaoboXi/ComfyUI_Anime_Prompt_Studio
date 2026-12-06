# Anime Prompt Studio（APS）

面向 ComfyUI 的可视化动漫提示词工作室，V1 首先适配 Illustrious XL。

项目开发目录：`D:\面试Project\项目\ComfyUI_Anime_Prompt_Studio`。

当前版本：`0.4.0rc3` 安装候选版，引擎版本仍为 0.4.0。核心、节点、面板/API 与结构化规则已实现，已有真实模型出图和隔离目录的 ZIP 安装验证。rc2 面板核心交互与独立出图已由用户手工验收；rc3 报告新样式、原融合工作流对比及跨机器验证仍待完成，不标为 V1.0 全量验收通过。

## 安装候选包

开发项目的 dist 目录提供 `ComfyUI_Anime_Prompt_Studio-0.4.0rc3.zip`、`.zip.sha256` 和 `.zip.validation.json`。最后一个文件记录与 ZIP 哈希绑定的实际安装验证结果；重新构建后，旧结果不会自动当成新包通过。

解压后把唯一的 ComfyUI_Anime_Prompt_Studio 文件夹放入 ComfyUI/custom_nodes 并重启，不需要 pip 安装或独立服务。参见 [安装与升级](docs/INSTALLATION.md)、[候选包验证报告](docs/STAGE6_REPORT.md)、[更新记录](CHANGELOG.md)。本轮没有公开上传、发布或指定开源许可证。

[查看实测图片](workflows/validation_fb6b1dd852/images/aps_00001_.png) · [实测 APS 工作流](workflows/validation_fb6b1dd852/APS_Workflow.json) · [Stage 5 验收报告](docs/STAGE5_REPORT.md)

固定提示词种子不保证所有运算后端都逐像素复现；本次保留了非受控后端的差异与受控复测结果。独立链路一致性通过不代表已证明画质改善。

## 可视化工作室

在 Composer 节点上点击 **Open Anime Prompt Studio** 打开工作室。界面包含角色/外貌/服装/姿势/表情/眼神/场景/构图/光照/风格，支持卡片搜索、收藏、三层权重、独立锁定和重抽，以及预设保存、载入、导入、导出。

最终正负向提示词可直接编辑；手动覆盖会明确标记，重新生成不会丢失，可点击“恢复自动结果”切回自动内容。配置写入当前节点，预览调用与节点相同的 Python 核心。预设和收藏使用 ComfyUI 用户数据目录，升级插件不会覆盖它们。

rc2 修复了延迟预览覆盖节点外部修改、预设导入覆盖其他节点或新编辑的竞态；重复挂载保留输入焦点，关闭侧栏使旧请求失效，重开后从节点恢复。详见 [面板稳定性复测](docs/RC2_REPORT.md)。

rc3 增加报告分级卡片、顶部警示框与卡片内修复按钮；明确冲突显示红色，警告显示黄色感叹号，已修复项显示绿色。见 [报告交互修复](docs/RC3_REPORT.md)。

冲突处理提供“仅警告”“自动修复”“手动选择”。规则按主体、时刻和结构化槽位判断；锁定内容保留，同级手动冲突不擅自取舍，未知词不删除。有歧义的闭眼/眼神组合只提示，服装互斥需明确声明。自由文本没有结构化作用域，语义匹配仅提示可能冲突。

当前面板/API 词库为内置原创数据，手动描述可直接使用；用户 JSON 词库扩展仍通过独立 CLI 的 `--user-data` 使用，尚未加入面板词库编辑器。

## ComfyUI 节点

将插件文件夹放入 `ComfyUI/custom_nodes/ComfyUI_Anime_Prompt_Studio`，排除 `.runtime`、缓存和本地用户数据后重启 ComfyUI。节点位于 Anime Prompt Studio 分类，无额外依赖，无需先打开面板。

| 节点 | 功能 |
| --- | --- |
| Prompt Composer | 输出 positive、negative、report、metadata，均为 STRING |
| Prompt Validator | 检查语法、完全重复标签与可能冲突；自由文本仅保守去重 |
| Prompt Merge | 追加、稳定去重、补充内容优先排序 |

[最小 CLIP 连接示例](examples/APS_Illustrious_Minimal.json) 是画布工作流。将已有 CLIP 输出连接到两个 CLIPTextEncode 的 clip 输入，再把 CONDITIONING 接入原采样流程；示例不指定或修改模型、LoRA、采样参数。未连接 CLIP 模型时不能执行编码。

[免模型队列示例](examples/APS_Model_Free_API.json) 是 `/prompt` 的 API 图格式，可执行三个 APS 节点并通过原生 PreviewAny 查看结果，不是画布工作流格式。开发测试仅在临时实例中加载 APS，现有 8188 实例未安装或重启。

## 立即试用

在本项目目录运行（Python 3.12+，无第三方依赖）：

```powershell
python tools/generate.py --config examples/core_config.json
python tools/generate.py --seed 42
python -m unittest discover -q
```

CLI 输出 JSON，包含 positive、negative、实际 seed、结构化字段快照、报告及可重放 config。`--seed -1` 分配新种子，重放时使用输出的 `metadata.config`，不要再次传入 -1。

内置 31 条原创通用数据：角色 3、服装 4、姿势 4、表情 4、眼神 3、场景 4、构图 3、光照 3、风格 3。数据位于独立 JSON 文件中，没有打包其他插件的角色库或图片。

```python
# 从本项目父目录运行；不依赖 ComfyUI。
from ComfyUI_Anime_Prompt_Studio import generate_prompt

first = generate_prompt({"seed": 42})
second = generate_prompt(
    first.metadata["config"],
    operation={"type": "reroll", "field": "expression"},
)
assert first.metadata["resolved_values"]["pose"] == second.metadata["resolved_values"]["pose"]
```

## 文档

- [环境检查与缺失项](docs/ENVIRONMENT_REPORT.md)
- [架构、目录与风险](docs/ARCHITECTURE.md)
- [数据与随机状态契约](docs/DATA_SCHEMA.md)
- [API 与节点接口](docs/INTERFACES.md)
- [分阶段开发与验收计划](docs/DEVELOPMENT.md)
- [Stage 1 测试与完成情况](docs/STAGE1_REPORT.md)
- [Stage 2 节点与真实队列验收](docs/STAGE2_REPORT.md)
- [Stage 3 面板、API 与测试边界](docs/STAGE3_REPORT.md)
- [Stage 4 语义规则与误删防护](docs/STAGE4_REPORT.md)
- [Stage 5 真实模型与独立基线](docs/STAGE5_REPORT.md)
- [Stage 6 候选安装包与干净目录验证](docs/STAGE6_REPORT.md)
- [后续工作流目录](workflows/README.md)
- [核心引擎使用说明](docs/USER_GUIDE.md)

后续源代码、测试和示例都在本项目目录开发。真实环境部署与测试使用独立 APS 插件及工作流副本，保留已有插件、模型及原工作流。
