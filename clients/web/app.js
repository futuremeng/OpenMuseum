// 状态层 + 路由：馆选择 → 协商 → 按位置取讲解 → 讲解/媒体展示。
// 只依赖 server/README.md 契约端点（INV-1）；渲染全走 render.js 的纯函数。
// 零构建原生 ES 模块——无打包器、无框架。

import { Api, ApiError, detectBaseUrl } from "./api.js";
import { pickUiLang, setUiLang, t, supportedLangs } from "./i18n.js";
import { el, clear, section, statusList, errorCard, mediaCard, routeBadge } from "./render.js";

const api = new Api(detectBaseUrl());
const root = document.getElementById("app");

const state = {
  uiLang: pickUiLang(),
  // 每馆协商只做一次并缓存——降级必须可见，缓存不改变语义
  negotiations: new Map(),
};

function str() { return t(state.uiLang); }

// -- 语言切换 ---------------------------------------------------------------

function renderLangSwitch() {
  for (const btn of document.querySelectorAll(".langswitch button")) {
    const l = btn.dataset.lang;
    btn.setAttribute("aria-pressed", String(l === state.uiLang));
    btn.onclick = () => {
      setUiLang(l);
      state.uiLang = l;
      document.documentElement.lang = l;
      renderLangSwitch();
      route(); // 手动可切：就地重渲染当前视图
    };
  }
}

// 讲解语言：跟随浏览器/手动 UI 语言，但只在包声明的语言内生效
async function packLanguages(museumId) {
  const m = await api.manifest(museumId);
  return m.languages || [];
}
async function resolveNarrativeLang(museumId) {
  const langs = await packLanguages(museumId);
  const want = state.uiLang;
  return langs.includes(want) ? want : null; // null → 让服务端默认值兜底（显式）
}

// -- 错误呈现：反例路径显式（馆错 / 语言不支持 / 定位 501 / 404） -------------

function showError(err) {
  clear(root);
  const box = el("div");
  box.append(errorCard(err, str()));
  // 语言不支持：给出支持清单与切换入口
  if (err.code === "lang_unsupported" && err.doc.supported) {
    const langrow = el("div", { class: "langrow" }, str().langSection + ": ");
    for (const l of err.doc.supported) {
      langrow.append(el("button", { class: "badge", onclick: () => { setUiLang(l); location.reload(); } }, l));
    }
    box.append(langrow);
  }
  // 展品/展厅不命中：把已知清单露出来方便改道
  if (err.doc.known) box.append(el("p", { class: "hint" }, `known: ${err.doc.known.join(", ")}`));
  if (err.doc.rooms) box.append(el("p", { class: "hint" }, `rooms: ${err.doc.rooms.join(", ")}`));
  if (err.doc.missing_paths) box.append(el("p", { class: "hint" }, str().licenseMissing + err.doc.missing_paths.join(", ")));
  if (err.code === "position_not_implemented") box.append(el("p", { class: "hint" }, str().positionNotImpl));
  if (err.code.startsWith("media") || err.code === "artwork_unknown") box.append(el("a", { class: "back", href: "#/museums" }, str().backToMuseums));
  root.append(box);
}

// -- 视图 1：馆选择 -----------------------------------------------------------

async function viewMuseums() {
  clear(root);
  const doc = await api.registry();
  const s = str();
  const sec = section(s.pickMuseum, s.museumsHint);
  const list = el("div", { class: "picklist" });
  for (const m of doc.museums) {
    list.append(el("a", { class: "card route-card", href: `#/museums/${m.museum_id}` },
      el("div", { class: "row" },
        el("strong", {}, m.name_zh && state.uiLang === "zh" ? m.name_zh : m.name),
        el("span", { class: "badge" }, `${m.tier} · MDP ${m.pack.mdp}`),
      ),
      el("div", { class: "hint" }, m.pack.pack_id),
    ));
  }
  root.append(sec, list);
}

// -- 视图 2：进馆协商（显式四态，不静默） ---------------------------------------

async function viewMuseum(museumId) {
  clear(root);
  root.append(el("div", { class: "loading" }, str().negotiating));
  let neg = state.negotiations.get(museumId);
  if (!neg) {
    neg = await api.negotiate(museumId, ["client.render.phone", "client.render.glasses", "client.voice.playback"]);
    state.negotiations.set(museumId, neg);
  }
  const s = str();
  clear(root);
  root.append(el("a", { class: "back", href: "#/museums" }, s.backToMuseums));
  root.append(section(s.negotiationTitle, s.negotiationHint));
  root.append(statusList(neg.negotiated, s));
  if (neg.degraded) {
    root.append(el("div", { class: "notice" }, `⚠ ${s.degradedNotice} ${neg.missing.length ? s.missingNotice + neg.missing.join(", ") : ""}`));
  } else if (neg.missing.length) {
    root.append(el("div", { class: "notice info" }, `${s.missingNotice}${neg.missing.join(", ")}`));
  }
  if (neg.hosting) {
    root.append(el("p", { class: "hint" }, `hosting: ${neg.hosting} · INV-2 read-only: ${neg.inv2.read_only}`));
  }
  root.append(el("a", { class: "back", href: `#/museums/${museumId}/position` }, s.continueBtn + " →"));
}

// -- 视图 3：按位置取讲解（最小定位：选择器即位置） ------------------------------

async function viewPosition(museumId) {
  const s = str();
  const [entry, narrativeIndex] = await Promise.all([
    api.registryEntry(museumId),
    api.narrativeIndex(museumId),
  ]);
  clear(root);
  root.append(el("a", { class: "back", href: `#/museums/${museumId}` }, s.backToMuseum));
  root.append(section(s.positionTitle, s.positionHint));
  const langrow = el("div", { class: "langrow" });
  langrow.append(el("strong", {}, s.langSection + ": "));
  for (const l of narrativeIndex.languages || []) {
    langrow.append(el("button", {
      class: "badge",
      "aria-pressed": String(l === state.uiLang),
      onclick: () => { setUiLang(l === "zh" ? "zh" : "en"); location.reload(); },
      title: `position?…&lang=${l}`,
    }, l));
  }
  root.append(langrow);

  // 路线（带双语标题）
  const routes = (narrativeIndex.routes || []);
  if (routes.length) {
    const sec = section(s.routeSection);
    const list = el("div", { class: "picklist" });
    for (const r of routes) {
      const title = r.title && typeof r.title === "object" ? (r.title[state.uiLang] || r.title.en || r.title.zh) : r.title;
      list.append(el("a", { class: "card route-card", href: `#/museums/${museumId}/artwork/${r.stops[0].artwork}` },
        el("div", { class: "row" }, el("strong", {}, `${r.id} · ${title}`), el("span", { class: "badge" }, `${r.stops.length} ${s.routeStops}`)),
        el("div", { class: "route-stop" }, r.stops.map(st => st.artwork).join(" → ")),
      ));
    }
    sec.append(list);
    root.append(sec);
  }

  // 展厅选择器：目录 on_display 字段（Cleveland 包无此字段 → 显式空）。
  // 展厅标签清单经 room 选择器的 404 反例通道取得（server 契约带 rooms 已知清单）。
  const roomLabels = await collectRooms(museumId);
  if (roomLabels.length) {
    const sec = section(s.roomsSection);
    const list = el("div", { class: "picklist" });
    for (const room of roomLabels) {
      list.append(el("a", { class: "card", href: `#/museums/${museumId}/room/${encodeURIComponent(room)}` }, room));
    }
    sec.append(list);
    root.append(sec);
  } else {
    root.append(el("p", { class: "hint" }, s.noRooms));
  }

  // 展品列表 + 搜索（定位的展品选择器）
  const sec = section(s.artworksSection);
  const input = el("input", { class: "searchbox", type: "search", placeholder: s.searchPlaceholder });
  const list = el("div", { class: "picklist" });
  root.append(sec, input, list);
  let allArtworks = null;
  try {
    // 目录没有单独端点——经 route 索引 + 逐展品 artworks 端点取会太贵；
    // 用首件展品请求触发服务端目录加载不现实。直接遍历 narrative 索引 stop
    // 覆盖路线展品；完整目录通过 artwork 端点按需取。
    allArtworks = await collectArtworksViaRoutes(museumId, narrativeIndex);
  } catch (err) {
    if (err instanceof ApiError) { showError(err); return; }
    throw err;
  }
  function renderList(filter = "") {
    clear(list);
    const f = filter.trim().toLowerCase();
    const items = !f ? allArtworks : allArtworks.filter(a =>
      a.accession.toLowerCase().includes(f) ||
      (a.title || "").toLowerCase().includes(f));
    if (!items.length && allArtworks.length) {
      list.append(el("p", { class: "hint" }, "—"));
      return;
    }
    for (const a of items.slice(0, 100)) {
      list.append(el("a", { class: "card", href: `#/museums/${museumId}/artwork/${encodeURIComponent(a.accession)}` },
        el("div", { class: "row" },
          el("strong", {}, a.title || a.accession),
          el("span", { class: "acc" }, a.accession),
        ),
        a.artists && a.artists.length ? el("div", { class: "hint" }, a.artists.join(" ; ")) : null,
      ));
    }
    if (allArtworks.length > 100) {
      list.append(el("p", { class: "hint" }, `${allArtworks.length - 100} more — keep searching`));
    }
  }
  if (!allArtworks.length) root.append(el("p", { class: "hint" }, s.noArtworks));
  input.addEventListener("input", () => renderList(input.value));
  renderList();
}

// 路线未覆盖展品时的目录补集：Cleveland 目录 1000 件，路线只有 10 件——
// 用 artwork 端点按 accession 补取不现实，故只列路线覆盖的展品 + 用户搜索直达。
// 搜索直达通过定位端点按需查询（见 viewArtwork）。

async function collectRooms(museumId) {
  // 展厅标签在 catalog 的 on_display 字段；position 端点按 room 取不中时
  // 404 room_unknown 带 rooms 已知清单——契约内的显式探测通道。
  try {
    await api.position(museumId, { room: "\u0000probe" }, null);
    return []; // 探针命中（不该发生）：无声空
  } catch (err) {
    if (err instanceof ApiError && err.code === "room_unknown" && err.doc.rooms) return err.doc.rooms;
    return [];
  }
}

async function collectArtworksViaRoutes(museumId, narrativeIndex) {
  const seen = new Map();
  const accs = [...new Set((narrativeIndex.stops || []).map(s => s.artwork).filter(Boolean))];
  for (const acc of accs) {
    try {
      const doc = await api._req("GET", `/museums/${encodeURIComponent(museumId)}/artworks/${encodeURIComponent(acc)}`);
      if (doc.artwork && !seen.has(acc)) seen.set(acc, doc.artwork);
    } catch { /* 单件取不到不阻塞列表 */ }
  }
  return [...seen.values()];
}

// -- 视图 4：讲解 + 媒体（按位置取讲解的兑现面） ---------------------------------

async function viewArtwork(museumId, accession) {
  clear(root);
  root.append(el("div", { class: "loading" }, str().loading));
  const narrativeLang = await resolveNarrativeLang(museumId);
  let pos;
  try {
    pos = await api.position(museumId, { artwork: accession }, narrativeLang);
  } catch (err) {
    if (err instanceof ApiError) { showError(err); return; }
    throw err;
  }
  const s = str();
  clear(root);
  root.append(el("a", { class: "back", href: `#/museums/${museumId}/position` }, s.backToMuseum));
  for (const entry of pos.entries) {
    const art = entry.artwork;
    if (pos.lang_defaulted) {
      root.append(el("div", { class: "notice info" }, `ℹ ${s.langDefaultedNotice} lang=${pos.lang}`));
    }
    // 展品头
    const head = el("div");
    head.append(el("h1", {}, art.title || art.accession_number));
    if (art.artists && art.artists.length) {
      head.append(el("div", { class: "meta-list" }, el("div", {}, `${s.artists}: ${art.artists.join(" ; ")}`)));
    }
    const metaBits = [];
    if (art.creation_date) metaBits.push(`${s.creationDate}: ${art.creation_date}`);
    if (art.technique) metaBits.push(`${s.technique}: ${art.technique}`);
    if (art.department) metaBits.push(`${s.department}: ${art.department}`);
    if (metaBits.length) head.append(el("div", { class: "meta-list" }, metaBits.map(m => el("div", {}, m))));
    if (entry.routes && entry.routes.length) head.append(el("div", {}, routeBadge(entry.routes)));
    root.append(head);

    // 媒体（_web 图 + 署名条）
    if (entry.media && entry.media.length) {
      root.append(section(s.mediaSection));
      for (const m of entry.media) {
        root.append(mediaCard(m, museumId, s));
      }
    }

    // 讲解（zh/en 按 lang 参数）
    root.append(section(s.narrativeSection, `lang=${pos.lang}${pos.lang_defaulted ? " (defaulted)" : ""}`));
    if (entry.narrative_available && entry.narrative) {
      const n = entry.narrative;
      root.append(el("div", { class: "narrative" },
        el("div", { class: "body" }, n.text),
        n.license ? el("div", { class: "credit" },
          el("span", { class: "lic" }, n.license.license || ""), " · ",
          n.license.attribution || s.creditUnknown) : null,
      ));
    } else {
      root.append(el("div", { class: "notice" }, s.noNarrative));
    }
  }
}

// -- 路由 ---------------------------------------------------------------------

function parseHash() {
  const h = location.hash.replace(/^#/, "");
  const m = h.match(/^\/museums\/([^/]+)\/position$/);
  if (m) return { view: "position", museumId: m[1] };
  const a = h.match(/^\/museums\/([^/]+)\/artwork\/([^/]+)$/);
  if (a) return { view: "artwork", museumId: a[1], accession: decodeURIComponent(a[2]) };
  const r = h.match(/^\/museums\/([^/]+)\/room\/([^/]+)$/);
  if (r) return { view: "room", museumId: r[1], room: decodeURIComponent(r[2]) };
  const mu = h.match(/^\/museums\/([^/]+)$/);
  if (mu) return { view: "museum", museumId: mu[1] };
  return { view: "museums" };
}

async function route() {
  const { view, museumId, accession, room } = parseHash();
  try {
    if (view === "artwork") return await viewArtwork(museumId, accession);
    if (view === "room") return await viewRoom(museumId, room);
    if (view === "museum") return await viewMuseum(museumId);
    if (view === "position") return await viewPosition(museumId);
    return await viewMuseums();
  } catch (err) {
    if (err instanceof ApiError) return showError(err);
    clear(root);
    root.append(el("div", { class: "error" }, `${str().somethingWrong}: ${err.message}`));
  }
}

async function viewRoom(museumId, room) {
  const s = str();
  const narrativeLang = await resolveNarrativeLang(museumId);
  let pos;
  try {
    pos = await api.position(museumId, { room }, narrativeLang);
  } catch (err) {
    if (err instanceof ApiError) { showError(err); return; }
    throw err;
  }
  clear(root);
  root.append(el("a", { class: "back", href: `#/museums/${museumId}/position` }, s.backToMuseum));
  root.append(el("h1", {}, `${s.roomsSection}: ${room}`));
  if (pos.lang_defaulted) {
    root.append(el("div", { class: "notice info" }, `ℹ ${s.langDefaultedNotice} lang=${pos.lang}`));
  }
  for (const entry of pos.entries) {
    root.append(el("a", { class: "card", href: `#/museums/${museumId}/artwork/${encodeURIComponent(entry.artwork.accession_number)}` },
      el("div", { class: "row" },
        el("strong", {}, entry.artwork.title || entry.artwork.accession_number),
        el("span", { class: "acc" }, entry.artwork.accession_number),
      ),
      entry.narrative_available ? null : el("div", { class: "hint" }, s.noNarrative),
    ));
  }
}

window.addEventListener("hashchange", route);
document.documentElement.lang = state.uiLang === "zh" ? "zh-CN" : "en";
renderLangSwitch();
route();