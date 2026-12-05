# 节点与 API 设计

Stage 4：三个节点、十个 HTTP 路由及有限结构化语义规则已实现，在真实 ComfyUI 临时实例完成 API 和免模型执行验证。面板 DOM 交互已测试，实际浏览器侧栏挂载与视觉验收待 UI 通道恢复。

## 节点

| 节点 ID | 输入 | 输出顺序 |
| --- | --- | --- |
| APSPromptComposer | model_profile: COMBO，仅 illustrious_xl；seed: INT；config_json: STRING | positive、negative、report、metadata，全部 STRING |
| APSPromptValidator | text: STRING；model_profile: COMBO；auto_fix: BOOLEAN | text、report，全部 STRING |
| APSPromptMerge | main: STRING；supplement: STRING；mode: COMBO | text: STRING |

显示名使用 Anime Prompt Studio - Prompt Composer / Prompt Validator / Prompt Merge，category 为 Anime Prompt Studio。Composer 的 config_json 默认有效最小配置，不依赖打开面板。report 和 metadata 使用稳定 UTF-8 JSON 字符串。seed 控件关闭自动 control_after_generate，防止预览后队列执行时种子被隐式改动。

Merge 模式为 append、deduplicate、supplement_first：追加保留两段，去重保持 main 顺序，补充优先先处理 supplement 再稳定去重；不声称执行语义覆盖。Validator 对原始文本仅做可确定处理，auto_fix 不能等价于允许删除未知标签。

当前导出 NODE_CLASS_MAPPINGS、NODE_DISPLAY_NAME_MAPPINGS、WEB_DIRECTORY="./js"。离线导入不加载 aiohttp 或 server；仅当 ComfyUI 的 PromptServer 已存在时注册路由，重复安装会明确失败。

Composer 在 Queue 预检时检查 JSON、256 KiB 大小上限与配置类型。固定 seed 的缓存指纹包含引擎版本及词库、profile、规则摘要；seed=-1 返回 NaN 指纹，不复用上次随机结果。原生 ComfyUI 的输入变化仍参与缓存判断。

Validator 节点检查完全重复标签、括号/转义和可能冲突，VALIDATION_SCOPE 说明原始文本缺少作用域。auto_fix 仅对边界明确的重复项去重；原始文本的语义匹配不删除内容。结构化语义检查由 Composer 配置和 /validate 的 records 入口提供，规则覆盖有限，报告不是任意提示词无冲突证明。

## HTTP 契约

前缀 `/aps/v1`，复用 PromptServer 的 aiohttp，使用 api.fetchApi 保留 ComfyUI 用户上下文。

| 方法/路径 | 请求或查询 | 成功 data |
| --- | --- | --- |
| GET /health | 无 | plugin_version、schema_version、可用 profile、存储模式 |
| GET /profiles | 无 | 已实现的 profile 列表 |
| GET /catalog | category、q、offset、limit | entries、total、catalog_digest；limit 最大 200 |
| POST /generate | config、可选 model_profile/seed、可选 operation | GenerationResult |
| GET /presets | 无 | 当前用户预设摘要列表 |
| POST /presets/save | id、name、config、expected_revision | 预设及新 revision |
| POST /presets/delete | id、expected_revision | deleted_id |
| GET /favorites | 无 | revision、收藏引用数组 |
| POST /favorites/toggle | category、id、expected_revision | 收藏列表和新 revision |
| POST /validate | 二选一：text + auto_fix，或 records + mode/decisions/required_fields；可选 model_profile | 原始文本返回 text/report；结构化记录返回 records/report/rules_digest |

成功为 `{ "ok": true, "data": ... }`；错误为 `{ "ok": false, "error": { "code": "INVALID_CONFIG", "message": "...", "field": "..." } }`。400 参数错误，404 引用缺失，409 revision 冲突，413 超大小，415 非 JSON，422 不支持的 schema 版本，500 内置规则或内部异常（详细堆栈仅服务端日志）。

422 用于不支持的 schema 版本。结构化冲突本身返回 200 和报告，不当成请求失败；错误的修复选项返回 400。损坏的内置规则返回结构化 500。health 返回 catalog_mode=builtin 及 scoped_rules_raw_text_advisory；用户预设、收藏按请求用户隔离，接口不接受路径或用户 ID。旧版缺少用户路径 API 时使用 `~/.anime_prompt_studio` 并明确报告 single_user_fallback，不宣称多用户隔离。

请求体上限 256 KiB，生成文本单段上限 32 KiB，计数与数组长度有限制。流式读取也要累计上限，不能仅相信 Content-Length。拒绝未知 schema_version、非有限数、错误类型及不合法 ID；布尔值不得当整数。保存接口不接受路径、URL 或代码。禁止任意文件读取、远程资源拉取、eval、exec。

operation 可为 generate、reroll(field_id)、reroll_all；都通过同一核心状态转换，返回下一份可直接写入节点的规范 config。面板与节点必须以相同规范 config 验证输出相等。手动覆盖也经过同一引擎，不只停留在 DOM 文本框中。

## 面板交互约束

以原生 sidebar 注册独立面板，Composer 按钮绑定当前节点并激活。顶部显示 profile、seed、随机、全部锁定、预设；主体左侧分类与检索，右侧候选卡片/字段细项，底部可编辑正负向及 report。角色显示名称、作品、外貌、收藏，缺图使用本地占位；不拉取任意远程图片。

每个字段显示选择来源、锁定状态、权重和重抽按钮。不同节点保存独立状态；面板切换节点前提交当前已确认状态。请求失败保留旧预览并显式标记过期，禁止标成最新结果。重开从节点 config_json 恢复，不能只靠面板内存或全局 localStorage。

预设导入在客户端读取 JSON 后通过严格校验接口，不能暴露文件系统路径；导出在浏览器生成下载。收藏只接受 catalog 已存在引用。数据编辑首先支持用户 JSON 与字段 custom，后续图形化 catalog 编辑需要独立契约，不混进预设保存接口。
