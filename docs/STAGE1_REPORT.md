# Stage 1 核心引擎 MVP 验收报告

日期：2026-12-05（Asia/Shanghai）。版本：0.1.0。

## 已完成

- 标准库 generate_prompt(config, catalog=None, operation=None)，返回 GenerationResult，可脱离 ComfyUI/torch/aiohttp 执行。
- SHA-256 字段与流派生、实际种子回写、字段级 counter、稳定候选顺序；词库和 profile 摘要记录。
- 三层权重、0 权重关闭、锁定快照优先、整角色与单字段锁定、局部重抽及绑定依赖控制。
- Illustrious XL 独立适配器，profile 控制顺序，正负向输出、准确标记字符数、手动最终覆盖。
- 31 条原创通用数据，5 份 JSON Schema（character/outfit/pose/profile/prompt），标准库运行时验证，用户扩展和显式覆盖。
- 原子写入、旧版本备份、revision 冲突保护、可信迁移回调工具。尚无旧版 APS 数据，不虚构实际生产迁移案例。
- 独立命令行、配置示例和使用说明。

## 自动化测试

在项目目录分别实际执行：

```powershell
& 'E:\comfyui\ComfyUI_windows_portable_nvidia_cu126\ComfyUI_windows_portable\python_embeded\python.exe' -s -m unittest discover -q
& 'D:\Anaconda\python.exe' -s -m unittest discover -q
```

| 环境 | 实测结果 |
| --- | --- |
| ComfyUI 便携 Python 3.12.10 | 63 tests，OK |
| Anaconda Python 3.13.5 | 63 tests，OK |

覆盖：同配置完整结果相等；不同种子集合有变化；-1 重放；不同 PYTHONHASHSEED 子进程结果相等；局部连续重抽不改其余字段；锁定/0 权重优先级；整角色外貌冻结；三层权重概率与极端有限数；空池；绑定；profile 顺序；多选约束；权重语法/转义/自然语言；数据损坏与引用缺失；失败写入保护与清理；备份；版本迁移；revision 并发冲突；严格 ID；隔离 CLI。

发现并已修复：便携版 ._pth 不包含当前目录，子进程显式按文件路径加载包；空用户补充不应作为非法空标签；整角色锁定应冻结概率控制的绑定外貌；默认服装绑定不应阻止局部服装重抽；重抽 counter 上限必须校验。

## 环境与剩余事项

本阶段全部代码与数据写入 D 盘开发工作区。没有部署至 E 盘 ComfyUI、注册节点、添加路由、重启服务或 Queue。现有 ComfyUI 日志仍作为环境基线检查，不代表 APS 已在真实服务中执行。

Stage 2 的三节点和最小工作流、Stage 3 API 与可视化面板、Stage 4 完整语义验证、Stage 5 出图对照、Stage 6 安装包均未完成。指定融合工作流仍缺失，后续真实连线分析和出图验收需要其实际 JSON。
