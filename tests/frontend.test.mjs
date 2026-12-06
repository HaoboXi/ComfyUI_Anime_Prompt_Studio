import test from "node:test";
import assert from "node:assert/strict";
import { JSDOM } from "../.runtime/frontend-tests/node_modules/jsdom/lib/api.js";
import { StudioState } from "../js/state.js";
import { StudioPanel } from "../js/panel.js";
import { reportTone, reportSummary } from "../js/report.js";

const dom = new JSDOM("<!doctype html><main id='test'></main>", { url: "http://aps.test/" });
Object.assign(globalThis, { window: dom.window, document: dom.window.document, Option: dom.window.Option });
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const clone = value => JSON.parse(JSON.stringify(value));
function node(id = 1) { return { id, title: "Test Composer", properties: {}, widgets: [
    { name: "config_json", value: "{}" }, { name: "seed", value: 42 }, { name: "model_profile", value: "illustrious_xl" },
], graph: { change() {} }, setDirtyCanvas() {} }; }
async function request(path, body) {
    const response = await fetch(`${process.env.APS_TEST_BASE}/aps/v1${path}`, body === undefined ? {} : {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    const value = await response.json();
    if (!response.ok || !value.ok) throw new Error(value.error?.message || "request failed");
    return value.data;
}
async function waitUntil(condition, message = "state did not settle") {
    const deadline = Date.now() + 10000;
    while (!condition()) { if (Date.now() > deadline) throw new Error(message); await sleep(20); }
}
async function ready(panel) { await waitUntil(() => panel.state && !panel.state.busy && panel.state.result); assert.equal(panel.state.error, ""); }
function change(input, value, event = "change") { input.value = value; input.dispatchEvent(new dom.window.Event(event, { bubbles: true })); }

function fakeGeneration(input) {
    const config = { ...clone(new StudioState(node(), () => {}).config), ...clone(input) };
    const positive = config.manual_overrides?.positive ?? config.user_positive ?? `seed ${config.seed}`;
    return { positive, negative: "", generated_positive: positive, generated_negative: "", report: [],
        metadata: { config, character_count: { positive: positive.length, negative: 0 } } };
}
function fakeLibrary(path, body) {
    if (path.startsWith("/catalog")) return { entries: [] };
    if (path === "/presets") return [];
    if (path === "/favorites") return { revision: 0, items: [] };
    return fakeGeneration(body.config);
}

test("stale responses and disposed state cannot overwrite node", async () => {
    const pending = [];
    const target = node();
    const state = new StudioState(target, () => new Promise(resolve => pending.push(resolve)));
    const first = state.generate();
    state.config.seed = 7;
    const second = state.generate();
    const result = seed => ({ positive: String(seed), negative: "", metadata: { config: { ...clone(state.config), seed } } });
    pending[1](result(7)); await second;
    pending[0](result(42)); await first;
    assert.equal(target.widgets[1].value, 7);
    const last = state.generate(); state.dispose(); pending[2](result(99)); await last;
    assert.equal(target.widgets[1].value, 7);
});

test("failed requests retain previous preview and expose stale status", async () => {
    const state = new StudioState(node(), async () => { throw new Error("offline"); });
    state.result = { positive: "previous prompt" };
    await state.generate();
    assert.equal(state.result.positive, "previous prompt");
    assert.equal(state.error, "offline");
    assert.equal(state.busy, false);
    assert.match(state.status, /旧预览/);
    assert.throws(() => state.ready(), /请等待/);
    state.dispose();
});

test("external node edits during preview are not overwritten and refresh adopts them", async () => {
    let finish;
    const target = node();
    const state = new StudioState(target, () => new Promise(resolve => { finish = resolve; }));
    const pending = state.generate();
    target.widgets.find(item => item.name === "seed").value = 7;
    target.widgets.find(item => item.name === "config_json").value = '{"user_positive":"external edit"}';
    finish(fakeGeneration({ seed: 42 })); await pending;
    assert.equal(target.widgets.find(item => item.name === "seed").value, 7);
    assert.equal(target.widgets.find(item => item.name === "config_json").value, '{"user_positive":"external edit"}');
    assert.ok(state.error);
    state.request = async (path, body) => fakeGeneration(body.config);
    await state.generate();
    assert.equal(state.config.seed, 7);
    assert.equal(state.result.positive, "external edit");
    state.dispose();
});

test("malformed rendering containers fail clearly before mounting controls", () => {
    for (const bad of [{ locked_fields: {} }, { selections: [] }, { resolved_values: { pose: { ids: [], tags: "wrong" } } }]) {
        const target = node(); target.widgets[0].value = JSON.stringify(bad);
        assert.throws(() => new StudioState(target, () => {}), /配置|字段|对象|数组/);
    }
});

test("late preset import cannot overwrite a different node", async () => {
    let finish, importing = false;
    const panel = new StudioPanel(async (path, body) => {
        if (path === "/generate" && body.config.user_positive === "imported") {
            importing = true; return new Promise(resolve => { finish = resolve; });
        }
        return fakeLibrary(path, body);
    });
    const host = document.createElement("main"); document.body.append(host); panel.mount(host);
    const first = node(40); await panel.bind(first); await ready(panel);
    Object.defineProperty(panel.importInput, "files", { value: [{ size: 50, text: async () => '{"seed":99,"user_positive":"imported"}' }] });
    panel.importInput.dispatchEvent(new dom.window.Event("change"));
    await waitUntil(() => importing);
    const second = node(41); await panel.bind(second); await ready(panel);
    const before = clone(second.widgets);
    finish(fakeGeneration({ seed: 99, user_positive: "imported" })); await sleep(30);
    assert.deepEqual(second.widgets, before);
    panel.state?.dispose(); panel.root.remove(); host.remove();
});

test("late import cannot discard edits made in the same panel", async () => {
    let finish, importing = false;
    const panel = new StudioPanel(async (path, body) => {
        if (path === "/generate" && body.config.user_positive === "imported") {
            importing = true; return new Promise(resolve => { finish = resolve; });
        }
        return fakeLibrary(path, body);
    });
    const host = document.createElement("main"); document.body.append(host); panel.mount(host);
    const target = node(42); await panel.bind(target); await ready(panel);
    Object.defineProperty(panel.importInput, "files", { value: [{ size: 50, text: async () => '{"seed":99,"user_positive":"imported"}' }] });
    panel.importInput.dispatchEvent(new dom.window.Event("change")); await waitUntil(() => importing);
    panel.state.edit(config => { config.manual_overrides.positive = "newer draft"; }, 0); await ready(panel);
    finish(fakeGeneration({ seed: 99, user_positive: "imported" })); await sleep(30);
    assert.equal(JSON.parse(target.widgets[0].value).manual_overrides.positive, "newer draft");
    panel.state?.dispose(); panel.root.remove(); host.remove();
});

test("sidebar remount preserves focus and reopening cancels old previews", async () => {
    let finish;
    const panel = new StudioPanel(async (path, body) => {
        if (path === "/generate" && body.config.user_positive === "closing draft") return new Promise(resolve => { finish = resolve; });
        return fakeLibrary(path, body);
    });
    const host = document.createElement("main"); document.body.append(host); panel.mount(host);
    const target = node(50); await panel.bind(target); await ready(panel);
    panel.outputs.positive.focus();
    panel.outputs.positive.setSelectionRange(1, 3);
    const area = panel.outputs.positive, root = panel.root;
    panel.mount(host);
    assert.equal(panel.root, root); assert.equal(document.activeElement, area);
    assert.equal(area.selectionStart, 1); assert.equal(area.selectionEnd, 3);
    panel.state.edit(config => { config.user_positive = "closing draft"; }, 0);
    await waitUntil(() => finish);
    const oldState = panel.state;
    panel.unmount();
    assert.equal(panel.root, null); assert.equal(host.children.length, 0);
    // A saved node can be edited while the sidebar is closed.
    target.widgets[0].value = '{"user_positive":"reopened draft"}';
    panel.mount(host); await ready(panel);
    assert.notEqual(panel.state, oldState);
    finish(fakeGeneration({ user_positive: "closing draft" })); await sleep(30);
    assert.equal(panel.state.result.positive, "reopened draft");
    assert.equal(JSON.parse(target.widgets[0].value).user_positive, "reopened draft");
    panel.unmount(); host.remove();
});

test("late preset save refreshes library without selecting it on another node", async () => {
    let finish, saved = [];
    const panel = new StudioPanel(async (path, body) => {
        if (path === "/presets/save") return new Promise(resolve => { finish = () => {
            const item = { ...body, revision: 1 }; saved = [item]; resolve(item);
        }; });
        if (path === "/presets") return saved;
        return fakeLibrary(path, body);
    });
    const host = document.createElement("main"); document.body.append(host); panel.mount(host);
    await panel.bind(node(51)); await ready(panel);
    panel.presetName.value = "first node";
    const pending = panel.savePreset(); await waitUntil(() => finish);
    await panel.bind(node(52)); await ready(panel);
    panel.presetName.value = "second node";
    finish(); await pending;
    assert.equal(panel.presets.length, 1);
    assert.equal(panel.activePreset, ""); assert.equal(panel.presetName.value, "second node");
    panel.unmount(); host.remove();
});

test("report differentiates scoped conflicts, advisory warnings and resolved items", () => {
    const scoped = { code: "POSE_CONFLICT", severity: "warning", scope: { subject_id: "subject_1" }, records: [{ text: "sitting" }, { text: "standing" }] };
    assert.equal(reportTone(scoped), "error");
    assert.equal(reportTone({ ...scoped, auto_fix_allowed: false }), "warning");
    assert.equal(reportTone({ ...scoped, resolved: true }), "success");
    assert.equal(reportTone({ ...scoped, scope: undefined }), "warning");
    assert.equal(reportTone({ code: "POTENTIAL_CONFLICT", severity: "warning" }), "warning");
    assert.equal(reportTone({ code: "UNKNOWN_TAG", severity: "info" }), "info");
    assert.equal(reportTone({ code: "FUTURE_ERROR", severity: "error" }), "error");
});

test("report cards show prominent alerts, safe tag text and working inline repairs", async () => {
    const panel = new StudioPanel(async (path, body) => fakeLibrary(path, body));
    const host = document.createElement("main"); document.body.append(host); panel.mount(host);
    await panel.bind(node(60)); await ready(panel);
    const conflict = { id: "pose-test", code: "POSE_CONFLICT", severity: "warning", message: "Conflicting poses",
        scope: { subject_id: "subject_1" }, records: [{ text: "sitting" }, { text: "standing" }],
        fields: ["pose"], options: [{ label: "移除 sitting，保留另一项", remove: ["sitting-id"] }] };
    panel.state.result.report = [
        { code: "UNKNOWN_TAG", severity: "info", message: "Preserved", before: '<img src=x onerror="bad()">' },
        { code: "POTENTIAL_CONFLICT", severity: "warning", message: "Advisory only" },
        conflict,
    ];
    panel.render();
    assert.equal(panel.reportAlert.hidden, false);
    assert.equal(panel.reportAlert.getAttribute("role"), "alert");
    assert.ok(panel.reportAlert.classList.contains("aps-tone-error"));
    assert.match(panel.reportAlert.textContent, /1 项未解决/);
    const cards = panel.report.querySelectorAll(".aps-report-item");
    assert.equal(cards[0].dataset.code, "POSE_CONFLICT"); // actionable issues first
    assert.equal(cards[1].dataset.tone, "warning");
    assert.equal(cards[1].querySelector(".aps-report-icon").textContent, "⚠");
    assert.equal(panel.report.querySelector("img"), null);
    const info = panel.report.querySelector('details[data-report-key="info"]');
    assert.equal(info.open, false); info.open = true;
    let scrolled = false;
    panel.report.scrollIntoView = () => { scrolled = true; };
    panel.reportAlert.querySelector("button").click();
    assert.equal(scrolled, true); assert.equal(document.activeElement, panel.report);
    panel.repairChoices.querySelector(".aps-report-actions button").click();
    await ready(panel);
    assert.deepEqual(panel.state.config.repair_decisions["pose-test"], ["sitting-id"]);
    panel.state.config.manual_overrides.positive = "sitting, standing";
    panel.state.result.report = [{ ...conflict, resolved: true, after: "standing" }]; panel.render();
    assert.equal(panel.reportAlert.hidden, true);
    assert.match(panel.report.textContent, /自动版本已修复/);
    assert.match(panel.report.textContent, /最终正向提示词仍为手动覆盖/);
    assert.equal(panel.report.querySelector(".aps-report-item").dataset.tone, "success");
    assert.equal(panel.report.querySelectorAll(".aps-report-actions button").length, 0);
    panel.state.result.report = [{ code: "POTENTIAL_CONFLICT", severity: "warning", message: "Advisory" }]; panel.render();
    assert.equal(panel.reportAlert.getAttribute("role"), "status");
    assert.ok(panel.reportAlert.classList.contains("aps-tone-warning"));
    assert.deepEqual(reportSummary(panel.state.result.report), { error: 0, warning: 1, success: 0, info: 0 });
    panel.state.result.report = [{ code: "UNKNOWN_TAG", severity: "info", message: "Preserved" }]; panel.render();
    assert.equal(panel.reportAlert.hidden, true);
    panel.unmount(); host.remove();
});

test("real API DOM interactions, persistence, local reroll and node parity", { skip: !process.env.APS_TEST_BASE }, async () => {
    const panel = new StudioPanel(request);
    panel.mount(document.getElementById("test"));
    const target = node(); await panel.bind(target); await ready(panel);
    await waitUntil(() => panel.entries.character?.length === 3);
    assert.equal(panel.cards.querySelectorAll(".aps-avatar").length, 3);
    change(panel.search, "blue", "input");
    assert.equal(panel.cards.querySelectorAll(".aps-card").length, 1);
    change(panel.search, "", "input");
    // Selected candidates set to zero are explicitly deselected by the UI.
    panel.category = "expression"; panel.render();
    panel.cards.querySelector(".aps-card-select").click(); await ready(panel);
    const chosen = panel.cards.querySelector(".aps-selected input");
    change(chosen, "0"); await ready(panel);
    assert.equal(panel.state.config.resolved_values.expression.tags.length, 0);
    panel.state.edit(config => { config.selections.expression = { mode: "random" }; }, 0); await ready(panel);
    panel.category = "character"; panel.render();
    const before = clone(panel.state.config.resolved_values);
    panel.state.lock("character"); await ready(panel);
    panel.state.lock("outfit"); await ready(panel);
    panel.state.lock("pose"); await ready(panel);
    panel.category = "expression"; panel.render(); panel.reroll.click(); await ready(panel);
    for (const field of Object.keys(before).filter(field => field !== "expression")) {
        assert.deepEqual(panel.state.config.resolved_values[field].ids, before[field].ids);
        assert.deepEqual(panel.state.config.resolved_values[field].tags.map(t => t.text), before[field].tags.map(t => t.text));
    }
    panel.outputs.positive.focus();
    change(panel.outputs.positive, "My edited final prompt", "input"); await ready(panel);
    assert.equal(document.activeElement, panel.outputs.positive);
    assert.equal(panel.outputs.positive.value, "My edited final prompt");
    assert.match(panel.badges.positive.textContent, /手动覆盖/);
    const savedConfig = JSON.parse(target.widgets[0].value);
    assert.equal(savedConfig.manual_overrides.positive, "My edited final prompt");
    // Recreate the panel and node from serialized workflow state, not memory.
    panel.state.dispose(); panel.root.remove();
    const restored = node(2); restored.widgets = clone(target.widgets);
    const reopened = new StudioPanel(request); reopened.mount(document.getElementById("test")); await reopened.bind(restored); await ready(reopened);
    assert.equal(reopened.outputs.positive.value, "My edited final prompt");
    reopened.presetName.value = "DOM roundtrip"; await reopened.savePreset();
    const preset = reopened.presets.find(item => item.id === reopened.activePreset);
    assert.equal(preset.config.manual_overrides.positive, "My edited final prompt");
    // Load a saved preset after other edits rather than relying on old memory.
    reopened.state.edit(config => { config.manual_overrides.positive = "temporary edit"; }, 0); await ready(reopened);
    reopened.state.load(preset.config); await ready(reopened);
    assert.equal(reopened.outputs.positive.value, "My edited final prompt");
    // Import uses an actual JSON file payload and server validation (no file paths).
    const exported = JSON.stringify({ schema_version: 1, name: "Imported roundtrip", config: reopened.state.config });
    Object.defineProperty(reopened.importInput, "files", { configurable: true, value: [{ size: exported.length, text: async () => exported }] });
    reopened.importInput.dispatchEvent(new dom.window.Event("change"));
    await waitUntil(() => reopened.presetName.value === "Imported roundtrip"); await ready(reopened);
    assert.equal(reopened.outputs.positive.value, "My edited final prompt");
    reopened.category = "character"; reopened.query = "blue"; reopened.render();
    const wasFavorite = reopened.favorites.items.some(f => f.id === "original_blue_traveler");
    reopened.cards.querySelector(".aps-card-tools button").click();
    await waitUntil(() => reopened.favorites.items.some(f => f.id === "original_blue_traveler") !== wasFavorite);
    const other = node(3); await reopened.bind(other); await ready(reopened);
    assert.notEqual(reopened.outputs.positive.value, "My edited final prompt");
    await reopened.bind(restored); await ready(reopened);
    assert.equal(reopened.outputs.positive.value, "My edited final prompt");
    // Execute the persisted config through real Composer, no panel dependency.
    const prompt = { "1": { class_type: "APSPromptComposer", inputs: { model_profile: "illustrious_xl", seed: reopened.state.config.seed, config_json: restored.widgets[0].value } }, "2": { class_type: "PreviewAny", inputs: { source: ["1", 0] } } };
    const queued = await fetch(`${process.env.APS_TEST_BASE}/prompt`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ prompt }) }).then(r => r.json());
    assert.ok(queued.prompt_id);
    let history;
    for (let i = 0; i < 100; i++) { history = await fetch(`${process.env.APS_TEST_BASE}/history/${queued.prompt_id}`).then(r => r.json()); if (history[queued.prompt_id]) break; await sleep(30); }
    assert.equal(history[queued.prompt_id].outputs["2"].text[0], reopened.outputs.positive.value);
    reopened.activePreset = preset.id;
    await reopened.deletePreset();
    assert.ok(!reopened.presets.some(item => item.id === preset.id));
    // Rebinding the same node reloads seed edits made outside the panel.
    restored.widgets.find(item => item.name === "seed").value = 7;
    await reopened.bind(restored); await ready(reopened);
    assert.equal(reopened.state.config.seed, 7);
    // Rule modes and explicit repair buttons use the same engine and preserve
    // the final manual overlay while changing the generated version.
    reopened.state.lock("pose"); await ready(reopened);
    reopened.category = "pose"; reopened.render();
    reopened.customText.value = "sitting, running";
    reopened.customApply.click(); await ready(reopened);
    assert.ok(reopened.state.result.report.some(item => item.code === "POSE_CONFLICT"));
    assert.equal(reopened.report.querySelector('[data-code="POSE_CONFLICT"]').dataset.tone, "error");
    assert.ok(reopened.reportAlert.classList.contains("aps-tone-error"));
    change(reopened.validationMode, "auto_fix"); await ready(reopened);
    assert.equal(reopened.state.config.resolved_values.pose.tags.length, 2); // equal manual priority -> preserved
    const repair = reopened.repairChoices.querySelector("button");
    assert.ok(repair);
    repair.click(); await ready(reopened);
    assert.equal(reopened.state.config.validation_mode, "manual");
    assert.deepEqual(reopened.state.config.resolved_values.pose.tags.map(tag => tag.text), ["running"]);
    assert.equal(reopened.outputs.positive.value, "My edited final prompt");
    assert.ok(reopened.state.result.report.some(item => item.code === "POSE_CONFLICT" && item.resolved));
    assert.equal(reopened.report.querySelector('[data-code="POSE_CONFLICT"]').dataset.tone, "success");
    reopened.state.dispose();
});
