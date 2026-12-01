function experimentChart(kind, subset, axis) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox","0 0 650 230");
  function draw(tag, attrs, label) {
    const node = document.createElementNS(svg.namespaceURI,tag);
    for(const [k,v] of Object.entries(attrs)) node.setAttribute(k,v);
    if(label != null) node.textContent=label;
    svg.append(node);
  }
  const arms=Object.entries(subset.各组);
  if(kind==="forest"){
    const pairs=Object.entries(subset.配对);
    const values=pairs.flatMap(([,p])=>p.joint.百分点区间);
    const low=Math.min(0,...values),high=Math.max(1,...values);
    const x=v=>185+275*(v-low)/(high-low);
    draw("line",{x1:x(0),x2:x(0),y1:0,y2:220,stroke:"#94a3b8","stroke-dasharray":"4 4"});
    pairs.forEach(([name,p],i)=>{
      const y=22+i*34,[lo,hi]=p.joint.百分点区间;
      draw("line",{x1:x(lo),x2:x(hi),y1:y,y2:y,stroke:"#0f766e","stroke-width":4});
      draw("circle",{cx:x(100*p.joint.净增/arms[0][1].题数),cy:y,r:5});
      draw("text",{x:5,y:y+4},name+"  ["+lo+", "+hi+"]");
      draw("text",{x:485,y:y+4},"救回 "+p.joint.救回+" / 退步 "+p.joint.退步+" / 净增 "+p.joint.净增);
    });
  }else arms.forEach(([name,a],i)=>{
    const y=22+i*42, rate=100*a.联合达标/a.题数;
    if(kind==="cost"){
      const x=35+510*a[axis]/Math.max(1,...arms.map(([,v])=>v[axis]));
      const py=205-rate*1.7;
      draw("circle",{cx:x,cy:py,r:5,fill:"#0f766e"});
      draw("text",{x:x+7,y:py},name+" "+rate.toFixed(1)+"%");
    }else{
      draw("text",{x:5,y},name);
      for(const [j,key] of ["联合达标","答对"].entries())
        draw("rect",{x:34,y:y-12+j*12,width:490*a[key]/a.题数,height:10,fill:j?"#94a3b8":"#0f766e"});
      draw("text",{x:540,y},a.联合达标+" ("+rate.toFixed(1)+"%) / "+a.答对);
    }
  });
  return svg;
}