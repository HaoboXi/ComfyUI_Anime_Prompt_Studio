import { StudioState, CATEGORIES, APPEARANCE, FIELDS } from "./state.js";
import { el, button, labeled, setValue, downloadJSON } from "./components.js";
import { reportSummary, reportIcon, renderReport } from "./report.js";

const copy = value => JSON.parse(JSON.stringify(value));

export class StudioPanel {
    constructor(request) {
        this.request = request;
        this.node = null;
        this.root = null;
        this.state = null;
        this.entries = {};
        this.presets = [];
        this.favorites = { revision: 0, items: [] };
        this.category = "character";
        this.appearanceField = APPEARANCE[0];
        this.query = "";
        this.onlyFavorites = false;
        this.activePreset = "";
        this.cardSignature = "";
        this.epoch = 0;
        this.libraryRequest = 0;
    }
    async guard(action) {
        const epoch = this.epoch;
        try { await action(); } catch (error) { if (epoch === this.epoch && this.root) this.notice.textContent = error.message; }
    }
    async bind(node) {
        if (this.node === node && this.state?.matchesNodeWidgets()) { this.render(); return; }
        this.epoch++;
        this.state?.dispose();
        this.node = node;
        const ui = node.properties?.aps_ui;
        this.category = CATEGORIES.some(([id]) => id === ui?.category) ? ui.category : "character";
        this.query = typeof ui?.query === "string" ? ui.query : "";
        this.activePreset = "";
        this.cardSignature = "";
        if (this.presetName) this.presetName.value = "";
        if (this.presetSelect) this.presetSelect.value = "";
        try {
            this.state = new StudioState(node, this.request, () => this.render());
            this.render();
            await this.state.generate();
        } catch (error) { this.state = null; this.render(); if (this.notice) this.notice.textContent = error.message; }
    }
    mount(container) {
        if (this.root?.parentElement === container) { this.render(); return; }
        if (this.root) this.unmount();
        this.cardSignature = "";
        this.root = el("section", "aps-studio");
        this.root.setAttribute("aria-label", "Anime Prompt Studio");
        container.append(this.root);
        const header = el("header", "aps-header");
        header.append(el("div", "aps-eyebrow", "ANIME PROMPT STUDIO"), el("h2", "", "搭配你的下一幅作品"));
        this.nodeLabel = el("p", "aps-muted", "从 Composer 节点的按钮打开工作室");
        header.append(this.nodeLabel);
        this.root.append(header);
        const toolbar = el("div", "aps-toolbar");
        this.profile = el("select");
        this.profile.append(new Option("Illustrious XL", "illustrious_xl"));
        this.profile.setAttribute("aria-label", "模型");
        this.seed = el("input");
        this.seed.type = "number"; this.seed.min = "-1"; this.seed.max = String(2 ** 53 - 1); this.seed.step = "1";
        this.seed.addEventListener("change", () => this.state?.edit(config => { config.seed = Number(this.seed.value); }));
        this.random = button("全部重抽", () => this.guard(() => this.state.reroll()), "aps-button aps-primary");
        this.allLock = button("全部锁定", () => this.guard(() => this.state.lockAll()));
        this.refresh = button("刷新预览", () => this.guard(() => this.state.generate()));
        this.validationMode = el("select"); this.validationMode.setAttribute("aria-label", "冲突处理方式");
        for (const [value, label] of [["warn", "仅警告 · 保留内容"], ["auto_fix", "自动修复 · 保护锁定"], ["manual", "手动选择修复方案"]]) this.validationMode.append(new Option(label, value));
        this.validationMode.addEventListener("change", () => this.state.edit(config => { config.validation_mode = this.validationMode.value; config.repair_decisions = {}; }));
        toolbar.append(labeled("模型", this.profile), labeled("种子 · -1 为新随机", this.seed), labeled("冲突处理", this.validationMode), this.random, this.allLock, this.refresh);
        this.root.append(toolbar);
        this.status = el("p", "aps-status"); this.status.setAttribute("role", "status");
        this.notice = el("p", "aps-notice"); this.notice.setAttribute("role", "alert");
        this.root.append(this.status, this.notice);
        this.reportAlert = el("div", "aps-report-alert"); this.reportAlert.hidden = true;
        this.reportAlert.setAttribute("aria-atomic", "true");
        this.root.append(this.reportAlert);
        this.reportSignature = ""; this.alertSignature = "";
        const library = el("details", "aps-library");
        library.append(el("summary", "", "预设 · 保存、载入与导入导出"));
        const presetTools = el("div", "aps-toolbar");
        this.presetSelect = el("select"); this.presetSelect.setAttribute("aria-label", "预设列表");
        this.presetSelect.addEventListener("change", () => { this.activePreset = this.presetSelect.value; const item = this.presets.find(p => p.id === this.activePreset); if (item) this.presetName.value = item.name; });
        this.presetName = el("input"); this.presetName.placeholder = "给这套搭配起个名字"; this.presetName.setAttribute("aria-label", "预设名称");
        presetTools.append(this.presetSelect, this.presetName,
            button("载入", () => this.guard(() => { const item = this.presets.find(p => p.id === this.activePreset); if (!item) throw new Error("先选择预设"); this.state.load(item.config); })),
            button("保存预设", () => this.guard(() => this.savePreset())),
            button("删除预设", () => this.guard(() => this.deletePreset())),
            button("导出", () => this.guard(() => { this.state.ready(); downloadJSON({ schema_version: 1, name: this.presetName.value || "APS 搭配", config: this.state.config }, "aps-preset.json"); })));
        this.importInput = el("input"); this.importInput.type = "file"; this.importInput.accept = ".json,application/json"; this.importInput.hidden = true;
        this.importInput.addEventListener("change", () => this.guard(async () => {
            const input = this.importInput;
            const file = input.files?.[0]; if (!file) return;
            const state = this.state, epoch = this.epoch, version = state?.version;
            if (!state) throw new Error("先从 Composer 节点打开工作室");
            const widgets = state.widgetSnapshot();
            const current = () => this.epoch === epoch && this.state === state && state.version === version && state.widgetSnapshot() === widgets;
            if (file.size > 256 * 1024) throw new Error("预设文件不能超过 256 KiB");
            try {
                const data = JSON.parse(await file.text());
                if (!current()) throw new Error("节点或配置已变化，请重新导入预设");
                const result = await this.request("/generate", { config: data.config ?? data });
                if (!current()) throw new Error("节点或配置已变化，请重新导入预设");
                this.activePreset = ""; this.presetSelect.value = "";
                this.presetName.value = typeof data.name === "string" ? data.name : "导入的搭配";
                state.load(result.metadata.config);
            } finally { input.value = ""; }
        }));
        presetTools.append(button("导入", () => this.importInput.click()), this.importInput);
        library.append(presetTools); this.root.append(library);
        const layout = el("div", "aps-layout");
        this.nav = el("nav", "aps-nav"); this.nav.setAttribute("aria-label", "提示词分类");
        for (const [id, label] of CATEGORIES) {
            const item = button(label, () => { this.category = id; this.query = ""; this.remember(); this.render(); }, "aps-tab");
            item.dataset.category = id; this.nav.append(item);
        }
        const work = el("div", "aps-work");
        this.heading = el("h3");
        const searchBar = el("div", "aps-toolbar");
        this.search = el("input"); this.search.type = "search"; this.search.placeholder = "搜索名称、作品、标签…"; this.search.setAttribute("aria-label", "搜索词库");
        this.search.addEventListener("input", () => { this.query = this.search.value; this.remember(); this.render(); });
        this.favoriteOnly = el("input"); this.favoriteOnly.type = "checkbox";
        this.favoriteOnly.addEventListener("change", () => { this.onlyFavorites = this.favoriteOnly.checked; this.render(); });
        searchBar.append(this.search, labeled("仅收藏", this.favoriteOnly));
        this.appearanceSelect = el("select"); this.appearanceSelect.setAttribute("aria-label", "外貌字段");
        for (const [index, label] of ["发色", "眼睛颜色", "发型"].entries()) this.appearanceSelect.append(new Option(label, APPEARANCE[index]));
        this.appearanceSelect.addEventListener("change", () => { this.appearanceField = this.appearanceSelect.value; this.render(); });
        const controls = el("div", "aps-toolbar");
        this.lock = button("锁定", () => this.guard(() => this.state.lock(this.field())));
        this.reroll = button("只重抽此项", () => this.guard(() => this.state.reroll(this.field())));
        this.off = button("关闭此项", () => this.state.edit(config => { config.selections[this.field()] = { mode: "off" }; }));
        controls.append(this.appearanceSelect, this.lock, this.reroll, this.off);
        const weights = el("div", "aps-weights");
        this.categoryWeight = this.probabilityInput(() => this.state.edit(config => { config.category_weights[this.category] = Number(this.categoryWeight.value); }));
        this.fieldWeight = this.probabilityInput(() => this.state.edit(config => { config.field_weights[this.field()] = Number(this.fieldWeight.value); }));
        weights.append(labeled("分类参与概率", this.categoryWeight), labeled("字段启用概率", this.fieldWeight));
        this.selection = el("p", "aps-selection");
        this.cards = el("div", "aps-cards");
        const custom = el("details", "aps-custom"); custom.append(el("summary", "", "手动描述这一项"));
        this.customText = el("textarea"); this.customText.rows = 3; this.customText.setAttribute("aria-label", "字段自定义描述");
        this.customApply = button("应用自定义描述", () => this.state.edit(config => { config.selections[this.field()] = { mode: "custom", tags: this.customText.value.trim() ? [this.customText.value] : [] }; }));
        custom.append(this.customText, this.customApply);
        work.append(this.heading, searchBar, controls, weights, this.selection, this.cards, custom);
        layout.append(this.nav, work); this.root.append(layout);
        const prompts = el("div", "aps-prompts");
        prompts.append(el("h3", "", "提示词预览"));
        this.outputs = {}; this.generated = {}; this.badges = {};
        for (const direction of ["positive", "negative"]) {
            const block = el("section", "aps-prompt-block");
            this.badges[direction] = el("span", "aps-badge", "自动生成");
            const title = el("div", "aps-prompt-title"); title.append(el("strong", "", direction === "positive" ? "Positive Prompt" : "Negative Prompt"), this.badges[direction]);
            const area = el("textarea"); area.rows = direction === "positive" ? 6 : 3; area.setAttribute("aria-label", direction === "positive" ? "最终正向提示词" : "最终负向提示词");
            area.addEventListener("input", () => this.state.edit(config => { config.manual_overrides[direction] = area.value; }));
            this.outputs[direction] = area;
            const details = el("details"); details.append(el("summary", "", "查看自动生成版本"));
            this.generated[direction] = el("pre", "aps-generated"); details.append(this.generated[direction]);
            const extra = el("textarea"); extra.rows = 2; extra.setAttribute("aria-label", direction === "positive" ? "正向补充描述" : "负向补充描述");
            extra.addEventListener("input", () => this.state.edit(config => { config[`user_${direction}`] = extra.value; }));
            this[`extra_${direction}`] = extra;
            block.append(title, area, button("恢复自动结果", () => this.state.edit(config => { config.manual_overrides[direction] = null; })), details, labeled(direction === "positive" ? "正向补充描述（追加）" : "负向补充描述（追加）", extra));
            prompts.append(block);
        }
        this.report = el("section", "aps-report"); this.report.setAttribute("aria-label", "生成报告"); this.report.tabIndex = -1;
        this.repairChoices = el("div", "aps-report-body"); this.repairChoices.setAttribute("aria-label", "报告详情与修复选项");
        this.report.append(this.repairChoices);
        prompts.append(el("h3", "", "生成报告 / Report"), this.report); this.root.append(prompts);
        this.render();
        if (this.node && !this.state) void this.bind(this.node);
        void this.guard(() => this.bootstrap());
    }
    unmount() {
        this.epoch++;
        this.libraryRequest++;
        this.state?.dispose();
        this.state = null;
        this.root?.remove();
        this.root = null;
        this.cardSignature = "";
    }
    probabilityInput(change) { const node = el("input"); node.type = "number"; node.min = "0"; node.max = "1"; node.step = "0.05"; node.addEventListener("change", change); return node; }
    field() { return this.category === "appearance" ? this.appearanceField : this.category; }
    remember() { if (this.node) { this.node.properties ??= {}; this.node.properties.aps_ui = { category: this.category, query: this.query }; this.node.graph?.change?.(); } }
    async bootstrap() {
        const root = this.root;
        const categories = CATEGORIES.map(([id]) => id).filter(id => id !== "appearance");
        const results = await Promise.all(categories.map(category => this.request(`/catalog?category=${category}`)));
        if (this.root !== root) return;
        categories.forEach((category, index) => { this.entries[category] = results[index].entries; });
        await this.refreshLibrary(); this.render();
    }
    async refreshLibrary() {
        const request = ++this.libraryRequest, root = this.root;
        const [presets, favorites] = await Promise.all([this.request("/presets"), this.request("/favorites")]);
        if (request !== this.libraryRequest || !root || this.root !== root) return;
        this.presets = presets;
        if (favorites.revision >= this.favorites.revision) this.favorites = favorites;
        this.presetSelect.replaceChildren(new Option("新预设", ""), ...this.presets.map(item => new Option(item.name, item.id)));
        this.presetSelect.value = this.activePreset;
        this.cardSignature = ""; this.render();
    }
    async savePreset() {
        this.state.ready();
        const epoch = this.epoch, selected = this.activePreset, name = this.presetName.value;
        const existing = this.presets.find(item => item.id === this.activePreset);
        const saved = await this.request("/presets/save", { id: existing?.id || `preset_${Date.now().toString(36)}`, name: this.presetName.value, config: copy(this.state.config), expected_revision: existing?.revision || 0 });
        if (epoch === this.epoch && selected === this.activePreset && name === this.presetName.value) this.activePreset = saved.id;
        await this.refreshLibrary(); if (epoch === this.epoch && this.root) this.notice.textContent = "预设已保存";
    }
    async deletePreset() {
        const epoch = this.epoch;
        const item = this.presets.find(p => p.id === this.activePreset); if (!item) throw new Error("先选择预设");
        await this.request("/presets/delete", { id: item.id, expected_revision: item.revision });
        if (epoch === this.epoch && this.activePreset === item.id) { this.activePreset = ""; this.presetName.value = ""; }
        await this.refreshLibrary(); if (epoch === this.epoch && this.root) this.notice.textContent = "预设已删除，服务端保留备份";
    }
    render() {
        if (!this.root) return;
        this.nodeLabel.textContent = this.node ? `当前节点 #${this.node.id} · ${this.node.title || "Prompt Composer"}` : "从 Composer 节点的按钮打开工作室";
        const state = this.state;
        this.root.classList.toggle("aps-unbound", !state);
        if (!state) { this.reportAlert.hidden = true; return; }
        const field = this.field();
        const config = state.config;
        const locked = config.locked_fields.includes(field);
        setValue(this.seed, config.seed); setValue(this.profile, config.model_profile); setValue(this.search, this.query);
        setValue(this.validationMode, config.validation_mode || "warn");
        this.status.textContent = state.status; this.status.dataset.busy = String(state.busy);
        this.notice.textContent = state.error;
        this.heading.textContent = CATEGORIES.find(([id]) => id === this.category)?.[1] || this.category;
        for (const tab of this.nav.children) tab.setAttribute("aria-pressed", String(tab.dataset.category === this.category));
        this.appearanceSelect.hidden = this.category !== "appearance";
        this.lock.textContent = locked ? "已锁定 · 解锁" : "锁定";
        this.lock.setAttribute("aria-pressed", String(locked));
        for (const control of [this.random, this.allLock, this.lock, this.reroll]) control.disabled = state.busy || Boolean(state.error) || !state.result;
        this.reroll.disabled ||= locked; this.off.disabled = locked;
        setValue(this.categoryWeight, config.category_weights[this.category] ?? 1);
        setValue(this.fieldWeight, config.field_weights[field] ?? 1);
        this.categoryWeight.disabled = locked; this.fieldWeight.disabled = locked; this.customText.disabled = locked; this.customApply.disabled = locked;
        this.allLock.textContent = FIELDS.every(id => config.locked_fields.includes(id)) ? "全部解锁" : "全部锁定";
        const resolved = config.resolved_values[field];
        this.selection.textContent = `当前：${resolved?.tags?.map(item => item.text).join(", ") || "未启用"}${locked ? " · 锁定内容保留" : ""}`;
        const selection = config.selections[field];
        setValue(this.customText, selection?.mode === "custom" ? selection.tags.join(", ") : "");
        this.renderCards(field, locked);
        for (const direction of ["positive", "negative"]) {
            const manual = config.manual_overrides[direction] != null;
            this.badges[direction].textContent = manual ? "手动覆盖 · 分类变化保留在自动版本" : "自动生成";
            this.badges[direction].dataset.manual = String(manual);
            setValue(this.outputs[direction], config.manual_overrides[direction] ?? state.result?.[direction] ?? "");
            setValue(this[`extra_${direction}`], config[`user_${direction}`] || "");
            this.generated[direction].textContent = state.result?.[`generated_${direction}`] || "";
        }
        this.renderReports();
    }
    renderReports() {
        const state = this.state, manualPositive = state.config.manual_overrides.positive != null;
        const signature = JSON.stringify([state.result?.report, state.result?.metadata.character_count, manualPositive, state.busy, state.error]);
        if (signature !== this.reportSignature) {
            this.reportSignature = signature;
            renderReport(this.repairChoices, { result: state.result, manualPositive, busy: state.busy, error: state.error,
                onRepair: (issue, option) => this.state.edit(config => {
                    config.validation_mode = "manual"; config.repair_decisions ??= {}; config.repair_decisions[issue.id] = option.remove;
                }, 0) });
        }
        const counts = reportSummary(state.result?.report || []);
        const tone = counts.error ? "error" : "warning";
        const alertSignature = JSON.stringify([counts.error, counts.warning, state.busy, Boolean(state.error)]);
        if (alertSignature === this.alertSignature) return;
        this.alertSignature = alertSignature;
        this.reportAlert.hidden = !counts.error && !counts.warning;
        this.reportAlert.className = `aps-report-alert aps-tone-${tone}`;
        // Announce only settled reports; edits must not repeatedly interrupt typing.
        this.reportAlert.setAttribute("role", tone === "error" && !state.busy && !state.error ? "alert" : "status");
        const text = counts.error ? `发现 ${counts.error} 项未解决的冲突或错误${counts.warning ? `，另有 ${counts.warning} 项警告` : ""}` : `${counts.warning} 项警告需要留意`;
        const stale = state.busy ? "上次预览 · 正在更新：" : state.error ? "上次成功预览：" : "";
        const jump = button("查看并处理", () => {
            const reducedMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
            this.report.scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth", block: "start" }); this.report.focus({ preventScroll: true });
        });
        this.reportAlert.replaceChildren(reportIcon(tone), el("strong", "", stale + text), jump);
    }
    renderCards(field, locked) {
        const config = this.state.config;
        const selected = config.resolved_values[field]?.ids || [];
        const weights = config.candidate_weights[field] || {};
        const signature = JSON.stringify([field, this.query, this.onlyFavorites, selected, weights, locked, this.favorites, this.entries[this.category]]);
        if (signature === this.cardSignature) return;
        this.cardSignature = signature;
        this.cards.replaceChildren();
        if (this.category === "appearance") { this.cards.append(el("p", "aps-muted", "外貌默认跟随角色。可锁定单个字段，或在下方手动填写描述。")); return; }
        const entries = (this.entries[this.category] || []).filter(item => (!this.query || JSON.stringify(item).toLocaleLowerCase().includes(this.query.toLocaleLowerCase())) && (!this.onlyFavorites || this.favorites.items.some(f => f.id === item.id && f.category === field)));
        for (const item of entries) {
            const card = el("article", `aps-card${selected.includes(item.id) ? " aps-selected" : ""}`);
            const choose = button(item.name, () => this.state.edit(state => {
                let ids = [item.id];
                if (["style", "lighting"].includes(field)) { const current = state.selections[field]?.ids || selected; ids = current.includes(item.id) ? current.filter(id => id !== item.id) : [...current, item.id]; }
                state.selections[field] = ids.length ? { mode: "selected", ids } : { mode: "off" };
            }), "aps-card-select");
            choose.disabled = locked; choose.setAttribute("aria-pressed", String(selected.includes(item.id)));
            if (field === "character") { const placeholder = el("div", "aps-avatar", item.name.slice(0, 1)); placeholder.setAttribute("aria-label", "角色预览占位图"); card.append(placeholder); }
            card.append(choose);
            if (item.work) card.append(el("p", "aps-muted", item.work));
            const tags = item.appearance ? Object.values(item.appearance).flat() : item.tags?.length ? item.tags : item.body || Object.values(item.components || {}).flat();
            card.append(el("p", "aps-card-tags", tags?.join(", ") || item.category || "结构化条目"));
            const favorite = this.favorites.items.some(f => f.category === field && f.id === item.id);
            const tools = el("div", "aps-card-tools");
            const fav = button(favorite ? "★ 已收藏" : "☆ 收藏", () => this.guard(async () => { this.favorites = await this.request("/favorites/toggle", { category: field, id: item.id, expected_revision: this.favorites.revision }); this.render(); }));
            fav.setAttribute("aria-pressed", String(favorite));
            const weight = el("input"); weight.type = "number"; weight.min = "0"; weight.step = "0.25"; weight.value = weights[item.id] ?? 1; weight.disabled = locked;
            weight.setAttribute("aria-label", `${item.name} 抽中权重`);
            weight.addEventListener("change", () => this.state.edit(state => {
                state.candidate_weights[field] ??= {};
                state.candidate_weights[field][item.id] = Number(weight.value);
                if (Number(weight.value) === 0 && state.selections[field]?.mode === "selected") {
                    const ids = state.selections[field].ids.filter(id => id !== item.id);
                    state.selections[field] = ids.length ? { mode: "selected", ids } : { mode: "off" };
                }
            }));
            tools.append(fav, labeled("抽中权重", weight)); card.append(tools); this.cards.append(card);
        }
        if (!entries.length) this.cards.append(el("p", "aps-muted", "没有匹配条目，试试其他关键词或关闭仅收藏。"));
    }
}
