// 渲染层——刻意薄：纯函数，吃 JSON 出「渲染指令树」，零状态零网络零 DOM。
// 与 clients/web/render.js 的 registerRenderer() 口子同构：renderer 是一个
// 接口实现——输入渲染指令树 + 屏幕适配，输出到屏。眼镜侧的出屏实现是
// rokid.js（Rokid SDK 的 HUD/视图叠加），浏览器/测试侧可用 dom.js 与
// fake 屏跑同一套指令树。数据/状态层不感知 renderer 是谁。
//
// 渲染指令树节点（普通 JSON，renderer 自行映射到 SDK 控件）：
//   { kind, text?, hint?, code?, nodes?: [...], on?: "nav"|"speak"|"tts-toggle"|..., payload? }
// kind ∈ root | heading | list | item | card | statuslist | row | statusline | notice | error | buttons

export function node(kind, attrs = {}, children) {
  const n = { kind };
  for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined && v !== false) n[k] = v;
  if (children !== undefined) n.nodes = [].concat(children).filter((c) => c);
  return n;
}

// 协商四态：显式呈现，不静默（与 clients/web statusList 同语义，不同出屏）。
export function statusList(negView, str) {
  const items = negView.rows.map((r) =>
    node("item", { on: "none" }, [
      node("statusline", { code: r.status }, [
        str[r.status] || r.status, " · ", r.cap,
        r.servedBy && r.servedBy.length ? `  (${r.servedBy.join(", ")})` : "",
        r.detail ? `  — ${r.detail}` : "",
      ]),
    ]));
  return node("statuslist", {}, items);
}

export function errorCard(err, str) {
  const hint = (str.errHints && str.errHints[err.code]) || str.errHints.default;
  return node("error", { role: "alert" }, [
    node("row", {}, [err.message || hint]),
    node("row", { class: "code" }, [`HTTP ${err.status} · ${err.code}`]),
    err.code !== "default" ? node("hint", {}, [hint]) : null,
    err.code === "network" || err.code === "http_error" ? node("hint", {}, [str.networkHint]) : null,
    err.code === "lang_unsupported" && err.doc && err.doc.supported
      ? node("buttons", { on: "lang" }, (err.doc.supported || []).map((l) => ({ kind: "button", text: l, payload: l })))
      : null,
    err.code === "museum_unknown" && err.doc && err.doc.known
      ? node("hint", {}, [`known: ${err.doc.known.join(", ")}`])
      : null,
    err.code === "room_unknown" && err.doc && err.doc.rooms
      ? node("hint", {}, [`rooms: ${err.doc.rooms.join(", ")}`])
      : null,
  ]);
}

// 讲解卡：文本 + TTS 能力位（缺件显式）+ 署名条（INV-3 出口）。
// ttsGranted 来自协商结果——按钮存在与否由它决定，不靠运气。
export function narrativeCard(entry, negView, str) {
  const art = entry.artwork || {};
  const parts = [];
  parts.push(node("heading", {}, [art.title || art.accession_number || "?"]));
  if (art.artists && art.artists.length) parts.push(node("hint", {}, [`${str.artists}: ${art.artists.join(" ; ")}`]));
  const metaBits = [];
  if (art.creation_date) metaBits.push(`${str.creationDate}: ${art.creation_date}`);
  if (art.technique) metaBits.push(`${str.technique}: ${art.technique}`);
  if (art.department) metaBits.push(`${str.department}: ${art.department}`);
  if (metaBits.length) parts.push(node("hint", {}, metaBits));
  if (entry.narrative_available && entry.narrative) {
    const n = entry.narrative;
    parts.push(node("card", { code: "narrative" }, [node("row", {}, [n.text])]));
    // 朗读：TTS 能力位决定按钮有无（缺件不静默——ttsOff 提示仍在协商屏出过）
    if (negView && negView.ttsGranted) {
      parts.push(node("buttons", { on: "speak" }, [{
        kind: "button", text: str.listenBtn,
        payload: { text: n.text, lang: n.lang || entry.lang || "zh" },
      }]));
    } else {
      parts.push(node("hint", { code: "tts_off" }, [str.ttsHints.noTts]));
    }
    if (n.license) {
      parts.push(node("credit", {}, [`${n.license.license || ""} · ${n.license.attribution || str.creditUnknown}`]));
    }
  } else {
    parts.push(node("notice", {}, [str.noNarrative]));
  }
  return node("card", { code: `artwork:${art.accession_number || ""}` }, parts);
}

// 媒体卡：url + 署名条（INV-3）。眼镜 renderer 把 url 交给 SDK 图像视图。
export function mediaCard(m, str) {
  const lic = m.license || {};
  return node("card", { code: "media" }, [
    node("row", { code: "media_url" }, [m.url || ""]),
    node("credit", {}, [
      lic.license || str.creditUnknown, " · ", lic.attribution || str.creditUnknown,
      lic.source ? ` — ${lic.source}` : "",
      lic.note ? `  ℹ ${lic.note}` : "",
    ]),
  ]);
}

export function serverSetupCard(str, savedUrl) {
  return node("root", {}, [
    node("heading", {}, [str.serverSetup]),
    node("hint", {}, [str.serverSetupHint]),
    node("input", { code: "server_url", value: savedUrl || "", placeholder: str.serverUrlPlaceholder, on: "connect" }),
  ]);
}

export function museumList(registry, str, uiLang) {
  const items = (registry.museums || []).map((m) =>
    node("item", { on: "nav", payload: `#/museums/${m.museum_id}` }, [
      node("row", {}, [
        uiLang === "zh" && m.name_zh ? m.name_zh : (m.name || m.museum_id),
        `  [${m.tier} · MDP ${m.pack && m.pack.mdp}]`,
      ]),
    ]));
  if (!items.length) return node("root", {}, [node("notice", {}, [str.noArtworks])]);
  return node("root", {}, [
    node("heading", {}, [str.pickMuseum]),
    node("hint", {}, [str.museumsHint]),
    node("list", { code: "museums" }, items),
  ]);
}

export function artworkList(cards, str) {
  if (!cards.length) return node("root", {}, [node("notice", {}, [str.noArtworks])]);
  return node("root", {}, [
    node("heading", {}, [str.positionTitle]),
    node("hint", {}, [str.positionHint]),
    node("list", { code: "artworks" }, cards),
  ]);
}

export function loading(str) { return node("root", {}, [node("notice", { code: "loading" }, [str.loading])]); }