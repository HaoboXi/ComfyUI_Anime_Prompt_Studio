# Stage 3 面板与 API 开发报告

日期：2026-12-05（Asia/Shanghai）。版本：0.3.0。

Stage 3 的功能代码、API 与 DOM 自动化验证已完成；真实 ComfyUI 页面中的侧栏挂载和视觉体验尚未验收，不能声称本阶段全部验收通过。

## 已实现

- 原生扩展注册、Composer 按钮、侧栏工作室；原生 JavaScript/CSS，无前端生产依赖，不启动独立插件服务。
- 十个分类，包括外貌三个子字段；角色卡片显示名称、原创作品、外貌、收藏及缺图占位。
- 搜索、单选/声明的多选、三层权重、禁用候选、字段锁定、全部锁定、独立重抽。
- 正负向预览、自动结果与手动覆盖区分、补充描述、实际种子回写、节点独立状态。
- 预设保存/更新/载入/删除、JSON 导入导出、收藏；使用 ComfyUI 请求用户目录，revision 冲突检查，原子写入和删除前备份。
- 十个 `/aps/v1` 路由、严格类型与 ID、结构化错误、JSON 大小与 chunked 累积上限；无路径/远程 URL/代码执行入口。
- 异步请求版本控制，过期结果不回写；错误保留旧预览；编辑中的文本不因重绘失焦；面板与节点使用同一 Python 引擎。

当前面板/API/节点统一使用内置 catalog，用户 catalog 扩展仍通过 CLI 的显式 --user-data 使用。未实现图形化词库编辑器或完整语义修复。

## 实测结果

| 验证 | 结果 |
| --- | --- |
| Python 3.12.10 单元测试 | 84 tests，OK |
| Python 3.13.5 单元测试 | 84 tests，OK |
| JavaScript 语法检查 | state/panel/extension 均通过 |
| 真实 ComfyUI 0.33.0 临时 CPU 实例 | 三节点注册，基础队列、缓存和随机种子回归通过 |
| 十个 API 路由 | 生成、搜索、验证、预设、收藏及错误响应通过 |
| 大小限制 | Content-Length 与 chunked 超限均返回结构化 413 |
| 自动局部重抽 API → Composer | 相同规范配置，正负向输出相等 |
| DOM 测试（jsdom 26.1.0 / Node 22.18.0） | 三组通过，不是实际浏览器视觉测试 |
| 原服务 | 8188 保持运行，临时测试进程均已停止 |

DOM 测试覆盖：过期响应与 dispose 后不写回；失败保留旧结果；卡片/搜索；手选候选设 0 后关闭；锁定角色/服装/姿势后只重抽表情；手动覆盖编辑不失焦；序列化控件后重建面板保留手改；预设保存、载入、删除和导入；收藏；两个节点切换；读取节点外部 seed 改动；将面板保存配置提交真实 Composer Queue，输出与预览相等。

[集成证据与源码摘要](evidence/STAGE3_INTEGRATION.json)。日志位于本机 `.runtime/stage2_883fa470f7/server.log`；已检查无 APS 内部异常或导入失败。预期日志错误来自故意缺少 clip 和错误 config_json 的拒绝测试。

## 复跑

Python 核心与服务测试：`python -m unittest discover -q`。

DOM 测试只需开发环境安装 jsdom，不是插件运行依赖：

```powershell
npm install --prefix .runtime/frontend-tests --no-audit --no-fund jsdom@26.1.0
& 'E:\comfyui\ComfyUI_windows_portable_nvidia_cu126\ComfyUI_windows_portable\python_embeded\python.exe' -s tools/check_comfy_integration.py --comfy-root 'E:\comfyui\ComfyUI_windows_portable_nvidia_cu126\ComfyUI_windows_portable\ComfyUI' --stage3
```

工具启动随机本地端口的临时 CPU ComfyUI，隔离用户/输入/输出/临时目录，数据库在内存，只白名单加载本项目；测试完成或异常时关闭其创建的进程。`.runtime` 和开发依赖不复制到安装目录。

## 尚未验证

浏览器工具返回 `The browser access host is unavailable`，本机 Computer Use 返回 `native pipe is unavailable`。已尝试浏览器与原生通道，未通过其他方式绕过 UI 工具。以下保留为实际页面验收项：

1. 在 ComfyUI 1.49.6 前端点击节点按钮，观察原生侧栏是否正确挂载、关闭和重开。
2. 检查宽窄窗口、滚动、键盘焦点、控件布局及卡片视觉效果。
3. 通过真实文件选择器导入、浏览器下载导出，以及真实工作流保存/重新载入后的控件恢复。

DOM 中的序列化/重建验证不替代上述真实页面流程。未加载模型、未执行真实 CLIP 编码、未生成图像；原融合工作流仍待提供。完整规则检查、真实出图和发布安装包仍为 Stage 4–6。
