"use strict";
// The instructor's files stay local. Only the selected rasterised slide enters the feed.
(() => {
  const trigger = $("deck"), input = $("slideFile");
  const fail = (reason="Unsupported deck. Export the presentation to PDF and try again.") => {throw Error(reason);};
  const limit = count => {
    if (!count || count > 39) fail("Use a deck with 1–39 pages. Split longer files first.");
  };
  function canvas() {
    const c=document.createElement("canvas");
    c.width=1280;c.height=720;
    const ctx=c.getContext("2d");
    ctx.fillStyle="white";ctx.fillRect(0,0,1280,720);
    return ctx;
  }
  const raster = ctx => ctx.canvas.toDataURL("image/webp",0.95);
  async function pdf(file) {
    let lib;
    try {lib=await import(trigger.dataset.pdf);}
    catch {fail("PDF renderer unavailable. Ask the administrator to install the slide assets.");}
    lib.GlobalWorkerOptions.workerSrc=trigger.dataset.worker;
    const job=lib.getDocument({data:new Uint8Array(await file.arrayBuffer()),isEvalSupported:false,
                              maxImageSize:16000000,stopAtErrors:true,useSystemFonts:true});
    try {
      const doc=await job.promise;
      limit(doc.numPages);
      const frames=[];
      for(let i=1;i<=doc.numPages;i++){
        const page=await doc.getPage(i);
        const box=page.getViewport({scale:1});
        const viewport=page.getViewport({scale:Math.min(1280/box.width,720/box.height)});
        const context=canvas();
        await page.render({canvasContext:context,viewport,
          transform:[1,0,0,1,(1280-viewport.width)/2,(720-viewport.height)/2]}).promise;
        frames.push({name:"Slide "+i,src:raster(context)});
        page.cleanup();
      }
      return frames;
    }finally{await job.destroy();}
  }
  // Read only named OOXML entries. Do not extract files, evaluate relationships or open external media.
  async function archive(file){
    const bytes=new Uint8Array(await file.arrayBuffer()), view=new DataView(bytes.buffer);
    const u16=i=>view.getUint16(i,true), u32=i=>view.getUint32(i,true);
    const text=new TextDecoder(), entries=new Map();
    let end=bytes.length-22, budget=48*1024*1024;
    while(end>=0 && end>=bytes.length-65557 && u32(end)!==0x06054b50)end--;
    if(end<0 || u32(end)!==0x06054b50 || u16(end+10)>2000)fail();
    let at=u32(end+16);
    for(let i=0;i<u16(end+10);i++){
      if(u32(at)!==0x02014b50 || u16(at+8)&1)fail();
      const len=u16(at+28), name=text.decode(bytes.subarray(at+46,at+46+len));
      if(entries.has(name))fail();
      entries.set(name,{start:u32(at+42),length:u32(at+20),size:u32(at+24),method:u16(at+10)});
      at+=46+len+u16(at+30)+u16(at+32);
    }
    async function read(name,max){
      const e=entries.get(name);
      if(!e || e.size>max || e.size>budget || u32(e.start)!==0x04034b50)fail();
      budget-=e.size;
      const start=e.start+30+u16(e.start+26)+u16(e.start+28);
      if(start+e.length>bytes.length)fail();
      const body=bytes.subarray(start,start+e.length);
      if(e.method===0 && body.length===e.size)return body;
      if(e.method!==8)fail();
      const reader=new Blob([body]).stream().pipeThrough(new DecompressionStream("deflate-raw")).getReader();
      const output=new Uint8Array(e.size);
      let offset=0;
      for(;;){
        const {done,value}=await reader.read();if(done)break;
        if(offset+value.length>e.size){await reader.cancel();fail();}
        output.set(value,offset);offset+=value.length;
      }
      if(offset!==e.size)fail();
      return output;
    }
    async function xml(name){
      const raw=text.decode(await read(name,2000000));
      if(/<!DOCTYPE|<!ENTITY/i.test(raw))fail();
      const doc=new DOMParser().parseFromString(raw,"application/xml");
      if(doc.getElementsByTagName("parsererror").length)fail();
      return doc;
    }
    return {xml,read,has:name=>entries.has(name)};
  }
  const all=(el,name)=>el?[...el.getElementsByTagNameNS("*",name)]:[];
  const first=(el,name)=>all(el,name)[0];
  const attr=(el,key)=>el?.getAttribute(key);
  const rel=(el,key)=>[...(el?.attributes||[])].find(a=>a.localName===key && a.namespaceURI)?.value;
  function color(el,fallback){
    const hex=attr(first(el,"srgbClr"),"val");
    return /^[a-f0-9]{6}$/i.test(hex)?"#"+hex:fallback;
  }
  const links=doc=>new Map(all(doc,"Relationship").filter(e=>attr(e,"TargetMode")!=="External")
    .map(e=>[attr(e,"Id"),attr(e,"Target")]));
  async function pptx(file){
    const zip=await archive(file), doc=await zip.xml("ppt/presentation.xml");
    const pages=all(doc,"sldId"), dims=first(doc,"sldSz"), width=+attr(dims,"cx"), height=+attr(dims,"cy");
    const order=links(await zip.xml("ppt/_rels/presentation.xml.rels"));
    limit(pages.length);
    if(!(width>0 && height>0))fail();
    const z=Math.min(1280/width,720/height), frames=[];
    for(const page of pages){
      const id=order.get(rel(page,"id"))?.match(/^(?:\/ppt\/)?slides\/(slide\d+\.xml)$/)?.[1];
      if(!id)fail();
      const slide=await zip.xml("ppt/slides/"+id), refs="ppt/slides/_rels/"+id+".rels";
      const targets=zip.has(refs)?links(await zip.xml(refs)):new Map();
      const c=canvas();
      c.translate((1280-width*z)/2,(720-height*z)/2);
      c.fillStyle=color(first(slide,"bg"),"white");c.fillRect(0,0,width*z,height*z);
      let fallbackY=45, rendered=0;
      for(const item of first(slide,"spTree")?.children||[]){
        const props=first(item,"spPr"),transform=first(props,"xfrm");
        const off=first(transform,"off"),ext=first(transform,"ext");
        const x=off?+attr(off,"x")*z:45,y=off?+attr(off,"y")*z:fallbackY;
        const w=ext?+attr(ext,"cx")*z:width*z-90,h=ext?+attr(ext,"cy")*z:height*z-y;
        if(!(w>0 && h>0))continue;
        if(item.localName==="pic"){
          const target=targets.get(rel(first(item,"blip"),"embed"));
          const image=target?.match(/^(?:\.\.\/|\/ppt\/)media\/([\w.-]+\.(?:png|jpe?g|webp))$/i)?.[1];
          if(!image)continue;
          const contents=await zip.read("ppt/media/"+image,8000000);
          if(!(contents[0]===137 || contents[0]===255 || contents[0]===82))continue;
          const bmp=await createImageBitmap(new Blob([contents]),{resizeWidth:Math.min(1600,Math.ceil(w)),resizeHeight:Math.min(1000,Math.ceil(h))});
          c.drawImage(bmp,x,y,w,h);bmp.close();rendered++;continue;
        }
        if(item.localName!=="sp")continue;
        const fill=first(props,"solidFill");
        if(fill){
          c.fillStyle=color(fill,"#eaf1ff");
          if(attr(first(props,"prstGeom"),"prst")==="ellipse"){
            c.beginPath();c.ellipse(x+w/2,y+h/2,w/2,h/2,0,0,Math.PI*2);c.fill();
          }else c.fillRect(x,y,w,h);
          rendered++;
        }
        c.save();c.beginPath();c.rect(x,y,w,h);c.clip();
        let top=y+5;
        const title=/title/i.test(attr(first(item,"ph"),"type")||"");
        for(const para of all(first(item,"txBody"),"p")){
          const style=first(para,"rPr"),size=Math.max(12,Math.min(88,+attr(style,"sz")*127*z||(title?42:28)));
          c.font=(title || attr(style,"b")==="1"?"bold ":"")+size+"px Onest, sans-serif";
          c.fillStyle=color(style,"#15223c");c.textBaseline="top";
          let line="";
          for(const word of all(para,"t").map(t=>t.textContent).join("").split(/\s+/)){
            if(line && c.measureText(line+" "+word).width>w-14){
              c.fillText(line,x+7,top,w-14);top+=size*1.22;line="";
            }
            line+=(line?" ":"")+word;
          }
          if(line){c.fillText(line,x+7,top,w-14);rendered++;}
          top+=size*1.32;
        }
        c.restore();fallbackY=top+20;
      }
      if(!rendered)fail();
      frames.push({name:"Slide "+(frames.length+1),src:raster(c)});
    }
    return frames;
  }
  trigger.onclick=()=>input.click();
  input.onchange=async()=>{
    const file=input.files[0];input.value="";
    if(!file)return;
    if(file.size>20000000 || !/\.(pdf|pptx)$/i.test(file.name))return studio.tip("Choose a PDF or PPTX up to 20 MB.");
    const power=/\.pptx$/i.test(file.name);
    if(power && !confirm("Import basic text, shapes and pictures? For exact layouts, charts and themes, export to PDF first."))return;
    trigger.disabled=true;
    studio.tip("Preparing slides on this device…");
    try{
      const frames=await (power?pptx(file):pdf(file));
      if(!confirm("Add "+frames.length+" pages and show the first slide"+(started?" to the live class":"")+"?"))return;
      await studio.slides(frames);
      studio.tip("Use Page Up and Page Down to move between slides.");
    }catch(e){
      studio.tip(/^(Use a deck|Make room|PDF renderer)/.test(e.message)?e.message:"Could not read this file. Try a smaller, unprotected PDF.");
    }finally{trigger.disabled=false;}
  };
})();
