// 渲染层 renderer 实现（二）：Rokid 真机件——把 render.js 的指令树映射到
// Rokid 官方 SDK 的出屏面（Android 系硬件：Rokid Glass 2 / Stylo 一类）。
// 硬件不在手，本件是**按 SDK 面写死的骨架**：拿到真机照 README 验收清单
// 跑通即真机成立；API 有出入时只改这里——数据/状态层不动（INV-1 的出屏侧）。
//
// Rokid 侧集成约定（骨架期，真机校准点全部集中在 ROKID_ADAPTER）：
//   - 眼镜应用是 Android WebView 容器：宿主 Activity 把本页挂进 WebView，
//     注入 `window RokidBridge`（Java→JS 桥），本件经桥调 SDK 控件；
//   - 没有桥（开发期/桌面）时自动落回纯文本打印 + DOM 渲染（render-dom.js），
//     保证无硬件也能全链跑。
//
// 能力对接：
//   - 出屏：RokidBridge.render(treeJson)——宿主把指令树画成 HUD/视图叠加；
//   - 事件：宿主 → onAction(action, payloadJson)（app.js 注册）；
//   - 朗读：RokidBridge.speak(text, lang) / stopSpeak()——SDK 的 TTS 件
//     （协商 granted 的 voice.tts.* 在眼镜侧的兑现位）；
//   - 语音输入：client.voice.capture 已申报——宿主 ASR 件就绪后把识别文本
//     当 nav/选择动作发回（onAction("voice", text)），骨架期不接。

export function createRokidRenderer({ bridge, fallback } = {}) {
  const listeners = { action: null };
  const b = bridge || (typeof globalThis !== "undefined" ? globalThis.RokidBridge : null) || null;

  function emit(action, payload) { if (listeners.action) listeners.action(action, payload); }

  return {
    name: "rokid",
    onAction(fn) {
      listeners.action = fn;
      // 宿主桥回调注册（Java 侧调 window.__rokid.onAction(json)）
      if (typeof globalThis !== "undefined") {
        globalThis.__rokid = {
          onAction: (actionJson, payloadJson) => {
            let payload;
            try { payload = payloadJson ? JSON.parse(payloadJson) : null; } catch { payload = payloadJson; }
            emit(actionJson, payload);
          },
        };
      }
    },
    render(tree) {
      if (b && typeof b.render === "function") {
        b.render(JSON.stringify(tree));
        return;
      }
      // 无桥兜底：开发期/无硬件走 DOM 或纯文本——不静默，标注出屏通道
      if (fallback && typeof fallback.render === "function") return fallback.render(tree);
      // eslint-disable-next-line no-console
      if (typeof console !== "undefined") console.log("[rokid:no-bridge] tree:", JSON.stringify(tree));
    },
    speak({ text, lang } = {}) {
      if (b && typeof b.speak === "function") return b.speak(String(text || ""), String(lang || "zh"));
      return false; // 无桥：TTS 不可用——调用方（app 层）已有能力位显式提示
    },
    stopSpeak() { if (b && typeof b.stopSpeak === "function") b.stopSpeak(); },
    destroy() { if (b && typeof b.destroy === "function") b.destroy(); },
  };
}

export { createRokidRenderer as default };