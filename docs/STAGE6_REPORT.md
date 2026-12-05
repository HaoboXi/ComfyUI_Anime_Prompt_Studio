# Stage 6 安装候选包与隔离安装验证

日期：2026-12-05（Asia/Shanghai）。候选版本：0.4.0rc1。引擎版本保持 0.4.0。

已交付中文安装/升级说明、版本与变更记录、受控 ZIP 构建工具及隔离安装检查，并已实际从 ZIP 验证通过。每次重新构建都需要重新检查，并把结果绑定到该 ZIP 的 SHA-256。当前是安装候选包，不是 V1.0 全量验收通过声明。

## 包结构与范围

ZIP 只有一个顶层 ComfyUI_Anime_Prompt_Studio 目录，解压后可复制到 custom_nodes。PACKAGE_MANIFEST.json 记录版本、候选渠道、文件字节数及 SHA-256；ZIP 外提供 .sha256 校验文件。

包含运行代码、JSON 数据、前端资源、示例、中文文档、自动化测试和本项目验证产物；排除 .git、.runtime、node_modules、缓存、用户数据和模型权重。未指定开源许可证，不执行注册表发布、上传或推送。

## 隔离验证设计

从本机 ComfyUI 已知 Git 提交导出代码快照，跳过其 models/custom_nodes/user/input/output/temp，创建空目录后仅安装 ZIP 中的 APS。使用现有 ComfyUI Python 依赖环境启动 CPU 实例，但显式去除便携 Python 中预置的原 ComfyUI 搜索路径，不加载开发目录作为插件路径。

验证解压后的独立引擎与单元测试、节点注册、空模型列表、前端资源内容、免模型 Queue、用户预设/收藏，以及重启后的持久化。该设计验证当前机器上的干净核心快照和安装目录，不等于另一台机器或全新 Python 依赖环境的实测。

## 已实测项目

| 检查 | 已实测结果（最终 ZIP 详见外部验证文件） |
| --- | --- |
| ZIP 解压后从无关工作目录运行 -I -S CLI | 通过，提示词/实际种子正确 |
| ZIP 解压后的 Python 单元测试 | 130 tests，OK |
| 仅 ZIP 插件注册 | Composer / Validator / Merge，恰好三个自定义节点 |
| Checkpoint / LoRA 枚举 | 均为空，未读到原安装模型 |
| 启动搜索路径 | 显式排除原 ComfyUI 和开发根目录 |
| 免模型队列 | 正负向与 metadata 对应同一核心结果 |
| 5 个前端文件 | HTTP 服务内容 SHA-256 与 ZIP 清单一致 |
| 预设和收藏 | 初始为空，写入隔离用户目录，重启后保留 |
| 旧插件依赖 | 无 Wardrobe 或其他自定义插件，仅本包 |
| 进程收尾 | 两次临时启动均结束，不修改或重启原 8188 服务 |

ComfyUI 核心快照来自已知提交 `0d80858061b511bd38c8cef4c235ef8e01040822`，核心/前端基线为 0.33.0 / 1.49.6。Python 依赖复用已安装的便携环境；这个范围与“另一台干净电脑独立安装”有区别，后者未验证。

新增五项发布测试，覆盖确定性 ZIP、清单哈希、禁止覆盖已有目录、篡改拒绝、路径穿越/反斜杠/符号链接拒绝，以及运行数据/模型权重排除。构建会原子替换 ZIP 与校验文件，更新 ZIP 后将不匹配的旧验证结果标记为待验证。

## 产物与复跑

最终文件位于开发项目的 dist：

- ComfyUI_Anime_Prompt_Studio-0.4.0rc1.zip
- ComfyUI_Anime_Prompt_Studio-0.4.0rc1.zip.sha256
- ComfyUI_Anime_Prompt_Studio-0.4.0rc1.zip.validation.json

外部 validation.json 含最终包哈希、干净目录、测试数量、模块路径隔离与重启验证信息。它不嵌进 ZIP，避免“包内记录自身 ZIP 哈希”的循环；历史阶段证据仍保留当时版本。

```powershell
python tools/build_release.py
& 'E:\comfyui\ComfyUI_windows_portable_nvidia_cu126\ComfyUI_windows_portable\python_embeded\python.exe' -s tools/check_clean_install.py --zip dist/ComfyUI_Anime_Prompt_Studio-0.4.0rc1.zip --comfy-root 'E:\comfyui\ComfyUI_windows_portable_nvidia_cu126\ComfyUI_windows_portable\ComfyUI'
```

不需要下载或安装额外 Python 包；开发用隔离检查需要 Git 命令和可读取的本机 ComfyUI Git 提交，用户正常安装插件不需要 Git。ZIP 不包含 ComfyUI 源码快照；快照只用于当前项目 .runtime 中的本地测试。真实 UI 测试仍未执行，前端资源可服务不等于侧栏视觉/交互已验收。

## 未完成的最终门槛

真实浏览器视觉/交互验收、原融合工作流迁移/效果对比仍未完成；不宣称画质提升，不把 0.4.0rc1 标为最终 V1.0 稳定版。
