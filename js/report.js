import { el, button } from "./components.js";

const CONFLICTS = new Set(["PEOPLE_COUNT_CONFLICT", "POSE_CONFLICT", "HAND_ACTION_CONFLICT", "COMPOSITION_CONFLICT", "OUTFIT_CONFLICT", "DECLARED_INCOMPATIBILITY"]);
const TITLES = {
    PEOPLE_COUNT_CONFLICT: "人数描述冲突", POSE_CONFLICT: "姿势描述冲突", HAND_ACTION_CONFLICT: "手部动作冲突",
    COMPOSITION_CONFLICT: "构图描述冲突", OUTFIT_CONFLICT: "服装描述冲突", DECLARED_INCOMPATIBILITY: "标签互斥",
    EXPRESSION_GAZE_CONFLICT: "表情与眼神需要确认", POTENTIAL_CONFLICT: "自由文本中可能存在冲突",
    UNKNOWN_TAG: "未收录标签，已保留", VALIDATION_SCOPE: "自由文本检查范围说明",
    MANUAL_OVERRIDE: "最终提示词处于手动覆盖", UNBALANCED_SYNTAX: "括号或权重语法不完整",
    EMPTY_PROMPT: "提示词为空", DUPLICATE_TAG: "重复标签", MISSING_REQUIREMENT: "缺少依赖标签",
    STALE_REPAIR_DECISION: "修复选择已过期", INACTIVE_REPAIR_DECISION: "当前模式未应用修复选择", REPORT_LIMIT: "报告达到数量上限",
};
const TONES = {
    error: { icon: "!", label: "冲突 / 错误", group: "需要处理" },
    warning: { icon: "⚠", label: "警告", group: "需要留意" },
    success: { icon: "✓", label: "已修复", group: "已修复" },
    info: { icon: "i", label: "说明", group: "信息与未收录标签" },
};

export function reportTone(item) {
    if (item.resolved) return "success";
    if (item.severity === "error") return "error";
    // Only explicit, scoped conflicts get the red treatment. Advisory matches
    // and unknown tags must not look like proven errors.
    if (CONFLICTS.has(item.code) && item.scope && item.records?.length >= 2 && item.auto_fix_allowed !== false) return "error";
    return item.severity === "warning" ? "warning" : "info";
}

export function reportSummary(items) {
    const counts = { error: 0, warning: 0, success: 0, info: 0 };
    for (const item of items) counts[reportTone(item)]++;
    return counts;
}

export function reportIcon(tone) {
    const icon = el("span", "aps-report-icon", TONES[tone].icon);
    icon.setAttribute("aria-hidden", "true");
    return icon;
}

export function renderReport(container, { result, manualPositive, busy, error, onRepair }) {
    const expanded = new Set([...container.querySelectorAll("details[open][data-report-key]")].map(node => node.dataset.reportKey));
    container.replaceChildren();
    if (!result) { container.append(el("p", "aps-muted", "等待生成报告")); return; }
    const counts = result.metadata.character_count;
    container.append(el("p", "aps-report-count", `${counts.positive} 个正向字符 · ${counts.negative} 个负向字符（非 Token）`));
    if (busy || error) container.append(el("p", "aps-report-stale", busy ? "正在更新，以下为上次预览的报告。" : "预览更新失败，以下为上次成功的报告。"));
    if (manualPositive && result.report.some(item => item.resolved || item.options?.length)) {
        container.append(el("p", "aps-report-overlay", "修复仅作用于自动生成版本；最终正向提示词仍为手动覆盖。点击正向提示词的“恢复自动结果”后才会使用自动版本。"));
    }
    const groups = Object.fromEntries(Object.keys(TONES).map(tone => [tone, []]));
    result.report.forEach((item, index) => groups[reportTone(item)].push({ item, key: item.id || `${item.code}:${index}` }));
    if (!result.report.length) container.append(el("p", "aps-muted", "已按当前结构化规则检查，无报告项；规则覆盖范围有限。"));
    for (const [tone, entries] of Object.entries(groups)) {
        if (!entries.length) continue;
        const group = el(tone === "info" ? "details" : "section", "aps-report-group");
        if (tone === "info") { group.dataset.reportKey = "info"; group.open = expanded.has("info"); }
        group.append(el(tone === "info" ? "summary" : "h4", "aps-report-group-title", `${TONES[tone].group} · ${entries.length}`));
        for (const { item, key } of entries) {
            const card = el("article", `aps-report-item aps-tone-${tone}`);
            card.dataset.code = item.code; card.dataset.tone = tone;
            const heading = el("div", "aps-report-item-heading");
            const label = tone === "success" && manualPositive ? "自动版本已修复" : TONES[tone].label;
            heading.append(reportIcon(tone), el("strong", "", `${label} · ${TITLES[item.code] || item.code}`));
            card.append(heading, el("code", "aps-report-code", item.code));
            const tags = item.records?.map(record => record.text) || (Array.isArray(item.before) ? item.before : item.before == null ? [] : [item.before]);
            if (tags.length) {
                const list = el("div", "aps-report-tags");
                for (const tag of tags) list.append(el("span", "aps-report-tag", String(tag)));
                card.append(list);
            }
            if (item.resolved && item.after != null) card.append(el("p", "", `修复后保留：${item.after}`));
            if (item.code === "POTENTIAL_CONFLICT") card.append(el("p", "", "仅提示可能的矛盾，自由文本缺少主体和作用域信息，原文保持不变。"));
            if (tone === "error") card.append(el("p", "", item.options?.length ? "请选择下面的修复方案，或返回对应分类修改。" : "相关内容受锁定保护或没有可用修复方案，请返回对应分类检查。"));
            const details = el("details", "aps-report-details"); details.dataset.reportKey = key; details.open = expanded.has(key);
            details.append(el("summary", "", "查看原始说明"), el("p", "", item.message));
            if (item.reason) details.append(el("p", "", item.reason));
            if (item.fields?.length) details.append(el("p", "", `相关字段：${item.fields.join(", ")}`));
            card.append(details);
            if (!item.resolved && item.options?.length) {
                const actions = el("div", "aps-report-actions");
                for (const option of item.options) {
                    const choose = button(option.label, () => onRepair(item, option));
                    choose.disabled = busy || Boolean(error); actions.append(choose);
                }
                card.append(actions);
            }
            group.append(card);
        }
        container.append(group);
    }
}
