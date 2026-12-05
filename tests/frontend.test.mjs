import test from "node:test";
import assert from "node:assert/strict";
import { JSDOM } from "../.runtime/frontend-tests/node_modules/jsdom/lib/api.js";
import { StudioState } from "../js/state.js";
import { StudioPanel } from "../js/panel.js";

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
    change(reopened.validationMode, "auto_fix"); await ready(reopened);
    assert.equal(reopened.state.config.resolved_values.pose.tags.length, 2); // equal manual priority -> preserved
    const repair = reopened.repairChoices.querySelector("button");
    assert.ok(repair);
    repair.click(); await ready(reopened);
    assert.equal(reopened.state.config.validation_mode, "manual");
    assert.deepEqual(reopened.state.config.resolved_values.pose.tags.map(tag => tag.text), ["running"]);
    assert.equal(reopened.outputs.positive.value, "My edited final prompt");
    assert.ok(reopened.state.result.report.some(item => item.code === "POSE_CONFLICT" && item.resolved));
    reopened.state.dispose();
});
