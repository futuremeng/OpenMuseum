// 渲染层——刻意薄：纯函数，吃服务端 JSON 画 DOM，零状态零网络。
// 数据层（api.js）与状态层（app.js）把一切喂进来；这里只出屏。
// XR 兜底口子：registerRenderer() —— 将来 WebXR 面（眼镜浏览器兜底）
// 在这里注册自己的出屏实现即可接管，不换数据/状态层。

export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k === "html") node.innerHTML = v;
    else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
    else if (v !== null && v !== undefined && v !== false) node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    node.append(c.nodeType ? c : document.createTextNode(String(c)));
  }
  return node;
}

export function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); return node; }

export function section(title, hint) {
  const s = el("section");
  if (title) s.append(el("h2", {}, title));
  if (hint) s.append(el("p", { class: "hint" }, hint));
  return s;
}

// 协商四态：显式呈现，不静默
export function statusList(negotiated, str) {
  const ul = el("ul", { class: "status-list" });
  for (const [cap, res] of Object.entries(negotiated)) {
    const s = res.status;
    const label = str[s] || s;
    ul.append(el("li", {},
      el("span", { class: `dot ${s}`, title: label }),
      el("span", { class: "cap" }, cap),
      el("span", { class: `tag ${s}` }, label),
    ));
  }
  return ul;
}

export function errorCard(err, str) {
  const hint = (str.errHints && str.errHints[err.code]) || str.errHints.default;
  return el("div", { class: "error", role: "alert" },
    el("div", {}, err.message || hint),
    el("div", { class: "code" }, `HTTP ${err.status} · ${err.code}`),
    err.code !== "default" ? el("div", { class: "hint" }, hint) : null,
  );
}

// 媒体卡：图 + license/credit 署名条（INV-3 出口显式）。m.url 是服务端
// 给的仓内绝对路径 /media/<museum>/<relpath>，同 host 部署直用。
export function mediaCard(m, museumId, str) {
  const url = m.url || null;
  const lic = m.license || {};
  return el("figure", {},
    url ? el("img", { src: url, alt: m.pack_path, loading: "lazy" }) : null,
    el("figcaption", { class: "credit" },
      el("span", { class: "lic" }, lic.license || str.creditUnknown),
      " · ",
      lic.attribution || str.creditUnknown,
      lic.source ? el("span", { class: "hint" }, el("br"), lic.source) : null,
      lic.note ? el("span", { class: "hint" }, el("br"), "ℹ ", lic.note) : null,
    ),
  );
}

export function routeBadge(routes) {
  return routes.map(r => {
    const title = r.title && typeof r.title === "object" ? r.title : {};
    return el("span", { class: "chip" },
      `${r.route_id}: ${title.zh || title.en || ""} (${r.stop_index + 1}/${r.stop_total} ${"stop"})`);
  });
}

// 渲染层注册口：XR 兜底面实现后从这里挂进来（同数据契约，不同出屏）。
const renderers = [];
export function registerRenderer(fn) { renderers.push(fn); }
export function activeRenderers() { return renderers.slice(); }