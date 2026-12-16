# MDP 规范 v0 与校验器（spec/）

MDP（Museum Data Pack）= serve 端宿主的数据包规范。本目录是规范的可执行形态：
schema + 五条入库门校验器 + 反例测试。设计依据：`docs/design-2026-12-16-v0.md` §2。

## 文件

| 文件 | 作用 |
|---|---|
| `manifest.schema.json` | manifest.json 的 JSON Schema（draft-07 子集） |
| `licenses-index.schema.json` | licenses/index.json 的结构定义 |
| `pack-structure.md` | 四目录包结构与版本固定算法 |
| `validate_pack.py` | 五条入库门校验器（Python 3 stdlib，零依赖，单命令） |
| `tests/test_validator.py` | 红绿反例测试（unittest） |
| `tools/` | 示例包的取数与构建脚本（provenance，可复跑） |

## 怎么跑

```sh
# 校验两个示例包（全绿 exit 0，任一门红 exit 1）
python3 spec/validate_pack.py packs/public/cleveland packs/private/demo-museum

# 跑红绿测试（5 条规则各至少一个红用例 + 两包绿用例）
python3 -m unittest discover -s spec/tests -v
```

零重依赖：Python 3.10+ 标准库即可；校验器内置一个 draft-07 子集 schema 检查器，
不需要 jsonschema 包。

## 五条入库门（设计 §2.3）

1. **schema**：manifest 字段齐全、类型正确、`mdp` 版本在支持区间（当前 0.1.x）；
   licenses/index.json 结构合法。
2. **逐条目 license 必达**：`media/`、`narrative/` 每个叶子文件在
   `licenses/index.json` 有条目；许可 ∈ {CC0, CC-BY, restricted, custom}。
3. **媒体完整性**：内容寻址哈希可复算——本地 media 叶子逐文件 sha256 复算比对；
   url 形态条目必须是 https URL；`manifest.versions.media` 摘要复算（算法见
   pack-structure.md）。
4. **语言闭合**：`narrative/routes.json` 必须存在；每个 stop 在声明语言中至少
   有一种语言的讲解文本落盘；每种声明语言至少被一个 stop 使用。
5. **能力自洽**：`serves_ext` 非空 ⇒ `hosting` 必填且 ∈ {shared, dedicated}；
   能力命名符合 `<轴>.<能力>.<变体>[@<馆>]`（2 段式仅 mdv.* 允许）；
   `@<馆>` 标签必须等于 `museum.id`。

## 示例包

| 包 | 轨道 | 内容 |
|---|---|---|
| `packs/public/cleveland/` | public | Cleveland Open Access 头 1000 件 CC0 子集：元数据全量入 catalog.json，1000 张 `_web` 图像本地化（media_profile.storage=file），10 件展品中英双语讲解 + 1 条路线。 |
| `packs/private/demo-museum/` | private | 虚构演示馆：3 件展品（图像借自 Cleveland 包，出处已注明）、虚构策展叙事 zh/en、persona 占位、扩展档能力声明（hosting=dedicated）。 |

## 重建示例包（provenance）

```sh
python3 spec/tools/fetch_cleveland.py            # 拉 1000 件元数据 + 图像（~300MB）
python3 spec/tools/build_cleveland.py            # 生成 packs/public/cleveland
python3 spec/tools/build_demo.py                 # 生成 packs/private/demo-museum（需先建 cleveland 包）
```