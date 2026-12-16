// 状态层 + 路由：serve 地址配置 → 选馆 → 协商 → 按位置取讲解 → 讲解/媒体展示。
// 与 clients/web/app.js 同构：数据层 api.js、文案层 i18n.js、协商逻辑 negotiate.js，
// 出屏全走 render.js 的纯函数指令树，交给注入的 renderer 实现（rokid.js 是真机件，
// dom.js 是浏览器/无硬件件）。renderer 是接口实现——换屏不换逻辑。
// 零构建原生 ES 模块——无打包器、无框架。

import { Api, ApiError, normalizeServerUrl, loadServerUrl, saveServerUrl } from "./api.js";
import { pickUiLang, setUiLang, t } from "./i18n.js";
import { GLASSES_CLIENT_CAPS, negotiationView, preflight, localStatus } from "./negotiate.js";
import * as render from "./render.js";

// storage 注入点：真机 Rokid WebView 传 localStorage，无硬件测试传内存 stub。
export function createApp({ storage, renderer, createApi, now } = {}) {
  const store = storage || globalThis.localStorage;
  const view = renderer || { name: "none", render() {}, destroy() {} };
  const mkApi = createApi || ((base) => new Api(base));

  const state = {
    uiLang: pickUiLang(store),
    api: null,                    // 地址配好后才实例化——之前是 serverSetup 屏
    negotiations: new Map(),      // 每馆协商一次并缓存（降级可见语义不变）
    route: { view: "museums" },
  };

  function str() { return t(state.uiLang); }
  function screen(tree) { view.render(tree, { lang: state.uiLang }); }
  function errorScreen(err) {
    screen(render.errorCard(err, str()));
  }

  // -- 路由（hash 路由，无历史栈魔法；与 clients/web 同形） ---------------------

  function parseHash() {
    const h = String(location.hash || "").replace(/^#/, "");
    let m = h.match(/^\/museums\/([^/]+)\/position$/);
    if (m) return { view: "position", museumId: m[1] };
    m = h.match(/^\/museums\/([^/]+)\/artwork\/([^/]+)$/);
    if (m) return { view: "artwork", museumId: m[1], accession: decodeURIComponent(m[2]) };
    m = h.match(/^\/museums\/([^/]+)\/room\/([^/]+)$/);
    if (m) return { view: "room", museumId: m[1], room: decodeURIComponent(m[2]) };
    m = h.match(/^\/museums\/([^/]+)$/);
    if (m) return { view: "museum", museumId: m[1] };
    return { view: "museums" };
  }

  // -- 视图 0：serve 端地址配置（眼镜侧唯一多出来的前置步） ----------------------

  function viewServerSetup() {
    screen(render.serverSetupCard(str(), loadServerUrl(store)));
  }

  function connectServer(rawUrl) {
    const n = normalizeServerUrl(rawUrl);
    if (!n.ok) { errorScreen(new ApiError(0, { error: "bad_server_url", detail: str().serverBadUrl })); return; }
    saveServerUrl(store, n.url);
    state.api = mkApi(n.url);
    // 连接自检：GET / 服务自述。不通 → 显式网络提示，不静默。
    state.api.root()
      .then(() => route())
      .catch((err) => {
        if (err instanceof ApiError) return errorScreen(err);
        const net = new ApiError(0, { error: "network", detail: String((err && err.message) || err) });
        errorScreen(net);
      });
  }

  // -- 视图 1：馆选择 -----------------------------------------------------------

  async function viewMuseums() {
    const reg = await state.api.registry();
    screen(render.museumList(reg, str(), state.uiLang));
  }

  // -- 视图 2：进馆协商（四态显式；TTS 能力位预判在这里亮/暗） --------------------

  async function viewMuseum(museumId) {
    screen(render.loading(str()));
    let neg = state.negotiations.get(museumId);
    if (!neg) {
      neg = await state.api.negotiate(museumId, GLASSES_CLIENT_CAPS);
      // 本地核对：响应状态与本地判定一致性是数据层自检（响应为权威）
      neg = reconcile(museumId, neg);
      state.negotiations.set(museumId, neg);
    }
    const nv = negotiationView(neg);
    const parts = [];
    parts.push(render.statusList(nv, str()));
    parts.push(node2(nv.ttsGranted ? "notice_ok" : "notice_tts_off",
      nv.ttsGranted ? str().ttsOn : str().ttsOff));
    if (nv.degraded) parts.push(node2("notice_warn", `⚠ ${str().degradedNotice} ${nv.missing.length ? str().missingNotice + nv.missing.join(", ") : ""}`));
    else if (nv.missing.length) parts.push(node2("notice_info", `${str().missingNotice}${nv.missing.join(", ")}`));
    if (nv.hosting) parts.push(node2("hint", `hosting: ${nv.hosting} · INV-2 read-only: ${nv.inv2ReadOnly}`));
    parts.push({ kind: "button", text: str().continueBtn + " →", on: "nav", payload: `#/museums/${museumId}/position` });
    screen({ kind: "root", nodes: [
      { kind: "button", text: "← " + str().backToMuseums, on: "nav", payload: "#/museums" },
      { kind: "heading", nodes: [str().negotiationTitle] },
      { kind: "hint", nodes: [str().negotiationHint] },
      ...parts,
    ]});
  }

  function node2(code, text) { return { kind: "notice", code, nodes: [{ kind: "row", nodes: [text] }] }; }

  // 响应 vs 本地判定核对：把不一致记进 detail（不静默吞掉）
  function reconcile(museumId, neg) {
    const serverCaps = neg.server_capabilities || [];
    for (const cap of GLASSES_CLIENT_CAPS) {
      const res = neg.negotiated && neg.negotiated[cap];
      if (!res) continue;
      const local = localStatus(cap, serverCaps);
      if (local.status !== res.status) {
        res.detail = `${res.detail || ""} [local check: expected ${local.status}]`.trim();
      }
    }
    return neg;
  }

  // -- 视图 3：按位置取讲解（选择器即位置） ---------------------------------------

  async function resolveNarrativeLang(museumId) {
    const m = await state.api.manifest(museumId);
    const langs = m.languages || [];
    return langs.includes(state.uiLang) ? state.uiLang : null; // null → 服务端默认兜底（显式）
  }

  async function viewPosition(museumId) {
    screen(render.loading(str()));
    const narrativeLang = await resolveNarrativeLang(museumId);
    const cards = [];
    const idx = await state.api.narrativeIndex(museumId);
    // 路线（作为「位置」的一等入口）+ 路线覆盖展品清单
    const seen = new Set();
    for (const st of idx.stops || []) {
      if (!st.artwork || seen.has(st.artwork)) continue;
      seen.add(st.artwork);
    }
    for (const acc of seen) {
      let pos;
      try { pos = await state.api.position(museumId, { artwork: acc }, narrativeLang); }
      catch { continue; } // 单件取不到不阻塞清单（契约反例路径已显式）
      const art = (pos.entries && pos.entries[0] && pos.entries[0].artwork) || { accession_number: acc };
      cards.push({
        kind: "item", on: "nav", payload: `#/museums/${museumId}/artwork/${encodeURIComponent(acc)}`,
        nodes: [
          { kind: "row", nodes: [art.title || art.accession_number, `  (${acc})`] },
          (pos.entries && pos.entries[0] && pos.entries[0].narrative_available) ? null
            : { kind: "hint", nodes: [str().noNarrative] },
        ],
      });
    }
    screen(render.artworkList(cards, str()));
  }

  // -- 视图 4：讲解 + 媒体（TTS 能力位 + 署名条） ---------------------------------

  async function viewArtwork(museumId, accession) {
    screen(render.loading(str()));
    const narrativeLang = await resolveNarrativeLang(museumId);
    const pos = await state.api.position(museumId, { artwork: accession }, narrativeLang);
    const nv = negotiationView(state.negotiations.get(museumId) || { negotiated: {} });
    const nodes = [];
    nodes.push({ kind: "button", text: "← " + str().backToMuseum, on: "nav", payload: `#/museums/${museumId}/position` });
    for (const entry of pos.entries || []) {
      if (pos.lang_defaulted) nodes.push({ kind: "notice", code: "lang_defaulted", nodes: [{ kind: "row", nodes: [`ℹ ${str().langDefaultedNotice} lang=${pos.lang}`] }] });
      nodes.push(render.narrativeCard(entry, nv, str()));
      for (const m of entry.media || []) nodes.push(render.mediaCard(m, str()));
    }
    screen({ kind: "root", nodes });
  }

  async function viewRoom(museumId, room) {
    screen(render.loading(str()));
    const narrativeLang = await resolveNarrativeLang(museumId);
    const pos = await state.api.position(museumId, { room }, narrativeLang);
    const nodes = [];
    nodes.push({ kind: "button", text: "← " + str().backToMuseum, on: "nav", payload: `#/museums/${museumId}/position` });
    if (pos.lang_defaulted) nodes.push({ kind: "notice", code: "lang_defaulted", nodes: [{ kind: "row", nodes: [`ℹ ${str().langDefaultedNotice} lang=${pos.lang}`] }] });
    nodes.push({ kind: "heading", nodes: [`${str().roomsSection}: ${room}`] });
    const cards = (pos.entries || []).map((entry) => ({
      kind: "item", on: "nav", payload: `#/museums/${museumId}/artwork/${encodeURIComponent(entry.artwork.accession_number)}`,
      nodes: [
        { kind: "row", nodes: [entry.artwork.title || entry.artwork.accession_number] },
        entry.narrative_available ? null : { kind: "hint", nodes: [str().noNarrative] },
      ],
    }));
    nodes.push(render.artworkList(cards, str()));
    screen({ kind: "root", nodes });
  }

  // -- 路由分发 -------------------------------------------------------------------

  async function route() {
    const savedUrl = loadServerUrl(store);
    if (!savedUrl) { state.api = null; state.route = { view: "serversetup" }; return viewServerSetup(); }
    if (!state.api) {
      state.api = mkApi(savedUrl);
      try { await state.api.root(); } catch (err) { return errorScreen(err); }
    }
    const { view: v, museumId, accession, room } = parseHash();
    try {
      if (v === "artwork") return await viewArtwork(museumId, accession);
      if (v === "room") return await viewRoom(museumId, room);
      if (v === "museum") return await viewMuseum(museumId);
      if (v === "position") return await viewPosition(museumId);
      return await viewMuseums();
    } catch (err) {
      if (err instanceof ApiError) return errorScreen(err);
      const code = /network|fetch|load/i.test(String((err && err.message) || err)) ? "network" : "internal";
      errorScreen(new ApiError(0, { error: code, detail: String((err && err.message) || err) }));
    }
  }

  // renderer 事件回调 → 状态层动作（renderer 只管出屏与发事件，不做决定）
  function onAction(action, payload) {
    if (action === "connect") return connectServer(payload);
    if (action === "nav") { location.hash = payload; return; }
    if (action === "speak") return view.speak && view.speak(payload);
    if (action === "lang") { setUiLang(store, payload); state.uiLang = payload; return route(); }
  }

  return {
    state, route, onAction, str, connectServer,
    start() {
      if (typeof location !== "undefined" && typeof window !== "undefined") {
        window.addEventListener("hashchange", () => route());
        if (view.onAction) view.onAction(onAction);
      }
      return route();
    },
  };
}