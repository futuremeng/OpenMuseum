# 4B 评估报告：serve 端应用层——自建 vs 采用 one-api-plus

日期：2026-12-16 ｜ 评估件：设计 v0 §4B（`docs/design-2026-12-16-v0.md`）
评估对象：`/Users/futuremeng/dnmp/www/one/one-api-plus`（九录文华·时空知识中枢，Laravel，codeup 私有仓），评估时 HEAD = `b4162b3`，**只读未改**。
OpenMuseum 侧基线：branch main，HEAD = `5fa6c6d`。

> 结论速览：**总判＝不采用（自建最小件）**。四条要点里 one-api-plus 骨架都能接上（层级换皮可行、审批管线现成、部署面达标），但三条硬伤使它「省不下来」：① 逐条目 license 在它的模型里**不存在**，S4 验收的「溯源+署名合流」无论采不采用都得 OpenMuseum 侧动手；② 它是单体——只用审批管线或溯源也躲不开整套部署，「部分采用」不成立；③ 跨仓归 bot:c531aa7b，凡是要动的件（类型映射、license 字段、入库钩子）都得走那边的 PR。自建最小件估 3~4 人周，采用侧集成估 1~2 人周 + 永久跨仓协调面，而它带来的 85% 功能（支付/激活码/会员/配额/教学出版语义）OpenMuseum 用不上。

---

## 1. 层级换皮可行性（馆›展厅›展品›讲解段）

**结论：可行，且换皮路线零 schema 改动。**

实查证据（均为 one-api-plus 仓内路径）：

- 多态关联是**类名无关**的通用设计：`database/migrations/2026_01_28_110510_create_galleryables_table.php` 只有 `galleryable_id / galleryable_type / parent_id / child_type / outside_uid / batch_id` 等通用列，无任何「书」专属列；`app/Models/Galleryable.php:180` 附近 `targetable(): MorphTo` 可指向任意模型类。
- 既有四级链 books › chapters › sections › sentences 与馆›展厅›展品›讲解段**层级数正好对齐**：`create_sentences_table.php:19-20`（book_id/section_id）、`create_sections_table.php:18-19`（article_id/book_id）、`create_chapters_table.php:19`（book_id）。馆=Book、展厅=Chapter、展品=Section、讲解段/词条=Sentence 纯展示语义换皮即可。
- 批量外部入库有现成承载：galleryables 的 `outside_uid`（外部系统唯一标识）+ `batch_id`（批次）列（迁移第 18-19 行），MDP 包批量灌入不必新增列。

**代价所在**：类型名是**硬编码白名单**散布多处，新增类型（如 Exhibit 独立模型）就要跨仓改表；换皮复用现有类则一处不用改：

- `app/Http/Controllers/Api/Concerns/GuardsChatAccess.php:30` `CHAT_ABLE_MODELS`（book/chapter/…/trope 写死）
- `app/Services/ConversationRagService.php:145` `decorateReferences()` 内 `$shortTypes` 映射
- `app/Services/AnomalyApplyService.php:23` `MODEL_MAP`（审批回写白名单）
- `app/Http/Controllers/Api/Concerns/AppliesAbleFilter.php` 的 `$map` 参数白名单

**判定**：换皮成立（估：零跨仓改动）；新增展品级类型不成立为默认路线（每次要动上面至少 4 处，都在别人仓里）。

## 2. 审批管线衔接（包内容→草稿→审核→发布门控）

**结论：骨架直接走通，缺口只在「MDP 包 → 草稿」的入库适配器。**

实查证据——链路四段全在：

1. **草稿/变更请求入口**：MCP 工具 `submit_system_change_request`（`app/Mcp/Servers/JiuluContentServer.php:131`）把变更请求落 anomalies 表；
2. **审核门**：管理端确认即执行——`app/Http/Controllers/Api/Admin/AnomalyController.php:281`（status=confirmed 且 anomaly_type=mcp_change_request 时走 `AnomalyApplyService`）；`app/Services/AnomalyApplyService.php:23-77` 支持 create/update/delete/**create_batch** 事务回写，且 `SYSTEM_COLUMNS` 屏蔽请求自带的 audit_status——审核者不能自己批自己；
3. **读者面审核可见性**：`app/Models/Concerns/GatesByAuditStatus.php:22` 全局作用域，reader 路由只放行 NULL/''/approved，draft/pending/rejected 对读者不可见、对拥有者可见；
4. **发布门控**：`app/Models/Concerns/GatesByBookPublication.php:27` `scopeOnPublishedBook`——所属 Book 的 `published_at` 为空则读者面一律不可见（配套 `create_books_table.php:49,66` 的 published_at/is_public 列）。

**缺口**：仓内无任何导入命令/服务把外部数据包转成草稿（`app/Console/Commands/` 下只有 Check*/Reindex*/Sync 类，无 import）。这个缺口**自建也存在**，不是采用理由的反面——但注意入库若走 MCP create_batch，MODEL_MAP 只认现有 11 个模型，讲解段之外的新类型要先扩 `AnomalyApplyService::MODEL_MAP`（跨仓）。

**判定**：走通（骨架实查在）；定制点＝入库适配器，主要写在 OpenMuseum 侧。

## 3. ChatShell 溯源 + 署名合流（x_references 承载逐条目 license）

**结论：结构能承载，但现状不承载——license 在 one-api-plus 里根本不存在；合流这刀横竖都要切。**

实查证据：

- 服务端引用装饰：`app/Services/ConversationRagService.php:145` `decorateReferences()`，每条引用输出 `content / document_name / similarity / source_type / source_id / book_id / breadcrumb / deep_link`（`deep_link = '/book/{id}'`，同文件 208 行附近），**没有 license 字段**；
- 前端消费：ChatShell 在 one-monorepo 仓 `apps/special-scenes/chat/src/views/chat-shell/index.vue`——175-199 行提取 `delta.x_references`，1636-1645 行渲染 breadcrumb 与 deep_link 深链，全文件 grep 无 license；
- 模型面：books/sentences/sections 等迁移 grep `license|copyright|署名` **零命中**——「逐条目 license」不在这个数据模型的世界里。

x_references 是自由结构的 map（JSON 透传），**加 license 字段在协议上无障碍**；路径两条：
① 跨仓改 `decorateReferences` 注入 license（要那边仓合一个 PR，且 license 数据得先入库）；
② OpenMuseum 侧客户端/网关用 `source_type + source_id` 反查 MDP 包的 `licenses/index.json` 做 join（MDP 包一字不改，合流发生在 serve 端出口——与 INV-2 相容）。

**判定**：溯源现成、署名缺位；无论总判如何，S4 验收「问答带出处溯源与署名」都要求 OpenMuseum 侧写 license join（估 2~3 人日，两条路径同理）。**这一条对总判是中性的**——它不给采用方加分，也不给自建方减分。

## 4. 部署面（零 GPU + 可自托管）

**结论：达标，但运维面偏重。**

实查证据：

- **零 GPU 成立**：LLM/Embedding/Rerank 全走 OpenAI 兼容网关（`config/ai.php:23` 注释「RAG 向量化统一走 OpenAI 兼容接口」；`.env.example:284-286` `OPENAI_URL=http://127.0.0.1:4000/v1`）——直接指 narrative-stack gateway 即可；检索是 **PHP 侧余弦相似度**，向量存 MySQL 列，无向量库、无 GPU（`app/Ai/RagRetriever.php:14` 注释「MySQL 8.2 无原生向量检索」）。
- **可自托管成立**：默认 MySQL（`.env.example:73`）但 126 个迁移里只有 2 个涉及 MySQL 方言，且 `.env.example:72` 留有 sqlite 档、`2026_11_10_000001` 等迁移带驱动守卫；仓内自带 docker-compose（php-fpm/nginx/redis）。
- **代价**：跑起来最少 4 件——PHP 8.3+ 应用、MySQL 8.x、Redis（session/queue/cache 默认全压 Redis，`.env.example:93-131`）、OpenAI 兼容端点。对比自建基线档（一个静态进程 + 一个 DB），这是 4 倍起步的运维件；对「每馆一个 serve 端」的拓扑，馆方自托管意愿要打折。
- 无外部搜索引擎硬依赖：Scout 驱动默认 `database`（`config/scout.php:19`）。

## 5. 自建对照：最小件与代价

**自建最小件**（对着设计 §4B 的空白「馆内内容的管理、审核、发布与对话」裁）：

| 件 | 内容 | 复用现成 | 估工时 |
|---|---|---|---|
| 内容入库 | MDP 包解析→校验（§2.3 五条规则）→写库（馆/展品/讲解段三级 + 逐条目 license 台账） | S1 校验器（另一 worker 在建） | 3~5 人日（**估**） |
| 审核发布 | draft→approved→published 状态机 + 读者面门控 + 管理面审核列表 | 语义照抄 one-api-plus 的 `GatesByAuditStatus`/`GatesByBookPublication` 两个 trait（可当参考实现读抄，不引代码） | 3~5 人日（**估**） |
| 对话与溯源 | SSE 流式问答经 narrative-stack gateway 透传 + 引用深链 + license join（§3 条路径②） | gateway 已有；ChatShell 交互可参考 one-monorepo 那 2,364 行 vue | 5~8 人日（**估**） |
| 合计 | | | **3~4 人周（估）** |

接线：MDP 包是唯一内容真源（INV-2 包内容一字不改），serve 端自建应用层把包索引进 DB 即「入库」；对话端点 = gateway 的 OpenAI 兼容调用 + 包内检索上下文注入；license join 在出口做。**narrative-stack 侧零新增接线**——它只认 gateway 端点，不认应用层是谁。

**与「采用」的代价对照**：

| 维度 | 采用 one-api-plus | 自建最小件 |
|---|---|---|
| 首次集成 | 5~10 人日（**估**）：入库适配 + 换皮映射验证 + 部署 | 3~4 人周（**估**） |
| S4 署名验收 | 仍要 OpenMuseum 侧写 license join（2~3 人日，**估**） | 同一笔，省不掉 |
| 依赖 | PHP/MySQL/Redis/gateway 四件 + one-monorepo 前端 | 应用 + 任一 DB + gateway |
| 跨仓协调面 | **永久**：模型语义换皮、MODEL_MAP、任何新类型/字段都走 bot:c531aa7b 的仓；上游演进（b4162b3 等近期都在修它自己的 bug）可能持续波及 | 零 |
| 用不上的负担 | 支付/激活码/会员/配额/微信/教学出版语义（books/articles/wordentries/tropes 是书卷教学模型）全部随仓携带 | 零 |

## 6. 部分采用的可能

**结论：不成立（在 MVP 窗口内）。**

- 审批管线**不是可拆件**：它长在全局作用域（`GatesByAuditStatus` 挂在模型 boot 上）、MCP 工具面和管理端里，拆出来＝读它的源码自己重写——而重写只要 3~5 人日（§5），正是自建最便宜的那件。
- 溯源/ChatShell 同样不可拆：服务端在 `ConversationRagService`、前端在 one-monorepo 另一个仓，取任何一件都得把 one-api-plus 整套跑起来——部署成本与全采用**同价**，省无可省。
- 一句话：单体仓里「部分采用」＝全套部署 + 部分使用，成本上不劣于全采用、收益上劣于全采用。**成立条件**只剩一个：将来某真实定制馆的馆方指名要九录文华的运营面（管理台/知识图谱/MCP 工具面）开箱即用——那是运营选型，不是代码选型，留作 MVP 后观察项。

## 反方意见（两个方向都给足）

**如果自建更好，理由是什么**（本报告总判方向）：
1. one-api-plus 的内容模型是**书卷教学**语义（出版物/生词条/桥段），OpenMuseum 要的是**展品**语义 + 逐条目 license——INV-3 的承重墙（license）在它的 126 个迁移里零落地，采用后仍要在别人仓外补一整层；
2. 它 85% 的功能面（支付/激活/会员/配额/图谱批处理）OpenMuseum 不消费，但运维与升级风险全额承担；
3. 自建最贵的担心是审批管线，实查后它恰是最便宜件（两个 trait 语义可抄，§2 证据）；真正要新写的只有入库与 license join，而这两件**采用方也躲不掉**；
4. 跨仓归 bot:c531aa7b——§4B 自己写了「集成面的对接与排障找那边」，MVP 期每个跨仓 PR 都是排期风险。

**如果 one-api-plus 更省，理由是什么**（反方向，如实记）：
1. 首次工时确实低一半（5~10 人日 vs 3~4 人周，**均为估**），S4 在时间紧时会兑现得快；
2. 审批/溯源/对话模式（guide/socratic/quiz）/MCP 工具面是**已投产打磨过**的实现（含 RAGFlow 兼容、审计列、软删除、多租户），自建的边界情况要靠 bug 来教；
3. 若主人把「九录文华运营面」当产品交付的一部分（馆方自己上手管理内容），采用是零运营成本——馆方不用学第二套后台；
4. 自建 3~4 人周里若 S1 校验器或 gateway 有任何滑期，串联风险全部压在自己仓内。

## 数字口径

- **实查**：所有文件路径、行号、符号名、迁移列名、仓 HEAD（`b4162b3`/`5fa6c6d`）、迁移计数（126 个，MySQL 相关 2 个）、ChatShell 前端行数（2,364）。
- **估**：全部工时（自建 3~4 人周、采用集成 5~10 人日、license join 2~3 人日）——按单人全职粗估，未含排期等待与跨仓 PR 往返；跨仓协调面为定性判断。

## 不确定项（如实记）

1. **未跑起来验**：one-api-plus 是读代码评估，没有实际部署跑通 visitor API 与审批流——「骨架走通」是代码层结论（证据行号在），运行时未验。
2. **ChatShell 前端只看了 chat-shell 主文件**：one-monorepo 里 special-scenes 还有其他 chat 相关 app，未逐一核对；license 缺失结论对主文件成立。
3. **跨仓改动成本按 PR 往返估**：bot:c531aa7b 的响应节奏、那边仓的 review 严格度未知。
4. **自建工时的技术栈假设**：按 OpenMuseum server/ 参考实现（尚未建）顺手写；若 S2 选型偏静态/无框架，入库与审核发布两件的 3~5 人日各自上浮。
5. **馆方自托管意愿未调查**：部署面结论只到「4 件依赖」，真实馆方能否运维 MySQL+Redis 无数据。