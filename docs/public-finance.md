# 原表取数与跨期财报核验

在 RAGFlow v0.27.3 主链路外增加两个离线工具。输入为已提供的表或已摘录的原表行，不调用模型，亦未替换线上检索。以下是同一版程序（[8682258](../backend/timeguard/research/table_program.py)）的结果，不能与问答盲评或模型排行榜直接比较。

## 用 FinQA 检查行列选择

[FinQA](https://github.com/czyssrs/FinQA/tree/0f16e2867befa6840783e58be38c9efb9229d742) 公开 dev 含 97 家公司的 883 题。固定两数运算模板，只换取数方法。A 依次读前两个有效数字。B 用问题词匹配行列标题，再按期间和分子分母方向选值。只给问题和原表。先封存两个预测文件，再调用原版 `code/evaluate/evaluate.py` 的 `evaluate_result`，无效程序保留在分母。按行计算的指标由项目另加，要求所有操作数都对应其单元格，行集合与标注完全一致。

| 同题计数 | A | B | 新增 | 退步 |
|---|---:|---:|---:|---:|
| 算式可执行 | 867 | 870 | 3 | 0 |
| 官方执行答案正确 | 45 | 204 | 168 | 9 |
| 官方符号程序等价 | 41 | 183 | 150 | 8 |
| 匹配证据行 | 111 | 318 | 214 | 7 |
| 答对且匹配证据行 | 35 | 175 | 143 | 3 |

剔除小试涉及的 2 家公司单列观察，其余 95 家公司联合通过 34→170/865。需要文本证据的 341 题全部保留，B 即使算对 19 题也不能通过证据检查。程序生成中位耗时由 0.035 增至 0.171 毫秒。结果来自开发集，未运行私有测试。

## 追查跨财报口径不一致

[Vals 公开仓库](https://github.com/vals-ai/finance-agent-v2/tree/88867d772a7a4d0e0299985760f3fb338f352c0e) 与 [HF v2.1](https://huggingface.co/datasets/vals-ai/finance_agent/tree/5cb3b88c7fdc51d7320a96dd0ec81ea0cb0ff91c) 的 27 个问题及准则逐项相同。选择 General Quantitative Analysis 整类 3 题。人工摘录 5 家公司 6 份 10-K 的财务行，程序根据问句决定公司、年份与公式，按提交日回查并记录原表行。将每家公司仅查最新报告改为缺值时查旧报告，所需操作数有据可查由 27/32 到 32/32，完整可算由 2/3 到 3/3。按公开准则的显示精度逐项核验，全部答对且有据均为 2/3。CZR 用租赁融资本金与利息的现金支付额近似租金，金额和增长率均偏离公开口径。补齐资料无法消除定义差异。这里未运行在线工具、模型或官方裁判。

## 离线复核

在私有运行根目录设置 `B`。输入包括 `raw/finqa-dev.json`、`raw/finqa-evaluate.py`、`raw/fab-public.csv`、`raw/vals-questions.csv`、`ids.json` 和 `filings/rows.csv`。前四项分别由上述固定版本的 dev、官方评分器、v2 仓库 data/public.csv 及 HF questions.csv 得到。官方评分器有固定 SHA-256 白名单。用 Python 3.12、numpy 2.2.6、sympy 1.14.0、tqdm 4.70.2。

- ids 文件用 dev 键按原序映射题号至分组。公司 C、V 是 pilot，其他公司 2018 至 2019 年为 late，其余为 other。vals 键为从 1 开始计数的 [4, 5, 6]。
- 财报行表头用 `ticker,filed,doc,url,line,metric,fy,unit,value`，每行是一份原件中某指标某财年的数字，filed 是 SEC 提交日。单位支持 USD_k、USD_m、week。数值、行号、原始题目和运行日志只保存在私有实验目录，未放入源码。财报来源和具体字段见随实验保存的报告。
- 原样、等值改写与故障分开。655 道可替换异值列的题各注入错列和丢失引用，再用原样与等值作对照。校验整表出现只能确认这个值在表里，校验坐标拦下全部 1,310 个注入错误，对照误拒 0/1,310。另对 3 道跨报表题首项分别篡改披露日、公司、单位，拦下 9/9，对照误拒 0/6。均为构造样例，不是线上故障率。

~~~bash
# 在新目录准备输入。先跑小试再正式预测，评分阶段才用参考标签。
python -m timeguard.evals.public_finance "$B" prepare
python -m timeguard.evals.public_finance "$B" predict --pilot
python -m timeguard.evals.public_finance "$B" score --pilot
python -m timeguard.evals.public_finance "$B" predict
python -m timeguard.evals.public_finance "$B" score
python -m timeguard.evals.audit_public_finance "$B"
~~~

复算另外实现数值解释器，按原表重算全部操作数、日期、来源和财务公式。符号等价仍由官方函数判断。运行时禁用 Python 优化模式，避免跳过断言。
