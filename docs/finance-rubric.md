# 财报短答评分的离线回归

在 [five62 的五组冻结对照](https://github.com/Jinhong-Luo/TimeGuard-RAG/tree/f929d473524cf694b50a5f0f1c86c0fd393a4e8a/reports/FinanceBench/6.2五组) 上，检验评分规则会放过哪些错误。输入来自 [FinanceBench](https://github.com/patronus-ai/financebench/tree/cc39aeb4afdf33909ee1412188bf89035950c2eb) 公开样本及原批次私有答卷。只做本地评估，未调用生成或评分服务。

## 运行

从仓库根目录运行。需要 Python 3.12，设置 FIVE62 为原批次目录，GOLD 为同批 gold.jsonl 的位置。公开仓库不含私有答卷。没有答卷也可运行人工构造的单元测试。

```bash
export PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1
python -m unittest tests.evals.test_finance_rubric -v
for phase in pilot full; do
  dest="runs/finance-rubric/$phase"
  python scripts/replay_finance_rubric.py --root "$FIVE62" --gold "$GOLD" --mode "$phase" --out "$dest" || exit 1
  python scripts/audit_finance_rubric.py --root "$FIVE62" --out "$dest" || exit 1
done
```

同配置可重新读入已完成的整题，版本或输入变化要用新目录。历史指针对应的答卷、评分请求和汇总必须通过冻结指纹和字段检查。失败与未知保留在历史分母。每个短答的 11 个样本各用 3 种方法评分，缺失、重复或预期标签冲突时停止。

## 评分边界

- [读入](../backend/timeguard/evals/analysis/five62_cards.py)核对 150 题五组共 750 个位置。模型联合通过需要答案正确和实际引用支持同时为真。R、B、D 依次为 16、40、86 题，属于历史实验。
- [造题与独立判据](../backend/timeguard/evals/trials/finance_controls.py)只选 D 组单值短答。参考值须非零且单位可定，开头 185 字符内首个加粗值须精确相等且出现目标年份，已映射的引文须同公司并含目标年报。用分数运算核对等价性，另核对原引文和终止财年。题号、变换名、预期标签和历史评分均不传给判分器。
- [判分](../backend/timeguard/evals/finance_rubric.py)从带符号数字匹配起步，再核对单位换算、终止年度、文件归属，最后比对同分区冻结映射中出现过的文件名与正文指纹。内容指纹按空白归一化。检验范围限于来源与结构，不能判断同一报告中另一段真实引文能否证明主张。对照没有重跑历史模型裁判。
- [独立复算](../scripts/audit_finance_rubric.py)不导入判分器或造题器。按原指针核验历史联合计数，按位置矩阵、实际来源、逐例结果核验分区及分类计数。

## 回归基线

运行代码 `a2dcf76`。23/150 题、15 家公司符合本次规则，调优、开发、历史保留分别 7、6、10 题。全量回归包含试跑所用的 3 道调优题，不合并计算。23 题各派生 3 个合法样本、6 个错误样本、2 个信息不足样本。错误包括反号、量纲变化、数值翻倍、错期、跨公司换引文、保留文件名替换正文。

| 方法 | 错误误收 / 138 | 合法误拒 / 69 | 可判样本实际作出二元判断 / 207 | 信息不足转复核 / 46 |
|---|---:|---:|---:|---:|
| 带符号数字 | 86 | 23 | 199 | 4 |
| 加单位、财年和来源文件 | 21 | 0 | 199 | 46 |
| 再核正文指纹 | 0 | 0 | 199 | 46 |

完整规则明确拒绝 132 个反例，接受 67 个合法样本。另有 6 个反例和 2 个合法样本因百分数附带说明转复核，未计作判对。原始短答中有两例数字和来源可核对，历史模型仍判引文不足。回归题和衍生模板已知，无法估计自然错误率、人工一致率或未见任务能力。
