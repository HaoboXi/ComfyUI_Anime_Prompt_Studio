# Stage 0 环境检查报告

检查日期：2026-12-05（Asia/Shanghai）。本报告区分运行时证据、磁盘证据与尚未验证内容。

## 环境实测

| 项目 | 结果与依据 |
| --- | --- |
| 开发工作区 | `D:\面试Project\项目\ComfyUI_Anime_Prompt_Studio`；初次检查为空目录 |
| ComfyUI 根目录 | `E:\comfyui\ComfyUI_windows_portable_nvidia_cu126\ComfyUI_windows_portable\ComfyUI` |
| 活跃进程 | PID 21320，`python_embeded\python.exe -s ComfyUI\main.py --windows-standalone-build --enable-manager --use-sage-attention` |
| 监听地址 | `127.0.0.1:8188`；只读 HTTP 请求成功 |
| ComfyUI 版本 | `/system_stats` 与 `comfyui_version.py` 均为 `0.33.0` |
| Git 描述 | `v0.33.0-16-g0d808580-dirty`；工作树已有删除和未跟踪文件，本次未修改 |
| 前端版本 | `comfyui-frontend-package 1.49.6`；运行时要求与安装包一致 |
| 活跃 Python | 便携版 `python_embeded\python.exe`，3.12.10，64 位 |
| 默认命令行 Python | `D:\Anaconda\python.exe`，3.13.5；不能用它代表 ComfyUI 运行环境 |
| aiohttp | 便携版环境安装 `3.14.3` |
| PyTorch | `/system_stats` 报告 `2.13.0+cu130`；目录名称中的 cu126 不是当前运行版本依据 |
| 用户数据 API | `folder_paths.get_user_directory()`、`UserManager.get_request_user_id()`、`get_request_user_filepath()` 在本机源码存在 |

## 插件与名称

`custom_nodes` 已有：Comfyui-Anima-Wardrobe-V6、ComfyUI-GGUF、ComfyUI-KJNodes、comfyui-krea2edit、comfyUI-llama-TE、ComfyUI-SolAttn_triton、rgthree-comfy、TE-Speed-MiniMaxH3、TE_MAN、websocket_image_save.py；另有缓存目录及 example_node.py.example。

运行时 `/object_info` 未检出以 APS 开头或含 AnimePromptStudio 的节点 ID。规划的 `APSPromptComposer`、`APSPromptValidator`、`APSPromptMerge` 当前无冲突；最终仍需在 Stage 2 安装时复查。API `/aps/v1/` 的占用未做完整路由清单核查，注册时必须检测重复。

只通过 `/object_info` 查询旧节点公开接口，没有导入、复制旧插件源码或词库。

| 旧节点 | 已核实的接口 |
| --- | --- |
| AnimaV6RandomPrompt | 输出依次为 text、report、level、cn_summary，均为 STRING；输入包括 seed、lock_fields、weights_json、selected_roles、appearance_follow 等 |
| AnimaV6PromptAssemble | main、supplement、mode，另有可选 max_level；输出 text: STRING |
| CLIPTextEncode | 输入 text: STRING、clip: CLIP；输出 CONDITIONING |

旧插件部分中文显示文本在运行时 JSON 中已经含替换字符；迁移必须按节点类型、槽位与连线 ID，不能依赖中文显示名或臆测 mode 字符串。

## 工作流检查及缺失项

开发工作区没有 JSON。ComfyUI 用户工作流目录实际存在以下三个文件，均已成功解析：

| 文件 | 格式版本 | 顶层节点/连线 | 指定旧节点 |
| --- | --- | --- | --- |
| workflow.json | 0.4 | 8 / 7 | 无 |
| video_minimax_h3_i2v.json | 0.4 | 9 / 5 | 无 |
| gsl_starter_1_1.json | 0.4 | 7 / 1 | 无 |

在工作区、ComfyUI 用户工作流目录及 `E:\comfyui` 文件名检索中未发现 `HSR_Illustrious_Wardrobe_V6_Fused`。这不是全盘不存在的证明，也不能确认浏览器未保存的当前画布内容。

因此无法报告该融合工作流的节点 ID、槽位连接、Checkpoint、LoRA、KSampler 参数或迁移映射。需要提供该 JSON 的实际路径或文件后再只读解析，不能将旧节点公开接口当成实际连线。Stage 1 的纯 Python 开发不依赖该文件；真实迁移和 Stage 5 验收依赖它。

## 扩展方式核查

本机 `nodes.py` 的自定义节点加载器支持 `NODE_CLASS_MAPPINGS` 和 `WEB_DIRECTORY`，也支持新的 `comfy_entrypoint`。V1 选择已实测存在的传统节点映射接口，保持简单和兼容性。

HTTP `/scripts/app.js` 返回指向 `window.comfyAPI.app.app` 的 shim。本机前端构建包含 `registerExtension`、`beforeRegisterNodeDef`、`registerSidebarTab`、`showExtensionDialog`。这些确认了接口存在，但不等于已验证面板挂载参数和完整交互；Stage 3 必须在运行页面验证。

计划从扩展注册和节点创建钩子添加按钮，再通过原生 sidebar 承载面板；节点按钮激活同一面板并绑定当前节点。面板只管理自身容器，不查询或替换 ComfyUI 内部 DOM。

参考官方资料（用于交叉核对，不替代本机证据）：

- https://github.com/Comfy-Org/ComfyUI_frontend/blob/main/docs/extensions/development.md
- https://github.com/Comfy-Org/docs/blob/main/custom-nodes/js/javascript_hooks.mdx
- https://github.com/Comfy-Org/docs/blob/main/custom-nodes/walkthrough.mdx

## 日志基线与核查结果

已检查 `ComfyUI\user\comfyui.log` 的启动段、尾部及 ERROR/Traceback/IMPORT FAILED/WARNING 匹配。日志显示现有 Wardrobe V6 已加载、服务启动成功，存在 `/scripts/ui/components/button.js` 和 `buttonGroup.js` 的旧 API 弃用警告。现有警告不归因于尚未创建的 APS。

本次未安装依赖、未启动或重启服务、未 Queue、未加载模型、未更改 ComfyUI、原插件或工作流。Stage 0 的验证为只读接口、源码能力与 JSON 解析核查；没有可声称通过的 APS 单元测试或出图验收。
