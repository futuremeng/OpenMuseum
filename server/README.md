# 参考 serve 端（基线档）

MDP v0 数据包的基线档宿主：零 GPU、Python 3.10+ 标准库、零重依赖，单机可跑。
设计依据：`docs/design-2026-12-16-v0.md` §1 架构与不变量、§3 协商协议、§5 仓布局。
**本文件是 API 契约**——S3 手机 Web 客户端（及眼镜端 WebXR 兜底）的消费面以本文为准。

## 起服务

```sh
python3 server/serve.py                          # 127.0.0.1:8000，读本仓 registry/ + packs/
python3 server/serve.py --port 8080 --verbose    # 换端口 / 逐请求日志
python3 server/serve.py --root /path/to/repo     # 指向别的仓布局（同 registry/ + packs/ 结构）
```

进程内起服务（测试与嵌入用）：

```python
import threading
from server.serve import create_server, serve_in_background
httpd, base_url = serve_in_background(".")   # port=0 自动选空闲端口
```

## 不变量在 serve 端的体现

- **INV-2**：基线档只读服务数据包；协商响应里带 `hosting` 声明与 `inv2.read_only` 注记——
  同一份包，扩展档挂生成能力，包字节一字不改。
- **INV-3**：位置取讲解时做 license join；被取到的媒体叶子若缺
  `licenses/index.json` 条目，显式 422（`license_missing`），不裸奔。
- **INV-4**：所有字节只从本地 `packs/` 读，无运行时上游代理；媒体响应带
  `Cache-Control: immutable`（包版本固定，同路径恒同字节）。

## 端点契约

除媒体静态文件外，全部返回 JSON（`Content-Type: application/json; charset=utf-8`，
`ensure_ascii=false`）。错误一律是：

```json
{ "error": "<machine_code>", "detail": "<人话>", ...错误专属字段 }
```

### 1. 服务自述

`GET /` → 200，`{service, tier, inv4, endpoints}`：端点索引，客户端可自发现。

### 2. 馆发现（registry 单文件目录直接 serve 出去）

| 端点 | 说明 |
|---|---|
| `GET /registry` | 200 → `{"count": N, "museums": [<registry entry>, ...]}`。条目即 `registry/museums/*.json` 原文（museum_id / pack.location / serve.capabilities / tier …）。 |
| `GET /registry/<museum_id>` | 200 → 单条 registry entry；未知馆 → 404 `museum_unknown`（带 `known` 清单）。 |

registry 只读；登记 = 往 `registry/museums/` 提 PR（设计拍板 4），本端点只是它的 HTTP 承载。
升级线：馆数 ≥10 或需按请求过滤时换同 schema 服务，**响应形状不变**，客户端不感知。

### 3. 能力协商（设计 §3）

`POST /museums/<museum_id>/negotiate`

请求体：

```json
{ "capabilities": ["client.render.phone", "client.voice.playback"] }
```

`capabilities` 两类条目：

- **`client.*`**（客户端自身能力）：按需求表翻译成服务端需求——
  | 客户端能力 | 要求服务端 serve |
  |---|---|
  | `client.render.glasses` / `client.render.phone` / `client.render.web` | `mdv.baseline` |
  | `client.voice.capture` | `voice.asr.*` |
  | `client.voice.playback` | `voice.tts.*` |

  表外能力 → `status: "unknown"`（显式告知，进 `missing`）。
- **服务端轴能力**（如 `mdv.generative`）：纯集合交——命中即 granted，不中即 missing。

响应 200：

```json
{
 "museum_id": "cleveland",
 "pack_id": "dev.openmuseum.cleveland",
 "mdp": "0.1.0",
 "hosting": null,                      // manifest 声明才有；基线纯包宿主为 null
 "server_capabilities": ["mdv.baseline", "...serves_ext"],
 "negotiated": {
   "client.render.phone":   {"status": "granted", "served_by": ["mdv.baseline"]},
   "client.voice.playback": {"status": "downgraded", "requires": ["voice.tts.*"],
                             "served_by": ["mdv.baseline"],
                             "detail": "extended capability not served here; baseline offered instead"},
   "client.hologram.ar":    {"status": "unknown", "detail": "..."},
   "mdv.holography":        {"status": "missing", "requires": ["mdv.holography"], "served_by": []}
 },
 "missing": ["voice.tts"],             // 未命中的需求，显式清单
 "degraded": true,                     // 有 downgraded 即 true——降级必须客户端可见
 "inv2": {"read_only": true, "note": "..."}
}
```

逐能力状态四态：`granted` / `downgraded`（缺扩展能力、显式降级到基线档）/
`missing` / `unknown`。**不静默降级**：任何回落都落在 `degraded` 与逐条 detail 里。

请求体校验：非 `{"capabilities": [str,...]}` 形 → 400 `bad_capabilities`；
body 非 JSON 对象 → 400 `bad_json`。

### 4. 包内容（manifest / 讲解 / 授权台账）

| 端点 | 参数 | 返回 |
|---|---|---|
| `GET /museums/<id>/manifest` | — | 包 `manifest.json` 原文。未知馆 404 `museum_unknown`。 |
| `GET /museums/<id>/licenses` | — | 包 `licenses/index.json` 原文（`entries`: 包内相对路径 → 许可/署名/sha256）。 |
| `GET /museums/<id>/narrative` | — | 讲解索引：`{"museum_id", "languages", "routes": [<routes.json 原文>], "stops": [{route_id, title, artwork, narrative: {lang: 包内路径}}]}`。 |
| `GET /museums/<id>/narrative/<accession>` | `lang`（可选） | 讲解文本：`{"museum_id", "accession", "lang", "lang_defaulted", "pack_path", "text", "license"}`。缺该语言文本 → 404 `narrative_unavailable`。 |
| `GET /museums/<id>/artworks/<accession>` | — | 目录元数据 + 媒体 join：`{"museum_id", "artwork", "media": {pack_path, url, license}, "narrative_languages": {lang: 路径}}`。未知展品 404 `artwork_unknown`。 |

语言规则（对 `lang` 参数统一的三条）：

1. 缺省 → 用 `manifest.languages[0]`，响应带 `lang_defaulted: true`——默认值必须可见；
2. 不在声明语言内 → 400 `lang_unsupported`（带 `supported` 清单）；
3. 讲解定位顺序：`routes.json` stop 映射优先，其次 `narrative/<lang>/<accession>.md` 直查。

### 5. 按位置取讲解（最小实现；定位基础设施 S3 再做）

`GET /museums/<id>/position`

选择器三选一（优先级 `artwork` > `room` > `position`）：

| 参数 | 语义 | 不命中 |
|---|---|---|
| `artwork=<accession>` | 按展品号取讲解+媒体清单 | 404 `artwork_unknown` |
| `room=<label>` | 按展厅/单元标识取（匹配目录 `on_display` 字段；Cleveland 包无展厅标签） | 404 `room_unknown`（带 `rooms` 已知清单） |
| `position=<lat,lon>` | **保留参数位**——S3 接定位触发后兑现 | 501 `position_not_implemented`（显式，不静默） |

都不给 → 422 `no_selector`。`lang` 规则同上。响应 200：

```json
{
 "museum_id": "cleveland",
 "selector": {"artwork": "2020.108"},
 "lang": "en",
 "lang_defaulted": false,
 "entries": [
  {
   "artwork": { "accession_number": "2020.108", "title": "...", "artists": [...],
                "department": "...", "description": "...", "media": "media/2020.108.jpg", ... },
   "media": [ { "pack_path": "media/2020.108.jpg",
                "url": "/media/cleveland/2020.108.jpg",
                "license": { "license": "CC0", "attribution": "...", "sha256": "..." } } ],
   "narrative": { "lang": "en", "pack_path": "narrative/en/2020.108.md",
                  "text": "By the court painter Bihzad, ...", "license": {...} },
   "narrative_available": true,
   "routes": [ { "route_id": "highlights-10", "title": {...},
                 "stop_index": 0, "stop_total": 10 } ]
  }
 ]
}
```

`room` 选择器返回同形 `entries[]`（该展厅全部展品）。展品有元数据无讲解时
`narrative_available: false`、`narrative: null`——显式空，不 404。

**INV-3 硬门**：任一被取展品的媒体叶子缺 license 条目 → 整体 422
`license_missing`（带 `missing_paths`），不做无署名的展示。

### 6. 媒体静态文件

`GET /media/<museum_id>/<relpath>`（relpath 为包 `media/` 下的相对路径，
如 `2020.108.jpg`）：

- 200 + 按扩展名的 Content-Type + `Cache-Control: public, max-age=31536000, immutable`；
- 路径逃逸守卫：resolve 后必须仍在包 `media/` 内，否则 404；
- 未知馆 404 `museum_unknown`；无此文件 404 `media_not_found`。

### 7. 零构建客户端静态挂载（S3 手机 / S5 眼镜）

`GET /app` → 301 → `GET /app/`：挂 `clients/web/`（零构建单页应用，无打包器
无框架，原生 ES 模块）。`GET /glasses` → 301 → `GET /glasses/`：挂
`clients/glasses/`（眼镜端骨架，Rokid SDK 一路；协商/讲解逻辑与 clients/web
同构分层，消费面见 `clients/glasses/README.md`）。同一套机制：静态件
逐字节 serve；未知子路径兜底回入口页（单页应用 hash 路由在客户端）；
尾斜杠规范化保证相对模块路径按目录解析；POST 两挂载点 → 405。
`--web-root` / `--glasses-root` 可改挂载源。

## 错误码索引

| HTTP | `error` | 触发 |
|---|---|---|
| 400 | `bad_capabilities` | negotiate body 形状不对 |
| 400 | `bad_json` | negotiate body 非 JSON 对象 |
| 400 | `lang_unsupported` | `lang` 不在包声明内（带 `supported`） |
| 400 | `no_languages` | 包未声明语言且请求未带 lang |
| 404 | `museum_unknown` | registry 无此馆（带 `known`） |
| 404 | `artwork_unknown` | 目录无此展品 |
| 404 | `room_unknown` | 无此展厅标签（带 `rooms`） |
| 404 | `narrative_unavailable` | 该语言无讲解文本 |
| 404 | `media_not_found` | 包 media/ 无此文件 |
| 404 | `not_found` | 路由不存在 |
| 405 | `method_not_allowed` | GET/POST 用反（含对 /app 发 POST） |
| 422 | `no_selector` | position 三选择器都没给 |
| 422 | `license_missing` | 取到的媒体缺 license 条目（INV-3） |
| 501 | `position_not_implemented` | `position` 参数位（S3 兑现） |

## 端到端示例（Cleveland 首件）

```sh
# 1. 发现
curl -s localhost:8000/registry/cleveland
# 2. 协商（手机渲染端）
curl -s -X POST localhost:8000/museums/cleveland/negotiate \
     -d '{"capabilities": ["client.render.phone"]}'
# 3. 按展品取讲解（英文）
curl -s 'localhost:8000/museums/cleveland/position?artwork=2020.108&lang=en'
# 4. 取媒体（_web 图本地化直接 serve）
curl -s -o /dev/null -w '%{http_code} %{content_type}\n' \
     localhost:8000/media/cleveland/2020.108.jpg
```

## 测试

```sh
python3 -m unittest discover -s server/tests -v
python3 -m unittest discover -s clients/web/tests -v   # S3 手机 Web 客户端冒烟
```

进程内起真服务（port 0 + 真 socket）跑全链：两包 发现→协商→讲解→媒体 全绿；
反例：未知馆 id、不支持语言、协商能力不命中（显式 downgraded/missing/unknown）、
license 缺条目（合成包 422）、媒体 404 与路径逃逸守卫、无选择器 422、保留参数位 501。