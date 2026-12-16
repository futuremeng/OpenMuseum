# OpenMuseum — agent notes

Serve 端数据包规范 MDP v0 的规范与示例包在 `spec/`。

## 跑校验与测试

```sh
python3 spec/validate_pack.py packs/public/cleveland packs/private/demo-museum
python3 -m unittest discover -s spec/tests -v
python3 -m unittest discover -s server/tests -v          # 参考 serve 端全链测试
python3 -m unittest discover -s clients/web/tests -v    # 手机 Web 客户端冒烟
python3 -m unittest discover -s clients/glasses/tests -v # 眼镜端骨架逻辑冒烟
python3 server/serve.py                                  # 起服务后浏览器可达 /app 与 /glasses
python3 server/serve.py --extension                      # 扩展档（S4，stub 零 GPU）
```

零依赖：Python 3.10+ 标准库。细节见 `spec/README.md`，包结构见 `spec/pack-structure.md`，serve 端 API 契约见 `server/README.md`。

## 布局

- `spec/` — MDP schema、校验器、红绿测试、示例包构建脚本（tools/）
- `server/` — 参考 serve 端（基线档：包宿主 + 馆发现 + 能力协商；扩展档 `server/extension/`：S4 叙事栈能力注册 + 自建最小件；API 契约在 server/README.md）
- `clients/web/` — 手机 Web 客户端（零构建单页，serve 端挂 /app；兼 XR 兜底同码）
- `clients/glasses/` — 眼镜端骨架（Rokid SDK 一路，挂 /glasses；协商/讲解逻辑与 clients/web 同构分层）
- `packs/public/` `packs/private/` — 示例馆包
- `registry/museums/` — 单文件馆目录（每馆一个 JSON，登记=PR）
- `docs/` — 设计文档（设计权威：design-2026-12-16-v0.md）