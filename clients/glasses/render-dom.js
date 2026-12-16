// 渲染层 renderer 实现（一）：DOM renderer——浏览器件。
// 零构建、零依赖：把 render.js 的指令树画进 DOM。两个用途：
// 1. 无硬件冒烟：眼镜代码在浏览器里同码跑（开发期验收通道）；
// 2. 手机 WebView 兜底（Rokid 眼镜浏览器即 Chromium 系——WebXR 不做，
//    但 DOM 出屏这条路对任何 WebView 都成立）。
// 与 clients/web/render.js 的 DOM 助手同气质（薄：树进屏出，不做决定）。

export function createDomRenderer(rootEl) {
  const listeners = { action: null };

  function emit(action, payload) { if (listeners.action) listeners.action(action, payload); }

  function draw(n, lang) {
    if (typeof n === "string" || typeof n === "number") return document.createTextNode(String(n));
    if (!n || !n.kind) return document.createTextNode("");
    const el = document.createElement(n.kind === "button" ? "button" : n.kind === "input" ? "input" : n.kind === "item" ? "a" : "div");
    el.className = `g-${n.kind.replace(/list$/, "")}` + (n.code ? ` code-${n.code}` : "");
    if (n.kind === "button") {
      el.type = "button";
      el.textContent = n.text || "";
      if (n.on === "nav") el.onclick = () => emit("nav", n.payload);
      else if (n.on === "speak") el.onclick = () => emit("speak", n.payload);
      else if (typeof n.payload === "string") el.onclick = () => emit(n.on || "action", n.payload);
    } else if (n.kind === "input") {
      el.type = "text"; el.value = n.value || ""; el.placeholder = n.placeholder || "";
      el.onkeydown = (e) => { if (e.key === "Enter" && n.on) emit(n.on, el.value.trim()); };
    } else {
      for (const c of n.nodes || []) {
        const child = draw(c, lang);
        if (child) {
          if (typeof child === "string") el.append(child);
          else if (child.nodeType || child instanceof Text) el.append(child);
          else el.append(child);
        }
      }
      if (n.on === "nav" && n.kind === "item" && n.payload) {
        el.href = n.payload; el.className += " route";
      }
    }
    // 文本型节点（heading/row/hint/notice/credit/statuslist…）的 nodes 可能是裸字符串
    if (typeof n.nodes === "string") el.textContent = n.nodes;
    return el;
  }

  return {
    name: "dom",
    onAction(fn) { listeners.action = fn; },
    render(tree) {
      while (rootEl.firstChild) rootEl.removeChild(rootEl.firstChild);
      rootEl.append(draw(tree, "glasses"));
    },
    speak() { /* DOM 面朗读留给宿主（真机走 rokid.js 的 TTS 件） */ },
    destroy() {},
  };
}