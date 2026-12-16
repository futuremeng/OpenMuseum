# OpenMuseum — agent notes

Serve 端数据包规范 MDP v0 的规范与示例包在 `spec/`。

## 跑校验与测试

```sh
python3 spec/validate_pack.py packs/public/cleveland packs/private/demo-museum
python3 -m unittest discover -s spec/tests -v
```

零依赖：Python 3.10+ 标准库。细节见 `spec/README.md`，包结构见 `spec/pack-structure.md`。

## 布局

- `spec/` — MDP schema、校验器、红绿测试、示例包构建脚本（tools/）
- `packs/public/` `packs/private/` — 示例馆包
- `registry/museums/` — 单文件馆目录（每馆一个 JSON，登记=PR）
- `docs/` — 设计文档（设计权威：design-2026-12-16-v0.md）