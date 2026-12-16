// 协商逻辑层（眼镜端专用）：纯函数——申报能力清单 → 本地核对 → 出屏视图模型。
// 不碰 DOM / 不碰网络 / 不碰状态；node 与眼镜 WebView 都能直接跑。
// 眼镜侧能力轴（S5 切片声明件）：
//   - 渲染   client.render.glasses
//   - 语音输入 client.voice.capture   → 服务端需 voice.asr.*（MVP 目标 voice.asr.mandarin）
//   - 语音播放 client.voice.playback  → 服务端需 voice.tts.*
// 设计：缺件显式，不静默——downgraded/missing 逐条带 detail 出屏。

// 需求表镜像 server/README.md §3 的翻译表（INV-1：客户端只依赖契约）。
// 眼镜申报清单按此顺序进协商请求——申报顺序不影响契约语义，只影响清单可读性。
export const GLASSES_CLIENT_CAPS = [
  "client.render.glasses",
  "client.voice.capture",
  "client.voice.playback",
];

const CAP_REQUIREMENTS = {
  "client.render.glasses": "mdv.baseline",
  "client.voice.capture": "voice.asr",
  "client.voice.playback": "voice.tts",
};

const AXIS_OF = (cap) => CAP_REQUIREMENTS[cap] || null;

// 服务端能力是否满足需求轴：2 段前缀命中（与 server/serve.py _satisfies 同义）。
// mdv.* 为精确 2 段形；voice.tts.female@demo-museum 的 @后缀不参与前缀匹配。
export function serverSatisfies(serverCaps, axis) {
  if (!axis) return false;
  for (const cap of serverCaps || []) {
    const segs = String(cap).split("@")[0].split(".");
    if (segs.length < 2) continue;
    if (segs.slice(0, 2).join(".") === axis) return true;
  }
  return false;
}

// 本地判定一件申报能力的状态（granted / downgraded / missing）。
// 用于进馆前自检与响应核对（响应是权威，本地判定只作预检兜底）。
export function localStatus(cap, serverCaps) {
  if (cap.startsWith("client.")) {
    const axis = AXIS_OF(cap);
    if (axis === null) return { status: "unknown", requires: [] };
    if (serverSatisfies(serverCaps, axis)) {
      // served_by：给出命中的服务端能力名（供人读，不进状态判定）
      const servedBy = (serverCaps || []).filter(
        (c) => String(c).split("@")[0].split(".").slice(0, 2).join(".") === axis,
      );
      return { status: "granted", requires: [axis], servedBy };
    }
    // 缺扩展能力 → 基线档兜底可走（服务端契约：downgraded 带 served_by=mdv.baseline）
    const baseline = serverSatisfies(serverCaps, "mdv.baseline");
    return {
      status: baseline ? "downgraded" : "missing",
      requires: [axis],
      servedBy: baseline ? (serverCaps || []).filter(
        (c) => String(c).split("@")[0].split(".").slice(0, 2).join(".") === "mdv.baseline") : [],
    };
  }
  // 服务端轴能力直报：纯集合交
  return serverSatisfies(serverCaps, cap)
    ? { status: "granted", requires: [cap], servedBy: [cap] }
    : { status: "missing", requires: [cap], servedBy: [] };
}

// 把协商响应（server/README.md §3 形状）归一成 renderer 友好的视图模型。
// 保持四态原样透传——归一只为排序分组，不改判定。
export function negotiationView(neg) {
  const rows = Object.entries(neg.negotiated || {}).map(([cap, res]) => ({
    cap,
    status: res.status,
    detail: res.detail || null,
    servedBy: res.served_by || [],
    requires: res.requires || [],
  }));
  const order = { granted: 0, downgraded: 1, missing: 2, unknown: 3 };
  rows.sort((a, b) => (order[a.status] ?? 9) - (order[b.status] ?? 9) || a.cap.localeCompare(b.cap));
  return {
    museumId: neg.museum_id,
    packId: neg.pack_id,
    hosting: neg.hosting ?? null,
    inv2ReadOnly: !!(neg.inv2 && neg.inv2.read_only),
    degraded: !!neg.degraded,
    missing: (neg.missing || []).slice(),
    rows,
    hasGranted: rows.some((r) => r.status === "granted"),
    // 讲解可用性预判：voice.tts 轴命中与否决定「朗读」按钮是否点亮
    ttsGranted: rows.some((r) => r.cap === "client.voice.playback" && r.status === "granted"),
  };
}

// 本地预检（无响应时也能算）：给定 registry 声明的 serve 能力做干跑。
export function preflight(serveCaps) {
  return GLASSES_CLIENT_CAPS.map((cap) => ({ cap, ...localStatus(cap, serveCaps) }));
}