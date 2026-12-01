const aliases={"三美": "3m", "爱依斯": "aes", "超威": "amd", "动视暴雪": "activision", "奥多比": "adobe", "亚马逊": "amazon", "安姆科": "amcor", "美国运通": "american express", "美国水务": "american water", "百思买": "best buy", "布洛克": "block", "波音": "boeing", "西维斯": "cvs", "可口可乐": "coca-cola", "康宁": "corning", "好市多": "costco", "富乐客": "foot locker", "通用磨坊": "general mills", "摩根大通": "jpmorgan", "强生": "johnson", "卡夫亨氏": "kraft", "洛克希德": "lockheed", "美高梅": "mgm", "微软": "microsoft", "奈飞": "netflix", "耐克": "nike", "贝宝": "paypal", "百事": "pepsico", "辉瑞": "pfizer", "尤尔塔": "ulta", "威瑞森": "verizon", "沃尔玛": "walmart", "营收": "revenue", "毛利率": "gross", "营业利润率": "operating", "现金流": "cash", "资本开支": "capital", "存货": "inventory", "应收账款": "receivable", "固定资产": "fixed", "养老金": "pension", "债务": "debt", "股息": "dividend", "收购": "acquisition", "流动性": "liquidity", "周转率": "turnover"};
function livePanel(center){
 const address=el(center,"input");address.value="http://127.0.0.1:8000";
 const date=el(center,"input");date.type="date"; const question=el(center,"textarea");question.placeholder="输入财报问题";
 const output=el(center,"section");let last=null,revision=0,busy=false;const session=crypto.randomUUID();
 async function send(action){
 if(busy)return;busy=true;
 try{const url=new URL(address.value);if(!["localhost","127.0.0.1"].includes(url.hostname)||!["http:","https:"].includes(url.protocol))throw Error("请输入本机服务地址");
 const metrics=action==="metrics";if(action==="new")last={session_id:session,request_id:crypto.randomUUID(),revision,question:question.value,as_of:date.value||null};
 if(!metrics&&!last)throw Error("请先发送问题");
 const res=await fetch(url.origin+(metrics?"/metrics":"/turn"),metrics?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(last)});
 if(!res.ok)throw Error(res.status+" "+({409:"会话版本或幂等键冲突",429:"并发容量已满",503:"上游熔断冷却",502:"上游响应未通过核验",504:"上游超时"}[res.status]||"服务请求失败"));
 const result=await res.json();output.replaceChildren();if(metrics){detail(output,"运行指标",result);return}
 revision=result.revision;el(output,"p","会话 "+session+" · revision "+revision+" · "+result.request_id);
 el(output,"article").innerHTML=window.renderFinancialAnswer(result.answer);detail(output,"执行轨迹",result.trace);if(result.facts?.length)detail(output,"计算操作数",result.facts);detail(output,"耗时与用量",[result.elapsed_seconds,result.usage]);
 }catch(e){output.textContent=e instanceof TypeError?"未检测到本机 FastAPI 服务，请切回离线模式或启动服务。":e.message}finally{busy=false}}
 button(center,"发送",()=>send("new"));button(center,"重发同 request_id",()=>send("retry"));button(center,"查看运行指标",()=>send("metrics"));
}
function ask(p){
 const work=el(main,"div",null,"tg-workbench"),rail=el(work,"aside",null,"tg-wb-rail"),center=el(work,"section",null,"tg-wb-main"),drawer=el(work,"aside",null,"tg-wb-drawer");
 for(const [id,name] of scenarios)button(rail,name,()=>route("ask","q",id.length===5&&/^\d/.test(id)?"financebench_id_"+id:id));
 const search=el(rail,"input");search.placeholder="搜索公司、题号、题干";const list=el(rail,"div",null,"results");
 function refresh(){list.replaceChildren();for(const q of questions.filter(q=>(q.company+q.q+q.id).toLowerCase().includes(aliases[search.value.trim()]||search.value.trim().toLowerCase())))button(list,q.company+" · "+q.id.slice(-5)+" · "+(q.latest.answer_correct===null?"？":q.latest.answer_correct?"✓":"✗")+(q.latest.pdf_trigger?" · PDF":""),()=>route("ask","q",q.id))}
 search.oninput=refresh;refresh();
 const mode=el(center,"select");for(const label of ["离线实录","实时直连本机 FastAPI"])el(mode,"option",label);
 mode.onchange=()=>{if(mode.selectedIndex===1){center.replaceChildren(mode);drawer.replaceChildren();livePanel(center)}else render()};
 const id=p.get("q");
 if(id==="time"){el(center,"h2","按披露日期核验可见财报");const date=el(center,"input");date.type="date";date.value=bench.checks.F04.after;
 function update(){drawer.replaceChildren();table(drawer,[["财报","披露日","状态"],...visibleFilings(dates,date.value)])}date.oninput=update;
 for(const day of new Set([bench.checks.F04.before_or_as_of,bench.checks.F04.after,...Object.values(dates).filter(x=>x.event_date).flatMap(x=>[x.event_date,x.published_at])]))button(center,day,()=>{date.value=day;update()});update();return}
 if(id==="decimal"){el(center,"h2","3M 营收增长率");el(center,"strong",bench.checks.F12.growth_percent+"%");detail(center,"查看核验记录",bench.checks.F12);el(center,"p",bench.calculation.answer);let blocked=false;const verdict=el(center,"p");button(center,"模拟误口径拦截",()=>{blocked=!blocked;verdict.textContent=blocked?"年份或金额单位不匹配，拒绝计算":"核验通过："+bench.calculation.answer});detail(center,"误口径拦截记录",bench.checks.F13);return}
 const q=questions.find(q=>q.id===id)||questions.find(q=>q.id.endsWith("02024"));
 el(center,"small","离线实录 · 6.2 完整版 D");el(center,"h2",q.q);const steps=el(center,"details");el(steps,"summary","执行链路");el(steps,"p","范围锁定 → 混合检索 → 补搜 "+q.latest.search+" 次 → PDF 送达 "+q.latest.pdf_pages.length+" 页 → 引用映射");
 const answer=el(center,"article");
 button(center,"单步演示执行",async()=>{
   const labels=["范围锁定","混合检索与重排","缺项检查与补搜","按需 PDF 回读","引用映射核验"];
   const status=el(center,"p");answer.hidden=true;
   for(const label of labels){status.textContent=label;await new Promise(done=>setTimeout(done,240))}
   answer.hidden=false;status.remove();
 });answer.innerHTML=window.renderFinancialAnswer(q.answer);
 function cite(n){drawer.replaceChildren();el(drawer,"h3","引用原文");for(const k of Object.keys(q.sources))button(drawer,"["+k+"]",()=>cite(k));const s=q.sources[n];if(s){el(drawer,"b",s.doc+" · "+s.pages.join("、"));el(drawer,"small",q.latest.pdf_pages.some(([doc,page])=>doc===s.doc&&s.pages.includes(page))?"与回读 PDF 页对应":"检索索引原文");el(drawer,"p",s.notice);el(drawer,"pre",s.text)}else el(drawer,"p","没有可展示的实收引用。");for(const c of answer.querySelectorAll(".cite"))c.classList.toggle("active",c.dataset.n===n)}
 answer.onkeydown=e=>{if(["Enter"," "].includes(e.key)&&e.target.dataset.n){e.preventDefault();cite(e.target.dataset.n)}};answer.onclick=e=>{if(e.target.dataset.n)cite(e.target.dataset.n)};cite(Object.keys(q.sources)[0]);if(q.id.endsWith("05915")){const card=el(center,"details",null,"tg-calc-card");el(card,"summary","CVS 固定资产周转率复算");el(card,"p",bench.spotlights[q.id].note.split("。").filter(line=>line.includes("平均值")||line.includes("两个年末")).join("。"))}
 if(q.id.endsWith("01079"))for(const id of ["00460","00882","07661"])button(center,"查看 #"+id,()=>route("ask","q","financebench_id_"+id));
 if(q.id.endsWith("00288")){const session=el(center,"section");el(session,"p","revision=0 · 缺公司，零检索");button(session,"补充：Best Buy",()=>{session.replaceChildren();el(session,"b","revision=1 · Best Buy");el(session,"p","续接查询："+q.q+" · 公司范围已锁定。冻结记录仅包含首轮，实时模式可执行续问。")})}
 el(center,"p","模型盲评 · 答案 "+String(q.latest.answer_correct)+" · 引用支持 "+String(q.latest.citation_support));
 const a=el(center,"a","开发者逐题回放 ↗");a.href=replay(q.id);
}
