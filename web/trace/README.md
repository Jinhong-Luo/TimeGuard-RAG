# FinanceBench 逐题回放

构建后有两个可双击打开的离线页面。开发者逐题回放默认展示原题、两组冻结判定和实际回答，切换环节或点击回答编号可检查证据。运行开销与计分说明默认折叠。

财报问答面向使用者。搜索公司、题号或题干关键词，选择一题即可阅读增强版的历史答卷、查看其实际引用的报告和页码。新导出的数据会包含当题实际送达且能绑定到相应编号的摘录。缺少绑定时仅展示可确认的位置。两个页面的右上角或侧栏入口可互相打开同一道题。

修改财报问答页时从[问答模板](../ask/index.html)进入，修改逐题回放时从[回放模板](index.html)进入。两页共用[回答文本渲染器](../shared/markdown.js)。

在服务器项目根目录执行，把示例路径换成要回放的已完成配对目录。导出器读取两组的作答和评分，输出供回放使用的 JSON。

~~~bash
FINANCEBENCH_RUN=runs/financebench-openai-20261125-v2 python3 web/trace/export_trace.py > web/trace/data.json
python3 web/trace/build.py
node web/trace/test.js
~~~

构建器默认读仓库根目录的 `data/financebench/gold.jsonl`，也可用 `FINANCEBENCH_GOLD` 指定。使用与该次运行一致的评分文件。打开 `web/TimeGuard-RAG-逐题回放.html` 即可逐题查看。导出的 JSON、分文件构建目录和离线 HTML 都保存在本地。
