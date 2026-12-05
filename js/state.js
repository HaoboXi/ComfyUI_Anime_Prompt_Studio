export const CATEGORIES = [
    ["character", "角色"], ["appearance", "外貌"], ["outfit", "服装"], ["pose", "姿势"],
    ["expression", "表情"], ["gaze", "眼神"], ["scene", "场景"],
    ["composition", "构图"], ["lighting", "光照"], ["style", "风格"],
];
export const APPEARANCE = ["appearance.hair_color", "appearance.eye_color", "appearance.hair_style"];
export const FIELDS = [...CATEGORIES.map(([id]) => id).filter(id => id !== "appearance"), ...APPEARANCE];
const clone = value => JSON.parse(JSON.stringify(value));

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
        this.config = JSON.parse(this.widget("config_json").value || "{}");
        if (!this.config || Array.isArray(this.config) || typeof this.config !== "object") throw new Error("config_json 必须是对象");
        this.config.seed = this.widget("seed").value;
        this.config.model_profile = this.widget("model_profile").value;
        for (const key of ["selections", "category_weights", "field_weights", "candidate_weights", "locked_values", "resolved_values", "reroll_counters", "manual_overrides"]) this.config[key] ??= {};
        this.config.locked_fields ??= [];
        this.config.binding ??= { appearance: "follow_character", outfit: "prefer_default" };
    }
    widget(name) {
        const widget = this.node.widgets?.find(item => item.name === name);
        if (!widget) throw new Error(`节点缺少 ${name} 控件`);
        return widget;
    }
    commit() {
        this.widget("config_json").value = JSON.stringify(this.config);
        this.widget("seed").value = this.config.seed;
        this.widget("model_profile").value = this.config.model_profile;
        this.node.graph?.change?.();
        this.node.setDirtyCanvas?.(true, true);
    }
    edit(change, debounce = 180) {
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
            const data = await this.request("/generate", { config: clone(this.config), ...(operation ? { operation } : {}) });
            if (version !== this.version) return null;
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
        if (this.busy || this.error || !this.result) throw new Error("请等待当前预览成功更新");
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
