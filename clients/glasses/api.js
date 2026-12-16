// 数据层：API 契约消费面（server/README.md 为权威契约）。
// 与 clients/web/api.js 同构同形——只认 JSON 与错误码 {error, detail, ...}；
// 不碰渲染。INV-1 体现：客户端只依赖契约端点，不依赖任何 serve 端实现细节。
// 差异点：serve 端地址是**眼镜侧要配置的**（眼镜 IP 与手机/主机不同源），
// 所以 baseUrl 走显式配置 + 持久化，而不是同源推断。

class ApiError extends Error {
  constructor(status, doc) {
    super(doc.detail || doc.error || `HTTP ${status}`);
    this.status = status;
    this.code = doc.error || "unknown";
    this.doc = doc;
  }
}

export class Api {
  constructor(baseUrl) {
    this.baseUrl = String(baseUrl || "").replace(/\/+$/, "");
  }

  async _req(method, path, body) {
    const init = { method };
    if (body !== undefined) {
      init.headers = { "Content-Type": "application/json" };
      init.body = JSON.stringify(body);
    }
    const res = await fetch(this.baseUrl + path, init);
    let doc = null;
    try { doc = await res.json(); } catch { /* 非 JSON 响应（不该发生） */ }
    if (!res.ok) throw new ApiError(res.status, doc || { error: "http_error", detail: `HTTP ${res.status}` });
    return doc;
  }

  root() { return this._req("GET", "/"); }
  registry() { return this._req("GET", "/registry"); }
  registryEntry(id) { return this._req("GET", `/registry/${encodeURIComponent(id)}`); }

  // 能力协商（设计 §3 四态显式）——申报清单见 negotiate.js GLASSES_CLIENT_CAPS
  negotiate(id, capabilities) {
    return this._req("POST", `/museums/${encodeURIComponent(id)}/negotiate`, { capabilities });
  }

  manifest(id) { return this._req("GET", `/museums/${encodeURIComponent(id)}/manifest`); }
  narrativeIndex(id) { return this._req("GET", `/museums/${encodeURIComponent(id)}/narrative`); }

  // 按位置取讲解：最小定位 = 选择器（artwork / room）；lang 跟随 UI 语言，
  // 只在包声明语言内生效（否则服务端默认值兜底，lang_defaulted 可见）。
  position(id, selector, lang) {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(selector)) if (v) q.set(k, v);
    if (lang) q.set("lang", lang);
    const qs = q.toString();
    return this._req("GET", `/museums/${encodeURIComponent(id)}/position${qs ? "?" + qs : ""}`);
  }
}

export { ApiError };

// -- serve 端地址配置（眼镜侧持久化） -----------------------------------------
// 眼镜硬件不在手时的注入口：storage 是一个 {getItem,setItem} 适配对象
//（Rokid WebView 用 localStorage 实现即满足），测试传内存 stub。

export const SERVER_URL_KEY = "om_glasses_server_url";

export function normalizeServerUrl(input) {
  let s = String(input || "").trim();
  if (!s) return { ok: false, url: "" };
  if (!/^https?:\/\//i.test(s)) s = "http://" + s;
  try {
    const u = new URL(s);
    if (!u.host) return { ok: false, url: s };
    return { ok: true, url: u.origin }; // 只保留 origin——端口与 scheme 显式
  } catch {
    return { ok: false, url: s };
  }
}

export function loadServerUrl(storage) {
  if (!storage) return "";
  return String(storage.getItem(SERVER_URL_KEY) || "");
}

export function saveServerUrl(storage, url) {
  const n = normalizeServerUrl(url);
  if (n.ok) storage.setItem(SERVER_URL_KEY, n.url);
  return n;
}