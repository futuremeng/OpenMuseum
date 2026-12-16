# 眼镜端骨架（Rokid SDK 一路）— clients/glasses/

MDP v0 的 S5 消费面：目标 **Rokid 眼镜**（Rokid Glass 2 / Stylo 一类 Android 系
硬件，SDK 走 Rokid 官方）。设计拍板（主人 12-16）：眼镜路径**只保 Rokid SDK 件**
——眼镜浏览器 WebXR 是 MVP 后观察项，不做。

与 `clients/web/` 同一套分层气质、**零构建**：纯 HTML+CSS+JS、原生 ES 模块、
无打包器无框架无依赖，serve 端静态挂在 `/glasses`。

```sh
python3 server/serve.py            # 起服务
# 桌面/浏览器冒烟： http://127.0.0.1:8000/glasses
# 真机：眼镜 WebView 打开 http://<serve主机IP>:8000/glasses/
```

## 分层（与 clients/web 同构 + 两个眼镜专属件）

| 件 | 层 | 说明 |
|---|---|---|
| `api.js` | 数据层 | 契约端点消费（server/README.md 权威）。差异：serve 端地址是**显式配置**（眼镜与主机不同源），`normalizeServerUrl` 归一 IP:端口 → origin，持久化走注入的 storage。 |
| `i18n.js` | 文案层 | zh/en 界面文案；眼镜 HUD 文案更短；TTS 朗读提示单独一组（ttsOn/ttsOff/speakPrefix）。 |
| `negotiate.js` | 协商逻辑层（纯函数） | 眼镜申报清单 `GLASSES_CLIENT_CAPS`、需求表镜像、本地判定 `localStatus`（与 server `_satisfies` 同义：2 段轴前缀命中，`@` 后缀不参与）、`negotiationView` 归一（含 `ttsGranted` 能力位）、`preflight` 干跑。**无硬件判绿靠它**。 |
| `render.js` | 渲染层 | 薄：纯函数吃 JSON 出**渲染指令树**（普通 JSON），零状态零网络零 DOM。 |
| `render-dom.js` | renderer 实现（一） | 指令树 → DOM。无硬件/开发期出屏；也是任何 Chromium 系 WebView 的兜底。 |
| `rokid.js` | renderer 实现（二） | 指令树 → Rokid 官方 SDK 出屏面（经 `window RokidBridge` Java↔JS 桥）。**真机校准点全部集中在此**——SDK 有出入只改这一件。无桥时自动落回 DOM/打印。 |
| `app.js` | 状态层 + 路由 | 地址配置 → 选馆 → 协商 → 讲解/媒体。`createApp({storage, renderer, createApi})` 全注入——测试传 stub 即可全链跑。 |
| `index.html` | 入口 | 挂 Rokid renderer + DOM 兜底；内联薄样式。 |

**renderer 是接口实现**：输入指令树、输出到屏、把用户动作经 `onAction(action,
payload)` 发回状态层。两个 renderer 同一接口——换屏不换逻辑（INV-1 的出屏侧）。

## 能力协商（眼镜侧申报件）

申报清单（`GLASSES_CLIENT_CAPS`，进馆协商时整体申报）：

| 客户端能力 | 要求服务端 | 眼镜侧兑现位 |
|---|---|---|
| `client.render.glasses` | `mdv.baseline` | 指令树 → RokidBridge 出屏 |
| `client.voice.capture` | `voice.asr.*` | 宿主 ASR 件把识别文本当动作发回（骨架期不接，申报件在场） |
| `client.voice.playback` | `voice.tts.*` | 讲解「朗读」按钮 → `RokidBridge.speak(text, lang)` |

四态 `granted / downgraded / missing / unknown` 逐条显式出屏，**不静默**：
协商屏对每能力列状态 + served_by + detail；`degraded` 有警示条；语音轴未满足时
讲解卡不出「朗读」按钮、出 `tts_off` 显式提示（能力位熄灭是有痕迹的）。
另有一层本地核对（`negotiate.js localStatus` 镜像判定）——响应状态与本地判定
不一致时把 `[local check: expected …]` 记进 detail，不吞。

## 协商样例（demo-museum，dedicated 托管 + 生成能力声明的活例）

demo-museum 的 registry/manifest 声明了 `voice.asr.mandarin`、
`voice.tts.female@demo-museum`、`persona.demo-museum`、`mdv.generative`——
眼镜申报清单在其上**全 granted、零降级**：

```jsonc
// POST /museums/demo-museum/negotiate  {"capabilities": GLASSES_CLIENT_CAPS} 响应要点
{
  "hosting": "dedicated",
  "server_capabilities": ["mdv.baseline", "mdv.generative",
                          "voice.asr.mandarin", "voice.tts.female@demo-museum",
                          "persona.demo-museum"],
  "negotiated": {
    "client.render.glasses":  {"status": "granted", "served_by": ["mdv.baseline"]},
    "client.voice.capture":   {"status": "granted", "served_by": ["voice.asr.mandarin"]},
    "client.voice.playback":  {"status": "granted", "served_by": ["voice.tts.female@demo-museum"]}
  },
  "missing": [], "degraded": false
}
```

对照 cleveland（纯基线档）：语音两轴显式 `downgraded`（voice.asr / voice.tts
进 `missing` 清单，`degraded: true`）——降级可见，同一套 UI 两馆都讲得通。

## 用户流程

1. **serve 端地址配置**（眼镜侧唯一多出来的前置步）：填主机 IP:端口 →
   归一持久化 → `GET /` 连接自检，不通显式网络提示。
2. **选馆**：`GET /registry` 清单。
3. **进馆协商**：如上——四态 + TTS 能力位显式。
4. **按位置取讲解**：展厅/展品选择器即「位置」；`lang` 跟随 UI 语言，包不
   声明则服务端默认兜底且 `lang_defaulted` 可见。
5. **讲解 + 媒体**：文本 + 「朗读」（仅 TTS granted 时在场）+ 媒体卡署名条
   （INV-3 出口：license/attribution/source/note 全带）。

## 无硬件怎么跑（测试判绿）

```sh
python3 -m unittest discover -s clients/glasses/tests -v
```

- 协商逻辑：`negotiate.js` 判定与 Python 镜像（测试内独立实现）对两包活响应
  逐能力核对同义 + 合成能力单元判定（`@` 前缀、unknown、空轴）。
- 契约级：眼镜申报清单对两包全链（发现→协商→讲解→媒体署名），demo-museum
  做协商样例断言（voice/persona 轴 granted、hosting dedicated）。
- 页面件：`/glasses` 挂仓内字节、SPA 兜底、405、无构建产物、文件齐套。
- node 在时**直接 import 四个逻辑层**（纯函数）冒烟：判定/视图归一/预检/
  文案/指令树/地址归一——无硬件也能把逻辑判绿。node 不在则 skip（Python
  镜像线仍绿）。

## 真机验收清单（拿到 Rokid 硬件照单执行）

前置：serve 主机与眼镜同一 Wi-Fi；眼镜装好 Rokid 官方 SDK 的运行容器
（Android 系宿主 App + WebView）。

| # | 步骤 | 验收 |
|---|---|---|
| 1 | 宿主容器加载 `http://<serve主机IP>:8000/glasses/`（地址可配置化：容器把 URL 传给入口，或改 index 内联脚本一处） | 入口页出屏，无 JS 报错 |
| 2 | 宿主注入 `window RokidBridge`（Java→JS 桥，`render/speak/stopSpeak/destroy` 四件，签名见 rokid.js 头注） | `rokid.js` 走桥路径而非兜底打印 |
| 3 | 桥出屏校准：宿主把指令树（`RokidBridge.render(treeJson)` 收到的 JSON）映射到 SDK 控件——`root/heading/list/item/card/notice/error/button` 各 kind 至少一处实绘；`item.on="nav"` 的 payload 是 `#/…` hash，宿主经 `window.__rokid.onAction("nav", payloadJson)` 发回 | 选馆列表可点进、讲解卡可渲染（HUD 可读、字号可接受） |
| 4 | 首屏：配置 serve 地址 → 连接自检 | 错误地址/不通有显式提示；正确地址进馆选择 |
| 5 | 选 demo-museum → 协商 | 三能力全 `granted` 显式（served_by 点名 `voice.tts.female@demo-museum` 等） |
| 6 | 选 cleveland → 协商 | 语音两轴显式 `downgraded` + 警示条；讲解卡无「朗读」按钮、有 `tts_off` 提示 |
| 7 | 讲解朗读：demo-museum 展品卡点「朗读」 | `RokidBridge.speak(text, lang)` 被调、能听声；`stopSpeak` 可停 |
| 8 | 媒体展示：借图卡 | 图出屏 + 署名条（license/attribution/note）完整 |
| 9 | 反例路径抽查：未知馆 id 手改 hash、`lang` 不支持（切 UI 语言后访问不声明语言馆） | 错误卡出机器码 + 人话 + 改道提示（known/supported 清单） |
| 10 | 断网抽查：serve 主机停掉刷新 | 显式网络提示，不白屏 |

全部过 = 真机验收成立。API 出入只改 `rokid.js`（校准点集中件），
数据/状态/协商逻辑层不动。

## 后续观察项（不在本切片）

- 眼镜浏览器 WebXR 兜底：MVP 后观察（拍板 12-16）；若要做，DOM renderer
  已是同码兜底面，WebXR 件按 clients/web render.js 的 `registerRenderer()`
  同思路挂第三个 renderer 即可。
- `client.voice.capture` 实接：宿主 ASR 件 → 识别文本当动作发回（申报件与
  协商轴已在场，只缺出屏侧接线）。
- 真定位：`position=<lat,lon>` 保留参数位（服务端 501 显式）。