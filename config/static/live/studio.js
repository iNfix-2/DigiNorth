"use strict";
(() => {
const paths={
  select:"M4 3l17 8-8 2-3 8z",hand:"M7 12V5a1.5 1.5 0 013 0v6-8a1.5 1.5 0 013 0v8-7a1.5 1.5 0 013 0v8-5a1.5 1.5 0 013 0v8a7 7 0 01-7 7c-3 0-5-2-6-4l-3-5a1.6 1.6 0 013-1l1 2z",
  edit:"M15 5l4 4M4 16L17 3q1-1 2 0l2 2q1 1 0 2L8 20l-5 1z",
  pen:"M15 5l4 4M4 16L17 3q1-1 2 0l2 2q1 1 0 2L8 20l-5 1zM14 21h7",
  marker:"M12 17l-5-5 9-10 6 6zM8 13l-4 4 3 3 4-4M2 22h12",
  shapes:"M8 3l5 9H3zM14 5h7v7h-6M12 18a4 4 0 11-8 0 4 4 0 018 0M15 15h6v6h-6z",
  connector:"M3 20h5q3 0 3-3V8q0-3 3-3h7m-4-3l4 3-4 4",
  arrow:"M3 21L21 3m-10 0h10v10",elbow:"M3 20h8V5h10m-4-3l4 3-4 4",line:"M3 21L21 3",double:"M3 21L21 3m-8 0h8v8M3 13v8h8",
  text:"M4 7V4h16v3M12 4v16m-4 0h8",note:"M5 3h14a2 2 0 012 2v10l-6 6H5a2 2 0 01-2-2V5a2 2 0 012-2zM15 21v-6h6",
  image:"M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2M3 18l5-5 4 4 5-7 4 5M10 8a1.5 1.5 0 11-3 0 1.5 1.5 0 113 0",
  eraser:"M6 20l-4-4a2 2 0 010-3L13 2a2 2 0 013 0l6 6a2 2 0 010 3l-9 9H6zM7 8l10 9M12 20h10",
  laser:"M3 18l10-10 3 3L6 21zM17 2v3m2 2l3-3m-2 6h3M9 12l3 3",
  board:"M3 5q0-2 2-2h14q2 0 2 2v11H3zM8 21l2-5m6 5l-2-5M7 12l3-4 3 3 3-4",code:"M7 6l-5 6 5 6M17 6l5 6-5 6M14 4l-4 16",
  screen:"M4 3h16q2 0 2 2v11H2V5q0-2 2-2M8 21h8m-4-5v5M9 10l3-3 3 3m-3-3v6",
  camera:"M4 5h10q2 0 2 2v10q0 2-2 2H4q-2 0-2-2V7q0-2 2-2M16 10l6-4v12l-6-4",
  templates:"M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  download:"M12 3v12m-5-5l5 5 5-5M3 15v4q0 2 2 2h14q2 0 2-2v-4",
  upload:"M12 15V3M7 8l5-5 5 5M3 15v4q0 2 2 2h14q2 0 2-2v-4",
  eye:"M2 12q10-17 20 0-10 17-20 0zM15 12a3 3 0 11-6 0 3 3 0 116 0",
  expand:"M3 9V3h6M3 15v6h6M15 3h6v6M15 21h6v-6",
  compress:"M3 9h6V3M3 15h6v6M15 3v6h6M15 21v-6h6",
  panel:"M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2M15 3v18",
  minus:"M5 12h14",plus:"M5 12h14M12 5v14",close:"M6 6l12 12M18 6L6 18",down:"M6 9l6 6 6-6",
  fit:"M3 8V3h5M3 16v5h5M16 3h5v5M16 21h5v-5M7 8h10v8H7z",
  undo:"M8 5l-5 5 5 5M3 10h12a5 5 0 010 10h-5",
  redo:"M16 5l5 5-5 5M21 10H9a5 5 0 000 10h5",
  more:"M5 12h.01M12 12h.01M19 12h.01",dots:"M12 5h.01M12 12h.01M12 19h.01",
  lock:"M5 10h14v11H5zM8 10V7a4 4 0 018 0v3m-4 5v2",
  timer:"M20 14a8 8 0 11-16 0 8 8 0 1116 0M9 2h6m-3 0v4m6 2l2-2m-8 8l3-3",
  clock:"M22 12a10 10 0 11-20 0 10 10 0 1120 0M12 6v6l4 2",reset:"M4 4v6h6M4 10a8 8 0 11.7 6",
  play:"M6 4l13 8-13 8z",pause:"M7 5v14M17 5v14",stop:"M5 5h14v14H5z",
  people:"M15 21v-2q0-4-4-4H6q-4 0-4 4v2M12.5 7a4 4 0 11-8 0 4 4 0 118 0M16 3a4 4 0 010 8m1 4q5 0 5 6",
  mic:"M9 5a3 3 0 016 0v6a3 3 0 01-6 0zM5 10a7 7 0 0014 0M12 17v5M9 22h6",
  muted:"M3 3l18 18M9 5q1-4 4-3 2 1 2 3v5M9 9v2a3 3 0 004.6 2.5M5 10a7 7 0 0011 6M19 10v3M12 17v5M9 22h6",
  record:"M21 12a9 9 0 11-18 0 9 9 0 1118 0M15 12a3 3 0 11-6 0 3 3 0 116 0",
  live:"M5 5a10 10 0 000 14m14-14a10 10 0 010 14M8 8a6 6 0 000 8m8-8a6 6 0 010 8m-2-4a2 2 0 11-4 0 2 2 0 114 0",
  library:"M3 4h4v16H3zM10 4v16M14 5l4-1 4 15-4 1z",keyboard:"M2 5h20v14H2zM6 9h.1m3.9 0h.1m3.9 0h.1m3.9 0h.1M7 15h10",
  copy:"M9 9h12v12H9zM5 15H3V3h12v2",trash:"M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7",
  up:"M5 15l7-7 7 7",check:"M4 12l5 5L20 6",palette:"M12 2a10 10 0 000 20q4 0 2-4t4-4C25 14 22 2 12 2M7 10h.1M11 6h.1M16 8h.1M6 15h.1",
  rect:"M3 4h18v16H3z",pill:"M8 6h8a6 6 0 010 12H8A6 6 0 018 6z",ellipse:"M22 12a10 10 0 11-20 0 10 10 0 1120 0",
  diamond:"M12 2l10 10-10 10L2 12z",triangle:"M12 3l10 17H2z",hexagon:"M7 3h10l5 9-5 9H7l-5-9z",
  star:"M12 2l3 7 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1z",cloud:"M5 19a4 4 0 010-8 7 7 0 0114-1 4.5 4.5 0 010 9z",
  cylinder:"M4 5a8 3 0 1016 0A8 3 0 104 5v14a8 3 0 0016 0V5",parallelogram:"M6 4h16l-4 16H2z",bubble:"M3 3h18v14H9l-5 5v-5H3z",
  heart:"M12 21C-10 6 8-2 12 6c4-8 22 0 0 15z"
};
const el=id=>document.getElementById(id);
function icon(name){
  const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
  svg.setAttribute("viewBox","0 0 24 24");svg.setAttribute("aria-hidden","true");svg.setAttribute("class","i-"+name);
  const path=document.createElementNS(svg.namespaceURI,"path");path.setAttribute("d",paths[name]);svg.append(path);return svg;
}
document.querySelectorAll("[data-i]").forEach(b=>b.prepend(icon(b.dataset.i)));
const button=(parent,label,i,fn,show=false)=>{
  const b=document.createElement("button");b.type="button";
  if(i)b.append(icon(i));if(show)b.append(label);
  b.title=label;b.setAttribute("aria-label",label);b.onclick=fn;parent.append(b);return b;
};
const title=(parent,label)=>{const h=document.createElement("h3");h.textContent=label;parent.append(h)};
const show=id=>el(id).showModal();
const setIcon=(b,n)=>b.querySelector("svg").replaceWith(icon(n));
const clone=structuredClone;
const cap=(n,a,b)=>Math.min(b,Math.max(a,n));
const signed=(x)=>x<0?-1:1;
const split=parent=>{const i=document.createElement("i");i.className="bar";parent.append(i)};
const pretty={rect:"Rectangle",pill:"Capsule",ellipse:"Ellipse",diamond:"Decision",triangle:"Triangle",hexagon:"Hexagon",star:"Star",cloud:"Cloud",cylinder:"Database",parallelogram:"Input / output",bubble:"Speech bubble",heart:"Heart",line:"Line",arrow:"Arrow",double:"Two-way arrow",elbow:"Elbow connector"};
window.createStudio=({feed,ctx,download,demo,source,composite})=>{
 const B=window.DNBoard, overlay=el("handles").getContext("2d"), pop=el("pop"), images=new Map();
 const docKey="dn:studio:v1:"+document.body.dataset.owner;
 const history=[], future=[];
 const tools=[
    ["select","Select","V"],["hand","Pan","H"],["pen","Pen","P"],["marker","Highlighter","M"],
    ["shapes","Shapes","S"],["connector","Connectors","A"],["text","Text","T"],["note","Sticky note","N"],
    ["image","Insert image","I"],["eraser","Eraser","E"],["laser","Laser pointer","L"]
 ];
 let pages=demo?B.templates.slice(0,3).map(f=>f()):[B.page("Page 1")], index=0;
 let mode="board",tool="select",selection=[],preview,gesture,space=false,laser,privateView=false,flash,anchor,buffer;
 let pen=B.blue,width=5, shape="rect",connector="arrow", highlight="#ffe04c", snap=false;

 const current=()=>pages[index], items=()=>current().items, view=()=>current().view;
 const picked=()=>items().filter(o=>selection.includes(o.id));
 const selected=()=>picked().at(-1);
 const tip=msg=>{el("toast").textContent=msg;el("toast").hidden=false;clearTimeout(flash);flash=setTimeout(()=>el("toast").hidden=true,3100)};
 const close=()=>{pop.hidden=true;anchor=null};
 function position(){
   const r=anchor.getBoundingClientRect(),p=pop.getBoundingClientRect();
   let x=r.left,y=r.bottom+8;
   if(anchor.closest("#rail")&&el("rail").offsetHeight>el("rail").offsetWidth){x=r.right+11;y=r.top-6}
   if(y+p.height>innerHeight-8)y=r.top-p.height-8;
   pop.style.left=cap(x,8,innerWidth-p.width-8)+"px";pop.style.top=cap(y,8,innerHeight-p.height-8)+"px";
 }
 function menu(b,fn,css=""){
   if(anchor===b)return close();
   pop.replaceChildren();anchor=b;pop.className=css;pop.hidden=false;
   fn((name,i,cb,on=false)=>{
     const btn=button(pop,name,i,()=>{close();cb()},true);
     if(on)btn.classList.add("selected");
     return btn;
   });
   position();
 }
 document.addEventListener("pointerdown",e=>{if(!pop.contains(e.target)&&!anchor?.contains(e.target))close()});
 document.querySelectorAll("[data-dismiss]").forEach(b=>b.onclick=()=>b.closest("dialog").close());
 document.querySelectorAll("dialog").forEach(d=>d.addEventListener("click",e=>{
   const r=d.getBoundingClientRect(); if(e.target===d && (e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom))d.close();
 }));
 function ask(question,fn){
   el("question").textContent=question;
   el("yes").onclick=()=>{el("confirmAction").close();fn()};
   show("confirmAction");
 }
 function edit(label,value,fn,max=500){
   const d=el("editBox"),t=el("words");d.returnValue="";
   el("editLabel").textContent=label;t.maxLength=max;t.value=value;
   t.onkeydown=e=>{if(e.key==="Enter"&&(e.ctrlKey||e.metaKey||max<100)){e.preventDefault();d.close("ok")}};
   d.onclose=()=>{if(d.returnValue==="ok")fn(t.value.trim())};
   d.showModal();t.select();
 }
 function stash(){
   try {
     const data=JSON.stringify({pages,index,title:el("title").value});
     sessionStorage.setItem(docKey,data);
     storageFailed=false;
   } catch{
     storageFailed=true;
     try{sessionStorage.removeItem(docKey)}catch{}
     tip("Draft too large for this tab. Export your editable lesson before leaving.");
   }
 }
 let persist,storageFailed=false;
 const later=()=>{clearTimeout(persist);persist=setTimeout(stash,350)};
 const snapshot=()=>({pages:clone(pages),index});
 function checkpoint(){
   history.push(snapshot());future.length=0;
   if(history.length>50)history.shift();
 }
 function restore(from,to){
   if(!from.length||gesture)return;
   to.push(snapshot());({pages,index}=from.pop());selection=[];refresh();
 }
 function updateButtons(){el("undo").disabled=!history.length;el("redo").disabled=!future.length}
 function redraw(){
   if(mode!=="board")return;
   B.render(ctx,current(),images,preview);
   if(laser){
     ctx.save();B.transform(ctx,view());ctx.shadowColor="#eb2444";ctx.shadowBlur=20;ctx.fillStyle="#ff2545";
     ctx.beginPath();ctx.arc(laser.x,laser.y,10/view().z,0,2*Math.PI);ctx.fill();ctx.restore();
   }
   composite?.();
   paintHandles();
 }
 const scale=()=>1280/Math.max(feed.clientWidth,1)/view().z;
 function paintHandles(){
   const c=overlay,v=view(),s=scale();
   c.clearRect(0,0,1280,720);
   if(privateView||mode!=="board")return;
   c.save();B.transform(c,v);c.strokeStyle="#1562eb";c.lineWidth=1.6*s;
   for(const o of picked()){
     const {x,y,w,h}=B.rect(o,items()),p=4*s;
     c.strokeRect(x-p,y-p,w+2*p,h+2*p);
     if(selection.length===1&&!B.isWire(o)&&!o.points){
       c.fillStyle="white";
       for(const a of [x-p,x+w+p])for(const b of [y-p,y+h+p]){
         c.beginPath();c.roundRect(a-4.5*s,b-4.5*s,9*s,9*s,2*s);c.fill();c.stroke();
       }
     }
   }
   if(gesture?.kind==="marquee"&&gesture.r){const r=gesture.r;c.fillStyle="#2563e61a";c.fillRect(r.x,r.y,r.w,r.h);c.strokeRect(r.x,r.y,r.w,r.h)}
   c.restore();
 }
 function grid(){
   const v=view(),ratio=feed.getBoundingClientRect().width/1280;
   let step=28*v.z;while(step<18)step*=2;
   const desk=el("desk");
   desk.classList.toggle("empty",!items().length);
   const a=desk.getBoundingClientRect(),b=feed.getBoundingClientRect();
   desk.dataset.grid=current().grid;
   desk.style.setProperty("--gap",step*ratio+"px");
   desk.style.setProperty("--dot",1.43*ratio+"px");
   desk.style.backgroundPosition=(b.left-a.left-(v.x*v.z+step/2)*ratio)+"px "+(b.top-a.top-(v.y*v.z+step/2)*ratio)+"px";
   el("zoom").textContent=Math.round(v.z*100)+"%";
 }
 function thumb(p,large=false){
   const c=document.createElement("canvas");c.width=large?576:256;c.height=c.width*9/16;
   B.render(c.getContext("2d"),p,images);return c;
 }
 function showPages(){
   el("total").textContent=pages.length;
   const list=el("pages");list.replaceChildren();
   pages.forEach((p,i)=>{
     const row=document.createElement("div");row.className="page"+(i===index?" current":"");
     const b=button(row,p.name,null,()=>goPage(i));
     b.setAttribute("aria-current",i===index?"page":"false");
     const info=document.createElement("span"),no=document.createElement("small");
     no.textContent="Page "+String(i+1).padStart(2,"0"); info.append(no,p.name);
     b.append(thumb(p),info);
     const opt=button(row,"Page options for "+p.name,"dots",()=>menu(opt,add=>{
       add("Rename","edit",()=>edit("Page name",p.name,t=>{if(t){checkpoint();p.name=t;refresh()}},60));
       add("Duplicate","copy",()=>addPage({...clone(p),name:p.name+" copy"},i+1));
       if(i)add("Move up","up",()=>movePage(i,-1));
       if(i<pages.length-1)add("Move down","down",()=>movePage(i,1));
       if(pages.length>1)add("Delete page","trash",()=>ask("Delete "+p.name+"?",()=>{
         checkpoint();pages.splice(i,1);if(i<index||index>=pages.length)index--;selection=[];refresh();
       }));
     }));
     list.append(row);
   });
 }
 function refresh(){
   updateButtons();grid();redraw();showPages();styles();
   el("speaker").value=current().notes;later();
 }
 function changed(){
   updateButtons();grid();redraw();styles();later();
   const c=el("pages").querySelector(".current canvas");
   if(c)B.render(c.getContext("2d"),current(),images);
 }
 function movePage(i,d){
   checkpoint();const cur=current();pages.splice(i+d,0,...pages.splice(i,1));index=pages.indexOf(cur);refresh();
 }
 function goPage(i){
   if(!pages[i])return;
   index=i;selection=[];preview=null;laser=null;gesture=null;
   if(mode!=="board")source("board");choose("select");refresh();
   el("pages").querySelector(".current")?.scrollIntoView({block:"nearest"});
   document.body.classList.remove("openSide");
 }
 function addPage(p,at=index+1){
   if(pages.length>=40)return tip("This lesson already has 40 pages. Export it before starting another.");
   checkpoint();pages.splice(at,0,p);goPage(at);
 }
 function append(o,focus=true){
   checkpoint();items().push(o);selection=focus?[o.id]:[];if(focus)choose("select");changed();
 }
 function remove(ids){
   const linked=items().filter(o=>ids.includes(o.a)||ids.includes(o.b)).map(o=>o.id);
   current().items=items().filter(o=>!ids.includes(o.id)&&!linked.includes(o.id));
   selection=selection.filter(id=>!ids.includes(id)&&!linked.includes(id));
 }
 function del(){
   if(!selection.length)return;
   checkpoint();remove(selection);changed();
 }
 function move(o,start,x,y){
   if(start.points)o.points=start.points.map(([a,b])=>[a+x,b+y]);
   else {o.x=start.x+x;o.y=start.y+y}
 }
 function copyObjects(){
   const list=items().filter(o=>selection.includes(o.id)||(selection.includes(o.a)&&selection.includes(o.b)));
   return clone(list.map(o=>{
     if(!B.isWire(o))return o;
     const pts=B.path(o,items()),[x,y]=pts[0];
     return {...o,x,y,w:pts.at(-1)[0]-x,h:pts.at(-1)[1]-y};
   }));
 }
 function paste(list){
   if(!list?.length)return;
   const map=new Map(list.map(o=>[o.id,B.id()]));checkpoint();
   const copies=list.map(o=>{
     const n={...o,id:map.get(o.id),a:map.get(o.a),b:map.get(o.b)};
     move(n,o,28,28);return n;
   });
   items().push(...copies);selection=copies.map(o=>o.id);choose("select");changed();
 }
 function labelObject(o){
   if(!o||o.kind==="image"||o.points)return;
   const k=B.isWire(o)?"label":"text";
   edit(k==="label"?"Connector label":"Edit text",o[k]||"",t=>{
     if(!items().includes(o))return;
     checkpoint();o[k]=t;changed();
   });
 }
 const palette=["#182b46","#2365e9","#8850db","#008665","#d02b53","#dd8121"];
 const fills=["#eef1f6","#deebff","#eee4ff","#d5f7e9","#ffe1ea","#ffed97"];
 function set(prop,value){
   if(!selection.length)return;
   checkpoint();
   for(const o of picked()){
     o[prop]=value;
     if(prop==="color"){delete o.fg;if(o.label)o.labelColor=value}
   }
   changed();
 }
 function dots(parent,colors,active,fn){
   colors.forEach((color,i)=>{
     const b=button(parent,["Slate","Blue","Purple","Green","Rose","Yellow"][i],null,()=>fn(color));
     b.className="swatch"+(active===color?" chosen":"");b.style.setProperty("--ink",color);
   });
 }
 function appearance(b,o){
   menu(b,add=>{
     if(o.kind!=="image"){
       const coloring=!B.isWire(o)&&!o.points&&o.kind!=="text";
       if(coloring){
         title(pop,"Fill");const group=document.createElement("div");group.className="row colors";pop.append(group);
         dots(group,fills,o.fill,c=>{close();set("fill",c)});
         add("No fill","ellipse",()=>set("fill","none"));
       }
       if(!o.points&&!B.isWire(o)){
         add("Bigger type","plus",()=>set("size",Math.min(84,o.size+5)));
         add("Smaller type","minus",()=>set("size",Math.max(14,o.size-5)));
         add(o.font==="hand"?"Use standard type":"Use handwriting","text",()=>set("font",o.font==="hand"?"sans":"hand"));
       }
       if(o.kind!=="note"&&o.kind!=="text")add(o.dash?"Solid stroke":"Dashed stroke","line",()=>set("dash",!o.dash));
     }
     add("Bring to front","up",()=>order(true));add("Send to back","down",()=>order(false));
     if(o.kind==="image")add(o.fixed?"Unlock picture":"Lock as background","lock",()=>{
       checkpoint();o.fixed=!o.fixed;
       if(o.fixed)current().items=[o,...items().filter(v=>v!==o)];
       selection=[];changed();
     });
   });
 }
 function order(front){
   const a=picked(),b=items().filter(o=>!a.includes(o));checkpoint();current().items=front?[...b,...a]:[...a,...b];changed();
 }
 function styles(){
   const bar=el("styles");bar.replaceChildren();
   const o=selected(),drawing=tool==="pen"||tool==="marker";
   bar.hidden=!o&&!drawing;
   if(bar.hidden)return;
   if(o&&o.kind!=="image"&&!o.points)button(bar,"Edit label","edit",()=>labelObject(o));
   if(o?.kind!=="image"){
     dots(bar,tool==="marker"?["#ffe04c","#3ba1ff","#bd6fff","#27dc95","#fb628a","#fa9634"]:palette,
       o?o.color:tool==="marker"?highlight:pen,c=>{
         if(o)set("color",c);else{if(tool==="marker")highlight=c;else pen=c;styles()}
       });
     if(drawing||o?.points||(o&&B.isWire(o))){
       const slider=document.createElement("input");slider.type="range";slider.min=1;slider.max=32;slider.value=o?.stroke||width;
       slider.setAttribute("aria-label","Stroke width");slider.onchange=()=>{if(o)set("stroke",+slider.value);else width=+slider.value};bar.append(slider);
     }
   }
   if(o){
     split(bar);
     const more=button(bar,"Appearance and layers","palette",()=>appearance(more,o));
     button(bar,"Duplicate","copy",()=>paste(copyObjects()));
     button(bar,"Delete","trash",del);
   }
 }
 // Tool gestures start in the clean video viewport, not in its surrounding controls.
 const rail=el("rail"), buttons={};
 function choose(next){
   tool=next;selection=[];laser=null;
   el("desk").dataset.tool=next;
   for(const [key,b] of Object.entries(buttons)){
     b.classList.toggle("selected",key===tool);b.setAttribute("aria-pressed",String(key===tool));
   }
   feed.style.cursor=next==="select"?"default":next==="hand"?"grab":next==="text"?"text":"crosshair";
   styles();redraw();
 }
 function activate(k){
   if(k==="image")return el("upload").click();
   if(k==="connector"||k==="shapes"){
     const shapes=k==="shapes";
     return menu(buttons[k],add=>{
       title(pop,shapes?"Shapes":"Connectors");
       for(const name of shapes?B.kinds:B.wires)add(pretty[name],name,()=>{
         if(shapes)shape=name;else connector=name;
         choose(k);tip(shapes?"Click or drag to add a shape. Double-click to label it.":"Drag between two shapes to link them.");
       },tool===k&&name===(shapes?shape:connector));
     },shapes?"shapeMenu":"");
   }
   close();choose(k);
 }
 for(const [k,label,key] of tools){
   if(["pen","eraser"].includes(k))split(rail);
   const b=button(rail,label+" ("+key+")",k,()=>activate(k));buttons[k]=b;
   b.addEventListener("mouseenter",()=>{
     const rect=b.getBoundingClientRect();
     el("toolTip").textContent=b.title;
     if(rail.offsetWidth<rail.offsetHeight){
       el("toolTip").style.left=rect.right+16+"px";
       el("toolTip").style.top=rect.top+3+"px";
       el("toolTip").hidden=false;
     }
   });
   for(const name of ["mouseleave","pointerdown","blur"])b.addEventListener(name,()=>el("toolTip").hidden=true);
   if(["shapes","connector"].includes(k))b.classList.add("fly");
 }
 function world(e){
   const r=feed.getBoundingClientRect(),v=view();
   return {x:v.x+(e.clientX-r.left)*1280/r.width/v.z,y:v.y+(e.clientY-r.top)*720/r.height/v.z};
 }
 function hit(p,anchored=false){
   return [...items()].reverse().find(o=>!o.fixed&&(!anchored||B.anchorable(o))&&B.near(o,p.x,p.y,items(),7*scale()));
 }
 function corner(o,p){
   if(!o||selection.length!==1||B.isWire(o)||o.points||o.fixed)return;
   const s=scale();
   for(const a of [0,1])for(const b of [0,1]){
     const dx=p.x-o.x-a*o.w-(a?4:-4)*s,dy=p.y-o.y-b*o.h-(b?4:-4)*s;
     if(Math.abs(dx)<11*s&&Math.abs(dy)<11*s)return {a,b};
   }
 }
 const snapTo=v=>snap?Math.round(v/28)*28:v;
 const updateLaser=p=>{laser=p;redraw()};
 function press(e){
   if(mode!=="board"||privateView||gesture||e.button>1)return;
   e.preventDefault();feed.focus({preventScroll:true});close();
   const p=world(e), k=space||e.button===1?"hand":tool;
   const o=hit(p,k==="connector");
   const c=k==="select"?corner(selected(),p):null;
   if(k==="text"||k==="note"){
     const v=view(),w=(k==="text"?360:255)/v.z,h=(k==="text"?115:176)/v.z;
     const x=cap(p.x-w*.14,v.x,v.x+B.W/v.z-w),y=cap(p.y-h*.38,v.y,v.y+B.H/v.z-h);
     edit(k==="note"?"Sticky note":"Add text","",text=>{
       if(!text)return;
       const obj=k==="note"?B.note(x,y,w,h,text):B.txt(x,y,w,h,text,38,{color:B.ink});
       obj.size=cap(Math.round(obj.size/v.z),12,120);
       append(obj);
     });
     return;
   }
   feed.setPointerCapture(e.pointerId);
   const g=gesture={pointer:e.pointerId,kind:k,p,x:e.clientX,y:e.clientY,origin:clone(view())};
   if(k==="hand"){feed.style.cursor="grabbing";return}
   if(k==="laser"){updateLaser(p);return}
   if(k==="select"){
     if(c){Object.assign(g,{kind:"resize",obj:selected(),orig:clone(selected()),...c});return}
     if(o){
       if(e.shiftKey)selection=selection.includes(o.id)?selection.filter(id=>id!==o.id):[...selection,o.id];
       else if(!selection.includes(o.id))selection=[o.id];
       g.kind="move";g.targets=picked().map(obj=>[obj,clone(obj)]);
     }else{
       g.kind="marquee";if(!e.shiftKey)selection=[];g.base=selection.slice();
     }
     styles();redraw();return;
   }
   if(k==="eraser"){erase(g,o);return}
   const z=view().z;
   if(k==="pen"||k==="marker"){
     preview=B.sketch([[p.x,p.y],[p.x+.05,p.y]],k==="pen"?pen:highlight,(k==="pen"?width:width+22)/z);preview.kind=k;
   }else if(k==="shapes")preview=B.box(shape,p.x,p.y,1,1,"",pen,fills[palette.indexOf(pen)]||"#e3efff",cap(32/z,12,100));
   else if(k==="connector")preview=B.box(connector,p.x,p.y,0,0,"",B.grey,"none",26,{a:o?.id,stroke:4});
   redraw();
 }
 function erase(g,o){
   if(o){if(!g.changed)checkpoint();g.changed=true;remove([o.id]);redraw()}
 }
 function drag(e){
   if(mode!=="board"||privateView)return;
   const g=gesture,p=world(e);
   if(!g){
     if(tool==="laser")updateLaser(p);
     if(tool==="select")feed.style.cursor=corner(selected(),p)?"nwse-resize":hit(p)?"move":"default";
     return;
   }
   if(e.pointerId!==g.pointer)return;
   if(g.kind==="hand"){
     const s=scale();
     view().x=g.origin.x-(e.clientX-g.x)*s;view().y=g.origin.y-(e.clientY-g.y)*s;
     grid();redraw();return;
   }
   let dx=p.x-g.p.x,dy=p.y-g.p.y;
   if(g.kind==="laser")return updateLaser(p);
   if(g.kind==="eraser")return erase(g,hit(p));
   if(Math.hypot(e.clientX-g.x,e.clientY-g.y)<3&&!g.moved)return;
   g.moved=true;
   if(g.kind==="move"||g.kind==="resize"){
     if(!g.changed)checkpoint();g.changed=true;
     if(g.kind==="move"){
       for(const [o,start] of g.targets){
         if(o.fixed)continue;
         if(B.isWire(start)&&(start.a||start.b)){
           if(start.a&&start.b)continue;
           if(start.a){o.w=start.w+dx;o.h=start.h+dy;continue}
           o.w=start.w-dx;o.h=start.h-dy;
         }
         move(o,start,snapTo(dx),snapTo(dy));
       }
     }else{
       const {obj:o,orig:t,a,b}=g;
       o.w=Math.max(40,snapTo(t.w+(a?dx:-dx)));o.h=Math.max(32,snapTo(t.h+(b?dy:-dy)));
       if(e.shiftKey||o.kind==="image")o.h=o.w*t.h/t.w;
       o.x=t.x+(a?0:t.w-o.w);o.y=t.y+(b?0:t.h-o.h);
     }
   }else if(g.kind==="marquee"){
     const r=g.r=B.bounds({x:g.p.x,y:g.p.y,w:dx,h:dy});
     selection=[...new Set([...g.base,...items().filter(o=>{
       const b=B.rect(o,items());return !o.fixed&&b.x>=r.x&&b.y>=r.y&&b.x+b.w<=r.x+r.w&&b.y+b.h<=r.y+r.h;
     }).map(o=>o.id)])];
   }else if(preview?.points)preview.points.push([p.x,p.y]);
   else if(preview){
     if(g.kind==="shapes"){
       if(e.shiftKey){const d=Math.max(Math.abs(dx),Math.abs(dy));dx=d*signed(dx);dy=d*signed(dy)}
       Object.assign(preview,B.bounds({x:snapTo(g.p.x),y:snapTo(g.p.y),w:snapTo(dx),h:snapTo(dy)}));
     }else{
       preview.w=dx;preview.h=dy;
       const b=hit(p,true);preview.b=b&&b.id!==preview.a?b.id:undefined;
     }
   }
   redraw();
 }
 function release(e){
   if(!gesture||e.pointerId!==gesture.pointer)return;
   const g=gesture, o=preview;
   gesture=null;preview=null;
   if(e.type==="pointercancel"||e.type==="lostpointercapture"){
     if(g.changed)restore(history,future);
     laser=null;redraw();return;
   }
   if(o){
     const v=view();
     if(g.kind==="shapes"&&(o.w<10||o.h<10)){
       o.w=220/v.z;o.h=125/v.z;
       o.x=cap(g.p.x-o.w/2,v.x,v.x+B.W/v.z-o.w);o.y=cap(g.p.y-o.h/2,v.y,v.y+B.H/v.z-o.h);
     }
     if(g.kind==="connector"&&(!g.moved||(o.w===0&&o.h===0))){tip("Drag from one shape to another.");return redraw()}
     append(o,!o.points);return;
   }
   if(g.kind==="laser")laser=null;
   if(g.kind==="hand")feed.style.cursor=tool==="hand"?"grab":"default";
   changed();
 }
 el("surface").onpointerdown=e=>{
   if(mode!=="board"||privateView||e.target!==el("surface"))return;
   if(tool==="select"){choose("select");return}
   if(tool==="hand"||space){press(e);return}
   tip("Draw inside the frame. Use the hand to pan across the board.");
 };
 feed.onpointerdown=press;feed.onpointermove=drag;
 feed.onpointerup=feed.onpointercancel=feed.onlostpointercapture=release;
 feed.onpointerleave=()=>{if(laser&&!gesture)updateLaser(null)};
 feed.ondblclick=e=>{if(mode==="board"&&tool==="select"&&!privateView)labelObject(hit(world(e)))};
 feed.oncontextmenu=e=>{
   if(mode!=="board"||privateView)return;e.preventDefault();
   const o=hit(world(e));if(!o)return;selection=[o.id];styles();redraw();
   menu({getBoundingClientRect:()=>({top:e.clientY,left:e.clientX,bottom:e.clientY}),closest:()=>false,contains:()=>false},add=>{
     if(!o.points&&o.kind!=="image")add("Edit label","edit",()=>labelObject(o));
     add("Duplicate","copy",()=>paste(copyObjects()));add("Bring to front","up",()=>order(true));
     add("Send to back","down",()=>order(false));add("Delete","trash",del);
   });
 };
 function zoom(f,p){
   if(gesture)return;
   const v=view(),z=cap(v.z*f,.2,4);
   const x=p?.x??v.x+640/v.z,y=p?.y??v.y+360/v.z;
   v.x=x-(x-v.x)*v.z/z;v.y=y-(y-v.y)*v.z/z;v.z=z;grid();changed();
 }
 feed.onwheel=e=>{
   if(mode!=="board"||privateView)return;
   e.preventDefault();zoom(e.deltaY<0?1.1:1/1.1,world(e));
 };
 function fit(){
   const p=current();
   if(!items().length)p.view=B.view();
   else {
     const r=B.extent(items(),items()),z=cap(Math.min(1160/(r.w||1),600/(r.h||1)),.02,4);
     p.view={x:r.x+r.w/2-640/z,y:r.y+r.h/2-360/z,z};
   }
   grid();changed();
 }
 el("fit").onclick=fit;el("plus").onclick=()=>zoom(1.25);el("minus").onclick=()=>zoom(.8);
 el("zoom").onclick=()=>{current().view=B.view();grid();changed()};
 el("undo").onclick=()=>restore(history,future);el("redo").onclick=()=>restore(future,history);
 el("more").onclick=()=>menu(el("more"),add=>{
   for(const k of ["dots","lines","plain"])add(({dots:"Dot grid",lines:"Square grid",plain:"Plain board"})[k],current().grid===k?"check":"board",()=>{
     checkpoint();current().grid=k;grid();changed();
   },current().grid===k);
   add(snap?"Disable snapping":"Snap to grid","fit",()=>snap=!snap);
   if(items().some(o=>o.fixed))add("Unlock backgrounds","lock",()=>{checkpoint();items().forEach(o=>o.fixed=false);changed()});
   add("Keyboard shortcuts","keyboard",()=>show("help"));
   add("Clear this page","trash",()=>ask("Clear this page?",()=>{
     checkpoint();current().items=[];current().view=B.view();selection=[];refresh();
   }));
 });
 el("addPage").onclick=()=>addPage(B.page("Page "+(pages.length+1)));
 el("speaker").onfocus=()=>{el("speaker").dataset.initial=current().notes};
 el("speaker").oninput=e=>{
   if(el("speaker").dataset.initial!==undefined){
     checkpoint();delete el("speaker").dataset.initial;updateButtons();
   }
   current().notes=e.target.value;later();
 };
 el("templates").onclick=()=>{
   const gallery=el("gallery");gallery.replaceChildren();
   for(const f of B.templates){
     const p=f(),b=button(gallery,p.name,null,()=>{el("library").close();addPage(f())},true);
     b.prepend(thumb(p,true));
   }
   show("library");
 };
 const examples=[
   ["If / else",'const score = 82;\n\nif (score >= 50) {\n  console.log("Pass");\n} else {\n  console.log("Try again");\n}'],
   ["Arrays & indexes",'const scores = [82, 95, 71, 88, 94];\n\nconsole.log(scores[2]);\nconsole.log(scores.length);'],
   ["Class average",el("source").value],
   ["For loop",'for (let i = 1; i <= 5; i++) {\n  console.log(i, "squared is", i * i);\n}'],
 ];
 el("examples").onclick=()=>menu(el("examples"),add=>{
   for(const [name,s] of examples)add(name,"code",()=>{el("edit").click();el("source").value=s;el("source").setCustomValidity("")});
 });
 const keylist=el("keys");
 for(const [label,key] of [...tools.map(t=>t.slice(1)),["Undo / redo","Ctrl Z / Ctrl Shift Z"],["Duplicate","Ctrl D"],["Pan","Hold Space"],["Next / previous","PgDn / PgUp"],["Fit objects","F"],["Edit label","Enter"],["Exit view","Esc"]]){
   const div=document.createElement("div"),kbd=document.createElement("kbd");kbd.textContent=key;div.append(label,kbd);keylist.append(div);
 }
 const typing=e=>!!e.target.closest?.("input,textarea,dialog,[contenteditable]");
 document.addEventListener("keydown",e=>{
   if(typing(e)||document.querySelector("dialog[open]"))return;
   if(e.key==="Escape"){
     if(gesture)return;
     if(!pop.hidden)return close();
     if(privateView)return student(false);
     if(document.body.classList.contains("openSide"))return document.body.classList.remove("openSide");
     if(selection.length||tool!=="select")return choose("select");
     if(document.body.classList.contains("focus"))return focusMode();
   }
   if(privateView||mode!=="board"||gesture||e.altKey)return;
   const key=e.key.toLowerCase(),cmd=e.metaKey||e.ctrlKey;
   if(cmd){
     if(key==="z")e.shiftKey?el("redo").click():el("undo").click();
     else if(key==="y")el("redo").click();
     else if(key==="d")paste(copyObjects());
     else if(key==="c"&&selection.length)return;
     else if(key==="a"){selection=items().filter(o=>!o.fixed).map(o=>o.id);styles();redraw()}
     else return;
   }else if(key===" "&&!e.target.closest("button")){space=true;feed.style.cursor="grab"}
   else if(["delete","backspace"].includes(key))del();
   else if(key==="enter"&&selected()&&!e.target.closest("button"))labelObject(selected());
   else if(key==="pageup"||key==="pagedown")goPage(index+(key==="pagedown"?1:-1));
   else if(key==="f") fit();
   else if(key==="?")show("help");
   else if(key.startsWith("arrow")&&selection.length){
     const n=e.shiftKey?20:3;checkpoint();
     for(const o of picked())move(o,clone(o),key==="arrowleft"?-n:key==="arrowright"?n:0,key==="arrowup"?-n:key==="arrowdown"?n:0);
     changed();
   }else{
     const found=tools.find(t=>t[2].toLowerCase()===key);
     if(!found||e.repeat)return;
     activate(found[0]);
   }
   e.preventDefault();
 });
 window.addEventListener("keyup",e=>{if(e.key===" ")space=false});
 window.addEventListener("blur",()=>space=false);
 // Raster imports are resized and re-encoded in this browser. Project files
 // only contain local image data, never network URLs or executable markup.
 const loadImage=src=>new Promise((resolve,reject)=>{
   if(images.has(src))return resolve(images.get(src));
   const im=new Image();im.onload=()=>{images.set(src,im);resolve(im)};im.onerror=reject;im.src=src;
 });
 async function addImage(file){
   if(!file||!["image/png","image/jpeg","image/webp"].includes(file.type)||file.size>12e6)return tip("Choose a PNG, JPEG or WebP under 12 MB.");
   try{
     const bmp=await createImageBitmap(file),c=document.createElement("canvas"),s=Math.min(1,1500/bmp.width,1200/bmp.height);
     c.width=Math.max(1,Math.round(bmp.width*s));c.height=Math.max(1,Math.round(bmp.height*s));
     c.getContext("2d").drawImage(bmp,0,0,c.width,c.height);bmp.close();
     const src=c.toDataURL("image/webp",.89);await loadImage(src);
     const v=view(),z=Math.min(840/c.width,500/c.height,1.5)/v.z,w=c.width*z,h=c.height*z;
     append(B.box("image",v.x+640/v.z-w/2,v.y+360/v.z-h/2,w,h,"",B.ink,"none",30,{src}));
   }catch{tip("Could not open that image. Try a smaller file.")}
 }
 el("upload").onchange=e=>{addImage(e.target.files[0]);e.target.value=""};
 document.addEventListener("copy",e=>{
   if(typing(e)||mode!=="board"||privateView||!selection.length)return;
   buffer=copyObjects();e.clipboardData.setData("application/x-diginorth-board","1");
   e.clipboardData.setData("text/plain",buffer.map(o=>o.text||o.label||o.kind).join("\n"));
   e.preventDefault();
 });
 document.addEventListener("paste",e=>{
   if(typing(e)||mode!=="board"||privateView)return;
   const file=e.clipboardData.files[0],t=e.clipboardData.getData("text/plain");
   if(file)addImage(file);else if(buffer&&e.clipboardData.getData("application/x-diginorth-board"))paste(buffer);
   else if(t){const v=view();append(B.txt(v.x+280/v.z,v.y+260/v.z,720/v.z,220/v.z,t.slice(0,500)))}
 });
 feed.ondragover=e=>{if(mode==="board")e.preventDefault()};
 feed.ondrop=e=>{e.preventDefault();if(mode==="board"&&!privateView)addImage(e.dataTransfer.files[0])};
 document.querySelectorAll("[data-capture]").forEach(b=>b.onclick=async()=>{
   const title={code:"Code example",camera:"Camera capture",screen:"Screen capture"}[mode];
   const src=feed.toDataURL("image/png");await loadImage(src);
   addPage(B.page(title,[B.box("image",0,0,1280,720,"",B.ink,"none",32,{src,fixed:true})]));
   choose("pen");tip("Frame captured. Draw on top or unlock it in Board options.");
 });
 function validate(data){
   const number=(n,m=1e6)=>Number.isFinite(n)&&Math.abs(n)<=m;
   const string=(s,n)=>typeof s==="string"&&s.length<=n;
   const check=v=>{if(!v)throw Error("Invalid lesson")};
   check(Array.isArray(data.pages)&&data.pages.length&&data.pages.length<=40);
   let count=0,totalPoints=0;
   for(const p of data.pages){
     check(string(p.name,240)&&Array.isArray(p.items)&&["dots","lines","plain"].includes(p.grid));
     check(!p.notes||string(p.notes,4000));p.notes=p.notes||"";
     check(number(p.view?.x)&&number(p.view.y)&&number(p.view.z,4)&&p.view.z>=.02);
     const ids=new Set();
     for(const o of p.items){
       check(++count<5000&&string(o.id,80)&&!ids.has(o.id));
       ids.add(o.id);check([...B.kinds,...B.wires,"text","note","image","pen","marker"].includes(o.kind));
       for(const k of ["text","label"])check(o[k]==null||string(o[k],500));
       for(const k of ["color","fill","fg","labelColor"])check(o[k]==null||o[k]==="none"||/^#[0-9a-f]{6}$/i.test(o[k]));
       check(number(o.stroke,4000)&&o.stroke>0&&(!o.tilt||number(o.tilt,7)));
       if(o.kind==="pen"||o.kind==="marker"){
         check(Array.isArray(o.points)&&o.points.length>0&&(totalPoints+=o.points.length)<200000);
         for(const pt of o.points)check(Array.isArray(pt)&&number(pt[0])&&number(pt[1]));
       }else{
         check(o.font==null||["code","hand","sans"].includes(o.font));
         check(!o.points&&number(o.x)&&number(o.y)&&number(o.w)&&number(o.h)&&number(o.size,200));
         check(B.isWire(o)||(o.w>0&&o.h>0));
         if(o.kind==="image")check(string(o.src,16000000)&&/^data:image\/(png|webp|jpeg);base64,[a-z0-9+/]+=*$/i.test(o.src));
       }
     }
   }
   return data.pages;
 }
 async function readImages(list){
   for(const p of list)for(const o of p.items)if(o.kind==="image")await loadImage(o.src);
 }
 el("restore").onchange=async e=>{
   const file=e.target.files[0];e.target.value="";
   if(!file)return;
   try{
     if(file.size>40e6)throw Error();
     const obj=JSON.parse(await file.text());
     if(obj.format!=="dn-board-1")throw Error();
     const list=validate(obj);
     if(list.length+pages.length>40)return tip("This would take the lesson over 40 pages.");
     await readImages(list);checkpoint();const next=pages.length;
     pages.push(...list.map(p=>({...p,notes:""})));goPage(next);
   }catch{tip("Select an editable DigiNorth board file under 40 MB.")}
 };
 const filename=()=>el("title").value.replace(/[^a-z0-9_-]+/gi,"-").slice(0,70)||"DigiNorth";
 function printAll(){
   const area=document.createElement("div");area.id="printPages";
   for(const p of pages){
     const c=document.createElement("canvas");c.width=1280;c.height=720;B.render(c.getContext("2d"),p,images);area.append(c);
   }
   document.body.append(area);window.print();area.remove();
 }
 el("export").onclick=()=>menu(el("export"),add=>{
   add("Current view · PNG","image",()=>feed.toBlob(b=>download(b,filename()+"-"+(index+1)+".png")));
   add("Print pages / PDF","board",printAll);
   add("Editable board · JSON","download",()=>{
     const data=JSON.stringify({format:"dn-board-1",pages:pages.map(({notes,...p})=>p)});
     download(new Blob([data],{type:"application/json"}),filename()+".json");
   });
   add("Import board pages","upload",()=>el("restore").click());
   add("Private notes · TXT","lock",()=>download(new Blob([pages.map(p=>p.name+"\n"+p.notes).join("\n\n")],{type:"text/plain"}),filename()+"-private.txt"));
 });
 el("rename").onclick=()=>{el("title").focus();el("title").select()};
 function sizeTitle(){el("title").style.width=Math.min(420,Math.max(105,el("title").value.length*9.5+24))+"px"}
 el("title").oninput=()=>{sizeTitle();later()};
 el("title").onkeydown=e=>{if(e.key==="Enter")el("title").blur()};
 el("profile").onclick=()=>show("account");
 el("shortcuts").onclick=()=>{el("account").close();show("help")};
 el("hideRecord").onclick=()=>el("recordingInfo").hidden=true;
 el("getRecording").onclick=()=>el("download").click();
 function focusMode(){
   const on=document.body.classList.toggle("focus");document.body.classList.remove("openSide");setIcon(el("expand"),on?"compress":"expand");
   el("expand").title=on?"Exit focus mode":"Focus mode";
 }
 el("expand").onclick=focusMode;
 function student(on){
   privateView=on;document.body.classList.toggle("peek",on);el("peek").hidden=!on;
   close();laser=null;redraw();
 }
 el("studentView").onclick=()=>student(true);el("leaveView").onclick=()=>student(false);
 el("panelBtn").onclick=()=>{
   document.body.classList.remove("focus");setIcon(el("expand"),"expand");
   document.body.classList.toggle(innerWidth<=1000?"openSide":"closedSide");
 };
 el("closeSide").onclick=()=>document.body.classList.remove("openSide");
 const timerLabel=el("duration");
 let seconds=300,remaining=seconds,deadline=0;
 function timer(){
   if(deadline){
     remaining=Math.max(0,Math.ceil((deadline-Date.now())/1000));
     if(!remaining){deadline=0;tip("Time is up");clockState()}
   }
   timerLabel.textContent=[Math.floor(remaining/60),remaining%60].map(v=>String(v).padStart(2,"0")).join(":");
   timerLabel.classList.toggle("urgent",remaining<=10);
 }
 function clockState(){
   setIcon(el("clock"),deadline?"pause":"play");
   el("clock").title=deadline?"Pause countdown":"Start countdown";
   el("clock").setAttribute("aria-label",el("clock").title);
 }
 function reset(){deadline=0;remaining=seconds;timer();clockState()}
 el("resetTimer").onclick=reset;
 el("clock").onclick=()=>{if(!remaining)remaining=seconds;deadline=deadline?0:Date.now()+remaining*1000;clockState();timer()};
 setInterval(timer,250);
 timerLabel.onclick=el("timerOptions").onclick=e=>menu(e.currentTarget,add=>{
   for(const n of [1,3,5,10,15,25])add(n+" min","timer",()=>{seconds=n*60;reset()},seconds===n*60);
   add("Custom duration","edit",()=>edit("Duration in minutes",String(seconds/60),s=>{
     if(!Number.isFinite(+s)||+s<.1||+s>180)return tip("Choose 0.1 to 180 minutes.");
     seconds=Math.round(+s*60);reset();
   },8));
 });
 function modeChanged(next){
   mode=next;close();gesture=null;preview=null;laser=null;selection=[];
   el("desk").classList.toggle("board",mode==="board");
   el("handles").hidden=mode!=="board";
   for(const b of document.querySelectorAll("[data-source]"))b.setAttribute("aria-pressed",String(b.dataset.source===mode));
   if(mode==="board"){choose("select");grid()}
   else {feed.style.cursor="default";if(mode==="screen")tip("Share only the lesson window. A full desktop may reveal your notes.")}
 }
 function toggle(id,on){
   const b=el(id);b.setAttribute("aria-pressed",String(on));
   if(id==="mic"){setIcon(b,on?"mic":"muted");b.title=on?"Mute microphone":"Enable microphone"}
   if(id==="record"){b.querySelector("span").textContent=on?"Stop":"Record";b.title=on?"Stop recording":"Record locally"}
 }
 function recorded(){
   el("recordingInfo").hidden=false;el("getRecording").hidden=false;
 }
 for(const b of document.querySelectorAll("button[aria-label]"))b.title=b.getAttribute("aria-label");
 try{
   const data=JSON.parse(sessionStorage.getItem(docKey));
   if(data){
     const list=validate(data);pages=list;index=cap(data.index|0,0,pages.length-1);
     if(typeof data.title==="string")el("title").value=data.title;
     readImages(list).then(()=>{redraw();showPages()}).catch(()=>tip("One or more saved images could not be loaded."));
   }
 }catch{tip("Saved draft unavailable. Import a saved board to continue.")}
 window.addEventListener("pagehide",stash);
 new ResizeObserver(()=>{grid();paintHandles();if(anchor)position()}).observe(feed);
 window.addEventListener("resize",close);
 document.fonts.load("700 40px Caveat").catch(()=>{});
 document.fonts.load("600 40px Onest").catch(()=>{});
 document.fonts.ready.then(()=>{redraw();showPages()});
 sizeTitle();refresh();
 function keepInk(strokes){
   if(!strokes.length||mode!=="board")return;
   const v=view();
   checkpoint();
   for(const pts of strokes)items().push(B.sketch(pts.map(([x,y])=>[v.x+x/v.z,v.y+y/v.z]),"#a331c9",5/v.z));
   changed();
 }
 async function slides(frames){
   if(pages.length+frames.length>40)throw Error("Make room in the lesson first. The limit is 40 pages.");
   const list=[];
   for(const {name,src} of frames){
     await loadImage(src);
     const slide=B.page(name,[B.box("image",0,0,1280,720,"",B.ink,"none",32,{src,fixed:true})]);
     slide.grid="plain";list.push(slide);
   }
   checkpoint();const next=pages.length;pages.push(...list);goPage(next);
 }
 const frame=()=>mode==="board"?JSON.stringify([index,current().name,view()]):"";
 return {frame,keepInk,slides,paint:redraw,modeChanged,toggle,recorded,tip,unsaved:()=>storageFailed};
};
})();
