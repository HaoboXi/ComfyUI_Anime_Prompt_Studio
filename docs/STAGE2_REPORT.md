# Stage 2 节点与连接验收报告

日期：2026-12-05（Asia/Shanghai）。插件版本：0.2.0。核心生成算法版本仍为 0.1.0，保持 Stage 1 随机序列。

## 交付内容

- APSPromptComposer、APSPromptValidator、APSPromptMerge 注册与 STRING 输出，均可脱离面板运行。
- Composer 默认配置可直接执行，外层 profile/seed 优先，config_json 禁用前端动态展开，预检严格 JSON 与 256 KiB 上限。
- 固定 seed 缓存指纹跟踪 catalog/profile 摘要；seed=-1 使用 NaN 指纹，避免缓存上一次随机结果。
- Validator 目前实现完全重复标签和括号/转义检查；语法不完整时不修复；未知内容保留。report 明确标记仅基础检查，完整语义规则留在 Stage 4。
- Merge 提供 append、deduplicate、supplement_first。补充优先表示顺序优先，不承诺语义冲突自动覆盖。
- [原生 CLIP 画布示例](../examples/APS_Illustrious_Minimal.json)、[免模型 API 图](../examples/APS_Model_Free_API.json)、[可重跑的集成检查脚本](../tools/check_comfy_integration.py)。

## 单元测试

两个环境均实际执行 `-s -m unittest discover -q`：

| 环境 | 结果 |
| --- | --- |
| ComfyUI 便携 Python 3.12.10 | 80 tests，OK |
| Anaconda Python 3.13.5 | 80 tests，OK |

新增覆盖三个节点注册、默认控件、输出类型与顺序、核心一致性、外层覆盖、错误 JSON/重复键/非有限数/超限输入、固定/随机缓存指纹、节点链、示例槽位、文本保守修复和三种合并模式。原有 63 项继续通过。

## 真实 ComfyUI 验证

使用 E 盘现有 ComfyUI 0.33.0、前端 1.49.6、Python 3.12.10 启动临时 CPU 实例。通过官方额外路径配置加载 D 盘本项目，关闭其他自定义插件和 API 节点；隔离用户/输入/输出/临时目录，数据库使用内存。没有创建永久部署副本或重启现有 8188 服务。

测试执行两轮，最后一轮直接读取交付的免模型 API 图。可追溯结果及源码摘要见 [集成证据 JSON](evidence/STAGE2_INTEGRATION.json)。临时端口已关闭，不是用户需要另行运行的插件服务。

| 检查 | 实际结果 |
| --- | --- |
| `/object_info` | 三节点均注册，输出类型/顺序匹配 |
| Composer → Validator → Merge → PreviewAny | 不开面板，Queue 执行成功 |
| 正向、负向及 metadata | 与独立 Python 核心逐项一致 |
| 相同固定 seed 重复 Queue | 第二次命中 Composer 缓存，结果不变 |
| seed=-1 连续两次 Queue | 两次都重新执行，actual_seed 不同 |
| 非对象 config_json | 在 Queue 预检阶段明确拒绝 |
| Composer 正负向 → 两个原生 CLIPTextEncode.text | 服务端未报告 STRING 类型不匹配 |
| 原生 CLIP 编码 | 未执行；预检仅返回预期的缺少 clip 输入错误 |

最终四个成功 prompt ID：ece2c7b0-a5eb-4a71-a4ae-e946960400ef、b4ef608c-5fef-47fb-a54e-2a8c5f6994c2、e969f2c6-d42e-4834-a1de-ac75609c73b7、6c3be2f8-8743-44f5-bd5d-c30f13f2eaab。

已检查临时服务器日志：APS 导入成功，无导入失败或执行异常；ERROR/WARNING 来自两个故意构造的拒绝案例（缺少 CLIP、配置不是对象），不能当作编码成功。测试结束仅终止所创建的进程，原 PID 21320 仍运行，原队列为空。

## 边界与下一阶段

Stage 2 已完成节点、免模型执行、STRING 连接契约和示例。画布示例的两个 clip 口需要连接已有模型流程，不能直接 Queue 编码；尚未做前端可视化导入验证、真实 CLIP 编码或出图。指定融合工作流仍缺失，不填造连接或模型参数。

下一阶段为 API 与可视化面板，重点验证字段状态、角色卡片、锁定、局部重抽、预设和节点输出一致性。当前没有 WEB_DIRECTORY、面板按钮或 APS API，不提供空壳功能。
