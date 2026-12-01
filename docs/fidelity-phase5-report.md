# Phase 5 多轮保真开发与验收记录

> 本文保留上轮验收事实。后续新增的多长度矩阵、真实布局测量、输入草稿修复及七成工作包交付，见 `fidelity-phase6-report.md` 与 `fidelity-70-checklist.md`；不要将本文当作最新覆盖范围。

日期：2026-12-01。数据性质：工程 API / 浏览器回归、固定 fixture、离线合成探针；全部非正式，无真实模型或用户研究数据。

## 仓库审计与隔离

本任务在新克隆的 `work/CHI` 中开发，分支 `feat/verified-fidelity-phase5`，继承 `origin/fidelity`。没有访问其他本地项目、覆盖已有配置或数据库，没有 push、merge 或部署；修改保留在本地工作树，未创建提交。

- 重新 `git fetch origin` 后：`main = 4e41868926f4d860896d5b704ab176baea3df86c`。
- `fidelity = 9151d98b15dfcd47c87d6a87b69ff39650fe43b2`，相对 main ahead 4 / behind 0。
- GitHub connector 重新确认 PR #3 已合并；本次查询没有开放 PR。
- 分支原有 7 个新增文件与任务书一致，`candidate_api.py` 未被 fidelity 分支修改。安装脚本只做静态审查和纯函数测试，没有执行安装。
- 工作区起初没有仓库。`clone --no-checkout` 后的 staged deletion 是尚未检出的克隆状态，并非用户删文件。系统 Git 不支持 `switch` / `branch --show-current`，改用兼容的 `checkout -b` / `symbolic-ref --short HEAD`，未执行 reset 或清理。
- `1.md` 已完整阅读，原文件已是 Markdown。读过 markitdown skill 与 Windows 工作流，无需对 Markdown 做 Office/PDF 转换。

### 已有 / 本轮增量 / 仍待完成

| 能力 | 本次审计 | 本轮处理 |
| --- | --- | --- |
| 三日行程、自然语言 Mock/LLM、候选预览、Diff、锁 | 已存在 | 复用；未扩充旅游目录 |
| 持续需求确认、替换、停用、版本及人工核验 | PR #3 已有 | 添加独立快照核验、未知覆盖率、版本绑定回归 |
| 受限 Patch 重放与持久状态保持率 | PR #3 已有 | 保留旧字段，添加 v2 适配层、精确派生证据与全量导出 |
| Pareto/TOPSIS 扩展 | fidelity 分支离线代码 | 审查、补拒绝条件、改影子输出、与旧排序对照 |
| 多轮研究任务与 A–D 合同 | 已存在 | 复用 6 类合同；新增真实应用 fixture 的 19 操作证据链 |
| 布局测量、真实开放语义与用户体验 | 独立证据不足 | 明确未知；未用结构检查代替 |

## 修改文件与能力

| 文件 | 具体增量 |
| --- | --- |
| `backend/verified_fidelity.py`（新增） | v2 指标与四态状态、独立任务/API断言、历史目标覆盖率、完整 payload 叶 Diff、组件 ID/类型/实体/父关系、SHA/源码哈希/环境与非正式标记 |
| `backend/fidelity.py` | 复用原重放；授权与重放可用路径取交集；直接范围和精确派生值分开；损坏快照返回结构失败证据 |
| `backend/fidelity_metrics.py` | 身份比较加入 entityId/parentId；派生声明不能授予整棵子树豁免；Pointer 转义校验 |
| `backend/governance_api.py` | 已有报告增量附上 `verified` 和可重放快照/授权；结构检查使用明确名称；旧别名留作兼容，不能解释成端到端功能 |
| `backend/multiobjective_optimizer.py` | `constraint-first-pareto-topsis-v2-shadow`；已知目标/功能/结构失败不能交易；重复 ID/异常权重检查；缺失/常量维度原因；保留旧 score/method/metrics/order |
| `evaluation/run_advanced_eval.py` | 未验证结构不能成为合法候选；已知失败断言排除；输出明确非正式 |
| `evaluation/run_verified_fidelity.py`（新增） | 独立临时 SQLite、固定杭州三日目录 fixture、19 操作/10 局部编辑、负向攻击、API 断言、状态证据 JSON/CSV、逐轮 checkpoint 和失败日志 |
| `tests/test_verified_fidelity.py`（新增） | 20 项独立证据/未知/派生越权/损坏快照/身份关系/影子排序/正确遗忘 API 测试 |
| `tests/governance-ui.cjs` | 增量断言 v2 导出、未知与覆盖率、390px 保真面板、重启后完整业务/展示/锁状态保持；修正截图等待，避免保存加载画面 |
| `src/features/agentic-editor/FidelityPanel.tsx` | 在已有面板加入逐版本新目标/历史目标覆盖/功能/布局列；未知原因、证据来源、逐路径 before/after 与分类 |
| `src/features/agentic-editor/governanceTypes.ts`, `governance.css` | v2 类型；未知采用中性色；移动表格内部滚动 |
| `docs/fidelity-study-alignment.md`（新增） | PPT A/B/C 与当前共享历史 A–D 的因素区别及后续提案 |
| `docs/verification/phase5/`（新增） | 本轮非正式样例、双次重放对照、原始命令记录与截图 |

`backend/candidate_api.py`、正式 `methods.json`、任务、Prompt、分析链及冻结哈希均无变更。没有生产排序开关需要打开：本轮完全没有接入生产排序。

## 指标定义与独立性

v2 主指标使用断言**数量比例**，不把 advanced 中可加权的规则分混成同一实验终点。旧 `rules-v1` 和 advanced 代理仅是候选对照字段。

| 指标 | 本轮口径与限制 |
| --- | --- |
| goalCompletionRate | 独立任务断言通过数 / 实际可判定数；产品没有 oracle 时 null。确认偏好的工具动作通过，只证明登记成功，不证明偏好语义实现 |
| activeGoalRetentionRate | 独立校验通过数 / 可校验活跃目标数，同时输出 verifiedGoals/activeGoals、unknownGoals、coverage；有未知且其余通过时整体状态仍为 unverified |
| unauthorizedChangeCount | 实际完整 payload 叶 Diff 对独立任务授权路径；正常产品受限编辑用保存选区与 guard 重放；派生值必须精确匹配，不接受候选自报子树 |
| protectedStateRetentionRate | 未获授权、未被精确派生解释的叶字段中原值保持数 / 分母；数组增删、空容器、类型和新增/删除均计入。包括不可变目录等持久字段，故不能单看高比例；同时看精确越权路径。全状态恢复授权覆盖全部字段时无保护分母，返回 null |
| componentIdentityRetention | 注册组件 ID、kind、entityId、parentId 的匹配；合法跨时段也可能改变关系，单独报告，不直接等价为越权 |
| functionalRegressionRate | **通过率**：真实执行 API/浏览器功能断言通过数 / 实际运行数，名称沿用任务书；不是“失败率”。本链每轮执行一个保存状态 GET 断言；独立浏览器 4 组另有证据，不自动写为每轮功能全覆盖 |
| layoutNonTargetShift | 本轮没有同视口同组件前后几何采集，始终 null；390px 无整页溢出不等于布局位移已测量，更不是 CLS |
| latencyMs / tokenUsage / costEstimate | 记录本次 API 操作墙钟；无模型 usage/费用，后二者 null。不能将无模型测试当真实模型免费/零成本结果 |

证据包含 `source`、`evidenceId`、`methodVersion`、Git HEAD、dirty 状态、6 个实现源码哈希和 Python/依赖版本。HEAD 是继承基线而非未提交修改的新 SHA；源码哈希补充绑定本轮实现。

产品端独立酒店原值比较与 DayCard 原始快照比较可核验；DayCard 身份查找仍复用注册表，已明确来源。时段/卡片保留及费用需求若没有独立 oracle，仍可显示已有守卫结果，但 v2 独立指标保留 unknown。人工标签只用于指定版本，绝不传播到后续轮。

## 本次实际测试

环境：Windows，Python 3.12.14，Node 24.15.0，pnpm 11.25.0；FastAPI 0.165.0、httpx 0.29.0、jsonschema 4.26.0、uvicorn 0.55.0、Pydantic 2.14.3。新建项目虚拟环境，按原 requirements 安装；前端按原 lockfile 安装。httpx/Starlette 产生弃用提示，当前测试可运行，没有为了提示变更依赖约束。

| 独立检查 | 基线 | 本轮增量后 |
| --- | --- | --- |
| `pnpm build` | 通过 | TS + Vite 通过 |
| `python -m unittest discover -s backend -p "test_*.py"` | 328 项，327 通过 / 1 失败 | 同为 328 项，327 通过 / 1 失败（121.475 秒） |
| `python -m unittest discover -s tests -p "test_*.py"` | 11 项通过 | 31 项通过，含新增 20 项 |
| `node tests/governance-ui.cjs` | 4 组通过 | 4 组通过，浏览器异常 0 / 外部请求 0；桌面、390px、真实服务重启 |
| `node tests/evaluation-metrics.cjs` | 75 项通过 | 75 项通过 |
| `pnpm test:evaluation` | 研究资产阶段失败 | 指标 75 项及内嵌 Python 24 项通过后，research-assets:318 失败 |
| `pnpm test:research` | 同类失败 | 同一冻结就绪断言失败 |
| `research/readiness_audit.py` | 非就绪 | formalExperimentReady=false；runtime hash stale，Rscript unavailable |
| `run_contract_pilot.py --all-families` | 本轮复用检查 | 6 类 × 4 方法 = 24 episode、120 轮合同通过 |
| `run_advanced_eval` 原合成文件 | 未作正式实验 | 2 条合成候选；已知目标失败者排除，1 条可排序；仅管线演示 |
| `git diff --check` | — | 通过 |

后端失败的原因为 `backend/test_integrations.py:62`：Windows 的 st_mode 显示 0666，原测试断言 POSIX 0600（438 != 384）。没有改断言、删测试或声称密钥 ACL 已验证。研究失败是原有 `runtime verification analysis-contract hash is stale`，本机同时没有注册的 Rscript；没有放宽门槛或更新冻结哈希。两者均不是本轮新增功能通过的证据。

原始命令输出位于 `docs/verification/phase5/logs/`，含基线、首次失败调试记录和最终结果。新增单测首次运行曾因预期路径顺序写反失败，已按函数规定的排序纠正为 ['', '/a']；最终扩展至 31 项通过。初次移动截图捕捉到加载态，已增加指标出现等待并重跑；交付截图为已加载面板。

## 连续任务与结果

交付样例见 `docs/verification/phase5/run-1/` 和 `run-2/`。初始 fixture 为真实 `demo-sessions` 接口生成的杭州三日、2 人、2026-12-10 起、预算输入 6000；包含 9 个活动、酒店、目录和真实 UI/业务结构，不是两个抽象活动。

连续操作依次为：保留酒店 → 预算上限5000 → 锁第一天 → 登记轻松偏好 → 第三天指定时段描述 → 第二天单卡时间 → 替换旧偏好 → 第三天单卡描述 → 停用新偏好 → 第二天描述 → 第三天地点 → 第二天描述 → 撤销 → 恢复 → 四次后续单卡描述 → 第二客户端预算4900。共 19 操作，10 次受限局部编辑。

- 两次独立运行各 19/19 操作断言通过，10/10 局部编辑通过；已测授权差异为 0，非空保护分母的原值保留率为 1。
- 每次历史核验共 71 个可判定结果通过，另有 5 个未知自由文本偏好机会；合计覆盖 71/76（93.42%）。这些是重复的逐轮断言机会，不是 71 个独立研究目标/受试者。
- 每次执行 19 个 API 保存状态读取断言，19/19 通过；不表示每轮所有 GUI 交互功能都已覆盖。
- 10/10 负向请求按预期拒绝且正式快照/版本数不变：预算越权、祖先替换、ID 破坏、数组新增、Pointer 逃逸、锁定日期修改、保留酒店冲突、旧版本写入、恢复未确认、双客户端旧候选提交。
- 预览/丢弃候选没有正式状态副作用；独立 Store 重开核对完整记录；浏览器脚本另行执行真实服务停止/重启与刷新，核对完整持久状态。
- 新增 API 测试进一步执行“保护时拒绝→明确替换酒店保留目标→新酒店实际写入成功”，以及“保护组件时拒绝→停用目标→实际候选生成成功”。这证明结构化目标确实退出守卫，不只是界面状态改成 superseded/retired；不能据此声称模型已语义遗忘。
- 只在离线副本注入的 day1.note 和 showBudgetDetails 两处损坏均被准确定位，未经保存。该样例演示失败定位能力，不能计为模型自然产生的错误。
- 两次初始 fixture SHA256 均为 `f52e93783d8ef9e3646188728f096cbb10c7784f549d7129e10bc0ad71a07c46`，源码哈希、逐轮指标一致；原始快照仅需求 createdAt 不同，去掉明确列举的三条时间戳后业务/展示/目标状态一致。没有要求耗时、候选缓存 ID 或创建时间逐字节相同。
- run-1 操作延迟为 289.401–2883.812 ms；本机非正式墙钟，包含验证与存储，不包含 LLM，不能用于方法效率结论。

### 旧排序与影子排序

同一实际 Mock 候选批次的旧分数完全保留。旧规则排名依次为：minimal_change（0.8733）、experience_first（0.8533）、efficiency_first（0.82）。影子排名为 minimal_change（0.778571）、efficiency_first（0.721429）、experience_first（0.25）。两套分数尺度不同，不可相减解读改进。新排序没有独立语义标签，`independentGoalsAvailable=false`。

合成反例另证明：明确未完成新目标的“小改动”候选不能压过已完成目标候选；非法、结构失败、功能失败也不能被 Pareto 分数重新接纳。这是算法安全合同，不是实际语义准确率提升结果。

## 可复现命令

在仓库根目录运行，选择不存在的新结果目录：

```powershell
pnpm build
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
.\.venv\Scripts\python.exe -m evaluation.run_verified_fidelity --out results/drafts/my-verified-run-1
.\.venv\Scripts\python.exe -m evaluation.run_verified_fidelity --out results/drafts/my-verified-run-2
.\.venv\Scripts\python.exe evaluation/run_contract_pilot.py --all-families --output results/drafts/my-contract.json
node tests/governance-ui.cjs
```

新 runner 在导入应用前设置临时数据目录和空凭据，fixture 请求固定；临时 DB 不进入交付。输出已有时拒绝覆盖，每轮进度写 progress.json；异常保留 failure.json 和部分证据。服务端 previewId 重启后过期，离线重放应使用保存的选区、Patch、初始状态和脚本，而非重用缓存 ID。

浏览器默认检查 8016 端口空闲，验证 projectRoot/PID，仅停止自己启动的测试服务。`PLAYWRIGHT_MODULE_DIR`、`UI_BROWSER_PATH`、`UI_OUTPUT_DIR` 可配置，详见脚本与 `tests/README.md`。

## 结论边界与下一阶段

本轮具体强化的是**完整持久状态与授权范围保真、历史目标的可核验性和未知覆盖率、版本/失败保护及解释能力**；并为结构、语义、功能、布局建立了不同的证据通道。

尚不能成立的结论：真实 LLM 长程语义保持更好；保真不随轮数下降；TOPSIS 优于旧规则；界面视觉无位移；用户更满意或恢复成本更低。固定守卫 fixture 没有出现已测状态失真，不能外推到模型、任务总体或用户。

下一步：增加预先冻结的 5/10/20 轮多任务与对抗 oracle；采集同视口 DOM、输入草稿/焦点/滚动状态及更多真实功能断言；对关键轮做独立双人语义标注；经审核修复冻结哈希绑定和精确 R 环境；明确模型版本、单价、预算并取得授权后运行小规模真实模型 pilot；最后按原协议开展方法比较与用户实验。课程 PPT 对齐见独立文档，本轮不替代正式 A–D 协议。
