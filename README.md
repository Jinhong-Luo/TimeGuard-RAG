# TimeGuard-RAG

TimeGuard-RAG 是一个面向企业财报查数与可核验指标计算的 RAG + Agent 系统，支持按公司别名和 SEC 披露截止日限定可查范围、追溯原文出处并复算财务指标。RAGFlow v0.27.3 提供 DeepDOC PDF 解析、BGE 向量化、Elasticsearch 混合检索与原生研究图；TimeGuard 在项目层实现索引完整性审计、时态披露日门控、双 Agent 缺项补搜、按需 PDF 原页回读、LangGraph + Decimal 核验计算以及 FinanceBench 五组配对评测。

## 核心评测结果（6.2 五组配对 · FinanceBench 150 题 × 84 份财报）

在 150 道公开题、同一版 **84 份财报（12,013 页 / 33,109 唯一片段）** 冻结索引与统一 **8,000 token** 终答证据预算下开展 2×2 析因 + 上游基线配对评测（生成 `gpt-6.2-sol/low`，独立盲评 `medium`，未知判定保留在分母中，最高同时研究 50 题）。

| 组别 | 策略说明 | 答对且引用支持（联合达标） | 答案正确 | 引用支持 | 定向补搜 | PDF 回读（触发 / 送达页） | 作答中位耗时 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **R** | 冻结上游 RAGFlow v0.27.3 | 16/150 (10.7%) | 23/150 | 31/150 | 0 | 0 / 0 | 349.97 s |
| **A** | 项目基础版（无筛选、无回读） | 11/150 (7.3%) | 19/150 | 24/150 | 0 | 0 / 0 | 304.32 s |
| **B** | 仅开启双 Agent 缺项筛选与补搜 | 40/150 (26.7%) | 51/150 | 74/150 | 118 | 0 / 0 | 510.05 s |
| **C** | 仅开启按需 PDF 原页回读 | 76/150 (50.7%) | 84/150 | 104/150 | 0 | 129 / 241 | 486.83 s |
| **D** | **完整版（筛选补搜 + 按需回读）** | **86/150 (57.3%)** | **93/150** | **111/150** | **118** | **97 / 182** | 590.97 s |

- **关键配对收益（4,000 次 Bootstrap 95% 区间）**：
  - `D − R`（完整版 vs 上游原生）：联合达标 **+70 题（+46.7 pp，95% CI `[38.0, 55.33]` pp）**；剔除 4 道验收题后为 `83/146 vs 16/146`（净增 +67 题）。
  - `D − B`（筛选基础上叠加原页回读）：联合救回 **46 题、退步 0 题**（`40 → 86`，95% CI `[23.33, 38.0]` pp），逐题额外耗时中位数 `61.07 s`。
  - `B − A`（无回读时单开双 Agent 筛选补搜）：净增 **+29 题**（`11 → 40`）；叠加原页回读后（`D − C`），点估计净增 `+10 题`（95% CI `[-0.67, 14.0]` pp，包含零），但**少触发 32 次回读、少送 59 页原页**，且有 11 题仅在两模块同开时达标。
- **跨公司泛化与工程验证**：按公司隔离划分题集，在 **23 题跨公司保留子集** 上，完整版 D 联合达标 **16/23（69.6%）**，上游原生 R 为 **2/23（8.7%）**（净增 +14 题、0 退步）。全部 557 次有证据终答均在 8,000 token 上限内（最大 7,746 token）；在线会话与核验闭环通过 `F01–F20` 20 项工程校验。
- **口径与边界**：以上为独立模型盲评结果，独立人工盲审按计划跳过（Exp 2）；`D − R` 反映当前 CLI 模型桥、原生研究时间预算及 50 题并发条件下的实际表现，会话 API（LangGraph + Decimal）与配对评测为两条独立入口。

### 增量消融验证（2026-12-03：历史时点门控 Exp 4 & 确定性计算 Exp 3）

- **Exp 4 · 历史披露日门控（30 题 × 7 组 = 210 位置）**：全库 **84/84 份财报** 绑定 SEC 官方披露日与冻结 PDF SHA-256（[filing_dates.json](configs/filing_dates.json)）。在 30 道历史时点题（10 题披露前一日 + 10 题沃尔玛/耐克/摩根大通跨年重列 + 10 题合法窗口）上，关闭门控的 `D-no-asof` 有 **29/30（96.7%）** 检索到未来文档（23 题终答收到、16 题引用，原生 `R` 为 `30/30`）；开启门控的 `A/B/C/D/E` 将未来文档检索、送达与引用全部压降至 **0/30（0%）**（泄漏率净降 `96.67 pp`，95% CI `[-100, -90]` pp），合法窗口 **10/10** 送达目标原件。同时观测到在 B 类重列题（合法范围仅 1 份早年报）上，`D` 组虽答对 `7/10` 但仅 `1/10` 引用达标（`B` 组 `6/10`），定位了小文档集下过度 PDF 回读稀释表格引用的问题。
- **Exp 3 · LangGraph + Decimal 端到端计算（E 组 150 题 × 6 组 = 900 位置）**：在 `D` 组（`86/150`）后接入 `LangGraph + Decimal` 核验计算流，全量 `E` 组联合达标 **85/150**（`E − D = -0.67 pp`，95% CI `[-2.0, 0.0]` pp，仅 1 题退步）。150 题中 `86` 题非计算题复用 `D`、`5` 题通过核验计算重答、**59/64 题（92.2%）在核验拦截后通过 Fail-Safe 安全回退至 `D`**（主因：`数值及正负号无法与引用原句核对` 28 次、`数值未落在指定行列` 28 次、`所引原句未出现在证据中` 25 次），验证了安全回退护栏的稳健性，并明确 V2 需在入库阶段输出结构化表格 AST 坐标替代纯文本布局匹配。
- **增量运行/展示归档分支**：[exp/financebench-increment-20261202](https://github.com/Jinhong-Luo/TimeGuard-RAG/tree/exp/financebench-increment-20261202) · [report/increment-20261203](https://github.com/Jinhong-Luo/TimeGuard-RAG/tree/report/increment-20261203)

## 从一个问题读起

| 想看什么 | 从哪里开始 |
| --- | --- |
| 一个请求怎样变成答案 | [会话 API](backend/timeguard/server/app.py) 接收请求，[财报流程](backend/timeguard/research/financial_agent.py) 组织取证、核验、计算与缺参追问。 |
| 哪些财报能参与检索 | [披露日期目录](backend/timeguard/retrieval/catalog.py) 校验原件身份，[范围判定](backend/timeguard/retrieval/scope.py) 从题干和截止日限定公司与文档。 |
| 原生研究结束后怎样补证据 | [增强入口](backend/timeguard/research/live_finance.py) 检查缺项、回读已检索原块，必要时在同一范围补搜一次。[事实筛选](backend/timeguard/evidence/fact_selection.py) 按行验证期间、单位和口径。 |
| 怎么核对并计算一个财务指标 | [表格行](backend/timeguard/evidence/table_rows.py) 保留模型看到的行号与文本，[财务操作数](backend/timeguard/evidence/operands.py) 核对期间、币种和单位并计算结果。 |
| 回答里的引用指向哪段原文 | [证据记录](backend/timeguard/evidence/evidence_layers.py) 保存送入模型的内容，[引用映射](backend/timeguard/evidence/citations.py) 把回答里的编号对应到原文。问答和评分使用同一套映射。 |
| 一份财报如何进入检索库 | [数据准备](backend/timeguard/indexing/data.py)、[入库与接续](backend/timeguard/indexing/ingest.py)、[索引核验](backend/timeguard/indexing/audit_index.py)。 |
| 如何对比原生参照和增强版 | [配对入口](backend/timeguard/evals/financebench_paired.py) 按冻结顺序逐题运行，[独立裁判](backend/timeguard/evals/judge.py) 在作答结束后读取参考答案和实际引用。 |

会话 API 和 FinanceBench 配对评测是两个入口。配对评测启动独立工作进程，直接调用固定版本 RAGFlow 的原生研究图。

## 目录

| 路径 | 内容 |
| --- | --- |
| [backend/timeguard/](backend/timeguard/) | 在线服务、入库、检索、研究流程和证据模块。模型协议在 `llm/`，环境准备在 `operations/`。 |
| [backend/timeguard/evals/](backend/timeguard/evals/) | 配对调度、评分与人工复核。原生基线在 `baselines/`，组件对照在 `trials/`，汇总和诊断代码在 `analysis/`。 |
| [web/showcase/](web/showcase/)、[web/ask/](web/ask/) 与 [web/trace/](web/trace/) | 四视图面试展示台（架构流程 / 三栏财报问答与时间旅行 / 6.2 实验看板 / 精选与全量回放），共用 [主题样式与纯 SVG 图表](web/shared/)。本地具备实验归档时运行 [build.py](web/trace/build.py) 生成离线单页 `web/TimeGuard-RAG-面试展示台.html` 与 `web/TimeGuard-RAG-逐题回放.html`，设计见[重构方案](docs/前端面试展示台重构方案.md)。 |
| [tests/](tests/) | 子目录与后端业务对应。例如，[证据测试](tests/evidence/)覆盖表格、引用与预算，[评测测试](tests/evals/)覆盖调度、评分、基线和组件对照。模型桥的协议测试随 [model_bridge/](model_bridge/) 维护。 |
| [deploy/](deploy/) 和 [configs/](configs/) | 容器、GPU 构建依赖锁、解析配置、披露日期和 FinanceBench 冻结排期。上游提交见 [版本锁](upstream.lock.json)。 |
| [scripts/](scripts/) | 解析运维、访问转发和独立重放脚本。 |
| [timeguard/](timeguard/) | 从仓库根目录运行 Python 的入口，兼容旧版 `timeguard.<模块>` 导入和命令。 |

## 开发与验证

在仓库根目录执行。安装应用依赖可以覆盖 FastAPI 与 LangGraph 相关测试。依赖和应用镜像按 Python 3.12 配置。

~~~bash
python -m pip install -r requirements-app.txt
python -m unittest discover -s tests -t . -v
python -m unittest discover -s model_bridge -v
python -m timeguard.evals.financebench_paired --help
~~~

只改一个模块时可单独运行其测试，例如 `python -m unittest discover -s tests/evidence -t . -v`。

有工程数据的环境可以继续按[部署与入库](docs/部署与入库.md)、[配对评测](docs/配对评测.md)或[逐题回放说明](web/trace/README.md)操作。从之前的版本升级时，为新代码创建新的运行目录。评测会校验源码、索引和数据的指纹。

本地归档从 `reports/阅读索引.md` 开始查阅。实验汇总和逐轮分析存入 `reports/`，逐题轨迹存入 `runs/`。这两个目录都由 Git 忽略。仓库提供评分实现、排期和部署输入。此前公开的冻结版本仍可在 Git 历史中查阅。

目录划分参考了 Onyx 按能力组织后端、将前端和部署单独放置的做法。[Onyx 后端源码](https://github.com/onyx-dot-app/onyx/tree/main/backend/onyx) · [固定版本的 RAGFlow](https://github.com/infiniflow/ragflow/tree/v0.27.3)
