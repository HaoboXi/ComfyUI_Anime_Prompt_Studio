import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { StudioPanel } from "./panel.js";

const TAB_ID = "anime-prompt-studio";
async function request(path, body) {
    const response = await api.fetchApi(`/aps/v1${path}`, body === undefined ? {} : {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    const data = await response.json();
    if (!response.ok || !data.ok) throw new Error(data.error?.message || `APS 请求失败 (${response.status})`);
    return data.data;
}
const panel = new StudioPanel(request);
function open(node) {
    void panel.bind(node);
    app.extensionManager.sidebarTab.activeSidebarTabId = TAB_ID;
}
app.registerExtension({
    name: "APS.AnimePromptStudio",
    setup() {
        const css = document.createElement("link"); css.rel = "stylesheet"; css.href = new URL("./styles.css", import.meta.url).href; document.head.append(css);
        app.extensionManager.registerSidebarTab({ id: TAB_ID, icon: "pi pi-palette", title: "Anime Prompt Studio", tooltip: "Anime Prompt Studio", type: "custom", render: element => panel.mount(element), destroy: () => panel.unmount() });
    },
    nodeCreated(node) {
        if (node.comfyClass !== "APSPromptComposer") return;
        const widget = node.addWidget("button", "Open Anime Prompt Studio", null, () => open(node), { serialize: false });
        widget.serialize = false;
    },
});
