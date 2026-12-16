# 公共轨逐馆授权清单 v0

日期：2026-12-16 ｜ 状态：调研收口件（调研下一步清单第③项）
用途：OpenMuseum 公共轨集成前的合规底账。入库规则见设计 §2.3 校验门 ②（逐条目 license 必达）与 §4B；集成一律「拉一次、打包进来」（INV-4），包内 `licenses/index.json` 逐条目记录下表信息。

## 一、海外 CC0 池（已核实署名要求）

| 馆 | 数据规模 | 许可 | 署名要求（已核实） | 接入通道与限额 | 备注 |
|---|---|---|---|---|---|
| **Cleveland**（首包） | 全馆过半藏品，每年 1 月更新 | 元数据全 CC0；图像仅 `share_license_status=CC0` 件 | **不强制**；官方给了引用格式（Open Access FAQ） | API 无 key、无限额公开；GitHub 全量批数据周更 | 坑：单次搜索上限 1000 条；勿拉 `_full.tif`（~500MB），取 `_web` 版 |
| AIC 芝加哥 | 5 万+ 图像 | CC0；**描述字段 CC BY 4.0**（混许可活例） | 请求署名（credit line requested） | 无 key；60 req/min/IP，须带 `AIC-User-Agent` 头 | 第二包首选：验证混许可处理 |
| The Met | 49.2 万张公有领域图像 | CC0 | 不强制；「欢迎引用」，引用信息在 Collection 页自取 | 无 key；80 rps 但有 bot 防护；**/v1.1/search 强制**（旧 API 已退役） | 上游漂移风险最高的活例，恰证 INV-4 打包式集成必要 |
| National Gallery of Art | 6 万+ 图像 | CC0 | 建议署名：`Courtesy National Gallery of Art, Washington` | — | 候补 |
| Getty | 16 万+ 图像（Open Content Program） | CC0 | **请求署名**：`Digital image courtesy of Getty's Open Content Program` | — | 署名串必须进 licenses/ |
| Rijksmuseum | 全馆（逐件三态） | 逐件 CC0 / CC BY 4.0 / 受限 | 署名 | 新 data services 无 key（旧 API 已退役）；Linked Art 格式；IIIF 图像 | 格式最重（嵌套 JSON-LD），接入排后 |
| Smithsonian OA | 全馆 CC0 标记件 | 仅 CC0 件可自由用；**CC0 件连署名都不要求** | 不强制（CC0 件） | 免费 key（api.data.gov）；1000 req/h | 第三方权利（商标/肖像）责任自负——写进包内声明 |
| Europeana | 跨馆聚合 | 逐件 `reusability=open` | 逐件 | 免费 key 放 header | 聚合层，可作补充源不作首包 |

## 二、中国馆（授权模式不同：申请制 + 用途分级）

| 馆 | 数据规模 | 授权模式 | 署名要求 | 接入判断 |
|---|---|---|---|---|
| 故宫「数字文物库」 | 186 万余件元数据 + 10 万余件高清影像 | 授权申请；「文物数据资源平台」统一门户 | 按协议 | 元数据可先行申请打包；影像按用途分级谈 |
| 敦煌研究院 开放素材库 | 石窟壁画线描/临摹/创意资产等 | **一事一议直接授权**（非独占、不可转授）：学术/公益收成本费或无偿；商业协商 | **必须注明确「由敦煌研究院提供」** | 公益轨首选中国源；整窟高清原始影像原则上不外授 |
| 数字藏经洞数据库平台 | 7.4 万余条目录、9900+ 卷文书、图像拼接/缘合成果 | 公益利用场景经官方平台**免费**开放 | 按平台 | 公益轨补充源 |

政策底座：国家文物局《国有文物资源数据管理办法》——「原始数据不出域、加工后数据分级开放」，正是本清单「馆内原始影像不进公共池、加工后资产入包」的依据。

## 三、入库规则（与 MDP 校验门咬合）

1. 每馆一条 registry 记录 + 一个数据包；包内 `licenses/index.json` 逐条目记：`license`（CC0/CC-BY/restricted/馆自定）、`credit`（署名串，按上表核实值）、`source_url`、`retrieved_at`。
2. 署名串集中放 `manifest.license_policy.attribution` 模板 + 条目级覆盖。
3. 中国馆的「一事一议」协议签署记录存 `docs/licensing/`（仓内台账），不入数据包本体。
4. 混许可馆（AIC 的描述字段、Rijksmuseum 的逐件三态）：条目级字段必须逐条判，不允许馆级默认。

## 四、结论

- 首包 Cleveland 合规成本为零（CC0 双池 + 不强制署名），S1 已开工不受阻；
- 第二包 AIC 是混许可处理的试金石；
- 中国轨首源建议走敦煌开放素材库（公益授权路径最清晰）+ 数字藏经洞平台，故宫影像后谈；
- 本清单 v0 覆盖 11 馆；扩馆时按同表续记，不另立格式。