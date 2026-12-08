# 会员空间平台 · 企业查重与合并（S2-CRM-033）

会员空间平台 CRM 的企业主档查重与合并能力：新建企业前提示疑似重复、查看某企业的疑似重复清单、
合并前预览影响面、在单个事务内把 1–5 家从记录并入主记录。后端为 Python 3.11 / FastAPI /
SQLAlchemy 2 / Alembic / PostgreSQL 16（pg_trgm）。

## 目录结构

```
crm/
  dedup/
    normalize.py        核心名规范化（括号内容、组织形式后缀、全角/空白归一）
    company.py          查重评分与候选检索（本工单核心文件）
  services/
    merge.py            合并 service：预览、单事务执行、三类 409 阻断
  api/
    companies.py        4 个 HTTP 接口
    deps.py             会话、请求上下文、权限依赖
    schemas.py          请求/响应模型（Pydantic v2）
  core/
    config.py           只从环境变量读取的配置
    db.py               Engine / Session 工厂
    iam.py              S2-IAM 对接桩（ActorContext）
  models/              Company + 7 张关联表
  audit.py             record_change 变更历史桩
alembic/versions/0001_initial.py   初始表结构 + pg_trgm + 核心名 GIN 索引
tests/                 56 个用例（含真并发）
scripts/seed.py        演示数据（全部虚构）
scripts/demo.py        依次调用 4 个接口并打印 JSON
```

## 快速开始

前置：PostgreSQL 16，数据库账号有建表与建扩展权限；Python 3.11+。

```bash
# 1) 建库（库名示例 crm_dedup，按需替换）
createdb crm_dedup

# 2) 配置只走环境变量
export DATABASE_URL='postgresql+psycopg://<用户>:<口令>@<数据库主机>:5432/crm_dedup'

# 3) 建表：迁移脚本会先 CREATE EXTENSION IF NOT EXISTS pg_trgm，再建 8 张表与 GIN 索引
python -m alembic upgrade head

# 4) 演示数据（可选，仅本地演示库）
python -m scripts.seed
python -m scripts.demo

# 5) 启动服务
python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

## 环境变量

| 变量 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- |
| DATABASE_URL | 是 | 无 | `postgresql+psycopg://<用户>:<口令>@<主机>:<端口>/<库>` |
| CRM_IAM_MOCK | 否 | 1 | 1=未带权限头时按演示身份授予全部 CRM 权限；0=只认请求头 |
| CRM_DEFAULT_ORG_ID | 否 | 11111111-1111-4111-8111-111111111111 | 请求未带 X-Org-Id 时的组织 |
| CRM_DEFAULT_SITE_ID | 否 | 22222222-2222-4222-8222-222222222222 | 站点 |
| CRM_DEFAULT_ACTOR_ID | 否 | 33333333-3333-4333-8333-333333333333 | 操作人 |
| CRM_ORG_SUFFIXES | 否 | 见下表 | 逗号分隔，覆盖组织形式后缀表 |
| CRM_SIMILARITY_THRESHOLD | 否 | 0.6 | pg_trgm 相似度阈值 |
| CRM_MAX_CANDIDATES | 否 | 10 | 候选上限 |
| CRM_MAX_DUPLICATES | 否 | 5 | 单次合并从记录上限 |

## 接口

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| POST | /api/crm/companies/duplicate-check | 新建前提示：传 name / uscc，返回疑似重复候选 |
| GET | /api/crm/companies/{id}/duplicates | 已有企业的疑似重复清单（排除自身与已合并/已删除） |
| POST | /api/crm/companies/merge/preview | 只读预览：各表将迁移行数、字段冲突、阻断条件 |
| POST | /api/crm/companies/merge | 执行合并（confirm 必须为 true），单事务 |

请求示例：

```json
{"name": "华夏智联科技有限公司", "uscc": "91110101MA01DEMO1X"}
```

```json
{
  "master_id": "aaaaaaaa-0000-4000-8000-000000000001",
  "duplicate_ids": ["aaaaaaaa-0000-4000-8000-000000000002"],
  "field_choices": {"address": "aaaaaaaa-0000-4000-8000-000000000002"},
  "confirm": true
}
```

候选结构：`{"company_id": "...", "name": "...", "score": 95, "reasons": ["core_name_exact"]}`，
最多 10 个，按分数降序（同分按名称升序，保证分页稳定）。

## 查重评分规则

| 规则 | 判定条件 | 得分 | reasons |
| --- | --- | --- | --- |
| 统一社会信用代码相同 | 双方 uscc 非空、去空格转大写后完全相等 | 100 | uscc_exact |
| 核心名完全相同 | 规范化核心名完全相等 | 95 | core_name_exact |
| 核心名相似 | pg_trgm similarity(核心名) ≥ 0.6 | round(相似度 × 90) | core_name_similarity:0.6111 |
| 其他 | 均不命中 | 不返回 | — |

同时命中多条规则时取最高分，reasons 记录全部命中原因；核心名相同时不再重复记录相似度原因。
得分 55 即来自 0.6111 × 90 = 54.99 → 55；相似度 0.5882 低于阈值不返回。

核心名规范化（`crm/dedup/normalize.py`）：

| 步骤 | 规则 |
| --- | --- |
| 1 | NFKC 归一：全角转半角、去首尾空白 |
| 2 | 去掉括号及其内容：（） () 【】 []，如「（北京）」「【杭州】」 |
| 3 | 去掉空白与常见分隔符（·、，、-、/ 等） |
| 4 | 拉丁字母小写 |
| 5 | 反复剥离组织形式后缀（最长优先，最多两轮） |

默认后缀表（可用 CRM_ORG_SUFFIXES 覆盖）：
集团股份有限公司、股份有限公司、集团有限责任公司、有限责任公司、集团有限公司、有限公司、分公司、集团、公司。
行业词（科技、信息技术、贸易等）保留在核心名中，因此「华夏智联科技有限公司」的核心名是「华夏智联科技」，
与「华夏智联科技股份有限公司」同核心名（95 分），而「华夏智联股份有限公司」核心名为「华夏智联」。

检索实现：SQL 层用 `core_name = 核心名 OR similarity(core_name, 核心名) >= 阈值` 下推，
companies.core_name 上有 GIN(gin_trgm_ops) 索引；Python 层再用纯函数 `score_pair()` 复核并合并原因，
便于单测复算。

## 合并规则

| 步骤 | 规则 | 实现 |
| --- | --- | --- |
| 1 | 校验 confirm 必须为 true，duplicate_ids 去重后 1–5 个且不含 master_id | services/merge.py |
| 2 | 按 id 升序 SELECT ... FOR UPDATE 锁定主记录与全部从记录（固定加锁顺序防死锁） | _load_records(lock=True) |
| 3 | 阻断校验：已合并/已删除、uscc 冲突、会籍重叠；任一命中 → 抛错，事务零写入 | _collect_blockers |
| 4 | 字段取值：field_choices > 主记录非空值 > 按 id 升序第一个非空值 | _resolve_fields |
| 5 | primary 联系人**有条件的**降级：仅当合并后 primary 多于一位时才降级。保留主记录企业原有的那一位（主记录有多位时取 contact.id 最小者）；主记录没有 primary 时按 contact.id 升序保留第一位；其余降为 staff。合并后 primary 只有一位或没有时不降级 | _plan_primary_contacts + UPDATE contacts |
| 6 | 7 张表 company_id 改指主记录：联系人、会籍、互动、线索、商机、合同、回款计划 | RELATED_MODELS |
| 7 | 从记录写 merged_into_id + deleted_at 软删除 | Company |
| 8 | 调用 record_change(action=merge) 记录变更历史（当前为空实现桩） | crm/audit.py |

阻断条件与错误码：

| HTTP | code | 条件 |
| --- | --- | --- |
| 409 | CRM_MERGE_USCC_CONFLICT | 参与合并的企业中，uscc 非空且存在两个不同值；响应含 uscc_by_company |
| 409 | CRM_MERGE_MEMBERSHIP_OVERLAP | 合并后会产生日期区间重叠的有效会籍（status=active、未过期）；响应含 conflicts 明细与 overlap_start/overlap_end |
| 409 | CRM_MERGE_CONFLICT | 任一记录已被合并（merged_into_id 非空）或已软删除 |
| 400 | CRM_MERGE_CONFIRM_REQUIRED | confirm 不为 true |
| 400 | CRM_MERGE_INVALID_REQUEST | duplicate_ids 为空、超过 5 个、含 master_id |
| 400 | CRM_MERGE_INVALID_FIELD_CHOICE | field_choices 含不可合并字段或指向范围外记录 |
| 404 | CRM_MERGE_NOT_FOUND | 主记录/从记录不存在或不属于当前组织 |
| 403 | CRM_FORBIDDEN | 缺少权限码 crm.company.merge |

preview 与 merge 使用同一套校验与取值函数，差别只在于 preview 不加锁、不写库，
因此「preview 预估行数 = 实际迁移行数」是结构性保证，并有测试断言。

primary 联系人规则补充：降级的前提是「合并后会出现多名 primary」。若主记录与全部从记录中
只有一位 primary，则不降级（修复前无条件降级会出现合并后企业零 primary 的情况）；
出现多名时保留主记录原有的 primary，主记录没有 primary 时按 contact.id 升序保留第一位。
preview 返回的 contacts_primary_to_demote 与实际降级数使用同一函数计算，二者一致。

并发：两个请求同时合并同一从记录时，二者都要按升序对同一行取 FOR UPDATE；
先提交者写 merged_into_id，后到者拿到锁后命中 CRM_MERGE_CONFLICT 并回滚，
不会出现同一批关联数据被迁移两次。

## 与 S2-IAM 的对接点

正式环境由 API 网关校验 JWT 后注入 ActorContext（actor_id / org_id / site_id / permissions）。
本工单先用请求头桩：`X-Actor-Id`、`X-Org-Id`、`X-Site-Id`、`X-Permissions`（逗号分隔）。
`CRM_IAM_MOCK=1`（默认）时未带 X-Permissions 的请求按演示身份授予全部 CRM 权限；
置 0 后只认请求头。合并接口要求权限码 `crm.company.merge`（读接口为 `crm.company.read`）。
对接时把 `crm/core/iam.py:resolve_actor` 换成网关注入即可，接口层无需改动。

变更历史：`crm/audit.py:record_change` 目前是空实现桩，签名已按 action/entity/entity_id/org_id/actor_id/payload
固定；S2 变更历史接口合入后替换函数体即可。

## 测试

```bash
# 需要一个真实 PostgreSQL 16 库（会执行 alembic upgrade head、逐用例 TRUNCATE）
export TEST_DATABASE_URL='postgresql+psycopg://<用户>:<口令>@<数据库主机>:5432/crm_dedup_test'
python -m pytest -v
```

| 验收标准 | 对应用例 |
| --- | --- |
| AC1 查重规则 ≥10 条用例 | tests/test_dedup_rules.py（case01–case14，含 0.5882 与 0.6111 边界）、tests/test_normalize.py、tests/test_dedup_api.py |
| AC2 合并 1 主 2 从、7 表零残留、preview 与实际一致 | tests/test_merge_execute.py::test_merge_moves_rows_of_all_seven_tables_and_preview_matches |
| AC3 并发合并同一从记录：一成功一 409、无重复迁移 | tests/test_merge_concurrency.py（两个线程各自独立会话，真行锁） |
| AC4 uscc 不同 → 409 且数据库零改动 | tests/test_merge_conflicts.py::test_ac4_uscc_conflict_returns_409_and_writes_nothing |

并发用例用 service 层的 `set_after_lock_hook` 把「已持锁未提交」的窗口拉长到可观测，
该插桩在业务代码中默认恒为 None，不改变生产行为。

## 数据与合规

- 业务表统一含 id(UUID)、org_id、site_id、created_at、created_by、updated_at、deleted_at；
  金额以整数分存储（amount_cents），软删除用 deleted_at。
- 测试与演示数据全部为虚构企业、虚构联系人，不含任何真实客户名称、个人信息或真实统一社会信用代码。
- 配置与口令只从环境变量读取，仓库内不含任何真实连接串。
- 无第三方跨境数据 SDK；依赖仅 fastapi / sqlalchemy / alembic / psycopg / pydantic / pytest / httpx。
