/* Behavioural Intelligence: the management dashboard.
   Layout, markup and interactions follow the approved v2 design. Every figure comes from Django (api/data/); this
   script only draws it. Writes go to api/do/<action>/ with the CSRF token and a one-time request token, and are
   checked on the server. Nothing is stored in the browser. */
(()=>{
'use strict';
const boot=JSON.parse(document.getElementById('bi-boot').textContent);
const icons=window.BI_ICONS||{};
const $=(q,p=document)=>p.querySelector(q), $$=(q,p=document)=>Array.from(p.querySelectorAll(q));
const app=$('#app'),sheet=$('#sheet'),pop=$('#pop');
const csrf=$('meta[name=csrf-token]')?.content||'';
const LOGO=window.BI_LOGO||'';
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
const I=(icon,n=19)=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" width="${n}" height="${n}" aria-hidden="true">${icons[icon]||icons.Circle}</svg>`;
const btn=(label,a,cls='',i='')=>`<button type="button" class="btn ${cls}" data-a="${esc(a)}">${i?I(i,17):''}${label}</button>`;
const ic=(i,a,l,cls='',inner='')=>`<button type="button" class="icon ${cls}" data-a="${a}" title="${esc(l)}" aria-label="${esc(l)}">${I(i,21)}${inner}</button>`;
const link=(label,a,i='')=>`<button type="button" class="link" data-a="${esc(a)}">${i?I(i,16):''}${label}</button>`;
const pill=(t,c='blue',i='')=>`<span class="pill t-${c}">${i?I(i,14):''}${esc(t)}</span>`;
const badge=(i,c='blue')=>`<span class="badge t-${c}">${I(i,20)}</span>`;
const info=(a,l)=>`<button class="info" data-a="${a}" title="${esc(l)}" aria-label="${esc(l)}">${I('Info',16)}</button>`;
const dot=c=>`<span class="keydot" style="--color:${c}"></span>`;
const head=(t,r='',h='')=>`<div class="head pair"><div class="row"><h2>${t}</h2>${h}</div>${r}</div>`;
const select=(opts,v,name,cls='')=>`<select aria-label="${esc(name)}" class="${cls}" name="${esc(name)}">${opts.map((l,i)=>`<option value="${i}"${+v===i?' selected':''}>${esc(l)}</option>`).join('')}</select>`;
const choose=(pairs,v,name,cls='')=>`<select aria-label="${esc(name)}" class="${cls}" name="${esc(name)}">${pairs.map(([k,l])=>`<option value="${esc(k)}"${String(v??'')===String(k)?' selected':''}>${esc(l)}</option>`).join('')}</select>`;
const field=(label,name,v='',place='',area=false,req=true,max=area?1500:100)=>`<label class="field">${label}${area?`<textarea name="${name}" rows="4" maxlength="${max}" placeholder="${esc(place)}" ${req?'required':''}>${esc(v)}</textarea>`:`<input name="${name}" maxlength="${max}" value="${esc(v)}" placeholder="${esc(place)}" ${req?'required':''}>`}</label>`;
const sf=(label,pairs,v,name)=>`<label class="field">${label}${choose(pairs,v,name)}</label>`;
const submit=(l,name='',value='',cls='')=>`<button type="submit" class="btn ${cls}"${name?` name="${name}" value="${value}"`:''}>${l}</button>`;
const sum=a=>a.reduce((p,q)=>p+q,0);
const pct=(n,d)=>d?+(100*n/d).toFixed(1)+'%':'—';
const rev=a=>a.slice().reverse();
const uuid=()=>crypto.randomUUID?crypto.randomUUID():'10000000-1000-4000-8000-100000000000'.replace(/[018]/g,c=>(c^crypto.getRandomValues(new Uint8Array(1))[0]&15>>c/4).toString(16));
const plural=(n,w,ws=w+'s')=>`${n} ${n===1?w:ws}`;

const sections=[
['Monitor',['home','Overview','Grid'],['activity','Activity feed','Pulse'],['members','Member journeys','Route']],
['Analyse',['funnels','Funnels','Funnel'],['retention','Retention','History'],['community','Community','UsersRound'],['work','Work & projects','FolderKanban'],['mail','Communications','Mail']],
['Improve',['friction','Friction points','Triangle'],['follow','Follow-ups','Inbox'],['experiments','Experiments','Flask'],['research','Research register','BookOpen'],['release','Release impact','Chart']]];
const menu=sections.flatMap(s=>s.slice(1));
const TABS={funnels:['activation','apply'],work:['week1','projects'],follow:['open','resolved','rota'],release:['baseline','compare']};
const DATED=['home','activity','members','retention'];
const colors=['#1668f3','#8157e7','#08a781','#ec9029'];
const groupNames=['Contributed','Visited only','No visit'];
const groupColors=['#1769ed','#14b7a1','#dce6f5'];
const seriesColors=['#1669ef','#865be8'];
const SEG=['contributed','visited','novisit','active','returning','eligible'];
const SEG_TITLE={contributed:'Contributed',visited:'Visited only',novisit:'No visit',active:'Active members',returning:'Returning members',eligible:'All members'};
const SEG_TEXT={contributed:'Posted, replied, cheered or responded to a meeting.',visited:'Visited without a visible action.',novisit:'No recorded visit in the selected window.',active:'At least one recorded visit or action.',returning:'Activity on two or more WAT dates.',eligible:'Members with an active membership, without staff and test accounts.'};
const STAGES=[['planned','Planned'],['testing','Testing'],['reviewed','Reviewed']];
const TYPES=['Observation','Hypothesis','Result'];
const NAMES={week1:'A shorter start to Week 1',first_reply:'First replies and return visits',guides:'Remember guide dismissals',idea_step:'Optional idea proposal',projects:'Let members ask before joining'};

let D=null,P={},params={},page='home',mode=0,query='',selectedStage=0,unit=0,focusSeries=-1,hist=[],lastFocus,failed='',loadedAt=0,feedLimit=60,busy=false,assistant;

// ---- people ------------------------------------------------------------------------------------------------------
const person=k=>P[k]||{name:'Member',initials:'?',color:'blue',cohort:''};
const nm=k=>k==null?'Unassigned':person(k).name;
const av=(k,n=38)=>{const p=person(k);return p.photo?`<img src="${esc(p.photo)}" width="${n}" height="${n}" style="width:${n}px;height:${n}px" class="avatar" alt="" loading="lazy">`:`<span class="avatar t-${esc(p.color||'blue')}" style="width:${n}px;height:${n}px">${esc(p.initials||'?')}</span>`};
const row=(t,d,a,i,c='blue',end='')=>`<button type="button" class="item" data-a="${esc(a)}">${typeof i==='number'?av(i):i?badge(i,c):''}<span class="grow"><b>${esc(t)}</b>${d?`<small>${esc(d)}</small>`:''}</span>${end}${I('ChevronRight',16)}</button>`;
const ownerPairs=()=>[['','Unassigned'],...D.owners.staff.map(k=>[k,nm(k)+' · Staff']),...D.owners.peers.map(k=>[k,nm(k)+' · Member'])];
const issueOf=key=>D.issues.find(f=>f.key===key);
const issuePairs=(none=true)=>[...(none?[['','No friction point']]:[]),...D.issues.map(f=>[f.key,f.label])];
const levelColor=l=>l==='High'?'red':l==='Done'?'teal':'orange';
const queueItem=id=>D.queue.find(t=>t.id===id);
const testOf=id=>D.register.tests.find(t=>String(t.id)===String(id));
const noteOf=id=>D.register.notes.find(t=>String(t.id)===String(id));
const since=()=>`Since ${D.observed.start_local}`;
const kpi=k=>D.kpis.find(m=>m.key===k);
const watDate=iso=>new Date(Date.parse(iso)+3600e3).toISOString().slice(0,10);
const fmtAt=iso=>iso?new Date(iso).toLocaleString('en-GB',{timeZone:'Africa/Lagos',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}):'';
const longDay=iso=>new Date(iso+'T12:00:00Z').toLocaleDateString('en-GB',{timeZone:'UTC',day:'numeric',month:'long',year:'numeric'});

// ---- server ------------------------------------------------------------------------------------------------------
async function load(quiet=false){
 if(D&&!quiet){busy=true;$('#body')?.classList.add('busy')}
 try{
  const r=await fetch(boot.api+'data/?'+new URLSearchParams(params),{credentials:'same-origin',headers:{Accept:'application/json'}});
  const type=r.headers.get('content-type')||'';
  if(r.status===403)throw Object.assign(new Error("You don't have access to Behavioural Intelligence."),{code:'access'});
  if(r.redirected||!type.includes('json'))throw Object.assign(new Error('Your session has ended. Sign in again to continue.'),{code:'signin'});
  if(!r.ok)throw new Error('The server could not prepare the figures ('+r.status+').');
  D=await r.json();P=D.people||{};loadedAt=Date.now();failed='';
 }catch(e){failed=e.code||'error';if(D)notify((e.message||'Could not refresh.')+' Showing figures as of '+D.asOfLabel+'.');else D=null;window.__biError=e.message||'Could not load the figures.'}
 busy=false;render();
}
async function send(what,data){
 const r=await fetch(boot.api+'do/'+what+'/',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRFToken':csrf,Accept:'application/json'},body:JSON.stringify(data)});
 let j={};try{j=await r.json()}catch{j={error:r.status===403?'This action needs a management account. Reload the page and sign in again.':'The server did not answer. Nothing was changed. Try again.'}}
 if(!r.ok||j.error)throw Object.assign(new Error(j.error||'Something went wrong. Nothing was changed.'),{field:j.field,status:r.status,data:j});
 return j;
}

// ---- notifications and panels -------------------------------------------------------------------------------------
let timeout;
function notify(t){if(sheet.open){let old=$('#localToast',sheet);if(old)old.remove();let alert=document.createElement('div');alert.id='localToast';alert.className='note t-orange';alert.setAttribute('role','alert');alert.textContent=t;$('.dialoghead',sheet).after(alert);setTimeout(()=>alert.remove(),4200);return}clearTimeout(timeout);$('#toast').textContent=t;$('#toast').classList.add('show');timeout=setTimeout(()=>$('#toast').classList.remove('show'),3600)}
function openSheet(title,body,kind='',back=false){
 if(!sheet.open){lastFocus=document.activeElement}
 if(back)hist.pop();
 sheet.className=kind;
 sheet.innerHTML=`<div class="dialoghead pair"><div class="row">${hist.length>1?ic('ChevronLeft','back','Previous panel'):''}<h2 id="sheetTitle">${esc(title)}</h2></div>${ic('Close','close','Close panel')}</div><div class="dialogbody stack">${body}</div>`;
 assistant?.addContext(hist.at(-1),sheet);
 if(!sheet.open)sheet.showModal();sheet.scrollTop=0;
 const auto=$('[autofocus]',sheet);if(auto)auto.focus();else $('[data-a=close]',sheet).focus({preventScroll:true});
}
function close(){if(sheet.open)sheet.close();hist=[];pop.innerHTML=''}
sheet.onclose=()=>{hist=[];if(lastFocus?.isConnected)lastFocus.focus({preventScroll:true})};
sheet.addEventListener('click',e=>{if(e.target===sheet){const r=sheet.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)close()}});

// ---- frame --------------------------------------------------------------------------------------------------------
const countOpen=()=>D?D.queueSummary.open:0;
const openIssues=()=>D?D.issues.filter(f=>f.level!=='Done'):[];
const navbutton=([k,l,i])=>`<button title="${l}" class="nav ${page===k?'active':''}" ${page===k?'aria-current="page"':''} data-a="go:${k}">${I(i,19)}<span>${l}</span>${k==='follow'&&countOpen()?`<span class="counter t-blue">${countOpen()}</span>`:k==='friction'&&openIssues().length?`<span class="counter t-orange">${openIssues().length}</span>`:''}</button>`;
const brand=`<button class="brand" data-a="go:home"><img src="${esc(LOGO)}" alt=""><span>DigiNorth</span></button>`;
const nav=()=>sections.map(([title,...items])=>`<div class="navblock"><div class="navtitle">${title}</div>${items.map(navbutton).join('')}</div>`).join('');
const unread=()=>D&&D.alerts.some(a=>!a.read);
const me=()=>D?D.me:{name:'',initials:''};
const top=(name)=>`<header class="top"><div class="row topin">
 ${ic('Panel','collapse','Toggle sidebar','desktop')}${ic('Menu','menu','Open menu','mobile')}
 <div class="row crumb desktop"><span class="muted">Management</span>${I('ChevronRight',15)}<span>${name}</span></div><div class="mobile">${brand}</div><div class="grow"></div>
 <button class="search row desktop" data-a="search">${I('Search',17)}<span class="cut">Search dashboard...</span><span class="key">${/Mac|iPhone|iPad/.test(navigator.platform)?'⌘ K':'Ctrl K'}</span></button>${ic('Search','search','Search','mobile')}
 ${assistant.button()}
 ${ic('Bell','alerts','Notifications','',unread()?'<span class="alertdot"></span>':'')}<div class="sep desktop"></div>
 <button class="topuser row" data-a="account" aria-label="Management account">${D?av(me().id,34).replace('class="avatar','class="avatar'):'<span class="avatar"></span>'}<span class="desktop">${esc(me().name)}<small>Management</small></span><span class="desktop">${I('ChevronDown',16)}</span></button>
 </div></header>`;
const title=(name,right='',status=false)=>`<div class="pair wrap title"><div class="row hgroup"><h1>${name}</h1>${status?`<button class="demolabel" data-a="sources">${pill(failed?'Not refreshed':boot.dataLabel||'Live records',failed?'orange':'blue')}</button>`:''}</div>${right}</div>`;
const dateBtn=()=>btn(esc(D.period.label)+I('ChevronDown',15),'dates','white','CalendarDays');
const exportBtn=()=>btn('Export report','export','','Download');
const tabs=(items,val,action='tab')=>`<div class="tabs">${items.map((t,k)=>`<button class="tab ${k===val?'selected':''}" data-a="${action}:${k}">${esc(t)}</button>`).join('')}</div>`;
const note=(label,text,i='Info',c='blue')=>`<div class="note t-${c} row start">${I(i,19)}<div class="grow">${label?`<b>${esc(label)}</b>`:''}<p class="small">${esc(text)}</p></div></div>`;
const empty=(t,d)=>`<div class="empty">${I('Inbox',28)}<h3>${esc(t)}</h3><p class="small">${esc(d)}</p></div>`;
const foot=()=>`<div class="pair wrap foot"><span>${esc(D.asOfLabel)} &nbsp; · &nbsp; ${DATED.includes(page)?esc(D.period.label)+' · WAT':esc(since())+' WAT'}${failed?' &nbsp; · &nbsp; Not refreshed':''}</span><span class="row">${link('Refresh','refresh','RotateCcw')}${link('About this data','sources','Database')}</span></div>`;

function routeOf(){return (page==='home'?boot.base:boot.base+page+'/')}
function writeUrl(replace=false){
 const q=new URLSearchParams();
 if(TABS[page]&&mode)q.set('tab',TABS[page][mode]);
 for(const k of ['period','from','to'])if(params[k])q.set(k,params[k]);
 if(assistant?.isOpen())q.set('assistant','1');
 const url=routeOf()+(q.toString()?'?'+q:'');
 if(url!==location.pathname+location.search)history[replace?'replaceState':'pushState']({bi:1},'',url);
}
function readUrl(){
 const u=new URL(location.href);
 let p=u.pathname.startsWith(boot.base)?u.pathname.slice(boot.base.length).replace(/\/$/,''):'';
 if(!menu.find(m=>m[0]===p))p='home';
 page=p;const tab=u.searchParams.get('tab');mode=TABS[p]&&tab?Math.max(0,TABS[p].indexOf(tab)):0;
 params={};for(const k of ['period','from','to']){const v=u.searchParams.get(k);if(v)params[k]=v.slice(0,12)}
 return u.searchParams.get('assistant')==='1';
}
function navigate(to,replace=false){
 close();query='';mode=0;selectedStage=0;feedLimit=60;
 let [k,s]=String(to).split('/');if(!menu.find(x=>x[0]===k))k='home';page=k;
 if(s&&TABS[k])mode=Math.max(0,TABS[k].indexOf(s==='apply'||s==='projects'||s==='rota'||s==='resolved'||s==='compare'?s:''));
 writeUrl(replace);render();window.scrollTo(0,0)
}
window.addEventListener('popstate',()=>{const before=JSON.stringify(params);readUrl();close();if(JSON.stringify(params)!==before)load();else render()});
function setParams(next){params=next;writeUrl(true);return load()}

function render(){
 const name=menu.find(n=>n[0]===page)[1];
 document.title=(page==='home'?'Behavioural Intelligence':name)+' · DigiNorth';
 let main;
 if(!D)main=failed?errorView():`<div class="bi-loading">${I('Pulse',22)}<span>Preparing the figures…</span></div>`;
 else main=views[page]()+foot();
 app.innerHTML=`<aside id="side">${brand}${D?nav():''}<div class="sidefoot"><div><a class="nav" title="Back to DigiNorth" href="${esc(boot.dashboard)}">${I('House')}<span>Back to DigiNorth</span></a><button class="nav" title="Help" data-a="guide">${I('CircleHelp')}<span>Help</span></button></div></div></aside>
 <div id="body" class="${busy?'busy':''}">${top(name)}<main>${main}</main></div>
 <nav class="bottom">${['home','activity','members','follow','menu'].map((k,i)=>`<button class="${page===k?'active':''}" data-a="${k==='menu'?'menu':'go:'+k}">${I(['Grid','Pulse','UsersRound','Inbox','Menu'][i],20)}${['Overview','Activity','Members','Follow-ups','More'][i]}</button>`).join('')}</nav>`;
 if(D&&page==='home')draw();
 assistant.update();
}
function errorView(){
 const text=window.__biError||'Could not load the figures.';
 return `<div class="stack"><section class="card"><div class="empty">${I(failed==='access'?'LockKeyhole':'Triangle',28)}<h3>${esc(failed==='access'?'Management access needed':failed==='signin'?'Sign in again':'The figures did not load')}</h3><p class="small">${esc(text)}</p><div class="wrap" style="justify-content:center">${failed==='signin'?`<a class="btn" href="${esc(location.href)}">Sign in</a>`:failed==='access'?`<a class="btn white" href="${esc(boot.dashboard)}">Back to DigiNorth</a>`:btn('Try again','refresh','','RotateCcw')}</div></div></section></div>`;
}

// ---- charts ---------------------------------------------------------------------------------------------------------
function curve(points){
 if(!points.length)return '';
 let path='M'+points[0].join(',');
 for(let i=1;i<points.length;i++){
  const [x0,y0]=points[i-1],[x,y]=points[i],d=(x-x0)/3;
  const tangent=j=>{
   if(!j)return (points[1][1]-points[0][1])*.65;
   if(j===points.length-1)return (points[j][1]-points[j-1][1])*.65;
   const a=points[j][1]-points[j-1][1],b=points[j+1][1]-points[j][1];
   return a*b<=0?0:2*a*b/(a+b)
  };
  path+=` C${x0+d},${y0+tangent(i-1)/3} ${x-d},${y-tangent(i)/3} ${x},${y}`
 }return path
}
function gradient(id,color,opacity){return `<defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1"><stop stop-color="${color}" stop-opacity="${opacity}"/><stop offset="1" stop-color="${color}" stop-opacity=".01"/></linearGradient></defs>`}
function spark(values,i){
 if(!values||values.length<2)return '';
 const max=Math.max(1,...values),c=colors[i],pts=values.map((v,j)=>[2+j*104/(values.length-1),32-v*27/max]);
 let path=curve(pts);return `<svg class="spark" viewBox="0 0 108 40" preserveAspectRatio="none" aria-hidden="true">${gradient('spark'+i,c,.21)}<path d="${path} V40H2Z" fill="url(#spark${i})"/><path d="${path}" fill="none" stroke="${c}" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linecap="round"/></svg>`
}
function kpiCard(label,num,desc,i,action,icon,line){
 return `<button class="card stat" data-a="${action}"><span class="klabel row">${badge(icon,['blue','purple','teal','orange'][i])}${label}</span><span class="pair"><span class="num">${num}</span>${line?spark(line,i):''}</span><span class="meta">${desc}</span></button>`
}
function stats(){
 const a=kpi('active'),r=kpi('returning'),c=kpi('contributors'),s=kpi('sessions');
 return `<div class="stats">${kpiCard('Active members',a.value,`<b>${pct(a.num,a.den)}</b> of ${plural(a.den,'member')}`,0,'segment:active','UsersRound',a.spark)}${kpiCard('Returning members',r.value==null?'—':r.value,r.value==null?'Needs two observed days':`<b>${pct(r.num,r.den)}</b> of active members`,1,'segment:returning','History',r.spark)}${kpiCard('Contributors',c.value,`<b>${pct(c.num,c.den)}</b> of active members`,2,'segment:contributed','MessagesSquare',c.spark)}${kpiCard('Total sessions',s.value,`<b>${s.per==null?'—':s.per}</b> per active member`,3,'go:activity','Pulse',s.spark)}</div>`
}
function activityChart(){
 return `<section class="card activityChart">${head('Member activity',select(['6-hour intervals','Daily'],unit,'Intervals','compact'),info('sources','Activity data definitions'))}
 <div class="legend">${['Sessions','Visible actions'].map((l,i)=>`<button class="${focusSeries>=0&&focusSeries!==i?'faded':''}" data-a="series:${i}">${dot(seriesColors[i])}${l}</button>`).join('')}</div>
 <div class="plot" id="plot"></div></section>`
}
function groups(){
 const src=unit?D.buckets.daily:D.buckets.six;
 return src.map((b,i)=>({k:i,b,label:b.label,day:b.dayLabel,h:b.hour,first:i===0||src[i-1].day!==b.day,values:[b.sessions,b.visible]}));
}
function draw(){
 const el=$('#plot');if(!el||el.offsetWidth<10||!D)return;delete el.dataset.show;
 const g=groups(),W=el.clientWidth,H=el.clientHeight,L=26,R=W-10,T=9,B=H-32;
 if(!g.length){el.innerHTML=empty('No intervals','The selected window is empty.');return}
 const max=Math.max(0,...g.flatMap(z=>z.values)),step=Math.max(1,Math.ceil(max/4)),topv=step*4;
 const X=i=>g.length===1?(L+R)/2:L+(R-L)*i/(g.length-1),Y=v=>B-v*(B-T)/topv;
 const ticks=[0,1,2,3,4].map(k=>`<text x="1" y="${Y(k*step)+4}" fill="#687994" font-size="12">${k*step}</text><path d="M${L} ${Y(k*step)} H${R}" stroke="#dfe6ef" ${k?'stroke-dasharray="4 4"':''}/>`).join('');
 // About one label per 120px, as in the design: a date where the day changes since the last label, otherwise the hour.
 const lastI=g.length-1,room=Math.max(2,Math.floor((R-L)/120)+1),s=Math.max(1,Math.ceil(lastI/(room-1)));
 let idx=g.map(v=>v.k).filter(i=>i%s===0);
 if(!idx.includes(lastI)&&X(lastI)-X(idx.at(-1))>70)idx.push(lastI);
 const labels=idx.map((i,j)=>{const v=g[i],prev=j?g[idx[j-1]]:null,t=unit||!prev||prev.b.day!==v.b.day?v.day:v.h;return `<text x="${X(i)}" y="${H-6}" fill="#687994" text-anchor="${g.length===1?'middle':i===0?'start':i===lastI?'end':'middle'}" font-size="12">${esc(t)}</text>`}).join('');
 const lines=seriesColors.map((c,k)=>{
  if(focusSeries>=0&&k!==focusSeries)return '';
  let pts=g.map((o,i)=>[X(i),Y(o.values[k])]),path=curve(pts);
  return `${gradient('fill'+k,c,k?.10:.20)}<path d="${path} L${X(lastI)} ${B}H${X(0)}Z" fill="url(#fill${k})"/><path d="${path}" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round" stroke="${c}" fill="none"/>${pts.map(([x,y],i)=>i===lastI||unit||g.length===1?`<circle cx="${x}" cy="${y}" r="4.4" fill="${c}" stroke="#fff" stroke-width="2"/>`:'').join('')}`
 }).join('');
 el.innerHTML=`<svg viewBox="0 0 ${W} ${H}" aria-label="Sessions and visible actions, ${esc(D.period.label)}">${ticks}${labels}${lines}<g class="hoverline"></g></svg><div class="tooltip"></div>`+g.map((v,i)=>{
  let l=i?(X(i)+X(i-1))/2:0,r=i===lastI?W:(X(i)+X(i+1))/2;
  return `<button data-a="bin:${i}" class="hit" style="left:${l}px;width:${r-l}px" aria-label="${esc(v.label)} WAT, ${plural(v.values[0],'session')}, ${plural(v.values[1],'visible action')}"></button>`}).join('');
 function hover(i){el.dataset.show='1';const v=g[i],x=X(i),tool=$('.tooltip',el);
  $('.hoverline',el).innerHTML=`<path d="M${x} ${T} V${B}" stroke="#9aacc4" stroke-dasharray="4 3"/>`+v.values.map((n,k)=>focusSeries<0||focusSeries===k?`<circle cx="${x}" cy="${Y(n)}" r="5" stroke="white" stroke-width="2" fill="${seriesColors[k]}"/>`:'').join('');
  tool.innerHTML=`<b>${esc(v.label)}</b>${v.values.map((n,k)=>`<div class="pair"><span class="row tight">${dot(seriesColors[k])}${['Sessions','Visible actions'][k]}</span><b>${n}</b></div>`).join('')}`;tool.style.top='8px';tool.style.left=Math.max(0,Math.min(W-tool.offsetWidth,x>W*.55?x-tool.offsetWidth-12:x+12))+'px'}
 $$('.hit',el).forEach((b,i)=>{b.onmouseenter=b.onfocus=()=>hover(i);b.onblur=()=>delete el.dataset.show});el.onmouseleave=()=>delete el.dataset.show;
}
function ring(){
 let offset=0;const total=D.eligible.length;
 const arcs=SEG.slice(0,3).map((k,i)=>{
  let len=total?D.segs[k].length/total*100:0,start=offset;offset+=len;
  return len?`<circle cx="100" cy="100" r="85" fill="none" pathLength="100" stroke="${groupColors[i]}" stroke-width="22" stroke-dasharray="${Math.max(0,len-.64)} ${100-len+.64}" stroke-dashoffset="${-start}" transform="rotate(-90 100 100)" data-arc="${i}" data-a="segment:${k}"/>`:''}).join('');
 return `<section class="card col">${head('Participation mix',info('sources','How members are counted'))}<div class="grow row" style="justify-content:center"><div class="ringbox"><svg viewBox="0 0 200 200" role="img" aria-label="${total} members by participation">${total?arcs:'<circle cx="100" cy="100" r="85" fill="none" stroke="#edf1f7" stroke-width="22"/>'}</svg><div class="ringtext"><b>${total}</b><span>Total members</span></div></div></div><div class="ringlabels">${groupNames.map((g,i)=>`<button class="ringrow" data-a="segment:${SEG[i]}" data-arc="${i}">${dot(groupColors[i])}<span>${g}</span><b>${D.segs[SEG[i]].length}</b><span class="meta">${pct(D.segs[SEG[i]].length,total)}</span></button>`).join('')}</div></section>`
}
const eventRow=(e,short=false)=>`<button class="item" data-a="member:${e.member}">${av(e.member,36)}<span class="grow"><b>${esc(nm(e.member))}</b><small>${esc(e.label)}${e.count>1?` · ${plural(e.count,'action')}`:''}</small></span>${short?'':pill(e.category,'gray')}<span class="meta">${esc(short?e.short:e.when)}</span></button>`;
function issueRow(f){return row(f.label,f.detail,'issue:'+f.key,f.icon,f.level==='Done'?'teal':f.color,pill(f.level,levelColor(f.level)))}
function overview(){
 const open=openIssues();
 return title('Behavioural Intelligence',`<div class="row">${dateBtn()}${exportBtn()}</div>`,true)+`<div class="stack">${gapNote()}${stats()}
 <div class="split">${activityChart()}${ring()}</div>
 <div class="split"><section class="card attention">${head('Needs attention',link('View all','go:friction'),open.length?`<span class="counter t-orange">${open.length}</span>`:'')}${open.map(issueRow).join('')||empty('Nothing needs attention','All four checks are clear right now.')}</section>
 <section class="card recent">${head('Recent activity',link('View feed','go:activity'))}${D.feed.slice(0,4).map(e=>eventRow(e,true)).join('')||empty('No sessions yet','Nothing is recorded in this window.')}</section></div></div>`
}
function gapNote(){
 if(!D.gaps.length)return '';
 return note('Tracking gap',D.gaps.map(g=>`${g.from} – ${g.to} WAT: ${g.reason}`).join(' '),'Triangle','orange');
}

// ---- Monitor ------------------------------------------------------------------------------------------------------
const bar=(n,d,c=colors[0])=>`<div class="bar"><div style="width:${Math.min(100,d?n/d*100:0)}%;background:${c}"></div></div>`;
const dist=(name,n,d,c=0,act='',suffix='')=>`<${act?'button data-a="'+esc(act)+'"':'div'} class="distribution wide"><span class="pair mb"><span>${esc(name)}</span><span class="row"><b>${n}${suffix}</b><small>${pct(n,d)}</small></span></span>${bar(n,d,colors[c%4])}</${act?'button':'div'}>`;
const metrics=items=>`<section class="card metrics" style="--n:${items.length}">${items.map(([label,num,desc])=>`<div class="mini"><span class="sub">${esc(label)}</span><strong class="num">${esc(num)}</strong><small>${esc(desc)}</small></div>`).join('')}</section>`;
const card=(t,body,r='',pad=true)=>`<section class="card">${head(t,r)}<div class="${pad?'inside flow':''}">${body}</div></section>`;
const wrap=html=>`<div class="stack">${html}</div>`;
const reportDate=()=>`<button class="link" data-a="sources">${I('Database',16)} ${esc(since())} WAT</button>`;
const searchbox=ph=>`<label class="finder row">${I('Search',18)}<input type="search" name="filter" placeholder="${ph}" aria-label="${ph}" value="${esc(query)}"></label>`;
const CATS=['','Community','Work','Meetings','Projects','Home'];
function activity(){
 const platforms=(D.platformActivity||[]).map(p=>'<p>'+esc(({android:'Android',ios:'iPhone',web:'Web API'})[p.platform]||p.platform)+' ? '+p.people+' members ? '+p.actions+' saved actions</p>').join('');
 return title('Activity feed',dateBtn())+(platforms?'<section class="card pad"><h2>App activity</h2>'+platforms+'</section>':'')+wrap(`<section class="card"><div class="pad pair wrap">${searchbox('Find a member or action')}${select(['All activity',...CATS.slice(1)],mode,'Activity type','compact')}</div><div id="results">${feed()}</div></section>${note('One row per session','Each row shows the main action of one session. Open a member to see every action. Page titles, post text and private drafts are not shown. All times use WAT.','LockKeyhole','gray')}`)
}
function feed(){
 const q=query.toLowerCase();
 const arr=D.feed.filter(e=>(!mode||e.category===CATS[mode])&&[nm(e.member),e.label,e.category].join(' ').toLowerCase().includes(q));
 if(!arr.length)return empty('No matching activity','Try another member or activity type.');
 const shown=arr.slice(0,feedLimit),days=[...new Set(shown.map(e=>e.day))];
 return days.map(d=>`<div class="groupLabel">${esc(longDay(d))} · WAT</div>${shown.filter(e=>e.day===d).map(e=>eventRow(e)).join('')}`).join('')+(arr.length>feedLimit?`<div class="pad">${btn('Show more · '+(arr.length-feedLimit)+' left','more','white')}</div>`:'');
}
const statOf=k=>D.stats[k]||{sessions:0,days:0,visible:0,last:null,status:'novisit'};
const statusIx=k=>({contributed:0,visited:1,novisit:2})[statOf(k).status]??2;
const byName=ids=>ids.slice().sort((a,b)=>nm(a).localeCompare(nm(b)));
function memberList(ids,verbose=false){
 return ids.length?byName(ids).map(k=>{const s=statOf(k),x=statusIx(k);return `<button class="item" data-a="member:${k}">${av(k)}<span class="grow"><b>${esc(nm(k))}</b><small>${s.last?esc(s.last.label+' · '+s.last.when):'No recorded session in this period'}</small></span>${verbose?`<span class="meta desktop">${plural(s.sessions,'session')}</span>`:''}${D.stats[k]?pill(groupNames[x],['teal','blue','gray'][x]):pill('Not in this view','gray')}${I('ChevronRight',15)}</button>`}).join(''):empty('No members here','Try a wider date range or a different filter.');
}
const MEMBER_SEG=['eligible','active','returning','contributed','visited','novisit'];
function memberResults(){const q=query.toLowerCase();return memberList(D.segs[MEMBER_SEG[mode]].filter(k=>nm(k).toLowerCase().includes(q)),true)}
function members(){return title('Member journeys',dateBtn())+wrap(`<section class="card"><div class="pad pair wrap">${searchbox('Search members')}${select(['All members','Active members','Returning members',...groupNames],mode,'Member segment','compact')}</div><div id="results">${memberResults()}</div></section>`)}
function journey(k){
 const s=statOf(k),list=D.feed.filter(e=>e.member===k),p=person(k);
 const open=D.queue.find(t=>t.member===k&&!t.done),done=D.queue.filter(t=>t.member===k&&t.done);
 const x=statusIx(k);
 return `<div class="row loose">${av(k,54)}<div class="grow"><h2>${esc(p.name)}</h2><p class="small">${p.staff?'Staff':'Member'} · ${esc(p.cohort||'No cohort yet')}</p></div>${pill(groupNames[x],'blue')}</div>
 ${metrics([['Sessions',s.sessions,D.period.label],['Days active',s.days,'WAT dates'],['Visible actions',s.visible,'Selected period']])}
 <div class="wrap">${open?btn('Open follow-up','task:'+open.id,'','Inbox'):btn('Create follow-up','newtask:'+k,'','Plus')}${btn('Record finding','newnote:','white','NotebookPen')}</div>
 ${done.slice(-3).map(t=>`<div>${note('Resolved · '+(t.reply?nm(t.reply.by):nm(t.owner)),t.kind==='first_reply'?`Answered after ${t.reply?t.reply.hours:t.hours} hours`:t.resolution||'Follow-up completed','CircleCheck','teal')}${link('Review follow-up','task:'+t.id)}</div>`).join('')}
 <div class="mini"><h3>Activity timeline</h3><p class="small">${esc(D.period.label)} · Most recent first</p></div>
 ${list.length?`<div class="timeline">${list.flatMap(e=>rev(e.events).map(v=>`<div class="row start">${badge(v.icon||'Circle',v.visible?'teal':'blue')}<div class="mini"><b>${esc(v.label)}</b><div class="sub">${esc(v.category)}</div><small>${esc(longDay(e.day).replace(/ \d{4}$/,''))} · ${esc(v.time)} WAT</small></div></div>`)).join('')}${list.some(e=>e.more)?'<p class="small">Long sessions are shortened to their first 40 actions.</p>':''}</div>`:empty('No activity in this window','A missing visit does not establish why someone was away.')}
 ${note('Private content stays private','Page titles, post text, messages and private drafts are never shown here.','LockKeyhole','gray')}`
}

// ---- Analyse ------------------------------------------------------------------------------------------------------
function funnels(){
 const a=mode===1;
 const data=a?D.applications.stages.map(s=>[s.label,s.n,s.text]):D.activation.map(s=>[s.label,s.n,s.text]);
 const [label,n,desc]=data[Math.min(selectedStage,data.length-1)];
 const st=a?null:D.activation[selectedStage];
 const ap=D.applications;
 return title('Conversion funnels',reportDate())+wrap(`${tabs(['Member activation','Applications'],mode)}
 <div class="split">${card(a?'Unfinished applications':'Participation by stage',data.map(([t,v],i)=>`<button class="stage ${i===selectedStage?'current':''}" data-a="stage:${i}"><span class="pair"><b>${esc(t)}</b><strong>${v}</strong></span>${bar(v,data[0][1],['#156bec','#4084fb','#795bdc','#14ac94'][i])}<small>${i?`${pct(v,data[i-1][1])} of previous stage`:'Starting group'}</small></button>`).join(''))}
 ${card('Stage details',`<div class="num">${n}</div><h3>${esc(label)}</h3><p>${esc(desc)}</p><div class="wrap">${a?btn('View applicants','applicants:'+selectedStage,'soft')+btn('Review idea step','issue:idea_step','white'):btn('View members',st.selection==='posters'?'posters':'segment:'+st.selection,'soft')}</div>`)}</div>
 ${a?note('Check eligibility before contact',`${ap.no_reminder} of the ${ap.stages[0].n} unfinished forms belong to people who are already approved or enrolled. They should not get a reminder. ${ap.to_review} still need an individual review.`,'Triangle','orange'):note('Counted since tracking began',`These stages use everything since ${D.observed.start_local} WAT, so the date selector does not change them. The population is the current list of eligible members.`)}`)
}
function retention(){
 const r=D.retention,v=r.visitors,d7=r.day7;
 const d7text=d7.state==='measured'?`${d7.num} of ${d7.den} first-time visitors`:d7.state==='not_tracked'?'Visits are not tracked yet':'Observation window incomplete';
 return title('Retention',dateBtn())+wrap(`${metrics([['Unique visitors',v,D.period.label],['Returned another day',r.returning==null?'—':r.returning,r.returning==null?'Needs another day':pct(r.returning,v)+' of visitors'],['7-day retention',d7.value==null?'—':d7.value+'%',d7text]])}<div class="duo">${card('Days visited',r.byDays.map((x,i)=>dist(x.label,x.n,v,i,'days:'+x.days)).join('')||empty('No visitors','Nobody visited in this window.'))}${card('Daily reach',r.daily.map(x=>dist(x.label,x.n,D.eligible.length,0,'day:'+x.day)).join(''))}</div>${note('How to read this',`Returning means activity on at least two different Lagos dates. Tracking began on ${D.observed.start_local} WAT. ${d7.text||''} Seven-day retention counts members first seen on a full day who came back exactly seven days later.`)}`)
}
function community(){
 const c=D.community,q=D.queue.filter(t=>t.kind==='first_reply'),drafts=c.questions.filter(x=>x.status==='draft');
 const list=q.filter(t=>!t.done).slice(0,5).concat(q.filter(t=>t.done).slice(-Math.max(0,5-q.filter(t=>!t.done).length)));
 return title('Community health',reportDate())+wrap(`${metrics([['Member posts',c.posts,plural(c.authors,'author')],['Member replies',c.member_replies,`${c.peer} to other members`],['Members who cheered',c.cheerers,'Unique members'],['Open questions',`${c.open_questions} / ${c.total_questions}`,`${drafts.length} still drafts`]])}
 <div class="duo">${card('First conversations',`<p class="small">${plural(D.queueSummary.first_open,'post')} waiting · last 14 days</p><div>${list.map(t=>row(nm(t.member),t.title,'task:'+t.id,t.member,'blue',pill(t.done?'Answered':t.hours+'h waiting',t.done?'teal':t.hours>=24?'red':'orange'))).join('')||empty('No member posts','No member posted in the last 14 days.')}</div>`,link('Manage queue','go:follow'))}
 ${card('Participation without staff',`<p>Are members starting conversations and helping one another without staff?</p>${note('What the records show',`${plural(c.peer,'reply','replies')} from members to other members, by ${plural(c.helpers,'helper')}. Staff replied ${plural(c.staff_replies,'time')} to members. ${c.self} were authors answering on their own post.`)}<p class="small">Measure peer replies, distinct helpers and conversations resolved without staff.</p>${btn('Plan a peer support experiment','newtest:first_reply','soft','Flask')}`)}</div>
 ${card('Starter questions',`${c.questions.length?`<div>${c.questions.slice(0,6).map(x=>`<div class="pair mb"><span>${esc(x.prompt)}</span>${pill(x.status==='open'?'Open':x.status==='closed'?'Closed':'Draft',x.status==='open'?'teal':'gray')}</div>`).join('')}</div>`:'<p>No starter questions yet.</p>'}<p class="small">${drafts.length?`${plural(drafts.length,'question is','questions are')} still drafts. Give one an owner and an opening date.`:'Plan the next question with an owner and an opening date.'}</p>${btn('Plan a question','question','white','CalendarDays')}`)}`)
}
function work(){
 const w=D.work,wk=(D.register.tests.find(t=>t.issue==='week1'));
 const ns=w.states.find(s=>s.key==='not_started');
 return title('Work & projects',reportDate())+wrap(`${tabs(['Week 1','Projects'],mode)}${mode===0?`${metrics([['Assigned tasks',w.assigned,'Week 1'],['Not started',w.not_started,pct(w.not_started,w.assigned)+' of assignments'],['Draft saved',w.drafts_saved,'First drafts since tracking began']])}
 <div class="duo">${card('Week 1 · Problem map',`<p class="small">${w.due?'Due '+esc(w.due):'No deadline set'}</p>${dist('Not started',ns.n,w.assigned,3,'taskstate:not_started')}${dist('Other task states',w.assigned-ns.n,w.assigned,2,'taskstates')}<p class="small">A task counts as started once a draft is saved. Saving a draft is private to the member.</p>`)}
 ${card('Try a two-minute start',`<p>Let a member describe one problem in two short lines. They can keep it private or share it with their cohort.</p>${btn('Preview member experience','firstpost','soft','Eye')}${wk?link('View the experiment','test:'+wk.id):link('Plan the experiment','newtest:week1')}`)}</div>`:
 `${metrics([['Project openings',w.openings,'Open positions'],['Join requests',w.joins,`${w.joins_window} since tracking began`],['Challenge entries',w.entries,w.challenge||'No current challenge']])}${card('Why might members hesitate?',`<p>Joining a team may feel like a large commitment. Let a member ask a team one question before deciding whether to request a place.</p><div class="wrap">${btn('Design experiment','newtest:projects','','Flask')}${btn('View project activity','projects','white','FolderKanban')}</div>`)}`}`)
}
function mail(){
 const m=D.mail;
 return title('Communications',reportDate())+wrap(`${metrics([['Emails sent',m.sent,`To ${plural(m.recipients,'member')}`],['Email-led sessions',`${m.led} / ${m.sessions}`,pct(m.led,m.sessions)+' of sessions'],['News emails',m.news?'On':'Off',m.news?'Sending':'Switched off']])}
 <div class="duo">${card('Clicks by email type',(m.byKind.map((k,i)=>dist(k.label+' · '+k.sent+' sent',k.clicks,k.sent,i,'mailtype:'+k.kind,' clicks')).join('')||empty('No emails','No member emails since tracking began.'))+(m.byKind.length?`<p class="small">${m.delivered} of ${m.sent} confirmed delivered. A click is counted once per email.</p>`:''))}
 ${card('Where sessions started',`<p class="small">${plural(m.led,'session')} began from an email link</p>${m.sources.map((s,i)=>dist(s.label,s.n,m.led,i)).join('')||'<p class="small">No session began from an email link yet.</p>'}`)}</div>
 ${note('A click is not an email open','Only clicks are tracked. Audiences and timings differ between email types, and small groups can swing widely. These figures do not establish which email works best.')}
 ${m.recent?card('Latest email batch',`<p>${m.recent.sent} ${esc((m.byKind.find(k=>k.kind===m.recent.kind)||{label:m.recent.kind}).label.toLowerCase())} emails on ${esc(m.recent.day)}: ${m.recent.delivered} confirmed delivered and ${plural(m.recent.clicks,'click')} about ${plural(m.recent.hours,'hour')} after sending. Give members time before considering any follow-up.</p>`,link('Record observation','newnote:')):''}`)
}

// ---- Improve ------------------------------------------------------------------------------------------------------
function friction(){
 const g=issueOf('guides');
 const list=D.issues.filter(f=>!mode||f.level===['','High','Medium','Done'][mode]);
 return title('Friction points',btn('Record finding','newnote:','','Plus'))+wrap(`${metrics([['Findings',openIssues().length,`Of ${D.issues.length} checks`],['High priority',D.issues.filter(f=>f.level==='High').length,'Need attention first'],['Automatic guides',g?g.automatic:'—',g?`Across ${plural(g.sessions,'session')} since ${g.sinceLabel}`:''] ])}<section class="card">${head('Issues to investigate',select(['All priorities','High','Medium','Done'],mode,'Priority','compact'))}${list.map(issueRow).join('')||empty('No matching findings','Try a different priority.')}</section>${note('Check the explanation','The records show where members stopped, not why. Use a small test or a voluntary conversation to find out.')}`)
}
function issueView(key){
 const f=issueOf(key);if(!f)return empty('Not available','This check is no longer listed.');
 const tests=D.register.tests.filter(t=>t.issue===key),notes=D.register.notes.filter(n=>n.issue===key);
 return `<div class="row">${badge(f.icon,f.color)}<div class="grow"><h3>${esc(f.label)}</h3><small>${esc(f.detail)}</small></div>${pill(f.level,levelColor(f.level))}</div>
 ${note('Observed · '+f.base,f.fact,'Database')}<div class="mini"><h3>Possible explanation</h3><p>${esc(f.why)}</p></div><div class="mini"><h3>Proposed change</h3><p>${esc(f.fix)}</p></div>
 <div class="mini"><h3>What to measure</h3><p>${esc(f.metric)}</p><small>${esc(f.rule)}</small></div><div class="wrap">${btn(esc(f.target),'go:'+f.route)}${btn('New experiment','newtest:'+key,'white','Flask')}${link('Record finding','newnote:'+key,'NotebookPen')}</div>
 ${tests.length||notes.length?`<section class="card">${tests.map(t=>row('Linked experiment',t.ref+' · '+t.title,'test:'+t.id,'Flask','purple')).join('')}${notes.slice(-3).map(n=>row(n.type+' · '+n.ref,n.title,'note:'+n.id,'NotebookPen','blue')).join('')}</section>`:''}
 ${f.people.length?`<div><div class="pair mb"><h3>Members involved</h3>${link('See all '+f.people.length,'affected:'+key)}</div>${memberList(f.people.slice(0,3))}</div>`:''}
 ${f.applicants&&f.applicants.length?`<div><div class="pair mb"><h3>Applicants to review</h3>${link('See all '+f.applicants.length,'applicants:review')}</div></div>`:''}`
}
const waitPill=t=>pill(t.done?(t.kind==='first_reply'?'Answered':'Resolved'):t.hours<1?'Just added':t.hours+'h waiting',t.done?'teal':t.hours>=24?'red':t.hours>=12?'orange':'blue');
function follow(){
 const s=D.queueSummary,rota=D.rota;
 const visible=D.queue.filter(t=>mode===0?!t.done:t.done).sort((a,b)=>mode===0?b.hours-a.hours:b.created.localeCompare(a.created));
 return title('Follow-ups',btn('New follow-up','newtask:','','Plus'))+wrap(`${metrics([['Open',s.open,'Waiting for a person'],['Over 24 hours',s.over24,'Awaiting action'],['Unassigned',s.unassigned,'Needs an owner'],['Rota coverage',rota.covered+' / '+rota.total,'Primary and backup']])}
 ${tabs(['Open ('+s.open+')','Resolved ('+s.resolved+')','Responder rota'],mode)}
 ${mode===2?rotaView():
 `<section class="card">${head(mode?'Resolved in the last 14 days':'Waiting for attention',pill('From Community','gray'))}
 ${visible.map(t=>`<button class="item" data-a="task:${t.id}">${av(t.member)}<span class="grow"><b>${esc(nm(t.member))}</b><small>${t.kind==='support'?'Support · ':t.first?'First post · ':''}${esc(t.title)}</small></span><span class="sub desktop">${t.owner?esc(nm(t.owner)):t.planned?'Planned · '+esc(nm(t.planned)):'Unassigned'}</span>${waitPill(t)}${I('ChevronRight',16)}</button>`).join('')||empty(mode?'No resolved items':'All caught up',mode?'Answered posts and resolved follow-ups appear here.':'Every member post from the last 14 days has a reply.')}</section>
 ${note('First reply coverage','After 12 hours the backup also sees the post. The 24-hour promise stays off for members until every shift has agreed coverage.','Clock','gray')}`}`)
}
function rotaView(){
 const r=D.rota,pairs=ownerPairs();
 return `<section class="card">${head('14-day reply rota',pill(`${r.agreed} of ${r.total} agreed`,'purple'))}<div class="inside flow">${note('Internal schedule only','Choose different people for primary and backup. Saving notifies no one, and no 24-hour promise is shown to members. Tick Agreed only after both people have said yes.','CalendarDays')}${r.days.map((d,i)=>`<div class="rota"><b class="pair">${esc(d.label)}${d.covered?'':pill('Needs cover','orange')}</b>${sf('Primary',pairs,d.primary,'primary'+i)}${sf('Backup',pairs,d.backup,'backup'+i)}<label class="agree"><input type="checkbox" name="agree${i}" ${d.agreed?'checked':''} ${d.primary&&d.backup&&d.covered?'':'disabled'}> Agreed by both</label></div>`).join('')}</div></section>`;
}
function taskPanel(id){
 const t=queueItem(id);if(!t)return empty('No longer in the queue','It may have been resolved or the post was removed.');
 const p=person(t.member),pairs=ownerPairs(),token=uuid();
 const head1=`<div class="row">${av(t.member,45)}<div class="grow"><h3>${esc(p.name)}</h3>${link('View member journey','member:'+t.member)}</div>${waitPill(t)}</div>`;
 const hist=t.history&&t.history.length?`<div class="mini"><h3>History</h3>${rev(t.history).map(h=>`<small style="display:block">${esc(fmtAt(h.at))} · ${esc(h.by?nm(h.by):'DigiNorth')} · ${esc(h.what||'')}${h.detail?' · '+esc(h.detail):''}</small>`).join('')}</div>`:'';
 if(t.kind==='first_reply'){
  return `${head1}${note((t.first?'First post':'Member post')+' · '+(p.cohort||'No cohort'),t.title,'MessagesSquare')}
  <div class="wrap">${t.url?`<a class="link" href="${esc(t.url)}" target="_blank" rel="noopener">${I('Eye',16)}Open in Community</a>`:''}</div>
  ${t.done?note(`Answered by ${nm(t.reply.by)} · ${t.reply.atLabel}`,`${t.reply.hours} hours after the post. ${t.reply.staff?'Staff reply.':t.reply.peer?'Reply from another member.':''}`,'CircleCheck','teal'):''}
  ${!t.done&&t.backup.length?`<p class="small">Waiting over 12 hours · backup: ${esc(t.backup.map(nm).join(', '))}</p>`:''}
  ${!t.done&&!t.owner&&t.planned?`<p class="small">Planned on the rota: ${esc(nm(t.planned))} (not yet agreed)</p>`:''}
  <form class="stack" data-form="task:${t.id}" data-token="${token}">${sf('Assigned to',pairs,t.owner,'owner')}${field('Internal note','note',t.note,'What should the responder check?',true,false)}
  ${t.done?'':`${field('Reply in Community','reply','','Write a specific, helpful response…',true,false)}<label class="row tight small"><input type="checkbox" name="confirm" value="yes"> Post this reply publicly under ${esc(p.name)}’s post</label>`}
  <div class="wrap">${submit('Save changes','save','yes')}${t.done?'':submit('Reply & resolve','resolve','yes','soft')}</div>
  <p class="small">Saving changes the owner and the internal note only. “Reply & resolve” posts your reply in Community under your name, and the member is told about it as with any reply.</p></form>${hist}`;
 }
 return `${head1}${note('Support follow-up',t.title,'LifeBuoy')}
 <form class="stack" data-form="support:${t.pk}" data-token="${token}">${sf('Assigned to',pairs,t.owner,'owner')}${field('Internal note','note',t.note,'What should the owner check?',true,false)}
 ${field('Resolution','resolution',t.resolution||'','What was done, and what did the member say?',true,false)}
 <div class="wrap">${submit('Save changes','op','save')}${submit(t.done?'Reopen':'Mark resolved','op',t.done?'reopen':'resolve','soft')}</div>
 <p class="small">This records the follow-up for the team. Nobody is contacted.</p></form>${hist}`;
}
function register(){
 const list=D.register.notes.filter(n=>!mode||n.type===TYPES[mode-1]);
 return title('Research register',btn('New finding','newnote:','','Plus'))+wrap(`<section class="card">${head('Research findings',select(['All findings',...TYPES],mode,'Research type','compact'))}${list.length?rev(list).map(f=>row(f.title,f.ref+' · '+(issueOf(f.issue)?.label||'No friction point'),'note:'+f.id,'NotebookPen','blue',pill(f.type,f.type==='Observation'?'blue':f.type==='Hypothesis'?'purple':'teal'))).join(''):empty('No findings of this type','Save a result from an experiment or add a finding.')}</section>${note('What belongs here','Keep observations, hypotheses and results separate. Use aggregated evidence and avoid personal details.','BookOpen','gray')}`)
}
function experiments(){
 return title('Experiments',btn('New experiment','newtest:','','Plus'))+wrap(`<div class="trio boards">${STAGES.map(([k,st],i)=>{const items=D.register.tests.filter(t=>t.stage===k);return `<section class="card"><div class="head pair"><h2 class="row">${dot(colors[i])}${st}</h2>${pill(String(items.length),'gray')}</div><div class="inside flow">${items.map(t=>`<button class="card lift test mini" data-a="test:${t.id}"><small>${esc(t.ref)}</small><h3>${esc(t.title)}</h3><p class="small">${esc(t.metric||issueOf(t.issue)?.metric||'')}</p><span class="row mt">${I('UserRound',16)} ${esc(t.owner?nm(t.owner):'No owner yet')}</span></button>`).join('')||empty(i===1?'No active tests':i===2?'No reviews yet':'Nothing planned',i===1?'Start a planned experiment here.':i===2?'Record a result once a test is complete.':'Plan an experiment from a friction point.')}</div></section>`}).join('')}</div>${note('Experiment workflow','Open an experiment to edit the plan, record when it starts and save its result. Results are linked to the research register. Starting an experiment does not change what members see.')}`)
}
function testView(id){
 const t=testOf(id);if(!t)return empty('Not available','This experiment no longer exists.');
 const f=issueOf(t.issue),i=STAGES.findIndex(s=>s[0]===t.stage);
 return `<div class="pair"><small>${esc(t.ref)}</small>${pill(STAGES[i][1],['blue','purple','teal'][i])}</div>
 <h2>${esc(t.title)}</h2><p>${esc(t.hypothesis||f?.why||'')}</p>
 ${note('Baseline',t.baseline||f?.base||'Not recorded','Database')}<div class="mini"><h3>What to test</h3><p>${esc(t.change||f?.fix||'')}</p></div>
 <div class="mini"><h3>Success measure</h3><p>${esc(t.metric||f?.metric||'')}</p><small>Owner · ${esc(t.owner?nm(t.owner):'No owner yet')}${t.testStarts?' · started '+esc(t.testStarts.slice(0,10)):''}</small></div>${t.stage==='reviewed'?note('Recorded result',t.results,'CircleCheck','teal'):''}${t.limitations?`<div class="mini"><h3>Limitations</h3><p>${esc(t.limitations)}</p></div>`:''}
 <div class="wrap">${t.stage!=='reviewed'?btn(t.stage==='testing'?'Record result':'Start test',t.stage==='testing'?'outcome:'+t.id:'starttest:'+t.id,'',t.stage==='testing'?'NotebookPen':'PlayCircle')+btn('Edit plan','editest:'+t.id,'white','Pencil'):btn('Open research register','go:research')}${f?link('View source finding','issue:'+f.key):''}</div>
 <p class="small">Planning only. Starting an experiment records the start date. It does not deploy code or change member journeys.</p>`
}
function testForm(key,edit=null,project=false,finding=''){
 const t=edit||{},f=issueOf(key)||{};
 const owner=t.owner??(D.owners.staff.includes(me().id)?me().id:'');
 return `<form class="flow" data-form="test:${edit?edit.id:'new'}" data-token="${uuid()}">${finding?`<input type="hidden" name="finding" value="${esc(finding)}">`:''}${field('Experiment name','name',t.title||(project?NAMES.projects:NAMES[key]||''),'Give the test a short name')}${sf('Linked finding',issuePairs(),edit?t.issue:key,'issue')}${field('Hypothesis','hyp',t.hypothesis||(project?'Members may prefer to ask one question before joining a team.':f.why||''),'',true)}${field('Proposed change','change',t.change||(project?'Show “Ask the team” before “Request to join”.':f.fix||''),'',true)}${field('Success measure','metric',t.metric||(project?'Questions followed by a join request':f.metric||''))}${sf('Owner',ownerPairs(),owner,'owner')}${submit(edit?'Save plan':'Add to experiments')}</form>`
}
function release(){
 const r=D.release;
 if(r.state==='unreleased')return title('Release impact',btn('Experiments','go:experiments','white','Flask'))+wrap(note('No release to compare','Release 1 is not live yet, or visits were not tracked before it.'));
 const ready=r.state==='measured';
 return title('Release impact',btn('Experiments','go:experiments','white','Flask'))+wrap(`${tabs(['Review baseline','Compare periods'],mode)}
 ${r.recordStale?note('Release record needs updating',`The register still lists Release 1 as ready. It went live on ${r.liveLabel}.`,'Triangle','orange'):''}
 ${mode?note(ready?'Equal windows, both complete':'Too early to compare',ready?`Before: ${r.before.from} – ${r.before.to}. After: ${r.after.from} – ${r.after.to} WAT. Small groups can change a lot by chance.`:`The after window ends at ${r.readyLabel}. Until then the after values show Pending, so both windows stay equally long (${r.hours} hours).`,'CalendarDays',ready?'blue':'purple'):note('Release 1 · Live since '+r.liveLabel,`The baseline runs from ${r.before.from} to ${r.before.to} WAT, ${r.hours} hours of tracking before the release. The after window has the same length.`)}
 <section class="card">${head('Release 1 · Member experience',pill(mode?(ready?'Ready to compare':'Collecting'):'Baseline',mode?(ready?'teal':'purple'):'gray'))}
 <div class="compare header"><span>Measure</span><span>Before</span><span>After</span></div>
 ${r.measures.map(m=>`<button class="compare wide" data-a="${esc(m.link)}"><div><b>${esc(m.label)}</b><small>${esc(m.detail)}</small></div><span>${esc(m.before)}</span><span class="${mode&&m.after!=='Pending'?'blue':'muted'}">${mode?esc(m.after):'—'}</span></button>`).join('')}</section>
 ${card('Review schedule',`<div class="flow">${r.schedule.map(s=>`<div class="row">${I(s.ready?'CircleCheck':'Clock',18)}<span>${esc(s.label)} · ${esc(s.text)} <small class="muted">· ${esc(s.due)} WAT</small></span></div>`).join('')}</div>`)}`)
}
const views={home:overview,activity,members,funnels,retention,community,work,mail,friction,follow,research:register,experiments,release};

// ---- panels ----------------------------------------------------------------------------------------------------------
const sourceInfo=()=>`${note(boot.dataLabel==='Live records'?'Live records · read-only view':(boot.dataLabel||'Records')+' · read-only view',`Figures are computed by DigiNorth from its own records each time this page loads (as of ${D.asOfLabel}). The assistant uses the same figures. Metric version ${D.version}.`,'LockKeyhole')}
 <div class="mini"><h3>Window</h3><p>${esc(D.period.label)}: ${esc(D.period.start_local)} to ${esc(D.period.end_local)} WAT, start included, end excluded. Visit tracking began on ${esc(D.observed.start_local)} WAT${D.period.partial_start?'; the first day is partial':''}.</p></div>
 <div class="mini"><h3>Who is counted</h3><p>${plural(D.eligible.length,'eligible member')}: people with an active member workspace and membership today. Staff, test and development accounts are left out. Someone who left is not counted in earlier windows either.</p></div>
 <div class="mini"><h3>What counts</h3><p>An active member has at least one recorded visit or action. A returning member was active on two or more Lagos dates. A contributor posted, replied, cheered, answered a starter question or responded to a meeting. Reading a page and saving a private draft are not visible actions. A session is a run of one member’s activity with no gap over 30 minutes, counted once at its first event. Participation mix uses eligible members as the base.</p></div>
 <div class="mini"><h3>What is not tracked</h3><p>Email opens, reading time and devices are not recorded. A missing visit does not show why someone was away.</p></div>
 <div class="mini"><h3>Privacy</h3><p>Private drafts, direct messages, staff notes, contact details and page titles are not shown here or sent to the assistant. Photos appear only where the member’s profile allows it.</p></div>
 ${D.gaps.length?note('Tracking gaps',D.gaps.map(g=>`${g.from} – ${g.to}: ${g.reason}`).join(' '),'Triangle','orange'):''}
 ${note('Review scope','The date selector changes Overview, Activity feed, Member journeys and Retention. Funnels, Community, Work, Communications and the Improve pages use everything since tracking began.','CalendarDays','gray')}`;
const guide=()=>`<p>Use the dashboard to see where members make progress, where they get stuck and what the team can do next.</p><div class="card">
 ${row('Ask the assistant','Explore a finding, look at its evidence and plan an experiment.','ask','Signal','blue')}
 ${row('Investigate a problem','Open a friction point and the members involved.','go:friction','Triangle','orange')}
 ${row('Respond to a member','Assign a waiting post, reply in Community and resolve it.','go:follow','MessagesSquare','teal')}
 ${row('Test a product change','Plan an experiment, start it and record a result.','go:experiments','Flask','purple')}
 ${row('Preview the two-minute start','See the proposed Week 1 prompt. Nothing is saved.','firstpost','UserRound')}
 ${row('Understand the data','Definitions, windows and privacy.','sources','Database')}
 </div><p class="small">Every change you make here is saved for the whole management team and recorded in the audit log.</p>`;
function searchResults(q){
 let entries=[...menu.map(([k,l,i])=>[l,'Page','go:'+k,i]),...D.issues.map(f=>[f.label,'Friction point','issue:'+f.key,f.icon]),...D.register.tests.map(t=>[t.title,'Experiment · '+t.ref,'test:'+t.id,'Flask']),...D.register.notes.map(n=>[n.title,'Research register · '+n.ref,'note:'+n.id,'BookOpen']),...byName(D.eligible).map(k=>[nm(k),'Member','member:'+k,k])];
 if(!q)entries=[entries[2],entries[9],entries[10],entries[8],entries[12],entries[3]];
 const out=entries.filter(e=>(e[0]+' '+e[1]).toLowerCase().includes(q.toLowerCase())).slice(0,40);
 return out.map(e=>row(...e)).join('')||empty('No results','Search for a member, experiment or dashboard page.');
}
function applicants(which){
 const ap=D.applications;let ids,label;
 if(which==='review'){ids=issueOf('idea_step')?.applicants||[];label='Applicants who still need the form'}
 else{const s=ap.stages[+which]||ap.stages[0];ids=s.ids;label=s.label}
 const rows=ap.rows.filter(r=>ids.includes(r.id));
 const st={questions:'At the idea questions',no_pdf:'Idea written, not sent',skipped:'Skipped the idea for now',past_idea:'Past the idea step',no_idea_step:'No idea step'};
 return [label,`<p class="small">${plural(rows.length,'application')} · started dates in WAT</p><div>${rows.map(r=>`<div class="item"><span class="avatar t-gray" style="width:38px;height:38px">${esc((r.name||'A').split(' ').map(w=>w[0]).slice(0,2).join(''))}</span><span class="grow"><b>${esc(r.name)}</b><small>${esc(st[r.stage]||r.step)} · started ${esc(r.started)}${r.pdf_required?' · PDF was required then':''}</small></span>${pill(r.review==='review'?'Review':'No reminder',r.review==='review'?'orange':'gray')}</div>`).join('')||empty('Nobody here','No unfinished application is in this group.')}</div>${note('Before any contact','Approved and enrolled people already have access and should not be reminded about the form. Contact is decided one person at a time, outside this dashboard.','LockKeyhole','gray')}`];
}
function panel(action,previous=false){
 if(!D)return;
 const parts=String(action).split(':'),op=parts[0],v=parts[1]??'',z=parts[2];const i=+v;
 if(!sheet.open)hist=[];if(!previous&&hist.at(-1)!==action)hist.push(action);
 const show=(t,b,k='')=>openSheet(t,b,k);
 switch(op){
 case 'sources':return show('About this data',sourceInfo());
 case 'guide':return show('Help',guide());
 case 'menu':return show('DigiNorth',`<div class="menuRows">${nav()}<div class="sidefoot"><button class="nav" data-a="guide">${I('CircleHelp')} Help</button><a class="nav" href="${esc(boot.dashboard)}">${I('House')} Back to DigiNorth</a></div></div>`,'menuSheet');
 case 'account':return show('Management profile',`<div class="row loose">${av(me().id,46)}<div><h2>${esc(me().name)}</h2><p>Management · DigiNorth</p></div></div><div class="card">${row('Help','How to use this dashboard','guide','CircleHelp')}${row('About this data','Sources, definitions and privacy','sources','Database')}${row('Export report','Download the overview as CSV','export','Download')}</div><a class="btn white" href="${esc(boot.dashboard)}">${I('House',17)}Back to DigiNorth</a>`,'modal');
 case 'alerts':{const list=D.alerts,keys=list.filter(a=>!a.read).map(a=>a.key);
  if(keys.length){send('alerts',{keys,token:uuid()}).then(()=>{list.forEach(a=>a.read=true);$('.alertdot')?.remove()}).catch(()=>{})}
  return show('Notifications',`<p class="small">From current records · ${esc(D.asOfLabel)}</p>${list.length?`<div class="card">${list.map(a=>row(a.title,a.text,a.a,a.icon,a.color)).join('')}</div>`:empty('No notifications','Nothing needs attention right now.')}`)}
 case 'search':return show('Search dashboard',`<label class="finder row">${I('Search')}<input type="search" name="global" aria-label="Search dashboard" autofocus placeholder="Search members, pages and findings"></label><div id="searchResults">${searchResults('')}</div>`,'modal searchModal');
 case 'segment':{const k=/^\d+$/.test(v)?SEG[i]:v;if(!D.segs[k])return;return show(SEG_TITLE[k],`<div class="pair"><b>${plural(D.segs[k].length,'member')}</b><small>${esc(D.period.label)}</small></div><p class="small">${SEG_TEXT[k]}</p><div>${memberList(D.segs[k])}</div>`)}
 case 'member':return show('Member journey',journey(i));
 case 'days':{const x=D.retention.byDays.find(b=>b.days===i);return show(`Visited on ${x?x.label:i+' days'}`,`<div>${memberList(x?x.members:[])}</div>`)}
 case 'day':{const x=D.retention.daily.find(b=>b.day===v);return show(x?x.label:v,`<p class="small">Members with activity on this WAT date</p><div>${memberList(x?x.members:[])}</div>`)}
 case 'bin':{const g=groups()[i];if(!g)return;const set=new Set(g.b.session_ids),evs=D.feed.filter(e=>set.has(e.id));return show('Activity details',`<div class="mini"><h3>${esc(g.label)} WAT</h3><p>${plural(g.values[0],'session')} · ${plural(g.values[1],'visible action')}</p></div>${evs.length?`<div>${evs.map(e=>eventRow(e,true)).join('')}</div>`:empty('No sessions','No session started in this interval.')}<small>Sessions are counted where they start. Visible actions are counted at their own time.</small>`)}
 case 'issue':return show('Friction point',issueView(v));
 case 'affected':{const f=issueOf(v);return show(f?f.label:'Members',`<p>Members behind this finding</p><div>${memberList(f?f.people:[])}</div>`)}
 case 'applicants':{const [t,b]=applicants(v);return show(t,b)}
 case 'posters':return show('Community authors',`<div>${memberList(D.activation[3]?.members||[])}</div>`);
 case 'projects':return show('Project activity',`<p class="small">Members who opened a project page ${esc(since())} WAT</p><div>${memberList(D.work.project_members)}</div>`);
 case 'taskstates':return show('Week 1 · Task states',`<div>${D.work.states.map((s,k)=>dist(s.label,s.n,D.work.assigned,k,'taskstate:'+s.key)).join('')}</div><p class="small">A task counts as started once a private draft is saved. Handed in means submitted for review.</p>`);
 case 'taskstate':{const s=D.work.states.find(x=>x.key===v);return show('Week 1 · '+(s?s.label:''),`<div>${memberList(s?s.members:[])}</div>`)}
 case 'mailtype':{const k=D.mail.byKind.find(x=>x.kind===v)||D.mail.byKind[i];if(!k)return;return show(k.label,`<p>${plural(k.clicks,'click')} from ${plural(k.sent,'email')} to ${plural(k.recipients,'member')}. ${k.delivered} confirmed delivered${k.failed?`, ${k.failed} bounced or failed`:''}.</p><p class="small">Opens are not tracked, so a quiet email may still have been read.</p>${btn('Record a finding','newnote:','soft')}`)}
 case 'task':return show('Follow-up details',taskPanel(v));
 case 'newtask':return show('Create follow-up',`<form class="stack" data-form="newtask" data-token="${uuid()}">${sf('Member',byName(D.eligible).map(k=>[k,nm(k)]),v||'','member')}${field('Reason','subject','','What support could help?')}${sf('Assign to',ownerPairs(),'','owner')}${field('Internal note','note','','Optional context',true,false)}${submit('Add to queue')}<small>Saved for the team. Nobody is contacted.</small></form>`);
 case 'question':{const today=watDate(D.asOf);return show('Plan a starter question',`<form class="stack" data-form="question" data-token="${uuid()}">${field('Question','title','What campus problem would you solve first?','',false,true,200)}${sf('Owner',ownerPairs().slice(1),D.owners.staff.includes(me().id)?me().id:'','owner')}<label class="field">Opening date<input type="date" name="date" value="${today}" min="${today}" required></label>${submit('Save as draft')}<small>This saves a draft question. It is not published until someone opens it in Community.</small></form>`)}
 case 'test':return show('Experiment',testView(v));
 case 'editest':{const t=testOf(v);return show('Edit experiment',testForm(t?.issue||'',t))}
 case 'newtest':return show('New experiment',testForm(v==='projects'?'':v,null,v==='projects'||z==='projects',/^n\d+$/.test(z||'')?z.slice(1):''));
 case 'outcome':{const t=testOf(v);return show('Record result',`<h3>${esc(t?.title||'')}</h3><form class="flow" data-form="outcome:${v}" data-token="${uuid()}">${field('Result','result','','What happened? Give the numbers and the windows.',true,true,3000)}${field('Limitations','limitations','','What remains uncertain?',true,false,2000)}${submit('Save to research register')}<small>This moves the test to Reviewed and adds one result to the register.</small></form>`)}
 case 'newnote':return show('Record finding',`<form class="stack" data-form="newnote" data-token="${uuid()}">${field('Title','title','','What did you notice?',false,true,160)}${sf('Type',TYPES.map(t=>[t.toLowerCase(),t]),'observation','type')}${sf('Related friction point',issuePairs(),v,'issue')}${field('Evidence or next step','body','','Summarise without personal details',true,true,3000)}${submit('Save finding')}</form>`);
 case 'note':{const n=noteOf(v);if(!n)return show('Research finding',empty('Not available','This finding no longer exists.'));const t=n.resultOf?testOf(n.resultOf):D.register.tests.find(x=>x.scope&&String(x.scope.finding)===String(n.id));return show('Research finding',`<div class="pair">${pill(n.type,'purple')}<small>${esc(n.ref)} · ${esc(n.createdLabel)}</small></div><h2>${esc(n.title)}</h2><p style="white-space:pre-line">${esc(n.body)}</p>${n.limitations?`<div class="mini"><h3>Limitations</h3><p>${esc(n.limitations)}</p></div>`:''}${n.issue&&issueOf(n.issue)?`<div class="card">${row('Related finding',issueOf(n.issue).label,'issue:'+n.issue,'Triangle','orange')}</div>`:''}${t?btn('See experiment','test:'+t.id,'soft','Flask'):btn('Plan experiment','newtest:'+(n.issue||'')+':n'+n.id,'soft','Flask')}`)}
 case 'firstpost':return show('Member preview',firstPost());
 case 'export':return show('Export overview',`<p>Download the overview numbers for ${esc(D.period.label)}, the current friction points and the follow-up totals.</p><div class="card pad flow">${[['Active members',kpi('active').value],['Contributors',kpi('contributors').value],['Returning members',kpi('returning').value??'Needs another day'],['Sessions',kpi('sessions').value]].map(([l,n])=>`<div class="pair"><span>${l}</span><b>${esc(n)}</b></div>`).join('')}</div>${btn('Download CSV','download','','Download')}<small>Aggregate figures only. Member names and notes are left out. The download is recorded in the audit log.</small>`,'modal');
 }
}
let preview=null;
function firstPost(){
 return `<div class="row"><span class="avatar t-blue" style="width:38px;height:38px">${I('UserRound',18)}</span><div><b>Preview member</b><small style="display:block">How a member would see it · Foundations</small></div></div><div class="mini"><small>Week 1 · Part 1 of 3</small><h2>What’s one problem you’ve noticed?</h2><p>Start with two short lines. You can edit them later.</p></div><form class="stack" data-form="firstpost" data-token="${uuid()}">${field('Who faces it?','who','Students travelling to campus')}${field('Why does it matter to them?','why','It’s hard to predict the cost of transport each morning.','',true,true,300)}<div class="wrap">${submit('Save privately','share','')}<button class="btn white" type="submit" name="share" value="yes">Share with my cohort</button></div><small>Preview only. Nothing is saved to anyone’s work, nothing is posted and no follow-up is created.</small></form>${preview?note('Your last preview',preview.who+' · '+preview.why,'Save','teal'):''}`;
}
async function download(){
 try{
  const r=await fetch(boot.api+'export/',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRFToken':csrf},body:JSON.stringify({params,token:uuid()})});
  if(!r.ok||!(r.headers.get('content-type')||'').includes('csv'))throw new Error();
  const blob=await r.blob(),name=(r.headers.get('content-disposition')||'').match(/filename="([^"]+)"/)?.[1]||'DigiNorth_Behavioural_Overview.csv';
  const url=URL.createObjectURL(blob),el=document.createElement('a');el.href=url;el.download=name;document.body.append(el);el.click();el.remove();setTimeout(()=>URL.revokeObjectURL(url),10000);close();notify('CSV report downloaded');
 }catch{notify('The report could not be prepared. Try again.')}
}
function showDates(el){
 if(pop.innerHTML){pop.innerHTML='';return}
 const r=el.getBoundingClientRect(),p=D.period,today=watDate(D.asOf),min=(p.tracked_from||'').slice(0,10)||today;
 const custom=!p.presets.some(x=>x.key===p.key);
 pop.innerHTML=`<div class="popover card" style="top:${r.bottom+7}px;left:${Math.max(10,Math.min(innerWidth-301,r.left))}px"><div class="mini"><b>Activity window</b><small>Ends at ${esc(p.end_local.split(' ').at(-1))} WAT on ${esc(p.end_local.split(' ').slice(0,2).join(' '))}</small></div>${p.presets.map(x=>`<button class="pick pair ${x.key===p.key?'blue':''}" data-a="period:${x.key}">${esc(x.label)}${x.key===p.key?I('Check',18):''}</button>`).join('')}
 <form class="flow" data-form="range"><div class="row tight"><label class="field">From<input type="date" name="from" min="${min}" max="${today}" value="${custom?p.from:min}" required></label><label class="field">To<input type="date" name="to" min="${min}" max="${today}" value="${custom?p.to:today}" required></label></div>${submit('Apply dates','','','white')}</form><small>Changes Overview, Activity feed, Member journeys and Retention. Dates before ${esc(D.observed.start_local)} have no visit records.</small></div>`
}

// ---- events ---------------------------------------------------------------------------------------------------------
document.addEventListener('click',e=>{
 const el=e.target.closest('[data-a]'),a=el?.dataset.a;
 if(e.target.closest('#pop .popover')&&!a)return;
 if(a!=='dates')pop.innerHTML='';
 if(!a||el.closest('#ask-container'))return;
 const [op,v]=a.split(':'),i=+v;
 switch(op){
 case 'close':return close();
 case 'back':hist.pop();return panel(hist.at(-1),true);
 case 'go':return navigate(v);
 case 'ask':{const fromGuide=sheet.open;close();assistant.open(fromGuide);return writeUrl(true)}
 case 'collapse':if(assistant.toggleNav())return;document.body.classList.toggle('slim');return draw();
 case 'dates':return D&&showDates(el);
 case 'period':return setParams({period:v});
 case 'refresh':return load();
 case 'more':feedLimit+=60;$('#results').innerHTML=feed();return;
 case 'series':focusSeries=focusSeries===i?-1:i;return render();
 case 'stage':selectedStage=i;return render();
 case 'tab':mode=i;selectedStage=0;writeUrl(true);return render();
 case 'download':return download();
 case 'starttest':return act('test-start',{id:v},'Test started',()=>panel('test:'+v,true));
 default:return panel(a);
 }
});
document.addEventListener('input',e=>{
 const el=e.target;if(!D)return;
 if(el.name==='filter'){query=el.value;feedLimit=60;$('#results').innerHTML=page==='activity'?feed():memberResults()}
 if(el.name==='global')$('#searchResults').innerHTML=searchResults(el.value);
});
document.addEventListener('change',e=>{
 const el=e.target,k=el.name,v=+el.value;if(!D||el.closest('#ask-container'))return;
 if(k==='Intervals'){unit=v;draw()}
 if(['Member segment','Activity type','Priority','Research type'].includes(k)){mode=v;feedLimit=60;render()}
 if(/^(primary|backup)\d+$/.test(k)){const ix=+k.replace(/\D/g,''),kind=k.startsWith('primary')?'primary':'backup',d=D.rota.days[ix],other=kind==='primary'?d.backup:d.primary;
  if(el.value&&String(other)===el.value){el.value=String(d[kind]??'');return notify('Choose two different responders')}
  act('rota',{day:d.day,kind,person:el.value||null},'Rota saved · nobody was notified')}
 if(/^agree\d+$/.test(k)){const d=D.rota.days[+k.replace(/\D/g,'')],status=el.checked?'confirmed':'proposed';
  el.disabled=true;send('rota',{day:d.day,kind:'primary',status,token:uuid()}).then(()=>send('rota',{day:d.day,kind:'backup',status,token:uuid()})).then(()=>load(true)).then(()=>notify(el.checked?'Marked as agreed':'Marked as not yet agreed')).catch(err=>{notify(err.message);load(true)})}
 if(k==='issue'&&el.form?.dataset.form?.startsWith('test:')){const f=issueOf(el.value),form=el.form.elements;if(f){form.hyp.value=f.why;form.change.value=f.fix;form.metric.value=f.metric}}
});
async function act(what,data,msg,after){
 try{const j=await send(what,{...data,token:data.token||uuid()});await load(true);after&&after(j);if(msg)notify(j.repeat?'Already saved':msg);return j}
 catch(err){notify(err.message);if(err.status===409)await load(true);return null}
}
document.addEventListener('submit',async e=>{
 const form=e.target;if(form.id==='ask-form'||!form.dataset.form)return;
 e.preventDefault();
 const [op,v]=form.dataset.form.split(':');
 const d=Object.fromEntries(new FormData(form));for(let k in d)if(typeof d[k]==='string')d[k]=d[k].trim();
 if(Array.from(form.elements).some(el=>el.required&&!String(el.value).trim()))return notify('Complete the required fields');
 if(op==='range'){if(d.from>d.to)return notify('The start date must be before the end date');pop.innerHTML='';return setParams({from:d.from,to:d.to})}
 const token=form.dataset.token||uuid(),by=e.submitter;
 const lock=on=>$$('button[type=submit]',form).forEach(b=>b.disabled=on);
 lock(true);
 const done=async(what,data,msg,then)=>{try{const j=await send(what,{...data,token});await load(true);then&&then(j);notify(j.repeat?'Already saved':msg)}catch(err){notify(err.message);if(err.field&&form.elements[err.field])form.elements[err.field].focus();if(err.status===409){await load(true);if(err.data?.id)panel('task:'+err.data.id)}}finally{lock(false)}};
 if(op==='task'){
  const t=queueItem(v);if(!t)return lock(false);
  if(by?.name==='resolve'){
   if(!d.reply){lock(false);return notify('Write the reply the member will see')}
   if(!d.confirm){lock(false);return notify('Tick the box to confirm the reply will be posted publicly')}
   return done('reply',{post:t.post,owner:d.owner,reply:d.reply,confirm:'yes'},'Reply posted in Community · item resolved',()=>panel('task:'+v,true));
  }
  return done('followup',{post:t.post,owner:d.owner,note:d.note},'Follow-up saved',()=>panel('task:'+v,true));
 }
 if(op==='support')return done('support',{id:v,op:by?.value||'save',owner:d.owner,note:d.note,resolution:d.resolution},by?.value==='resolve'?'Follow-up resolved':by?.value==='reopen'?'Follow-up reopened':'Follow-up saved',()=>panel('task:s'+v,true));
 if(op==='newtask')return done('support-new',{member:d.member,subject:d.subject,owner:d.owner,note:d.note,source:'dashboard'},'Added to the queue · nobody was contacted',j=>{assistant.leaveMobile();navigate('follow');if(j.id)panel('task:'+j.id)});
 if(op==='question')return done('question',{title:d.title,owner:d.owner,date:d.date},'Draft question saved · not published',()=>{close();render()});
 if(op==='test')return done(v==='new'?'test-new':'test',{id:v==='new'?undefined:v,name:d.name,issue:d.issue,hyp:d.hyp,change:d.change,metric:d.metric,owner:d.owner,finding:d.finding||undefined},'Experiment saved',j=>{assistant.leaveMobile();navigate('experiments');panel('test:'+(j.id||v))});
 if(op==='outcome')return done('test-result',{id:v,result:d.result,limitations:d.limitations},'Result saved to the research register',()=>{assistant.leaveMobile();navigate('research')});
 if(op==='newnote')return done('note-new',{title:d.title,type:d.type,issue:d.issue,body:d.body,scope:form._scope||{page}},'Finding saved',j=>{assistant.leaveMobile();navigate('research');if(j.id)panel('note:'+j.id)});
 if(op==='firstpost'){
  try{const j=await send('preview',{who:d.who,why:d.why,share:by?.value==='yes',token});preview=j.preview;
   openSheet('Member preview',`${note('Part 1 of 3 complete',preview.shared?'In the real flow this would be shared with Foundations so a facilitator can reply. In this preview nothing was posted.':'In the real flow this would be saved privately; the cohort could not see it. In this preview nothing was saved to anyone’s work.','CircleCheck','teal')}<p>${esc(preview.who)} · ${esc(preview.why)}</p>${btn('Done','close','white')}`)}
  catch(err){notify(err.message)}finally{lock(false)}
  return;
 }
 lock(false);
});
document.addEventListener('keydown',e=>{
 if(e.defaultPrevented)return;
 if(e.key==='Escape')pop.innerHTML='';
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&D){e.preventDefault();close();panel('search')}
});
document.addEventListener('mouseover',e=>{const el=e.target.closest('[data-arc]');if(!el||!D)return;const i=+el.dataset.arc;const t=$('.ringtext');if(t)t.innerHTML=`<b>${D.segs[SEG[i]].length}</b><span>${groupNames[i]}</span>`});
document.addEventListener('mouseout',e=>{if(e.target.closest('[data-arc]')&&$('.ringtext')&&D)$('.ringtext').innerHTML=`<b>${D.eligible.length}</b><span>Total members</span>`});
window.addEventListener('resize',()=>{pop.innerHTML='';draw()});window.addEventListener('scroll',()=>pop.innerHTML='',{passive:true});
document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible'&&D&&Date.now()-loadedAt>5*60e3&&!sheet.open)load(true)});

assistant=window.createInsightAssistant({
 I,esc,draw,app,sheet,close,navigate,panel,groups,openSheet,notify,av,nm,memberList,send,uuid,boot,
 state:()=>({page,mode,params,D,menu,TABS,unit}),
 setParams,writeUrl,
 prefillNote(t){panel('newnote:'+(t.issue||''));const form=sheet.querySelector('form');if(!form)return;const el=form.elements;el.title.value=String(t.title).slice(0,160);el.body.value=[t.scope,t.text,t.hyp?'Possible explanation: '+t.hyp:'',t.tip?'Proposed next step: '+t.tip:''].filter(Boolean).join('\n\n');el.type.value=t.topic==='plan'?'hypothesis':'observation';form._scope={from:'assistant',page:t.page||page,window:t.scope,asOf:t.asOf,question:t.q}},
 prefillTest(key){panel('newtest:'+key)}
});
const askOpen=readUrl();
assistant.init();
render();
load().then(()=>{if(askOpen)assistant.open(true)});
})();
