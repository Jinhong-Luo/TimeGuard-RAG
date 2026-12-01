const scenarios=[
 ["02024","Verizon · 退休福利"],["05915","CVS · 固定资产周转率"],
 ["decimal","3M · Decimal 增长率核验"],["time","3M 与 PepsiCo · 披露日门控"],
 ["00288","缺公司 · 多轮追问"],["01079","Amcor · 引用边界"]
];
function visibleFilings(dates,cutoff){
 return Object.entries(dates).map(([doc,item])=>[doc,item.published_at,item.published_at<=cutoff?"允许":"拦截"]);
}