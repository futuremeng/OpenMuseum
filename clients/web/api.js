// 数据层：API 契约消费面（server/README.md 为权威契约）。
// 只认 JSON 与错误码 {error, detail, ...}；不碰渲染。
// INV-1 体现：客户端只依赖契约端点，不依赖任何 serve 端实现细节。
// 媒体 url 是服务端返回的仓内绝对路径（/media/<museum>/<relpath>）。
// /app 与 API 同 host 挂载时直接可用；独立部署时改这里一处。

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
    this.baseUrl = baseUrl.replace(/\/+$/, "");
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

  // 服务自述（可自发现）
  root() { return this._req("GET", "/"); }
  registry() { return this._req("GET", "/registry"); }
  registryEntry(id) { return this._req("GET", `/registry/${encodeURIComponent(id)}`); }

  // 能力协商（设计 §3 四态显式）
  negotiate(id, capabilities) {
    return this._req("POST", `/museums/${encodeURIComponent(id)}/negotiate`, { capabilities });
  }

  manifest(id) { return this._req("GET", `/museums/${encodeURIComponent(id)}/manifest`); }
  narrativeIndex(id) { return this._req("GET", `/museums/${encodeURIComponent(id)}/narrative`); }

  // 按位置取讲解：最小定位 = 选择器（artwork / room）；
  // position=<lat,lon> 是服务端保留参数位（现 501），真定位接入位。
  position(id, selector, lang) {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(selector)) if (v) q.set(k, v);
    if (lang) q.set("lang", lang);
    const qs = q.toString();
    return this._req("GET", `/museums/${encodeURIComponent(id)}/position${qs ? "?" + qs : ""}`);
  }
}

// 从挂错位置/独立部署兜底：优先相对仓根，其次同源 /。
export function detectBaseUrl() {
  const here = location.pathname; // 例如 /app/ 或 /app
  const idx = here.indexOf("/app");
  if (idx > 0) return here.slice(0, idx);
  return ""; // 与客户端同源部署
}

export { ApiError };