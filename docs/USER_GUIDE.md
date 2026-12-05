# 核心引擎与节点使用说明

## ComfyUI 使用

将插件目录复制到 ComfyUI/custom_nodes 下的独立目录，复制时排除 `.runtime`、`__pycache__` 和本地用户数据。当前没有额外 Python 依赖。重启后搜索 Anime Prompt Studio，可以使用 Composer、Validator、Merge 三个节点。

Composer 的 seed 控件和 model_profile 控件优先于 config_json 中的同名值。默认 config_json 已可生成；seed=-1 每次执行生成新实际种子，metadata 输出记录 actual_seed，固定 seed 保持可复现。config_json 不使用 ComfyUI 的动态提示词扩展，以免其中括号被前端改写。

导入 examples/APS_Illustrious_Minimal.json 后，两个原生 CLIPTextEncode 的 text 已接到 Composer 的正负向输出。clip 输入需要连接你已有模型流程的 CLIP 输出；两个 CONDITIONING 输出再接入原流程。示例未选择 Checkpoint 或 LoRA，没有修改现有采样参数。

Validator 当前保留所有未知标签和自然语言，只在 auto_fix=true 且语法边界明确时去除完全重复项。Merge 的 supplement_first 是补充内容排在前面并去重，不会自动删掉语义冲突的 main 标签。

本轮开发没有向原 8188 实例部署插件；真实队列验证在自动关闭的临时 CPU 实例完成。安装、前端重载和模型编码属于不同操作，测试通过不代表原实例已出现新节点。

## 工作室面板

安装并重启后，在 Composer 上点击 Open Anime Prompt Studio。面板通过 ComfyUI 原生侧栏注册，不需要额外 Web 服务。当前尚未完成实际浏览器的侧栏挂载与视觉验收，已完成服务端和 DOM 交互测试。

- 左侧分类切换，角色卡片显示原创作品、外貌与占位图，可搜索和收藏。
- 分类参与概率、字段启用概率在 0–1 之间；每张卡片的抽中权重独立设置，0 表示关闭该候选。若候选正被手选，设为 0 会取消其选择。
- 先等待预览成功，再锁定或局部重抽。整角色锁定同时冻结绑定外貌；锁定项不可在面板直接编辑。服装单独重抽会解除默认服装绑定。
- 直接编辑最终提示词形成手动覆盖，修改分类后覆盖仍保留；自动生成版本可展开查看。“正向/负向补充描述”是追加内容，与最终覆盖分开。
- 预设区域支持保存、更新、载入、删除、JSON 导入导出。删除前服务端保存备份；若出现 revision conflict，重新打开工作室刷新列表后再操作。
- 节点 config_json 和实际种子随操作更新，节点之间互不混用；生成失败保留旧预览并标记过期。等待“预览已同步到当前节点”再 Queue，以使用最新搭配。

本版面板仅浏览内置词库和手动描述；CLI 的用户扩展词库尚未自动进入面板。预设与收藏位于当前 ComfyUI 用户目录的 aps 子目录，插件升级不覆盖。

## 命令行

在项目目录运行 `python tools/generate.py --config examples/core_config.json`。无需安装 Python 包；可以使用 ComfyUI 自带 python_embeded/python.exe 代替 python。CLI 的显式路径导入兼容便携环境的 ._pth 和非 ASCII 开发路径。

参数：`--seed` 覆盖 JSON 内 seed；`--user-data` 指向明确的用户 catalog 根目录；`--reroll expression` 对 config 内的完整已解析快照进行局部重抽。配置错误返回退出码 2，并输出字段错误，不输出伪造结果。

输出为 GenerationResult 的 JSON。`metadata.config` 是下一次调用的配置，不要将整个 GenerationResult 当成 config。`metadata.character_count` 是字符数，不是 tokenizer 测得的 token 数。

## Python 调用与锁定

```python
from copy import deepcopy
from ComfyUI_Anime_Prompt_Studio import generate_prompt

first = generate_prompt({"seed": 42})
state = deepcopy(first.metadata["config"])
state["locked_fields"] = ["character", "outfit", "pose"]
state["locked_values"] = {
    field: deepcopy(state["resolved_values"][field])
    for field in state["locked_fields"]
}
next_result = generate_prompt(
    state, operation={"type": "reroll", "field": "expression"}
)
print(next_result.positive)
```

整个 character 锁定同时冻结绑定外貌；whole-character 锁定需要前次外貌快照。单个外貌字段也可独立锁定。锁定值优先于 0 权重，并产生 LOCKED_DISABLED 报告。解锁需从 locked_fields 移除对应项，解除整角色时同时移除自动添加的 appearance 字段。

`operation={"type": "reroll_all"}` 随机化所有未锁定字段；局部重抽只修改目标字段及声明的角色绑定依赖。重抽不保证每次抽中不同候选，而是保证只推进目标随机流。单独重抽服装会解除其默认服装绑定。

## 三层权重

category_weights 控制分类参与概率，field_weights 控制字段参与概率，两者在 0–1 之间且相乘。candidate_weights 覆盖候选抽中权重，乘以条目 weight。它们不是提示词括号强调权重；括号语法可通过 custom 或 user_positive 输入。

手动 selected/custom 不经过非零概率抽样，但分类或字段为 0 时会关闭未锁定字段。手选候选为 0 时明确报错，锁定快照则保留并报告。仅 Illustrious XL 可用；不提供其他模型的占位支持。

## 用户数据

建立独立目录并使用 `--user-data`，例如目录内放 `poses/my_pose.json`。每条数据独立 JSON，包含 schema_version、id、name、enabled；姿势可按 body、left_hand、right_hand 等字段描述。

新增条目不需要改核心代码。ID 全局唯一；用户覆盖内置条目必须同 ID 并显式设置 `overrides`。CLI catalog 加载为只读，需显式提供用户目录。面板/API 的预设与收藏已集成 ComfyUI 用户目录；用户 catalog 尚未接入面板。

profile 控制输出顺序、默认质量和负向词。正负向独立去重，保留作品标签、下划线、合法权重和自然语言。最终手改可放在 manual_overrides，null 使用自动结果，空串表示有意留空。生成结果始终另有 generated_positive/generated_negative 可供比较。

## 当前边界

提供确定性生成、结构验证、锁定外貌冲突提醒、三个节点、面板代码与十个 API；完整语义互斥检查与自动修复尚未实现。词库是小型原创通用样例，不含星铁角色数据包，不承诺出图质量已经改善。真实浏览器视觉验收、真实 CLIP 编码与出图仍待完成。
