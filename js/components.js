export function el(tag, className = "", text = "") {
    const node = document.createElement(tag);
    node.className = className;
    if (text) node.textContent = text;
    return node;
}
export function button(label, action, className = "aps-button") {
    const node = el("button", className, label);
    node.type = "button";
    node.addEventListener("click", action);
    return node;
}
export function labeled(label, input) {
    const node = el("label", "aps-label");
    node.append(el("span", "", label), input);
    return node;
}
export function setValue(node, value) {
    if (document.activeElement !== node && node.value !== String(value ?? "")) node.value = value ?? "";
}
export function downloadJSON(value, filename) {
    const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: "application/json" }));
    const anchor = el("a");
    anchor.href = url;
    anchor.download = filename;
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}
