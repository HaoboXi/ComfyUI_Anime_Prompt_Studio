# 数据、随机与面板状态契约

schema_version 为整数 1。data/schema 提供 JSON Schema，运行时另外检查字节长度、有限数、跨条目引用、锁定依赖和快照作用域。Stage 4 以可选字段扩展 v1 记录，旧记录仍可读取；缺少左右手槽位时不猜测手部作用域。

## 数据条目

所有条目必含 schema_version、id、name、enabled；ID 匹配 `^[a-z][a-z0-9_]{0,63}$`。tags 为字符串数组，weight 为有限非负数，拒绝 NaN、Infinity、bool 冒充数字。跨目录引用需要存在且类型正确。

角色条目示例（原创通用示例，非既有作品角色）：

```json
{
  "schema_version": 1,
  "id": "original_blue_traveler",
  "name": "蓝发旅人",
  "work": "APS Originals",
  "enabled": true,
  "weight": 1.0,
  "tags": ["1girl", "solo"],
  "appearance": {
    "hair_color": ["blue hair"],
    "eye_color": ["blue eyes"],
    "hair_style": ["long hair"]
  },
  "default_outfit": "travel_cape",
  "default_expression": "gentle_smile",
  "preview": null
}
```

服装独立保存 category、tags、components（top/bottom/legwear/shoes/accessories）。姿势独立保存 body、head、left_arm、right_arm、left_hand、right_hand、legs、camera，避免合成后丢失左右手和动作作用域。appearance 支持对子字段单独选择与锁定。

TagRecord 必含 text、field_id、section、source（random/manual/binding）、locked、subject_id、moment_id；可选 slot、exclusive_group、incompatible_with、requires、priority、severity。slot 标记 body、left_hand、right_hand、camera、bottom 等位置；priority 是 0–1000 的整数，severity 为 info/warning/error。requires 和 incompatible_with 是精确标签列表，不执行代码或字符串子串推断。

catalog 条目与 custom 选择可以声明 constraints 对象：键为该条目实际包含的标签，值为上述可选约束字段。不存在的标签、未知字段和非法优先级会报错。catalog 的标签必须独立数组项，不能把一组逗号标签塞进一个条目；custom 输入可使用逗号描述，由共享边界解析器拆分并保留合法权重语法。

规则集中放在 data/rules JSON，通过字段、主体、时刻和槽位限定作用域。例如同一主体同一时刻 body 主动作互斥；不同主体的 sitting 与 running 不判冲突。左右手分别分组。原始自由文本无法确定作用域时最多警告，不自动语义删词。

## 生成配置

```json
{
  "schema_version": 1,
  "model_profile": "illustrious_xl",
  "seed": 42,
  "selections": {
    "character": {"mode": "random"},
    "expression": {"mode": "selected", "ids": ["gentle_smile"]}
  },
  "category_weights": {"character": 1.0, "expression": 1.0},
  "field_weights": {"appearance.hair_color": 1.0},
  "candidate_weights": {"expression": {"gentle_smile": 2.0}},
  "locked_fields": [],
  "locked_values": {},
  "reroll_counters": {"expression": 0},
  "resolved_values": {},
  "binding": {"appearance": "follow_character", "outfit": "prefer_default"},
  "user_positive": "",
  "user_negative": "",
  "manual_overrides": {"positive": null, "negative": null},
  "validation_mode": "warn",
  "repair_decisions": {},
  "required_fields": []
}
```

选择模式：random、selected、custom、off。单选/多选限制由字段定义，不能将所有分类硬编码为单选。custom 使用结构化 tags；user_positive/user_negative 接受保留权重语法的自由文本。外层 seed/profile 来自节点独立控件，覆盖 config_json 中同名值；API 采用同一优先级。

manual_overrides 的 null 表示使用生成结果，字符串（包括空串）表示最终手动覆盖。每次生成仍返回 generated_positive/generated_negative，最终 positive/negative 使用覆盖层；报告显示“手动覆盖，分类变化未应用到最终文本”。通过“恢复自动结果”显式清除覆盖。

## 确定性、重抽和锁定

- seed 接受 -1 或 0 至 2^53-1 的整数，前端避免 JS 精度丢失；-1 仅在首次生成用 secrets 分配实际种子，结果返回 actual_seed，面板必须写回节点后再预览/Queue。
- 子种子由版本化的规范 JSON `[engine_version, seed, field_id, reroll_counter, stream_id]` 的 SHA-256 派生。启用抽样和候选抽样使用不同 stream_id，不使用 Python hash()。
- 候选按稳定 ID 排序。profile、catalog 内容摘要和 engine_version 写入 metadata；相同数据版本、规范配置和实际种子可复现。种子相同但词库变化不保证旧结果，需要保存快照或匹配数据摘要。
- 分类权重 c、字段权重 f 均在 [0,1]，启用概率为 c*f；候选权重为条目 weight 乘候选覆盖系数，有限且非负。0 不参加随机抽样；所有候选为 0 或候选池为空时返回空字段与报告。
- 手动选择不会被概率随机跳过，但显式关闭分类/字段会使未锁定内容停用；候选为 0 时不允许通过手选启用，返回清晰校验错误。界面必须解释概率与候选抽中权重的差异。
- 锁定保存已解析 TagRecord 快照，优先于随机、绑定、概率和修复。缺少锁定值时拒绝请求，不能重新抽取后假装锁定。锁定值与权重 0 并存时保留锁定值并报告；需解锁才能关闭。
- 锁定整个 character 且启用 follow_character 时，引擎同时锁定三项外貌快照；调用方必须提供此前的完整 resolved_values。服装保持独立锁定。解锁整角色时应显式移除相应 appearance 锁定项。
- 全局随机增加未锁定字段的 counter；局部重抽只增加指定字段 counter，并将该字段切换到 random。其他字段使用 resolved_values 快照，不能因重新解析角色默认值而变化。
- 普通字段重抽不扩大变更范围。角色更换可以更新未锁定的绑定外貌和默认服装；返回 affected_fields 清单。锁定绑定字段与新角色不符时保留并报告，不静默覆盖。
- 单独重抽 outfit 会将 binding.outfit 切换为 independent，避免角色默认服装阻止重抽；之后显式设回 prefer_default 可恢复绑定。
- 自动去重及修复也不能移除锁定的结构化字段。两个锁定值冲突保持原样，报告 unresolved。输出中重复文本可稳定合并，但 metadata 保留全部来源。

validation_mode 为 warn、auto_fix 或 manual。warn 保留原始结构化记录；auto_fix 保护锁定及局部重抽外的冻结字段，再按手动来源、声明优先级、稳定顺序处理。同级手动冲突不自动删除；闭眼/眼神等有歧义规则禁用自动删除。requires 和 required_fields 缺失只报告，不编造标签。

manual 使用报告中的 issue.id 和 options[].remove 设置 repair_decisions。选项只能指向当前冲突中可移除的记录，锁定/冻结内容不可选；旧决定不匹配当前问题时报告 STALE_REPAIR_DECISION 并忽略。未知标签仅表示未收入本地规则/词库，不表示无效，不删除。

## 结果与序列化

GenerationResult：schema_version、positive、negative、generated_positive、generated_negative、actual_seed、metadata、report。

metadata 包含 selections、resolved_values、reroll_counters、affected_fields、engine_version、profile_id/profile_digest、catalog_digest、rules_digest、规范化配置，以及 character_count（不是 CLIP token 数）。report 包含 code、severity、fields、message、action、before、after、resolved；结构化冲突另外包含 issue.id、作用域、记录 ID、修复选项及保留原因。规则/引擎/词库版本变化不承诺沿用旧提示词，复现需匹配这些摘要与版本。

输出序列化去重单独报告 SERIALIZED_DUPLICATE，作用域为 generated；它不删除结构化来源。最终 manual_overrides 始终原样保留，即使自动生成版本已修复。

Illustrious profile 配置输出顺序：质量、人数、身份、外貌、服装、身体、手、表情、眼神、构图、场景、光照、风格、补充。正负向分别处理，不跨方向去重。不移除下划线、不改作品括号、不把自然语言转成标签。逗号分割必须识别转义和括号层级，避免破坏合法加权内容；仅完全相同的规范标签去重。

预设保存配置和锁定快照，带 schema_version、id、name、revision、data_digest。收藏引用稳定的类型与 ID，不存任意文件路径。缺失引用以可定位错误报告，不能无提示换成随机角色。

Stage 3 已提供 UserLibrary 预设/收藏服务和对应 API，基于 JsonStore revision 存储；删除预设前保存完整备份。导出文件包含 schema_version、name、config，导入通过服务器生成校验后写入节点。character.default_expression 当前只进行引用有效性检查，不自动绑定表情；表情默认独立随机。
