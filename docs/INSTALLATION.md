# 安装与升级

本包是 **0.4.0rc3 候选版本**，不是 V1.0 全部验收通过的声明。实际模型链路已验证；rc2 面板核心交互已由用户手工验收，rc3 报告新样式和原融合工作流对比仍待验收。项目所有者尚未指定开源许可证，本轮只交付本地测试安装包，不执行公开发布或上传。

## 环境

- 已安装并能启动的 ComfyUI；本机集成基线为 0.33.0、前端 1.49.6。
- Python 3.12+；核心测试覆盖 3.12.10 和 3.13.5。
- 插件核心和节点不新增 Python 依赖；API 复用 ComfyUI 已有的 aiohttp，前端为原生 JavaScript/CSS。
- 生成提示词无需 GPU 或模型。实际出图需要自己已有的 Checkpoint/LoRA，本 ZIP 不包含 ComfyUI、模型、第三方插件或用户数据。

## 安装

1. 如有 SHA-256 校验文件，可运行 `Get-FileHash .\ComfyUI_Anime_Prompt_Studio-0.4.0rc3.zip -Algorithm SHA256` 与 `.sha256` 比对。
2. 解压 ZIP，将里面唯一的 `ComfyUI_Anime_Prompt_Studio` 文件夹放到 `ComfyUI/custom_nodes/`。
3. 确认实际路径是 `ComfyUI/custom_nodes/ComfyUI_Anime_Prompt_Studio/__init__.py`，避免多套一层同名目录。
4. 正常重启 ComfyUI，再重新载入浏览器页面。搜索 Anime Prompt Studio，应该能找到 Composer、Validator、Merge。
5. 可先访问 `/aps/v1/health`，确认返回候选版本号及 `illustrious_xl` profile，再使用 [免模型 API 图](../examples/APS_Model_Free_API.json) 或配置 Composer 验证提示词。

这是文件夹安装，不需要 pip install 本项目，不需要启动独立服务，也不需要复制开发目录的 `.runtime`、node_modules 或 dist。ZIP 已排除这些文件。

## 接入绘图流程

导入 [最小画布示例](../examples/APS_Illustrious_Minimal.json)，将已有模型流程的 CLIP 输出接到两个 CLIPTextEncode 的 clip 端口，再将两个 CONDITIONING 接到采样器的正负向输入。没有模型时这两个编码节点不能执行，但 Composer 本身可正常生成字符串。

[真实出图样例](../workflows/README.md) 引用了验证机器上已有的 WAI Illustrious 与星铁风格 LoRA。其他机器若没有同名文件，需要在新样例流程中自行选择本机模型；安装插件本身不需要这些模型。样例不等于画质参数推荐。

Composer 的 Open Anime Prompt Studio 按钮注册原生侧栏。rc2 的挂载、布局、文件选择器及核心交互已经用户手工验收，rc3 新增报告样式仍待用户确认；见[手工验收记录](MANUAL_ACCEPTANCE.md)与 [RC3 报告](RC3_REPORT.md)。

## 数据、升级与回退

当前 ComfyUI 用户目录下的 `aps/presets/` 保存预设，`aps/settings/favorites.json` 保存收藏；写入前备份在各自目录的 backups 下。多用户环境由 ComfyUI 请求用户目录 API 隔离，不由客户端指定路径。老版本若缺少该 API，会明确报告 single_user_fallback 并使用 `~/.anime_prompt_studio`。

升级前备份用户数据和自定义工作流，将旧插件目录移到 custom_nodes 之外保存，再放入新插件目录并重启。不要把旧目录简单重命名留在 custom_nodes 中；两份 APS 同时加载会发生节点/路由重复。回退时换回备份的插件目录，保留用户数据，未知未来 schema 版本不会被强行覆盖。

本版面板仍浏览内置词库。用户 JSON catalog 使用独立 CLI 的 --user-data 指定外部目录，不会因升级插件而被覆盖；不要把个人词库改写到内置 data 中。

## 排查

- 没有节点：先检查目录层级及启动日志；确认 Python 版本，排除重复安装。
- health 不存在：确认访问的是已加载 APS 的那个 ComfyUI 实例，并检查导入错误。
- 节点有、按钮没有：重新载入前端，核对 `/extensions` 是否包含 APS extension.js；UI 仍有待真实页面验收。
- 预设 revision conflict：刷新工作室列表后重新选择，避免覆盖其他窗口的更新。
- 固定 seed 图片不同：固定提示词种子只保证引擎上下文一致时的文本复现，不保证所有 GPU 后端逐像素一致，见 Stage 5 报告。

开发者可以运行 `python -m unittest discover -q`。DOM 测试的 jsdom 只用于开发，不是安装依赖。
