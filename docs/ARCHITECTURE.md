# 架构与目录设计

状态：Stage 1 核心、Stage 2 节点、Stage 3 API/面板与 Stage 4 有限结构化规则已实现。API/DOM/队列测试通过，真实浏览器视觉验收待补齐；真实出图与发布准备尚未执行。

## 四层边界

1. 数据层：内置 JSON、用户扩展、严格校验、版本迁移、原子写入与备份。数据错误带文件和字段定位，不能吞掉异常或覆盖损坏文件。
2. 核心层：字段随机、锁定、角色绑定、规则检查、修复及结构化结果。仅使用标准库，不导入 ComfyUI、torch 或 aiohttp。
3. 适配层：ModelAdapter 提供 normalize_tag、serialize_positive、serialize_negative、validate_tag、get_default_profile；V1 仅注册 IllustriousXLAdapter。顺序和默认词由 profile JSON 定义。
4. 集成层：Python 节点及 PromptServer API 调用相同核心；原生 JS/CSS 面板只提交状态并展示服务器结果，不另写随机算法。

依赖方向：面板 → API → 核心 → 数据/适配器；节点 → 同一核心。离线调用显式传入 catalog 与存储上下文，不依赖全局 PromptServer。

## 规划目录

以下是完整目录规划。当前仅创建有实现的模块，未提前创建节点、API 或面板空壳。

```text
ComfyUI_Anime_Prompt_Studio/
  __init__.py           # 节点映射、WEB_DIRECTORY、路由注册入口
  nodes.py              # 三个薄节点
  api.py                # PromptServer 路由、请求约束、错误映射
  config.py             # 配置与目录解析
  core/
    engine.py           # 统一 generate_prompt
    catalog.py          # 内置与用户数据读取、索引及引用校验
    storage.py          # 原子 JSON、备份、迁移和写入锁
    schema.py           # 输入及数据契约校验
    seed.py             # SHA-256 字段子种子
    randomizer.py       # 启用概率及加权候选
    resolver.py         # 角色绑定与字段来源解析
    validator.py        # 规则报告和保守修复
    semantic.py         # 主体/时刻/槽位约束、优先级和修复选项
    rules.py            # 声明式规则校验与摘要
    tokens.py           # 共享提示词边界解析
    serializer.py       # 提示词解析、稳定去重、结果编码
  adapters/{base.py,illustrious_xl.py}
  data/
    schema/             # character/outfit/pose/prompt/profile schema
    profiles/
    characters/         # 少量原创通用档案
    outfits/
    poses/
    expressions/
    gazes/
    scenes/
    compositions/
    lighting/
    styles/
    rules/
    presets/
  js/{extension.js,panel.js,components.js,styles.css}
  tests/                # unittest，核心测试无需 ComfyUI/GPU
  examples/             # 最小工作流及独立迁移副本
  tools/                # 只读环境检查及发布工具
  docs/
  README.md
```

开发代码全部位于 D 盘本项目目录；E 盘便携版仅作为集成验证环境。Stage 2 使用官方 extra-model-paths-config 将 D 盘源目录提供给临时 CPU 实例，仅白名单加载 APS；没有向已有 custom_nodes 写入部署副本。用户、输入、输出和临时目录均位于项目 .runtime，数据库为内存。测试结束关闭临时实例，原 8188 实例保持运行。

## 用户数据与持久化

优先使用 `PromptServer.instance.user_manager.get_request_user_filepath(request, 'aps/...')` 定位请求用户数据。独立运行时显式指定用户根目录；老版本无用户 API 时使用独立持久化目录，并在 health 中说明存储模式。

用户目录规划：characters、outfits 等扩展目录、presets、favorites.json、settings.json、backups。安装包仅分发内置数据，不分发运行时用户文件。API 不允许客户端指定路径或其他用户 ID。

内置与用户 ID 默认禁止碰撞；显式 overrides 指定被覆盖的内置 ID 才允许覆盖，并记录来源。读取按 ID 排序，JSON 文件顺序不会改变候选抽样。

上述用户 catalog 合并目前用于显式 --user-data 的离线引擎。Stage 3 面板/API 与 ComfyUI 节点统一使用内置 catalog，避免执行节点缺少请求用户上下文时读取其他用户词库。面板可用 custom 描述；用户词库编辑与可携带的词库上下文尚未实现。

写入：验证完整数据 → 同目录临时文件 → flush/fsync → 保存上一有效版本备份 → os.replace。失败保留原文件并报告；临时文件清理。API 修改使用进程内按用户写入锁与 revision 防止丢更新；多进程共享目录暂不支持。版本迁移先备份，再逐版本迁移，未知未来版本拒绝写入。

## 主要风险及处理

| 风险 | 处理与验证阶段 |
| --- | --- |
| 融合工作流缺失 | 明确未核实，不猜路径和参数；补文件后解析，Stage 5 前完成 |
| 前端接口变化 | 固定本机版本基线；Stage 3 验证 sidebar 的 mount/unmount、按钮与节点切换 |
| 局部重抽污染其他字段 | 保存 resolved 快照；局部操作限定可变字段及明确依赖，自动化比较其余字段 |
| 锁定与概率 0 冲突 | 锁定优先，禁止权重静默清空；界面解释锁定豁免，解锁后 0 才关闭 |
| 异步预览覆盖新状态 | 请求版本号、过时结果丢弃、保存/应用前等待最新预览 |
| 用户手改随预览丢失 | 显式覆盖层和 dirty 标记，关闭重开与工作流保存均保留 |
| 规则误删正常标签 | 结构化作用域与来源；未知词不删除，锁定冲突只报告 |
| 数据升级覆盖用户内容 | 用户目录外置、原子写入、revision、备份与迁移测试 |
| Python 环境混淆 | 核心以便携 Python 3.12.10 验收，再补默认 3.13.5 兼容检查 |
| 模型效果未经证实 | quality 默认词是初始配置，真实 Illustrious XL 出图对照后才评价 |

架构检查结论：采用标准库核心、JSON 数据和薄集成层可满足任务边界。进入 Stage 1 不需要更改现有 ComfyUI；Stage 0 的实际融合连线分析仍有外部输入缺口。

Stage 4 补充：规则数据单独存于 data/rules，记录规则摘要用于复现和节点缓存失效。修复顺序为锁定/局部冻结范围、手动来源、声明优先级、稳定的随机来源顺序；同级手动冲突保留。有歧义的规则可声明 auto_fix=false，不执行自动删除。未解析的自由文本不推断主体与动作槽位。
