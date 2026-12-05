# Stage 4 语义规则与保守修复验收

日期：2026-12-05（Asia/Shanghai）。插件与引擎版本：0.4.0。

## 已交付

规则位于 `data/rules/illustrious_xl.json`，包含 9 个互斥组及 2 条作用域不兼容规则。新增 rules.schema.json，并扩展 v1 的可选约束字段；旧记录仍可读取，缺失手部槽位时不猜测左右手。

| 检查 | 适用范围与防误删措施 |
| --- | --- |
| 完全重复标签 | 同主体/时刻/字段/槽位检查；锁定结构记录不删除，输出去重另记报告 |
| 人数 | 同作用域的 solo/多人数及同类数量矛盾；1girl 与 1boy 不直接判互斥 |
| 主姿势 | 同主体、同一时刻的 body 主动作；不同主体/时刻/槽位不互相删除 |
| 左右手 | 左右手分开检查；手形与动作可共存；没有左右信息时保留 |
| 镜头构图 | 单一构图与 pose.camera 的明确冲突；portrait 与 full body 可共存 |
| 服装 | 仅明确声明互斥层组时判断；裙子与裤子等正常分层不直接删除 |
| 表情和眼神 | 闭眼/朝向组合有歧义，提示并允许手选，禁用自动删除 |
| 角色绑定 | 报告外貌偏离，保留明确手改/锁定；合法权重形式不当成颜色改变 |
| requires/必要字段 | 精确作用域依赖及显式 required_fields；缺失只报告，不编造内容 |
| 未知标签 | 仅表示本地词库未收录，info 提醒，始终保留 |

支持条目/custom 选择的 slot、exclusive_group、incompatible_with、requires、priority、severity 声明。规则和声明数据有严格校验，不接受可执行谓词或外部资源地址。元数据包含规则摘要；节点缓存跟踪引擎、词库、profile 和规则变化。

## 三种处理方式

warn 保留结构化内容并报告。auto_fix 保护锁定及局部重抽外的字段，再按手动来源、声明优先级、稳定随机顺序处理；同级手动冲突不擅自取舍。manual 使用当前报告的 issue.id/options[].remove 选择方案；不能选择锁定或冻结内容。过期决定忽略并报告，非手动模式的决定标记为 inactive。

每次删除记录 before、after、移除的记录 ID、作用域、来源和 resolved。多锁定冲突保持未解决；有歧义规则可以 auto_fix=false。面板新增处理模式与手动方案按钮，说明修复的是自动生成版本，最终手动覆盖保持不变。

普通 Validator 字符串没有主体/时间/槽位信息：只对完全重复项做保守去重，语义匹配仅为 POTENTIAL_CONFLICT，绝不因两个词同时出现便删词。正负向及最终手动覆盖不混入结构化正向规则自动修复。

## 实际验证

| 验证 | 结果 |
| --- | --- |
| ComfyUI Python 3.12.10 | 120 tests，OK |
| Anaconda Python 3.13.5 | 120 tests，OK |
| 构造回归矩阵 | 36/36；17 个预期有报告、19 个预期无报告的样例 |
| 矩阵报告代码对照 | 预期外代码 0、缺失代码 0 |
| 真实 ComfyUI 临时 CPU 实例 | warn/auto_fix/manual、结构化 API、锁定保护、跨主体不误判、修复后节点一致性通过 |
| DOM + 真实 API | 三组通过，包含模式切换和修复按钮，最终手动文本仍保留 |

矩阵结果仅针对人工构造的回归样例，不是任意提示词的准确率、误报率估计或实际模型效果。相关证据：[样例矩阵结果](evidence/STAGE4_SEMANTIC_MATRIX.json)、[API/DOM/队列结果及源码摘要](evidence/STAGE4_INTEGRATION.json)。

专项测试还覆盖：锁定优先于手动和数值优先级；手动优先于随机；双锁定/同级手动保留；未知词不删；缺少 requires 不自动添加；报告上限明确提示未覆盖内容；非法/过期决定；合法加权语法；零强调权重不推断为主动作；修复结果可重放；局部重抽不改其他字段。

开发时进一步收紧了闭眼/looking at viewer 规则：这可能表达朝向，故改为只提示、手动选择。对应回归测试要求自动模式保留双方，不把满足某个删除预期当成正确性标准。两个绑定矩阵样例的 section 拼写错误也已修正，预期报告代码未改变。

## 复跑

```powershell
python -m unittest discover -q
python tools/check_semantic_cases.py
& 'E:\comfyui\ComfyUI_windows_portable_nvidia_cu126\ComfyUI_windows_portable\python_embeded\python.exe' -s tools/check_comfy_integration.py --comfy-root 'E:\comfyui\ComfyUI_windows_portable_nvidia_cu126\ComfyUI_windows_portable\ComfyUI' --stage4
```

最后一条包括 Stage 3 DOM 测试，需要开发环境的 jsdom，安装方式见 Stage 3 报告；插件生产运行不需要它。测试结束关闭其创建的临时实例，不重启现有 8188 服务。

日志：`.runtime/stage2_b80ac36897/server.log`。已检查未出现 APS 导入失败或内部执行异常；故意缺少 clip 与非法配置的拒绝日志属于预期。当前规则集有限，自动修复并不承诺解决全部问题；报告截断时保留未处理内容。

## 待完成与兼容边界

- Stage 3 真实视觉验收仍缺：本轮 UI 通道再次返回 native pipe/browser access host unavailable，未声称已在真实页面验证侧栏布局。
- 已按用户要求在当前项目建立 [workflows](../workflows/README.md) 子目录，但原融合工作流 JSON 仍未提供；未猜测模型、LoRA 或采样参数。
- 未加载 Checkpoint、未真实 CLIP 编码、未出图，Stage 5 与 Stage 6 尚未完成。
- 引擎版本更新为 0.4.0，SHA 派生上下文随版本变化，不承诺延续开发版 0.1–0.3 的抽样序列；复现须匹配引擎及词库/profile/规则摘要。
