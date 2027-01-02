"use strict";
// Each page uses world coordinates. A 1280 by 720 viewport is shared by
// the presenter, LiveKit, local recordings and the image exporter.
window.DNBoard = (() => {
  const W = 1280, H = 720, ink = "#172640", blue = "#2263e9", grey = "#526581";
  const kinds = ["rect","pill","ellipse","diamond","triangle","hexagon","star","cloud","cylinder","parallelogram","bubble","heart"];
  const wires = ["line","arrow","elbow","double"];
  const fonts = {sans:"Onest, sans-serif", hand:"Caveat, cursive", code:"monospace"};
  const id = () => crypto.randomUUID();
  const view = () => ({x:0,y:0,z:1});
  const page = (name,items=[],notes="") => ({name,items,notes,view:view(),grid:"dots"});
  const box = (kind,x,y,w,h,text="",color=blue,fill="#e3eeff",size=32,props={}) =>
    ({id:id(),kind,x,y,w,h,text,color,fill,size,stroke:3,...props});
  const txt = (x,y,w,h,str,size=34,props={}) =>
    box("text",x,y,w,h,str,ink,"none",size,{align:"left",...props});
  const note = (x,y,w,h,str,fill="#ffed91",props={}) =>
    box("note",x,y,w,h,str,"#37301a",fill,39,{font:"hand",...props});
  const link = (a,b,props={}) => box("arrow",0,0,0,0,"",grey,"none",25,{a:a.id,b:b.id,stroke:4,...props});
  const sketch = (points,color=blue,stroke=5) => ({id:id(),kind:"pen",points,color,stroke});
  function condition() {
    const a=box("pill",79,296,265,110,"score = 82","#8056d9","#eee6ff",32,{font:"code",fg:"#573599"});
    const b=box("diamond",455,218,320,266,"score >= 50?","#3576ed","#e0edff",31,{fg:"#164ba5"});
    const c=box("rect",964,152,239,104,"Pass","#18a877","#d9f7e9",36,{badge:"check",fg:"#04764f"});
    const d=box("rect",964,446,239,104,"Try again","#ee697a","#ffe3e7",33,{badge:"cross",fg:"#ba314d"});
    return page("If / else",[
      txt(79,49,950,82,"How if / else works",53,{bold:true}),
      sketch([[202,133],[288,122],[427,128]],blue,6),
      link(a,b),link(b,c,{kind:"elbow",label:"Yes",labelColor:"#07865c"}),
      link(b,d,{kind:"elbow",label:"No",labelColor:"#d43652"}),a,b,c,d,
      note(175,466,287,176,"What happens if\nthe score is 50?", "#ffed94",{tilt:-.067}),
      sketch([[478,562],[564,558],[582,522],[548,514],[546,552],[636,534],[658,482]],"#485779",3.5),
      sketch([[636,497],[659,480],[666,504]],"#485779",3.5),
    ],"Ask the class what happens when the score is exactly 50. Then change >= to > and compare the results.");
  }
  const heading = (str) => txt(80,46,1100,80,str,49,{bold:true});
  function arrays() {
    let items=[heading("Arrays & indexes"),txt(85,160,1100,65,"const scores = [82, 95, 71, 88, 94];",38,{font:"code",color:"#305cc2"})];
    ["82","95","71","88","94"].forEach((n,i)=>{
      const col=["#7756d8","#2772ed","#079977","#da9228","#db5673"][i];
      items.push(box("rect",90+227*i,274,187,123,n,col,["#ebe5ff","#e1eeff","#d7f7e9","#fff2cd","#ffe3ed"][i],45),
        txt(90+227*i,407,187,70,"["+i+"]",33,{align:"center",font:"code",color:grey}));
    });
    items.push(note(154,515,375,124,"Start counting at zero!","#fff0a6",{tilt:-.045}),
      txt(627,527,569,86,"scores[2]  →  71",43,{font:"code",color:"#007a5b"}));
    return page("Arrays & indexes",items,"Ask a member to identify the third score before revealing its index.");
  }
  function functions() {
    const a=box("pill",64,273,243,121,"Input","#8451df","#eee6ff",36);
    const b=box("rect",443,229,378,208,"average(scores)","#2870e6","#e2eeff",35,{font:"code"});
    const c=box("pill",955,273,252,121,"Output","#0c996f","#def8eb",36);
    return page("Functions",[heading("How functions work"),link(a,b),link(b,c),a,b,c,
      txt(55,411,260,106,"5 scores",34,{font:"hand",align:"center"}),txt(957,420,247,87,"86",42,{align:"center"}),
      note(445,506,376,127,"What does return do?","#ffe89a",{tilt:-.04})],
      "Switch to Code and run the class average example. Point out the input, calculation and return value.");
  }
  function mind() {
    const core=box("ellipse",456,258,368,182,"Project idea",blue,"#ddecff",42);
    const arms=["Problem","Users","Prototype","Test"].map((s,i)=>box("rect",i%2?914:77,i<2?82:493,280,122,s,["#8757d9","#08a278","#e59e2e","#e8657a"][i],["#eee5ff","#dbf8ec","#fff1c9","#ffe6eb"][i],34));
    return page("Mind map",[...arms.map(a=>link(core,a)),...arms,core]);
  }
  function sprint(){
    const items=[heading("Project sprint")];
    ["To do","In progress","Done"].forEach((s,i)=>{
      const x=66+i*389;
      items.push(box("rect",x,172,368,484,"","#dce4ef","#f7f9fe",28),txt(x+30,187,299,84,s,34,{bold:true}),
        note(x+38,294,287,165,["Test with\nthree members","Build a\nprototype","Pick a problem"][i],["#ffeda0","#dfeaff","#c7f5df"][i]));
    });
    return page("Task board",items);
  }
  function system(){
    const a=box("rect",72,260,250,134,"Browser","#7b5bd6","#eee7ff",34);
    const b=box("rect",500,260,276,134,"Django API",blue,"#e5efff",34);
    const c=box("cylinder",965,215,245,230,"Database","#109b7b","#d1f8e8",34);
    return page("Architecture",[heading("A web request"),link(a,b,{kind:"double"}),link(b,c,{kind:"double"}),a,b,c,
      txt(327,248,168,58,"HTTPS",24,{align:"center",color:grey}),txt(786,248,168,58,"SQL",24,{align:"center",color:grey}),
      note(350,502,561,128,"Where do we check permissions?","#ffef9e",{tilt:-.02})]);
  }
  const templates=[condition,arrays,functions,mind,sprint,system];
  const isWire = o => wires.includes(o.kind);
  const anchorable = o => !isWire(o) && !o.points && !o.locked;
  function bounds(o){
    if(o.points){
      let x=Infinity, y=Infinity, X=-Infinity, Y=-Infinity;
      for(const [a,b] of o.points){x=Math.min(x,a);X=Math.max(X,a);y=Math.min(y,b);Y=Math.max(Y,b)}
      return {x,y,w:X-x,h:Y-y};
    }
    return {x:Math.min(o.x,o.x+o.w),y:Math.min(o.y,o.y+o.h),w:Math.abs(o.w),h:Math.abs(o.h)};
  }
  const center = o => [o.x+o.w/2,o.y+o.h/2];
  // For curved and angled shapes use the actual vector outline. Test a
  // centre ray on a separate context, with no transform from the viewport.
  let probe;
  function borderPoint(o,x,y,dx,dy){
    probe ||= document.createElement("canvas").getContext("2d");
    shape(probe,o.kind,o.w,o.h);
    let lo=0,hi=1.001/Math.max(Math.abs(dx)*2/o.w,Math.abs(dy)*2/o.h);
    for(let i=0;i<15;i++){
      const t=(lo+hi)/2;
      if(probe.isPointInPath(o.w/2+t*dx,o.h/2+t*dy))lo=t;
      else hi=t;
    }
    return [x+lo*dx,y+lo*dy];
  }
  function edge(o,to,axis){
    const [x,y]=center(o), dx=to[0]-x, dy=to[1]-y;
    const ax=Math.abs(dx)*2/o.w, ay=Math.abs(dy)*2/o.h;
    if(!ax&&!ay)return [x,y];
    if(axis==="h")return borderPoint(o,x,y,dx<0?-1:1,0);
    if(axis==="v")return borderPoint(o,x,y,0,dy<0?-1:1);
    if(kinds.includes(o.kind)&&!["diamond","ellipse"].includes(o.kind))return borderPoint(o,x,y,dx,dy);
    const div=o.kind==="diamond"?ax+ay:o.kind==="ellipse"?Math.hypot(ax,ay):Math.max(ax,ay);
    return div?[x+dx/div,y+dy/div]:[x,y];
  }
  function path(o,items){
    const a=items.find(v=>v.id===o.a&&anchorable(v)),b=items.find(v=>v.id===o.b&&anchorable(v));
    let start=a?center(a):[o.x,o.y],end=b?center(b):[o.x+o.w,o.y+o.h];
    const el=o.kind==="elbow";
    const axis=el?(Math.abs(start[0]-end[0])<Math.max(65,((a?.w||0)+(b?.w||0))*.42)?"v":"h"):"";
    const p=a?edge(a,end,axis):start, q=b?edge(b,start,axis):end;
    if(axis==="v"){
      const mid=(p[1]+q[1])/2;
      return [p,[p[0],mid],[q[0],mid],q];
    }
    const middle=(p[0]+q[0])/2;
    return el?[p,[middle,p[1]],[middle,q[1]],q]:[p,q];
  }
  function rect(o,items){return isWire(o)?bounds({points:path(o,items)}):bounds(o)}
  function extent(list,items){
    const pts=[];
    for(const o of list){const r=rect(o,items);pts.push([r.x,r.y],[r.x+r.w,r.y+r.h])}
    return bounds({points:pts});
  }
  const transform=(c,v)=>c.setTransform(v.z,0,0,v.z,-v.x*v.z,-v.y*v.z);
  function curve(c,pts,smooth){
    c.beginPath();c.moveTo(...pts[0]);
    if(smooth) for(let i=1;i<pts.length-1;i++){
      const a=pts[i],b=pts[i+1];
      c.quadraticCurveTo(a[0],a[1],(a[0]+b[0])/2,(a[1]+b[1])/2);
    }
    else for(let i=1;i<pts.length-1;i++)c.lineTo(...pts[i]);
    c.lineTo(...pts.at(-1));c.stroke();
  }
  function arrow(c,[x,y],[p,q]){
    const angle=Math.atan2(y-q,x-p);
    c.save();c.translate(x,y);c.rotate(angle);
    curve(c,[[-15,-9],[0,0],[-15,9]]);c.restore();
  }
  function shape(c,k,w,h){
    c.beginPath();
    const poly=pts=>{pts.forEach(([x,y])=>c.lineTo(x*w,y*h));c.closePath()};
    switch(k){
      case "ellipse":c.ellipse(w/2,h/2,w/2,h/2,0,0,2*Math.PI);break;
      case "diamond":poly([[.5,0],[1,.5],[.5,1],[0,.5]]);break;
      case "triangle":poly([[.5,0],[1,1],[0,1]]);break;
      case "hexagon":poly([[.22,0],[.78,0],[1,.5],[.78,1],[.22,1],[0,.5]]);break;
      case "parallelogram":poly([[.2,0],[1,0],[.8,1],[0,1]]);break;
      case "star":poly(Array.from({length:10},(_,i)=>[.5+Math.sin(i*Math.PI/5)*(i%2?.24:.5),.5-Math.cos(i*Math.PI/5)*(i%2?.24:.5)]));break;
      case "bubble":poly([[0,0],[1,0],[1,.8],[.36,.8],[.18,1],[.18,.8],[0,.8]]);break;
      case "heart":
        c.moveTo(w/2,h);c.bezierCurveTo(-.6*w,.25*h,.38*w,-.3*h,.5*w,.2*h);
        c.bezierCurveTo(.62*w,-.3*h,1.6*w,.25*h,w/2,h);break;
      case "cloud":
        c.moveTo(w*.2,h*.93);c.bezierCurveTo(-w*.09,h*.93,-w*.04,h*.35,w*.15,h*.34);
        c.bezierCurveTo(w*.12,0,w*.43,0,w*.49,h*.14);c.bezierCurveTo(w*.62,-h*.09,w*.91,h*.04,w*.86,h*.4);
        c.bezierCurveTo(w*1.1,h*.42,w*1.02,h*.96,w*.8,h*.93);c.closePath();break;
      case "cylinder":
        c.ellipse(w/2,.14*h,w/2,.14*h,0,Math.PI,2*Math.PI);
        c.lineTo(w,h*.86);c.ellipse(w/2,.86*h,w/2,.14*h,0,0,Math.PI);c.closePath();break;
      default:c.roundRect(0,0,w,h,k==="pill"?Math.min(w,h)/2:k==="note"?2:Math.min(20,w/5,h/5));
    }
  }
  function label(c,o){
    if(!o.text)return;
    const left=o.align==="left", badge=o.badge?49:0;
    const ratio=({diamond:.72,triangle:.5,star:.48,heart:.57,hexagon:.72,parallelogram:.72})[o.kind]||.91;
    const w=Math.max(1,(left?o.w:o.w*ratio)-badge),h=o.h*(o.kind==="diamond"?.48:.85);
    c.textAlign=left?"left":"center"; c.textBaseline="middle";
    let size=o.size||32,rows;
    for(;;){
      c.font=(o.bold||o.font==="hand"?"700 ":"600 ")+size+"px "+fonts[o.font||"sans"];
      rows=[];
      for(const line of o.text.split("\n")){
        let current="";
        for(const word of line.split(" ")){
          const test=current?current+" "+word:word;
          if(current&&c.measureText(test).width>w){rows.push(current);current=word}
          else current=test;
        }
        rows.push(current);
      }
      if(size<=10||rows.length*size*1.16<=h)break;
      size-=2;
    }
    c.save();c.beginPath();c.rect(0,0,o.w,o.h);c.clip();
    const y=o.h*(o.kind==="triangle"?.65:o.kind==="bubble"?.4:.51);
    if(badge){
      const x=(o.w-Math.min(w,c.measureText(rows[0]).width)-badge)/2+18;
      c.fillStyle=o.color;c.beginPath();c.arc(x,y,17,0,2*Math.PI);c.fill();
      c.strokeStyle="white";c.lineWidth=3;
      if(o.badge==="check")curve(c,[[x-8,y],[x-2,y+6],[x+8,y-6]]);
      else {curve(c,[[x-6,y-6],[x+6,y+6]]);curve(c,[[x-6,y+6],[x+6,y-6]])}
    }
    c.fillStyle=o.fg||(o.kind==="text"||o.kind==="note"?o.color:ink);
    rows.forEach((row,i)=>c.fillText(row,left?0:(o.w+badge)/2,y+(i-(rows.length-1)/2)*size*1.16,w));
    c.restore();
  }
  function draw(c,o,items,images){
    c.save();c.lineJoin="round";c.lineCap="round";
    c.lineWidth=o.stroke||3;c.strokeStyle=o.color||ink;
    if (o.dash) c.setLineDash([13,10]);
    if(o.points){
      if(o.kind==="marker")c.globalAlpha=.34;
      curve(c,o.points,true);
    }else if(isWire(o)){
      const pts=path(o,items);
      curve(c,pts);c.setLineDash([]);
      if(o.kind!=="line")arrow(c,pts.at(-1),pts.at(-2));
      if(o.kind==="double")arrow(c,pts[0],pts[1]);
      if(o.label){
        const vertical=Math.abs(pts.at(-2)[0]-pts.at(-1)[0])<5;
        const x=(pts.at(-1)[0]+pts.at(-2)[0])/2+(vertical?44:0);
        c.fillStyle=o.labelColor||o.color;c.textAlign="center";c.font="bold 30px Onest,sans-serif";
        c.fillText(o.label,x,vertical?(pts.at(-2)[1]+pts.at(-1)[1])/2:pts.at(-1)[1]-19,180);
      }
    }else{
      c.translate(o.x,o.y);
      const w=o.w,h=o.h;
      if(o.tilt){c.translate(w/2,h/2);c.rotate(o.tilt);c.translate(-w/2,-h/2)}
      if(o.kind==="image"){
        const image=images.get(o.src);
        if(image?.naturalWidth)c.drawImage(image,0,0,w,h);
      }else{
        if(o.kind!=="text"){
          shape(c,o.kind,w,h);
          if(o.kind==="note"){c.shadowColor="#39260b26";c.shadowBlur=13;c.shadowOffsetY=7}
          if(o.fill!=="none"){c.fillStyle=o.fill;c.fill()}
          c.shadowColor="transparent";
          if(o.kind!=="note")c.stroke();
          if(o.kind==="cylinder"){
            c.beginPath();c.ellipse(w/2,h*.14,w/2,h*.14,0,0,Math.PI);c.stroke();
          }
          if(o.kind==="note"){
            c.fillStyle="#63400013";c.fillRect(0,0,w,h*.13);
            c.fillStyle="#fff9";c.beginPath();c.moveTo(w-23,h);c.lineTo(w,h-23);c.lineTo(w,h);c.fill();
          }
        }
        label(c,o);
      }
    }
    c.restore();
  }
  function render(c,p,images,preview){
    c.save();
    c.setTransform(c.canvas.width/W,0,0,c.canvas.height/H,0,0);
    c.fillStyle="#fcfdff";c.fillRect(0,0,W,H);
    const v=p.view;
    if(p.grid!=="plain"){
      let step=v.z*28;
      while(step<18)step*=2;
      const x0=(-v.x*v.z)%step,y0=(-v.y*v.z)%step;
      c.fillStyle=p.grid==="dots"?"#ced9e9":"#dfe6f3";
      for(let x=x0;x<W;x+=step){
        if(p.grid==="lines")c.fillRect(x,0,1,H);
        else for(let y=y0;y<H;y+=step){c.beginPath();c.arc(x,y,1.43,0,Math.PI*2);c.fill()}
      }
      if(p.grid==="lines")for(let y=y0;y<H;y+=step)c.fillRect(0,y,W,1);
    }
    c.scale(v.z,v.z);c.translate(-v.x,-v.y);
    for(const o of p.items)draw(c,o,p.items,images);
    if(preview)draw(c,preview,p.items,images);
    c.restore();
  }
  function near(o,x,y,items,tolerance){
    const pts=o.points||(isWire(o)&&path(o,items));
    if(!pts){
      if(x<o.x-3||x>o.x+o.w+3||y<o.y-3||y>o.y+o.h+3)return false;
      if(!kinds.includes(o.kind))return true;
      probe ||= document.createElement("canvas").getContext("2d");
      shape(probe,o.kind,o.w,o.h);
      return probe.isPointInPath(x-o.x,y-o.y);
    }
    for(let i=0;i<pts.length;i++){
      const [a,b]=pts[i], [d,e]=pts[i+1]||pts[i],dx=d-a,dy=e-b;
      const t=Math.max(0,Math.min(1,((x-a)*dx+(y-b)*dy)/(dx**2+dy**2||1)));
      if(Math.hypot(x-a-t*dx,y-b-t*dy)<tolerance+o.stroke/2)return true;
    }
    return false;
  }
  return {W,H,id,kinds,wires,fonts,view,page,box,txt,note,templates,sketch,ink,blue,grey,isWire,anchorable,bounds,rect,extent,transform,path,render,near};
})();
