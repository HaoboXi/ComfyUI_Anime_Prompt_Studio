# rc2 面板稳定性复测

后续更新：2026-12-06，用户已逐组完成面板核心交互手工验收，见 [用户手工验收记录](MANUAL_ACCEPTANCE.md)。下文保留构建时的测试状态与边界。

日期：2026-12-05（Asia/Shanghai）。插件版本 0.4.0rc2；引擎版本仍为 0.4.0。

## 修复

本轮先加入回归用例，复现了四个失败：延迟预览覆盖节点外部修改、延迟导入覆盖新节点、延迟导入覆盖同一节点的新编辑，以及错误配置容器未在渲染前拒绝。修复后这些用例通过。

预览请求记录 config_json、seed、model_profile 控件快照，返回前再次比对。外部修改会被保留并提示刷新；刷新读取节点的新配置。导入还检查节点身份与编辑版本，文件读取或服务端验证期间有新编辑就取消旧导入。

侧栏重复 render 保留原 DOM、焦点和光标；原生 destroy 回调使旧状态失效，关闭前的请求不能再回写。重开从节点持久化配置恢复。延迟预设保存可完成服务端写入，但不会给切换后的节点选中这个预设。列表读取使用请求序号，避免旧响应覆盖新列表。

## 已完成验证

| 验证 | 结果 |
| --- | --- |
| Python 3.12.10 | 130 tests，OK |
| Python 3.13.5 | 130 tests，OK |
| Node 22.18.0 / jsdom 26.1.0 | 9 组通过，0 跳过 |
| ComfyUI 0.33.0 临时 CPU 实例 | 三节点、队列、缓存、随机种子、原生 CLIP 文本端口预检通过 |
| API 回归 | 预设、收藏、局部重抽、请求限制、语义三模式及节点输出一致性通过 |
| 生命周期回归 | 重复挂载保留焦点、关闭使旧预览失效、重开读取节点修改通过 |

新增六组测试，加上原有三组，共九组；这些是 JavaScript 状态/DOM 与真实后端集成验证，不是浏览器视觉验收。临时实例已关闭，现有 8188 实例没有被安装、重启或修改。

[集成证据与源码 SHA-256](evidence/RC2_INTEGRATION.json)。原始日志和 TAP 位于本机 `.runtime/stage2_d54864fea7/`。历史阶段报告保留当时版本与结果。

## 安装复验

构建新的 `dist/ComfyUI_Anime_Prompt_Studio-0.4.0rc2.zip`，保留 rc1。对最终 ZIP 的安装复验结果写在同目录的 `.zip.validation.json`，通过 zip_sha256 绑定实际文件；详细隔离方式与边界见 [Stage 6 报告](STAGE6_REPORT.md)。该外部记录不会打包进 ZIP，避免文件自身哈希循环。

```powershell
python -m unittest discover -q
& 'E:\comfyui\ComfyUI_windows_portable_nvidia_cu126\ComfyUI_windows_portable\python_embeded\python.exe' -s tools/check_comfy_integration.py --stage4 --comfy-root 'E:\comfyui\ComfyUI_windows_portable_nvidia_cu126\ComfyUI_windows_portable\ComfyUI'
python tools/build_release.py
& 'E:\comfyui\ComfyUI_windows_portable_nvidia_cu126\ComfyUI_windows_portable\python_embeded\python.exe' -s tools/check_clean_install.py --zip dist/ComfyUI_Anime_Prompt_Studio-0.4.0rc2.zip --comfy-root 'E:\comfyui\ComfyUI_windows_portable_nvidia_cu126\ComfyUI_windows_portable\ComfyUI'
```

## 仍待验收

浏览器 access host 和原生 Computer Use pipe 仍不可用。本轮没有实际点击 ComfyUI 页面，不能据 DOM 测试宣称原生侧栏的真实挂载、窄屏布局、文件选择器与下载验收完成。

原融合工作流 JSON 仍未找到；Stage 5 保留用户选择的原生默认参数独立基线。Python 引擎和采样流程未变化，本轮不重新出图，也不新增画质改善结论。跨机器安装仍未验证。
