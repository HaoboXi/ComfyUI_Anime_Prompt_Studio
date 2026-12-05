export const CATEGORIES = [
    ["character", "角色"], ["appearance", "外貌"], ["outfit", "服装"], ["pose", "姿势"],
    ["expression", "表情"], ["gaze", "眼神"], ["scene", "场景"],
    ["composition", "构图"], ["lighting", "光照"], ["style", "风格"],
];
export const APPEARANCE = ["appearance.hair_color", "appearance.eye_color", "appearance.hair_style"];
export const FIELDS = [...CATEGORIES.map(([id]) => id).filter(id => id !== "appearance"), ...APPEARANCE];
const clone = value => JSON.parse(JSON.stringify(value));
const isObject = value => value !== null && typeof value === "object" && !Array.isArray(value);

// Check only containers consumed by the renderer; semantic validation belongs to the API.
function prepareConfig(config) {
    if (!isObject(config)) throw new Error("config_json 配置必须是对象");
    for (const key of ["selections", "category_weights", "field_weights", "candidate_weights", "locked_values", "resolved_values", "reroll_counters", "manual_overrides", "binding"]) {
        config[key] ??= key === "binding" ? { appearance: "follow_character", outfit: "prefer_default" } : {};
        if (!isObject(config[key])) throw new Error(`配置字段 ${key} 必须是对象`);
    }
    config.locked_fields ??= [];
    if (!Array.isArray(config.locked_fields)) throw new Error("配置字段 locked_fields 必须是数组");
    for (const [field, selection] of Object.entries(config.selections)) {
        if (!isObject(selection)) throw new Error(`配置字段 selections.${field} 必须是对象`);
        for (const key of ["ids", "tags"]) {
            if (selection[key] !== undefined && !Array.isArray(selection[key])) throw new Error(`配置字段 selections.${field}.${key} 必须是数组`);
        }
        if (selection.mode === "custom" && !Array.isArray(selection.tags)) throw new Error(`配置字段 selections.${field}.tags 必须是数组`);
    }
    for (const key of ["resolved_values", "locked_values"]) {
        for (const [field, value] of Object.entries(config[key])) {
            if (!isObject(value) || !Array.isArray(value.ids) || !Array.isArray(value.tags) || value.tags.some(tag => !isObject(tag))) {
                throw new Error(`配置字段 ${key}.${field} 必须包含 ids 和 tags 对象数组`);
            }
        }
    }
    return config;
}

export class StudioState {
    constructor(node, request, changed = () => {}) {
        this.node = node;
        this.request = request;
        this.changed = changed;
        this.version = 0;
        this.timer = null;
        this.result = null;
        this.status = "等待预览";
        this.busy = false;
        this.error = "";
        this.config = this.readNode();
    }
    widget(name) {
        const widget = this.node.widgets?.find(item => item.name === name);
        if (!widget) throw new Error(`节点缺少 ${name} 控件`);
        return widget;
    }
    widgetSnapshot() {
        return JSON.stringify(["config_json", "seed", "model_profile"].map(name => this.widget(name).value));
    }
    matchesNodeWidgets() { return this.observedWidgets === this.widgetSnapshot(); }
    readNode() {
        const config = prepareConfig(JSON.parse(this.widget("config_json").value || "{}"));
        config.seed = this.widget("seed").value;
        config.model_profile = this.widget("model_profile").value;
        this.observedWidgets = this.widgetSnapshot();
        return config;
    }
    commit() {
        this.widget("config_json").value = JSON.stringify(this.config);
        this.widget("seed").value = this.config.seed;
        this.widget("model_profile").value = this.config.model_profile;
        this.observedWidgets = this.widgetSnapshot();
        this.node.graph?.change?.();
        this.node.setDirtyCanvas?.(true, true);
    }
    edit(change, debounce = 180) {
        if (!this.matchesNodeWidgets()) this.config = this.readNode();
        change(this.config);
        this.version++;
        this.commit();
        clearTimeout(this.timer);
        this.busy = true;
        this.error = "";
        this.status = "预览更新中，旧预览待刷新";
        this.changed();
        this.timer = setTimeout(() => { this.timer = null; void this.generate(); }, debounce);
    }
    async generate(operation = null) {
        clearTimeout(this.timer);
        this.timer = null;
        const version = ++this.version;
        this.busy = true;
        this.error = "";
        this.status = "正在生成预览…";
        this.changed();
        try {
            if (!this.matchesNodeWidgets()) this.config = this.readNode();
            const widgets = this.widgetSnapshot();
            const data = await this.request("/generate", { config: clone(this.config), ...(operation ? { operation } : {}) });
            if (version !== this.version) return null;
            if (widgets !== this.widgetSnapshot()) throw new Error("节点配置已在外部修改，已保留修改；请刷新预览");
            this.config = data.metadata.config;
            this.result = data;
            this.commit();
            this.status = "预览已同步到当前节点";
            return data;
        } catch (error) {
            if (version === this.version) {
                this.error = error.message;
                this.status = "生成失败，当前显示的是旧预览";
            }
            return null;
        } finally {
            if (version === this.version) { this.busy = false; this.changed(); }
        }
    }
    ready() {
        if (this.busy || this.error || !this.result || !this.matchesNodeWidgets()) throw new Error("请等待当前预览成功更新；节点修改后请刷新预览");
    }
    lock(field) {
        this.ready();
        this.edit(config => {
            if (config.locked_fields.includes(field)) {
                const remove = field === "character" ? [field, ...APPEARANCE] : [field];
                config.locked_fields = config.locked_fields.filter(id => !remove.includes(id));
                for (const id of remove) delete config.locked_values[id];
            } else {
                config.locked_fields.push(field);
                config.locked_values[field] = clone(config.resolved_values[field]);
            }
        }, 0);
    }
    lockAll() {
        this.ready();
        this.edit(config => {
            const all = FIELDS.every(field => config.locked_fields.includes(field));
            config.locked_fields = all ? [] : [...FIELDS];
            config.locked_values = all ? {} : clone(config.resolved_values);
        }, 0);
    }
    async reroll(field = null) {
        this.ready();
        return this.generate(field ? { type: "reroll", field } : { type: "reroll_all" });
    }
    load(config) {
        this.edit(() => { this.config = clone(config); }, 0);
    }
    dispose() {
        clearTimeout(this.timer);
        this.version++;
        this.changed = () => {};
    }
}
