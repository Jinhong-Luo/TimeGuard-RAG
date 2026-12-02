const architectureNodes = [
        {
          no: "01", title: "DeepDOC 入库与索引审计", layer: "base", layerName: "RAGFlow 底座 + 审计",

          file: "backend/timeguard/indexing/audit_index.py",
          why: "单纯“解析成功”会隐藏漏页与重复块计数；通过按任务重建连续页段并校验唯一片段 ID 与位置摘要，确保底层证据可追溯到 PDF 物理页。",

        },
        {
          no: "02", title: "公司别名与披露日门控", layer: "time", layerName: "时态门控",

          file: "backend/timeguard/retrieval/scope.py",
          why: "2022 年报可能重列 2020 年数据；必须将“数据所属期间”与“实际披露日 (as_of)”分离，严禁从财年反推披露日。",

        },
        {
          no: "03", title: "原生 Agentic 混合研究", layer: "base", layerName: "RAGFlow 底座",

          file: "RAGFlow v0.27.3 (冻结提交 8090ffd8)",
          why: "复用开源成熟的查询规范化、检索与充分性判断，将项目精力集中在财报场景最致命的证据残缺与引用错配问题上。",

        },
        {
          no: "04", title: "双 Agent 缺项检查与补搜", layer: "brand", layerName: "TimeGuard 自研",

          file: "backend/timeguard/research/live_finance.py",
          why: "原生 top-k 易截断关键行或返回摘要碎片。先由问答 Agent 标缺项，筛选 Agent 回读索引原文，仍缺才在合法范围内补搜一次。",

        },
        {
          no: "05", title: "按需回读 PDF 原页重答", layer: "pdf", layerName: "按需 PDF 回读",

          file: "backend/timeguard/research/pdf_excerpt.py",
          why: "当草稿仍缺少完整财务报表、年份列或千/百万单位时，按缺失词 IDF 定位允许 PDF 的连续两页原版布局文本并重答。",

        },
        {
          no: "06", title: "证据核验 · Decimal · 会话服务", layer: "calc", layerName: "核验计算与服务",

          file: "backend/timeguard/evidence/operands.py & server/app.py",
          why: "防止 LLM 算术幻觉、年份串列与单位错配；通过 FastAPI + SQLite 提供可续接的多轮问答与工程容错。",

        }
      ];
const read=id=>JSON.parse(document.getElementById(id).textContent);
const bench=read("bench-data"), questions=read("ask-data"), dates=read("filing-dates");
const main=document.querySelector("#view"), nav=document.querySelector("#nav");
const tabs={arch:"架构流程",ask:"财报问答",bench:"实验看板",trace:"逐题回放"};
function el(parent,tag,value,cls){
 const n=document.createElement(tag); if(value!=null)n.textContent=value;
 if(cls)n.className=cls; parent.append(n); return n;
}
function button(parent,label,fn){el(parent,"button",label).onclick=fn}
function link(parent,label,href){const a=el(parent,"a",label,"tg-nav-item");a.href=href;return a}
function table(parent,rows){
 const t=el(el(parent,"div",null,"tw"),"table");
 for(const [i,row] of rows.entries()){const tr=el(t,"tr");for(const cell of row)el(tr,i?"td":"th",cell)}
}
function detail(parent,title,value){
 const d=el(parent,"details");el(d,"summary",title);el(d,"pre",JSON.stringify(value,null,2));
}
function route(tab,key,value){const p=new URLSearchParams({tab});if(key)p.set(key,value);location.hash=p}
const replay=id=>document.body.dataset.replay+"#q="+id;
function architecture(){
 const hero=el(main,"section",null,"tg-hero");el(hero,"h1","企业财报问答与可核验计算");el(hero,"p","RAGFlow 原生研究流程与 TimeGuard 证据核验");
 button(hero,"体验财报问答",()=>route("ask"));button(hero,"查看消融实验",()=>route("bench"));
 const grid=el(main,"div",null,"tg-kpi-grid"),s=bench.summary.全部;
 for(const [name,value] of [["完整版联合达标",s.各组.D.联合达标+" / "+s.各组.D.题数],["冻结索引 · 财报 / 页 / 唯一片段",[bench.index.document_count,bench.index.pages,bench.index.verified_document_totals.unique_available_chunk_count].join(" / ")],["PDF 回读净增",s.配对.DB.joint.净增+" 题"],["工程检查通过",Object.values(bench.checks).filter(x=>x.passed).length]]){
 const card=el(grid,"div",null,"tg-kpi");el(card,"div",name,"tg-kpi-label");el(card,"strong",value,"tg-kpi-value")}
 const track=el(main,"div",null,"tg-flow-track"),panel=el(main,"section",null,"tg-card");
 function show(node){panel.replaceChildren();el(panel,"h2",node.title);el(panel,"b",node.layerName);el(panel,"p",node.why);el(panel,"code",node.file);button(panel,"查看相关案例",()=>route("ask","q",["financebench_id_05915","time","financebench_id_01079","financebench_id_00460","financebench_id_02024","decimal"][architectureNodes.indexOf(node)]))}
 for(const node of architectureNodes)button(track,node.title,()=>show(node));show(architectureNodes[0]);
 const boundary=el(main,"section",null,"tg-card");el(boundary,"h2","工程职责边界");
 table(boundary,[["RAGFlow 原生底座","TimeGuard 项目层"],["DeepDOC 分块解析","入库审计、公司与披露日门控"],["BGE 向量化","期间重排、双 Agent 缺项补搜"],["ES 混合检索","按需 PDF 原页回读"],["原生 Agentic 研究图","LangGraph 与 Decimal 核验、会话容错"]]);
}
function incrementalResults(parent){
 const results=bench.increment;
 const card=el(parent,"section",null,"tg-card");
 el(card,"h2","确定性计算与财报披露日");
 el(card,"p","同一批 150 道公开题，D 组答对且引用充分 86 题，增加计算核验的 E 组为 85 题。E 组实际重新作答 5 题。两组沿用同一套模型盲评。");
 const publicRows=Object.entries(results.公开题);
 const groups=["R","A","B","C","D","E"];
 const joint=([answer,citation])=>answer===true&&citation===true;
 table(card,[["公开题",...groups],["答案与引用均达标",...groups.map(g=>publicRows.filter(([,arms])=>joint(arms[g])).length+" / 150")]]);
 const details=el(card,"details");
 el(details,"summary","查看 150 题逐配置评分");
 const mark=v=>v===true?"通过":v===false?"未通过":"待核";
 table(details,[["题号（答案 / 引用）",...groups],...publicRows.map(([id,arms])=>[id,...groups.map(g=>arms[g].map(mark).join(" / "))])]);
 el(card,"h3","30 道时点题");
 el(card,"p","开启截止日过滤的 D 组没有检索到未来文档。关闭过滤后，29 题检索到未来文档，其中 23 题将未来文档送入终答，16 题在答案里实际引用。");
 const timeGroups=[...groups,"D-no-asof"];
 const timeRows=Object.entries(results.时点题);
 table(card,[["题数（共 30）",...timeGroups],...["检索到未来文档","终答收到未来文档","引用了未来文档"].map((name,i)=>[name,...timeGroups.map(g=>timeRows.filter(([,row])=>row.配置[g][i]).length)])]);
 const matrix=el(card,"details");
 el(matrix,"summary","查看 T01 至 T30 的逐题矩阵");
 el(matrix,"p","每格依次记录检索、送达、引用是否出现未来文档。引文映射不完整时另行标注。");
 table(matrix,[["题号","公司","截止日",...timeGroups],...timeRows.map(([id,row])=>[id,row.公司,row.截止日,...timeGroups.map(g=>{
  const values=row.配置[g];
  return values.slice(0,3).map(b=>b?"有":"无").join(" / ")+" · "+values[3];
 })])]);
}

function dashboard(p){
 incrementalResults(main);
 const key=p.get("split"),s=bench.summary[key]?.各组?bench.summary[key]:bench.summary.全部;
 el(main,"h1","五组配对消融实验");for(const [name,set] of Object.entries(bench.summary))if(set.各组)button(main,name+" ("+set.各组.D.题数+")",()=>route("bench","split",name));
 for(const [kind,label] of [["bars","联合达标与答案正确"],["forest","配对差值与 95% 区间"],["cost","联合达标率与成本"]]){
 const card=el(main,"section",null,"tg-card");el(card,"h2",label);const plot=el(card,"div");function draw(axis){plot.replaceChildren(experimentChart(kind,s,axis))}if(kind==="cost")for(const axis of ["耗时中位秒","input","pages"])button(card,axis,()=>draw(axis));draw("耗时中位秒")}
 table(main,[["组别","缺项筛选与补搜","按需 PDF"],["R","上游原生","上游原生"],["A","关","关"],["B","开","关"],["C","关","开"],["D","开","开"]]);table(main,[["组别",...Object.keys(s.各组.D)],...Object.entries(s.各组).map(([k,v])=>[k,...Object.keys(s.各组.D).map(col=>v[col])])]);detail(main,"模块交互效应",s.交互);
 el(main,"p","模型盲评结果，本批已按计划跳过人工审查。D−R 反映当前 CLI 模型桥、上游时间预算及并发条件。全量 D−C 联合差值区间包含零。");
 const categories=[["入库与索引审计",2],["范围与披露日",6],["证据筛选与补搜",10],["证据交付与计算",13],["会话续接与幂等",16],["服务容错",20]];
 let start=0;
 for(const [name,end] of categories){
   const card=el(main,"section",null,"tg-card");el(card,"h3",name);
   for(const [code,result] of Object.entries(bench.checks).slice(start,end))
     detail(card,code+" · "+(result.passed?"通过":"失败")+(result.assertion_cases?" · "+result.assertion_cases+" 项断言":""),result);
   start=end;
 }
 const subsetIds=questions.filter(q=>key==="剔除验收题"?!bench.pilots.includes(q.id):!["test","dev","tune"].includes(key)||bench.splits[q.id]===key);
 const matrix=new Map();
 for(const q of subsetIds){
 const {C,D}=bench.arms[q.id],cp=C.pdf_pages,dp=D.pdf_pages;
 const label=!cp.length&&!dp.length?"两组均未送达":!cp.length?"仅 D 送达":!dp.length?"仅 C 送达":JSON.stringify(cp)===JSON.stringify(dp)?"送达相同页":"送达不同页";
 const row=matrix.get(label)||[0,0,0],pass=v=>!!(v.answer_correct&&v.citation_support);
 row[0]++;if(pass(D)&&!pass(C))row[1]++;if(pass(C)&&!pass(D))row[2]++;matrix.set(label,row)}
 el(main,"h2","D 与 C 的 PDF 物理页定位");table(main,[["送达情况","题数","D 救回","D 退步"],...Array.from(matrix,([k,v])=>[k,...v])]);
 el(main,"h2","实验设计与评测纪律");table(main,[["控制项","冻结条件"],["证据预算",bench.budget+" token"],["数据隔离","按公司划分调优、开发、保留子集"],["计分","引用映射到实收原文，未知与超时保留在分母"],["完整性审计",bench.index.audit_report_sha256]]);
 detail(main,"实际桥接用量",bench.summary.实际桥接用量);
 spotlights();el(main,"h2","逐题对照");
 const company=el(main,"select"),pair=el(main,"select"),change=el(main,"select"),search=el(main,"input"),list=el(main,"div");search.placeholder="题号或题干";
 for(const c of ["全部公司",...new Set(questions.map(q=>q.company))])el(company,"option",c);
 for(const code of Object.keys(s.配对))el(pair,"option",code);
 for(const label of ["全部变化","救回","退步","持平"])el(change,"option",label);
 function compare(){list.replaceChildren();for(const q of subsetIds){
 const arms=bench.arms[q.id],pass=k=>arms[k].answer_correct===true && arms[k].citation_support===true;
 const [after,before]=pair.value,delta=Number(pass(after))-Number(pass(before)),label=["退步","持平","救回"][delta+1];
 if(company.selectedIndex&&company.value!==q.company||change.selectedIndex&&change.value!==label||!(q.q+q.id).toLowerCase().includes(search.value.toLowerCase()))continue;const d=el(list,"details");el(d,"summary",label+" · "+q.company+" · "+q.id.slice(-5)+" · "+q.q);table(d,[["组别","答对","引用支持"],...Object.entries(bench.arms[q.id]).map(([k,v])=>[k,String(v.answer_correct),String(v.citation_support)])]);el(d,"a","逐题回放").href=replay(q.id)}}
 for(const input of [company,pair,change,search])input.oninput=compare;compare();
}
function spotlights(expand=false){for(const [id,s] of Object.entries(bench.spotlights)){const c=el(main,"article",null,"tg-card");el(c,"h3",id.slice(-5)+" · "+s.title);el(c,"b",s.comparison);el(c,"p",s.note);if(expand===true){for(const [arm,record] of Object.entries(bench.replays[id]))detail(c,"历史双组轨迹 · "+arm,record)}button(c,"查看问答",()=>route("ask","q",id));el(c,"a","完整回放").href=replay(id)}}
function render(){const p=new URLSearchParams(location.hash.slice(1));const tab=p.get("tab")||(p.has("q")?"ask":document.body.dataset.tab);nav.replaceChildren();main.replaceChildren();for(const [k,label] of Object.entries(tabs))link(nav,label,"#tab="+k).classList.toggle("active",k===tab);({arch:architecture,ask,bench:dashboard,trace:()=>spotlights(true)}[tab]||architecture)(p)}
window.addEventListener("hashchange",render);render();