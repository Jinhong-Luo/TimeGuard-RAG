# TimeGuard-RAG

**财报里找到了正确数字，能按引用独立复算吗？** TimeGuard-RAG 按公司和披露日期限定检索范围，补齐财报证据，把回答中的引用编号映射回实际原文。

RAGFlow v0.27.3 提供 DeepDOC 解析、BGE 向量化、Elasticsearch 混合检索和原生研究图。项目实现索引审计、范围约束、缺项筛选与补搜、PDF 原页回读、引用映射和配对评测。

[原表取数工具与离线对照](docs/财报取数复核.md)　固定 64 道计算候选题的选数和实收材料，能逐项核对来源并执行算式的题数由 5 增至 11。包含把营业利润率误当成 EBITDA 利润率的反例。

## 一分钟看案例

[离线演示](docs/interview/index.html) · [完整对照表与实验限制](docs/interview/README.md)

在 GitHub 打开演示文件，点击 **Download raw file** 后双击下载的 HTML。无需启动服务、下载原始数据或配置模型密钥。先看 CVS 的两年净值，再切到 Block，检查引用能否支持单位换算。页面为脱敏案例摘要，完整版的逐题原文依赖本地归档。

![TimeGuard-RAG 离线案例首页](docs/interview/preview.png)

## 处理流程

```mermaid
flowchart TD
  A[财报原件与披露目录] --> B[解析和索引审计]
  B --> C[限定范围检索]
  C --> D[核对缺项]
  D -->|有缺项| E[原范围至多补搜一次]
  D --> F[按需回读 PDF 原页]
  E --> F
  F --> G[按编号作答与引用核对]
```

## 同题评测

在 84 份财报上评测 FinanceBench 的 150 道公开题。联合通过要求答案正确、实际引用足以支持答案。同系列模型隐藏组别盲评，未完成独立人工盲审。

| 统一作答流程 | 关闭原页回读 | 开启原页回读 |
| --- | ---: | ---: |
| 关闭筛选补搜 | A　11/150 | C　76/150 |
| 开启筛选补搜 | B　40/150 | D　86/150 |

**B → D** 增加原页回读后，46 题改善，0 题退步。**C → D** 净增 10 题，95% 区间含零，输入增加约 477 万 token。原生参照组 R 有调用异常，单独列在[五组明细](docs/interview/README.md)中。

D 组的 86 题来自离线研究流程。在线会话的 LangGraph 与 Decimal 核验另行验证，程序核验覆盖 5/64 道计算候选题。

## 从一个问题读起

| 想看什么 | 从哪里开始 |
| --- | --- |
| 一个请求怎样变成答案 | [会话 API](backend/timeguard/server/app.py) 接收请求，[财报流程](backend/timeguard/research/financial_agent.py) 组织取证、核验、计算与缺参追问。 |
| 哪些财报能参与检索 | [披露日期目录](backend/timeguard/retrieval/catalog.py) 校验原件身份，[范围判定](backend/timeguard/retrieval/scope.py) 从题干和截止日限定公司与文档。 |
| 原生研究结束后怎样补证据 | [增强入口](backend/timeguard/research/live_finance.py) 检查缺项、回读已检索原块，必要时在同一范围补搜一次。[事实筛选](backend/timeguard/evidence/fact_selection.py) 按行验证期间、单位和口径。 |
| 怎么核对并计算一个财务指标 | [表格行](backend/timeguard/evidence/table_rows.py) 保留模型看到的行号与文本，[财务操作数](backend/timeguard/evidence/operands.py) 核对期间、币种和单位并计算结果。 |
| 回答里的引用指向哪段原文 | [证据记录](backend/timeguard/evidence/evidence_layers.py) 保存送入模型的内容，[引用映射](backend/timeguard/evidence/citations.py) 把回答里的编号对应到原文。问答和评分使用同一套映射。 |
| 一份财报如何进入检索库 | [数据准备](backend/timeguard/indexing/data.py)、[入库与接续](backend/timeguard/indexing/ingest.py)、[索引核验](backend/timeguard/indexing/audit_index.py)。 |
| 如何对比原生参照和增强版 | [配对入口](backend/timeguard/evals/financebench_paired.py) 按冻结顺序逐题运行，[盲评入口](backend/timeguard/evals/judge.py) 在作答结束后读取参考答案和实际引用。 |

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
