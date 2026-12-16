# 手机 Web 客户端（零构建单页应用）— clients/web/

MDP v0 的 S3 消费面：**零构建**——纯 HTML+CSS+JS，原生 ES 模块，无打包器、
无框架、无依赖，与仓内 stdlib 气质一致。由参考 serve 端直接静态服务：

```sh
python3 server/serve.py            # 起服务
# 浏览器打开 http://127.0.0.1:8000/app
```

server 把 `clients/web/` 挂在 `/app`（`GET /app` → 301 → `/app/`，静态件
逐字节 serve，未知子路径兜底回入口页——hash 路由在客户端）。契约见
`server/README.md` §7。

## 定位

- 主人 12-16 拍板：WebXR 兜底用**手机 Web 同码**——这份代码既服务手机浏览器
  直用，将来也是 XR 兜底面。所以分层刻意：
  - `api.js` — 数据层：只认契约端点与错误码（INV-1：不依赖 serve 端实现细节）
  - `i18n.js` — 界面文案（zh/en）与语言选择
  - `render.js` — 渲染层：**薄**，纯函数吃 JSON 画 DOM，零状态零网络。
    末尾 `registerRenderer()` 是 XR 口子——WebXR 面实现后从这里注册接管出屏，
    数据/状态层不动。**口子留了，XR 不实现。**
  - `app.js` — 状态层 + 路由（hash 路由，无历史栈魔法）
  - `style.css` — 唯一样式件（浅色/暗色随系统）

## 用户流程（全链消费面）

1. **馆选择**：`GET /registry` 清单，tier/pack_id 可见。
2. **进馆协商**：`POST /museums/<id>/negotiate`（申报
   `client.render.phone` / `client.render.glasses` / `client.voice.playback`），
   四态 `granted/downgraded/missing/unknown` 显式呈现——**不静默**；有降级即
   显式警示条。每馆协商一次并缓存。
3. **按位置取讲解**（S3 最小定位）：展厅/路线/展品选择器即「位置」
   （`position?artwork=|room=`）。展厅清单经 room 选择器 404 反例通道
   （`room_unknown` 带 `rooms` 清单）取得；Cleveland 包无展厅标签时显式空。
   `position=<lat,lon>` 是服务端保留参数位（现 501），真定位接入位。
4. **讲解展示**：`lang` 跟随 UI 语言（浏览器 Accept-Language 兜底 + 手动可切），
   只在包声明语言内生效；否则交给服务端默认值兜底并显式标注
   （`lang_defaulted` 可见）。
5. **媒体展示**：Cleveland `_web` 图本地化直取；demo-museum 借图在署名条
   带出处 note/source。

## 授权与署名（INV-3 出口）

媒体卡与讲解尾都带 `license` / `attribution`（来自 position 响应 join 的
license 字段）；license 缺条目时服务端整体 422 `license_missing`，客户端把
`missing_paths` 显式呈现——不做无署名的展示。

## 反例路径

错误统一 `{error, detail, ...}` → 客户端错误卡：机器码 + 人话 + 改道提示
（`museum_unknown` 带 known 清单、`lang_unsupported` 带 supported 切换入口、
`room_unknown` 带 rooms、`position_not_implemented` 说明 501 保留位）。

## 测试

```sh
python3 -m unittest discover -s clients/web/tests -v
```

- 契约级：对活服务（进程内 port 0 真 socket）打全链 curl 等价请求，两包都过
  （发现→协商四态→按位置讲解→媒体+署名），反例：馆 id 错、语言不支持、
  position 参数位 501、无选择器 422。
- 页面件静态检查：入口存在、`/app` 挂的是仓内字节、SPA 兜底、无构建产物
  依赖（无 dist/bundle/package.json，index 只引用相对源码件）。

## 手机实测路径

`python3 server/serve.py --host 0.0.0.0` 后手机同 Wi-Fi 访问
`http://<机器IP>:8000/app`：选馆 → 看协商四态 → 继续进馆 → 选展品/展厅 →
读讲解（中/英可切）→ 看图带署名条。