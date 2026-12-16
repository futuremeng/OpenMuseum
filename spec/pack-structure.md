# MDP 包结构定义 v0（MDP pack structure）

依据设计文档 §2.1/§2.2（docs/design-2026-12-16-v0.md）。规范版本：MDP 0.1.x。

## 目录结构

```
<pack-id>/
  manifest.json          # 馆信息 + 能力声明 + 版本固定（见 manifest.schema.json）
  media/                 # 图像/音频/3D；每叶子文件在 licenses/index.json 有逐条目授权
                         # 本地形态：文件即叶子；url 形态：无本地文件，licenses 条目带 url
  narrative/             # 展品脚本、路线、讲解文本、persona 占位
    catalog.json         # 全量元数据目录（每展品一条）
    routes.json          # 路线 → stops（artwork 键 + 各语言讲解文本相对路径）
    <lang>/<artwork>.md  # 分语言讲解文本（zh/、en/ …）
    persona.json         # 人设槽声明位（定制轨；公共轨可无）
  licenses/
    index.json           # 授权台账：path → {license, attribution, sha256|url, …}
```

硬约束：

- 四目录之外的文件不允许出现在包根（manifest.schema 的 additionalProperties=false 管 manifest，包结构管目录）。
- `licenses/index.json` 的每个 entry 键 = 包内相对路径，必须是 `media/` 或 `narrative/` 下的叶子。
- entry 两态：**文件态**（有本地文件；media 叶子必填 `sha256`）或 **url 态**（无本地文件，必填 `https` 的 `url`）。
- 许可四态：`CC0` / `CC-BY` / `restricted` / `custom`。

## 版本固定（INV-4）

`manifest.versions.content` = 打包日期（YYYY-MM-DD）；`manifest.versions.media` =
对 `licenses/index.json` 中全部 `media/` 条目的 `sha256` 排序行 `"<path>:<hex>"` 以 `\n`
连接后的 sha256（带 `sha256:` 前缀）。校验器复算此值（gate 3）。

## 能力轴语法（gate 5）

`<轴>.<能力>.<变体>[@<馆>]`；2 段式仅允许 `mdv.*` 档位列（`mdv.baseline`、`mdv.generative`）与 `persona.<馆>`（人设槽按馆 id 命名，可含连字符）。
`@<馆>` 标签必须等于 `manifest.museum.id`。`serves_ext` 非空 ⇒ `hosting` 必填。