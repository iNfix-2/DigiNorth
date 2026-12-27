/* Behavioural Intelligence Assistant: the panel. Layout and wording follow the approved v2 design.
   Every answer comes from the server (api/ask/), which computes the figures with Django and keeps the assistant
   read-only. This script draws the conversation, opens the screens an answer points to and keeps nothing between
   page loads except what the server holds in the manager's session. */
window.createInsightAssistant=function(api){
 'use strict';
 const {I,esc,app,sheet,state,draw,close,navigate,panel,notify,boot}=api;
 const root=document.getElementById('ask-container'),$=(q,p=root)=>p.querySelector(q);
 const narrow=matchMedia('(max-width:1120px)'),dock=matchMedia('(min-width:1121px) and (max-width:1530px)');
 const csrf=document.querySelector('meta[name=csrf-token]')?.content||'';
 const status=boot.assistant||{mode:'reports',label:'Reports mode · AI model not configured',missing:[]};
 const icon=(k,name,label)=>`<button type="button" class="icon" data-ask="${k}" aria-label="${esc(label)}" title="${esc(label)}">${I(name,19)}</button>`;
 const action=(label,k,symbol='',css='')=>`<button type="button" class="as-button ${css}" data-ask="${esc(k)}">${symbol?I(symbol,16):''}<span>${esc(label)}</span></button>`;
 const plural=(n,w,ws=w+'s')=>`${n} ${n===1?w:ws}`;
 const prompts={
 summary:['Why are members losing interest?','Who needs a reply?','What should we test first?'],
 return:['How many came back?','Did replies bring them back?','Compare this with last week'],
 quiet:['Which of them returned?','What should we test first?','Who contributed instead?'],
 absent:['Why are members inactive?','Should we send another email?','Who visited but didn’t contribute?'],
 visible:['Which members contributed?','Who still needs a reply?','How many came back?'],
 reply:['Who needs a reply?','Is the 14-day rota covered?','Do replies improve retention?'],
 week:['Why is Week 1 stalled?','What should we try for Week 1?','How can we measure success?'],
 guides:['How often did pop-ups appear?','What should we change?','How do we measure success?'],
 apply:['Is the PDF the blocker?','Which applicants should we contact?','Why are the member totals different?'],
 projects:['Why is nobody joining projects?','What should we test for projects?','What should we measure next?'],
 mail:['Which emails performed best?','Should we send another email?','How many visits came from email?'],
 community:['Are members helping one another?','Who needs a first reply?','How can we test peer support?'],
 activity:['When was activity highest?','Who came back?','What counts as a contribution?'],
 rota:['Is the 14-day rota covered?','Who is unassigned?','Which replies are overdue?'],
 test:['Which experiments are running?','What should we test first?','What changed after release?'],
 impact:['Did Release 1 work?','What should we measure next?','Which experiments are running?'],
 research:['What have we learned?','Which experiments are running?','Where are members stuck?'],
 priorities:['Who needs a reply?','Why is Week 1 stalled?','What should we measure next?']
 };
 const labels={quiet:'Who visited without contributing?',unassigned:'Who is unassigned?',reply:'Who needs a reply?',week:'Why is Week 1 stalled?',guides:'What is happening with page guides?',apply:'Where are applicants stuck?',visible:'Who contributed?',return:'Who came back?',absent:'Who had no recorded visit?',summary:'Summarise participation.',test:'What experiments are in progress?',activity:'When was activity highest?',community:'Are members helping each other?',interest:'Why are members losing interest?',rota:'Is the 14-day rota covered?',projects:'Why is nobody joining projects?',mail:'Which emails performed best?',impact:'Did Release 1 work?',research:'What have we learned?',priorities:'Where are members stuck?'};
 const ISSUE_TOPIC={week1:'week',first_reply:'reply',guides:'guides',idea_step:'apply'};
 const SEG_TOPIC={contributed:'visible',visited:'quiet',novisit:'absent',active:'summary',returning:'return',eligible:'summary'};
 let isOpen=false,ready=false,turns=[],lastView='',lastData='',oldFocus=null,pending=false;
 const last=()=>turns.filter(t=>!t.pending&&!t.error).at(-1);
 const model=()=>{const {page,mode}=state();return ({home:'summary',members:['summary','summary','return','visible','quiet','absent'][mode]||'summary',activity:'activity',retention:'return',funnels:mode?'apply':'summary',friction:'priorities',community:'community',work:mode?'projects':'week',mail:'mail',follow:mode===2?'rota':'reply',experiments:'test',research:'research',release:'impact'})[page]||'summary'};
 function getContext(){
  const {page,mode,D,menu}=state(),title=menu.find(n=>n[0]===page)[1];
  const name=page==='work'?(mode?'Projects':'Week 1'):page==='funnels'&&mode?'Applications':page==='follow'&&mode===2?'Responder rota':title;
  const scope=!D?'Loading':['home','members','activity','retention'].includes(page)?D.period.label.replace(/ \d{4}$/,''):['follow','experiments','research'].includes(page)?'Current records':'Since '+D.observed.start_local;
  return {name,scope,topic:model()}
 }
 function digest(){
  const {D}=state();if(!D)return '';
  return JSON.stringify([D.queueSummary,D.rota.covered,D.rota.agreed,D.register.tests.map(t=>t.stage),D.register.notes.length]);
 }
 const suggested=list=>`<div class="as-qs">${list.map((q,i)=>`<button type="button" class="as-question" data-question="${esc(q)}">${I(['Pulse','UsersRound','Flask'][i%3],17)}<span>${esc(q)}</span></button>`).join('')}</div>`;
 function values(items){
  return `<div class="as-evidence">${items.map(r=>`<${r.key?'button':'div'} class="as-value" ${r.key?`type="button" data-ask="${esc(r.key)}"`:''}><span class="as-eval"><span>${esc(r.label)}</span><b>${esc(r.value)}</b>${r.key?I('ChevronRight',15):''}</span>${r.w!=null?`<span class="as-track"><i style="width:${Math.max(0,Math.min(r.w,100))}%;background:${esc(r.c||'#216df2')}"></i></span>`:''}</${r.key?'button':'div'}>`).join('')}</div>`
 }
 // The opening card: a headline from the figures already on screen (computed by Django), never a guess.
 function headline(t){
  const {D}=state(),k=key=>D.kpis.find(m=>m.key===key),f=key=>D.issues.find(x=>x.key===key);
  const issue=(key,topic)=>{const x=f(key);return x?{h:x.detail+'.',p:x.fact,a:['Inspect finding','issue:'+key,'Triangle']}:{h:'Nothing to report.',p:'',a:null}};
  const a=k('active'),q=D.segs.visited.length,s=D.queueSummary,r=D.rota;
  switch(t){
  case 'summary':return a.value?{h:`${q} of ${a.value} active members made no visible contribution.`,p:'They visited without posting, replying, cheering or responding to a meeting. Their reasons are still unknown.',a:['Explore these visitors','prompt:quiet','UsersRound']}:{h:'No member activity in this window.',p:'Choose a longer window, or check whether tracking was running.',a:['About this data','sources','Database']};
  case 'return':{const ret=D.retention.returning;return ret==null?{h:'One day can’t show a return visit.',p:'Choose a window of two or more days to see who came back.',a:['Change dates','prompt:return','CalendarDays']}:{h:`${ret} of ${D.retention.visitors} active members came back on another day.`,p:'Returning means activity on two or more WAT dates. A missing visit does not show why someone stayed away.',a:['Who came back?','prompt:return','History']}}
  case 'quiet':return {h:`${q} members visited without a visible action.`,p:'Reading and saving a private draft are not visible actions.',a:['Which of them returned?','prompt:quiet','UsersRound']};
  case 'visible':return {h:`${D.segs.contributed.length} members contributed.`,p:'A post, reply, cheer or meeting response counts.',a:['Who contributed?','prompt:visible','MessagesSquare']};
  case 'absent':return {h:`${D.segs.novisit.length} members had no recorded visit.`,p:'A missing visit does not show lost interest. Check deadlines and eligibility first.',a:['Who had no visit?','prompt:absent','UsersRound']};
  case 'activity':{const b=D.buckets.six.reduce((m,x)=>x.sessions>(m?.sessions??-1)?x:m,null);return b&&b.sessions?{h:`The busiest interval was ${b.label} WAT.`,p:`${plural(b.sessions,'session')} started then. Sessions are counted where they start.`,a:['When was activity highest?','prompt:activity','Pulse']}:{h:'No sessions in this window.',p:'Choose a longer window.',a:null}}
  case 'reply':return {h:`${plural(s.first_open,'post is','posts are')} waiting for a first reply.`,p:`${s.over24} waited 24 hours or more. ${s.unassigned} have no owner.`,a:['Who needs a reply?','prompt:reply','Inbox']};
  case 'rota':return {h:`${r.covered} of ${r.total} days have a primary and a different backup.`,p:`${r.agreed} are agreed by both people. The 24-hour promise stays off.`,a:['Is the rota covered?','prompt:rota','CalendarDays']};
  case 'week':return issue('week1');case 'guides':return issue('guides');case 'apply':return issue('idea_step');
  case 'projects':return {h:`${plural(D.work.openings,'project opening')} and ${plural(D.work.joins,'join request')}.`,p:'How many members saw an opening is not recorded.',a:['Why is nobody joining?','prompt:projects','FolderKanban']};
  case 'mail':return {h:`${D.mail.led} of ${D.mail.sessions} sessions began from an email link.`,p:'Clicks are tracked; opens are not.',a:['Which emails performed best?','prompt:mail','Mail']};
  case 'community':{const c=D.community;return {h:`${plural(c.peer,'member reply','member replies')} went to other members.`,p:`${plural(c.helpers,'member')} helped someone else since tracking began.`,a:['Are members helping each other?','prompt:community','UsersRound']}}
  case 'test':{const n=x=>D.register.tests.filter(t=>t.stage===x).length;return {h:`${n('planned')} planned, ${n('testing')} testing, ${n('reviewed')} reviewed.`,p:'Experiments are recorded plans. Starting one does not change what members see.',a:['What is in progress?','prompt:test','Flask']}}
  case 'research':return {h:`${plural(D.register.notes.length,'finding')} in the research register.`,p:'Observations, hypotheses and results are kept separate.',a:['What have we learned?','prompt:research','BookOpen']};
  case 'impact':{const rel=D.release;return {h:rel.state==='measured'?'Release 1 can now be compared.':rel.state==='immature'?'It’s too early to judge Release 1.':'No release to compare yet.',p:rel.state==='immature'?`The after window ends at ${rel.readyLabel}.`:'',a:['Did Release 1 work?','prompt:impact','Chart']}}
  case 'priorities':{const hi=D.issues.filter(x=>x.level==='High');return {h:hi.length?`${plural(hi.length,'finding')} need attention first.`:'No high-priority findings right now.',p:hi.map(x=>x.label).join(' · '),a:['Where are members stuck?','prompt:priorities','Triangle']}}
  }
  return {h:'',p:'',a:null};
 }
 function intro(){
  const {D}=state();if(!D)return `<div class="as-first"><p class="small">Loading the figures…</p></div>`;
  const t=model(),{name}=getContext(),r=headline(t);
  const waves=`<svg class="as-waves" aria-hidden="true" viewBox="0 0 160 60" fill="none">${Array.from({length:12},(_,i)=>`<path d="M0 ${45+i*2} C42 ${50+i},55 ${1+i*5},92 ${25+i*2} S142 ${35-i*2},175 ${3+i*3}" stroke="#578bfb" stroke-width="1" opacity="${.34-i*.017}"/>`).join('')}</svg>`;
  const reports=status.mode!=='model';
  return `<div class="as-first">
  <section class="as-highlight"><div class="as-over"><span class="row tight">${I('Pulse',16)} ${t==='summary'?'Participation insight':esc(name)}</span>${waves}</div>
  <h3>${esc(r.h)}</h3><p>${esc(r.p)}</p>${r.a?action(...r.a,'as-soft'):''}</section>
  <h4>Ask about ${esc(name==='Overview'?'this overview':name)}</h4>
  ${suggested(prompts[t]||prompts.summary)}
  <div class="as-info">${I('Database',16)}<span>${reports?`Answers come from DigiNorth’s own reports. The AI model is not configured${status.missing&&status.missing.length?' (needs '+esc(status.missing.join(' and '))+')':''}.`:'Answers are checked against DigiNorth’s records. Names are not sent to the AI model.'} <button data-a="sources" type="button">Data sources</button></span></div>
  </div>`
 }
 function message(t,i){
  if(t.pending)return `<article data-turn="${i}" class="as-turn"><div class="as-question-line">${esc(t.q)}</div><div class="as-source">${I('Database',14)} Checking DigiNorth records…</div></article>`;
  if(t.error)return `<article data-turn="${i}" class="as-turn"><div class="as-question-line">${esc(t.q)}</div><h3>No answer this time</h3><p>${esc(t.error)}</p><div class="as-acts">${action('Try again','retry','RotateCcw','as-main')}</div></article>`;
  const canSave=!!t.issue&&t.topic!=='member';
  return `<article data-turn="${i}" class="as-turn"><div class="as-question-line">${esc(t.q)}</div>
  <div class="as-source">${I('Database',14)} ${esc(t.scope)}${t.asOf?' · as of '+esc(t.asOf.split('·').at(-1).trim()):''}</div>
  <h3>${esc(t.title)}</h3><p>${esc(t.text)}</p>
  ${t.rows&&t.rows.length?values(t.rows):''}
  ${t.hyp?`<div class="as-tip hyp"><b>Possible explanation</b><p>${esc(t.hyp)}</p></div>`:''}
  ${t.tip?`<div class="as-tip"><b>Next step</b><p>${esc(t.tip)}</p></div>`:''}
  ${t.actions&&t.actions.length?`<div class="as-acts">${t.actions.map((a,i)=>action(a[0],a[1],a[2],i?'':'as-main')).join('')}</div>`:''}
  ${t.note?`<p class="small muted">The AI model did not answer, so this answer comes from the built-in reports.</p>`:''}
  <div class="as-tools">${canSave?action('Save finding','save','Bookmark'):''}${action('Show sources','sources','Database')}</div></article>`
 }
 function layout(){
  if(!ready)return;
  const active=isOpen&&!root.hidden;
  document.body.classList.toggle('as-open',active);
  document.body.classList.toggle('as-compact',active&&dock.matches&&!document.body.classList.contains('as-fullnav'));
  app.inert=active&&narrow.matches;
  const b=document.querySelector('#app .ask-launch');
  if(b){b.setAttribute('aria-expanded',String(active));b.title=active?'Hide assistant':'Ask assistant'}
  root.setAttribute('role',narrow.matches?'dialog':'complementary');
  if(narrow.matches)root.setAttribute('aria-modal','true');else root.removeAttribute('aria-modal');
  draw()
 }
 function paint(scroll=false){
  const sc=$('.as-scroll');
  if(!turns.length)sc.innerHTML=intro();
  else sc.innerHTML=turns.map(message).join('')+(last()&&!pending?`<div class="as-next"><h4>Follow up</h4>${suggested(last().follow||prompts.summary.slice(0,2))}</div>`:'');
  if(scroll){const a=sc.querySelector('article:last-of-type');sc.scrollTop=a?a.offsetTop-12:0}
 }
 function update(){
  if(!ready||!isOpen)return;
  const ctx=getContext(),vk=JSON.stringify(ctx),dk=digest(),changed=lastView&&lastView!==vk,edit=lastData&&dk&&lastData!==dk;
  $('.as-context').innerHTML=`${I('Layers',15)} <b>${esc(ctx.name)}</b><span>·</span>${esc(ctx.scope)}`;
  if(!turns.length)paint();
  else if(changed||edit){
   $('.as-change').hidden=false;
   $('.as-change').innerHTML=`<span>${changed?'Viewing '+esc(ctx.name):'Records updated'}</span>`+action(changed?'Ask about this view':'Refresh answer',changed?'view':'refresh',changed?'Signal':'RotateCcw');
  }
  lastView=vk;lastData=dk;
  layout()
 }
 async function ask(q,topic,arg){
  if(pending||!state().D)return;
  const {page,mode,params}=state();
  pending=true;turns.push({q,pending:true});if(turns.length>30)turns.shift();
  $('.as-change').hidden=true;const inp=$('#ask-text');inp.value='';resizeText();$('#ask-form button').disabled=true;paint(true);
  let result;
  try{
   const r=await fetch(boot.api+'ask/',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRFToken':csrf,Accept:'application/json'},body:JSON.stringify({q,page,mode,params,topic:topic||undefined,arg:arg??undefined})});
   let j={};try{j=await r.json()}catch{j={error:r.status===403?'This needs a management account. Reload the page and sign in again.':'The server did not answer. Try again.'}}
   if(!r.ok||j.error)throw new Error(j.error||'The server did not answer. Try again.');
   result={...j,params:{...params},retry:[q,topic,arg]};
  }catch(e){result={q,error:e.message||'The server did not answer. Try again.',retry:[q,topic,arg]}}
  turns[turns.length-1]=result;pending=false;paint(true);resizeText();
  $('.as-announcer').textContent=result.error?result.error:result.title+' '+result.text;
  if(narrow.matches)inp.blur();
 }
 function resizeText(){const box=$('#ask-text');box.style.height='auto';box.style.overflowY='hidden';box.style.height=Math.min(box.scrollHeight,110)+'px';if(box.scrollHeight>110)box.style.overflowY='auto';$('#ask-form button').disabled=pending||!box.value.trim()}
 function open(focus=true){
  if(!isOpen)oldFocus=document.activeElement;
  close();isOpen=true;root.hidden=false;update();
  if(focus&&!narrow.matches)$('#ask-text').focus({preventScroll:true});
  else if(narrow.matches)$('[data-ask="hide"]').focus({preventScroll:true})
 }
 function hide(){
  root.hidden=true;isOpen=false;document.body.classList.remove('as-fullnav');layout();api.writeUrl(true);
  if(oldFocus?.isConnected)oldFocus.focus?.({preventScroll:true});
  else document.querySelector('.ask-launch')?.focus({preventScroll:true})
 }
 async function reset(){
  turns=[];lastView='';lastData='';$('#ask-text').value='';resizeText();$('.as-change').hidden=true;paint(true);update();
  try{await fetch(boot.api+'ask/reset/',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRFToken':csrf},body:'{}'})}catch{}
 }
 async function group(t){
  if(!t.selection)return notify('This answer has no group to open.');
  try{
   const r=await fetch(boot.api+'selection/'+encodeURIComponent(t.selection)+'/',{credentials:'same-origin',headers:{Accept:'application/json'}});
   const j=await r.json();
   if(j.expired)return api.openSheet('Members in this answer',`<p>${esc(j.text)}</p>`);
   api.openSheet('Members in this answer',`<p>${plural(j.ids.length,'member')} · ${esc(t.scope)}</p>${j.text?`<p class="small">${esc(j.text)}</p>`:''}<div>${api.memberList(j.ids)}</div>`);
  }catch{notify('The group could not be opened. Ask the question again.')}
 }
 function evidence(t){
  const src=t.sources&&t.sources.length?t.sources:[['About this data','Definitions, windows and privacy.','sources']];
  api.openSheet('Evidence for this answer',`<div class="mini"><small>${esc(t.scope)}</small><h3>${esc(t.title)}</h3></div><div class="card">${src.map(([l,d,k])=>`<button class="item" data-ask="${esc(k)}"><span class="grow"><b>${esc(l)}</b><small>${esc(d)}</small></span>${I('ChevronRight',16)}</button>`).join('')}</div><p class="small">${esc(t.asOf||'')} · The same figures appear on the dashboard and in the CSV export. Opening a dashboard section shows its current filters.</p><button class="btn white" data-a="sources">All data definitions</button>`);
  sheet.querySelectorAll('[data-ask]').forEach(b=>b.onclick=()=>{close();operate(b.dataset.ask,t)});
 }
 function split(k){const i=k.indexOf(':');return i<0?[k,'']:[k.slice(0,i),k.slice(i+1)]}
 async function operate(k,turn){
  const [op,key]=split(k);
  const t=turn||last();
  if(op==='hide')return hide();
  if(op==='new'){await reset();if(!narrow.matches)$('#ask-text').focus();return}
  if(op==='view')return ask('Explain the '+getContext().name+' view.','view');
  if(op==='retry'&&t?.retry)return ask(...t.retry);
  if(op==='refresh'&&t)return ask(t.q,t.topic,t.arg??undefined);
  if(op==='prompt')return ask(labels[key]||'Explain this view.',key);
  if(op==='fullperiod'){const {D}=state(),from=(D.period.tracked_from||'').slice(0,10),to=new Date(Date.parse(D.asOf)+3600e3).toISOString().slice(0,10);await api.setParams(from?{from,to}:{period:'30d'});return ask('How many people returned since tracking began?','return')}
  if(op==='go'){if(narrow.matches)hide();return navigate(key)}
  if(!t)return panel(k);
  if(op==='people')return group(t);
  if(op==='sources'&&!key)return evidence(t);
  if(op==='save')return api.prefillNote(t);
  if(op==='experiment')return api.prefillTest(key);
  if(['segment','member','day','days','bin'].includes(op)&&t.params&&JSON.stringify(t.params)!==JSON.stringify(state().params))await api.setParams(t.params);
  panel(k)
 }
 function addContext(route,dialog){
  if(!route)return;
  const [op,id]=split(route);let t='',q='',arg;
  if(op==='issue')t=ISSUE_TOPIC[id]||'';
  if(op==='member'){const {D}=state();if(!D||!D.stats[id])return;t='member';arg=+id;q='Summarise '+api.nm(+id)+'’s journey.'}
  if(op==='segment')t=SEG_TOPIC[id]||'';
  if(op==='test'){const {D}=state(),x=D&&D.register.tests.find(v=>String(v.id)===id);t='plan';arg=x?.issue||'week1';q='How can we measure this change?'}
  if(op==='bin'){const g=api.groups()[+id];if(!g)return;t='interval';arg=(state().unit?1:0)+':'+id;q='Explain the activity at '+g.label+' WAT.'}
  if(!t)return;
  const c=document.createElement('div');c.className='as-context-question';
  c.innerHTML=`<button type="button">${I('Signal',18)} Ask assistant about this ${op==='issue'?'finding':op==='member'?'member':op==='test'?'test':op==='bin'?'chart':'group'}</button>`;
  c.querySelector('button').onclick=()=>{close();open(false);api.writeUrl(true);ask(q||labels[t]||'Explain this.',t,arg)};
  dialog.querySelector('.dialogbody').prepend(c)
 }
 function init(){
  root.setAttribute('aria-label','Behavioural Intelligence Assistant');
  root.innerHTML=`<section class="as-panel"><header class="as-head"><div class="as-logo">${I('Signal',24)}</div><div class="grow"><h2>Behavioural Intelligence<br>Assistant</h2></div>${icon('new','Plus','New conversation')}${icon('hide','Close','Close assistant')}</header>
  <div class="as-context"></div>
  <div class="as-scroll" tabindex="0" aria-label="Assistant conversation"></div><div hidden class="as-change"></div>
  <div class="as-compose"><form id="ask-form"><textarea rows="1" aria-label="Ask a question" placeholder="Ask about your dashboard…" id="ask-text" maxlength="500"></textarea><button type="submit" disabled aria-label="Ask question">${I('Send',19)}</button></form>
  <div class="as-disclaim" title="Read-only: the assistant cannot send, post or change anything. Private drafts, messages, notes and contact details are never used.">${I('LockKeyhole',13)} ${esc(status.label)}</div></div>
  <div class="as-announcer" aria-live="polite"></div></section>`;
  ready=true;
  root.addEventListener('click',e=>{
   const b=e.target.closest('button');
   if(!b)return;
   if(b.dataset.question)ask(b.dataset.question);
   else if(b.dataset.ask)operate(b.dataset.ask,turns[b.closest('article')?.dataset.turn]);
   else if(b.dataset.a==='sources'){panel('sources')}
  });
  $('#ask-form').onsubmit=e=>{e.preventDefault();const q=$('#ask-text').value.trim();if(q)ask(q)};
  $('#ask-text').oninput=resizeText;
  $('#ask-text').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();$('#ask-form').requestSubmit()}};
  document.addEventListener('keydown',e=>{
   if(!isOpen||sheet.open||root.hidden)return;
   if(e.key==='Escape'){e.preventDefault();hide()}
  },true);
  window.addEventListener('resize',()=>{if(isOpen&&!root.hidden)layout()});
 }
 function toggleNav(){if(isOpen&&dock.matches){document.body.classList.toggle('as-fullnav');document.body.classList.remove('slim');layout();return true}return false}
 function button(){return `<button class="ask-launch" data-a="ask" aria-label="Ask assistant" aria-controls="ask-container" aria-expanded="${isOpen}">${I('Signal',20)}<span>Ask assistant</span></button>`}
 return {init,reset,isOpen:()=>isOpen,leaveMobile(){if(isOpen&&narrow.matches)hide()},open:(guide=false)=>isOpen&&!guide?hide():open(),update,addContext,button,toggleNav,suspend(){if(isOpen){root.hidden=true;layout()}},resume(){if(isOpen){root.hidden=false;layout()}}}
};
