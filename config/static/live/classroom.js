"use strict";
// Loaded after room.js. No LiveKit data publish capability is needed for classroom events.
window.DNClass = (() => {
  const teacher = host(), endpoint = document.body.dataset.classroom;
  let active, snapshot, timer, pending = Promise.resolve(), frame, lastActivity, lastRoster;
  let speakingTrack, audioTimer, permissionKey, reviewRoom, lastInk, gap, guestGeneration = 0;
  const show = message => { $("classStatus").textContent = message; };
  function node(parent, tag, label = "", style = "") {
    const child = document.createElement(tag);
    child.textContent = label;
    if (style) child.className = style;
    parent.append(child);
    return child;
  }
  function button(parent, text, fn, style = "") {
    const b = node(parent,"button",text,style);
    b.type = "button";
    b.onclick = async () => {
      b.disabled = true;
      try { await fn(); }
      catch (e) { show(e.message); }
      finally { b.disabled = false; }
    };
    return b;
  }
  async function request(action, payload = {}, session = active) {
    const response = await fetch(endpoint, {
      method:"POST", cache:"no-store", keepalive:action==="leave",
      headers:{"Content-Type":"application/json","X-CSRFToken":document.querySelector("[name=csrfmiddlewaretoken]").value},
      body:JSON.stringify({room:session?.room,seat:session?.seat,host:teacher,action,...payload}),
      signal:AbortSignal.timeout(9000)
    });
    if (response.redirected) throw Error("Sign in again to take part.");
    const data = await response.json().catch(() => null);
    if (!response.ok || !data) throw Error(data?.error || "Class controls unavailable. Check your access or connection.");
    return data;
  }
  // Keep strokes, responses and moderator actions in the same order as user gestures.
  function send(action, payload = {}) {
    const session = active;
    const result = pending.then(async () => {
      if (!session || session !== active) return;
      const next = await request(action,payload,session);
      if (session !== active) return;
      snapshot = next;
      gap = Date.now() - Date.parse(next.now);
      if ($("classStatus").dataset.lost) {show(""); delete $("classStatus").dataset.lost;}
      render(next);
      return next;
    });
    pending = result.catch(() => {});
    return result;
  }
  async function poll(session) {
    if (!session || session !== active) return;
    let delay = teacher ? (snapshot?.artist ? 500 : 2000) : 3000;
    try {
      await send("state");
      if (teacher && snapshot?.turn && frame !== studio.frame()) {
        await send("stopBoard");
        show("The board view changed. Invite the member again to continue.");
      }
    } catch (e) {
      if (session !== active) return;
      if (!teacher && speakingTrack) muteSelf();
      show(e.message); $("classStatus").dataset.lost = "1"; delay = 6000;
    }
    if (active === session) timer = setTimeout(() => poll(session),delay);
  }
  function join(ticket) {
    reset();
    active = {room:ticket.room,seat:ticket.seat};
    if (teacher) $("pastList").replaceChildren();
    else $("memberClass").hidden = false;
    show("");
    poll(active);
  }
  function reset() {
    clearTimeout(timer);
    if (active && !teacher) request("leave").catch(() => {});
    active = snapshot = frame = lastActivity = permissionKey = lastRoster = lastInk = null;
    pending = Promise.resolve();
    $("activityNow").replaceChildren();
    if (teacher) {
      $("roster").replaceChildren();
      $("classToggle").classList.remove("attention");
      $("classToggle").lastChild.textContent = "Class";
      $("activityDialog").close();
      show("Go live to invite students and start activities.");
      for (const b of $("activityButtons").children) b.disabled = true;
      paint();
    } else {
      stopVoice();
      $("guestPad").hidden = $("memberClass").hidden = true;
      $("permission").replaceChildren();
      clearPad();
    }
  }
  function render(data) {
    if (teacher) {
      const key = JSON.stringify([data.people,data.speaker,data.artist,data.audio,data.finished]);
      if (key !== lastRoster) { roster(data); lastRoster = key; }
      const inkKey = JSON.stringify([data.turn,data.ink]);
      if (lastInk !== inkKey) {lastInk = inkKey; paint();}
      for (const b of $("activityButtons").children) b.disabled = !!data.activity && !data.activity.closed;
    } else {
      permissions(data);
    }
    const key = JSON.stringify(data.activity);
    if (key !== lastActivity) {
      activity(data.activity); lastActivity = key;
    }
  }
  function departed(identity) {
    if (snapshot?.people?.some(p=>p.identity===identity && (p.mic_offer || p.board_offer))) send("dismiss",{target:identity}).catch(()=>{});
    if (identity === snapshot?.speaker) send("mute").catch(e=>show(e.message));
    if (identity === snapshot?.artist) send("stopBoard").catch(e=>show(e.message));
  }
  function roster(data) {
    const list = $("roster");
    list.replaceChildren();
    const raised = data.people.filter(p=>p.raised).length;
    $("classToggle").lastChild.textContent = raised ? "Class · "+raised : "Class";
    $("classToggle").classList.toggle("attention",!!raised);
    if (data.speaker) {
      button(list,"Mute speaker",()=>send("mute"),"danger");
      button(list,"Enable guest audio",playSound);
    }
    if (data.artist) {
      const tools = node(list,"div","","tile");
      node(tools,"strong",data.finished?"Drawing ready for review":"Student drawing");
      button(tools,"Keep ink & finish", async () => {
        const points = snapshot.ink, same = frame === studio.frame();
        await send("stopBoard");
        if (same && frame === studio.frame()) studio.keepInk(points);
      },"primary");
      button(tools,"Discard & finish",()=>send("stopBoard"));
    }
    node(list,"p",data.people.length ? "Participants · "+data.people.length : "Waiting for members to join.");
    const ordered = [...data.people].sort((a,b) => (a.raised||"z").localeCompare(b.raised||"z"));
    for (const person of ordered) {
      const tile = node(list,"div","","tile"), target = person.identity;
      node(tile,"div",person.name+(person.raised ? " · Hand raised" : ""));
      if (!data.artist && !person.board_offer) button(tile,"Invite to draw",async () => {
        if (!studio.frame()) throw Error("Open the board first.");
        frame = studio.frame();
        await send("inviteBoard",{target});
        show("Invitation sent. Keep this page and zoom while the member draws.");
      });
      if (data.audio && !data.speaker && !person.mic_offer) button(tile,"Invite to speak",()=>send("inviteMic",{target}));
      if (person.board_offer || person.mic_offer) button(tile,"Cancel invitation",()=>send("dismiss",{target}));
      else if (person.raised) button(tile,"Lower hand",()=>send("dismiss",{target}));
    }
  }
  function line(c,points) {
    if (!points.length) return;
    c.save(); c.lineWidth=5; c.strokeStyle="#a331c9"; c.lineCap=c.lineJoin="round";
    c.beginPath(); c.moveTo(...points[0]);
    for (const pt of points.slice(1)) c.lineTo(...pt);
    c.stroke(); c.restore();
  }
  function draw(c) {
    if (teacher && snapshot?.turn && frame && frame === studio.frame()) {
      for (const points of snapshot.ink) line(c,points);
    }
  }
  function clearPad() {
    $("guestPad").getContext("2d").clearRect(0,0,1280,720);
  }
  function initPad() {
    const pad = $("guestPad"), c = pad.getContext("2d");
    let points, turn, pointer;
    function point(e) {
      const r=pad.getBoundingClientRect();
      return [Math.round(1280*Math.max(0,Math.min(1,(e.clientX-r.left)/r.width))),
              Math.round(720*Math.max(0,Math.min(1,(e.clientY-r.top)/r.height)))];
    }
    pad.onpointerdown = e => {
      if (!snapshot?.turn || !e.isPrimary) return;
      pad.setPointerCapture(e.pointerId);
      pointer=e.pointerId; turn=snapshot.turn; points=[point(e)]; clearPad();
    };
    pad.onpointermove = e => {
      if (!points || e.pointerId!==pointer || turn!==snapshot?.turn) return;
      const pt=point(e);
      line(c,[points.at(-1),pt]); points.push(pt);
      if (points.length>=512) points=points.filter((_,i)=>i%2===0);
    };
    pad.onpointerup = e => {
      if (!points || pointer!==e.pointerId) return;
      if (snapshot?.turn===turn && points.length>1) {
        while (points.length>256) points=points.filter((_,i)=>i%2===0);
        send("stroke",{turn,points}).catch(e=>show(e.message));
      }
      points=null; clearPad();
    };
    pad.onpointercancel=()=>{points=null; clearPad();};
    $("undoGuest").onclick=()=>send("undo",{turn:snapshot.turn}).catch(e=>show(e.message));
    $("handUp").onclick=()=>send(snapshot?.raised?"lower":"raise").catch(e=>show(e.message));
  }
  function stopVoice() {
    guestGeneration++;
    clearTimeout(audioTimer);
    const track=speakingTrack;
    speakingTrack=null;
    if (track) {
      track.stop();
      try { Promise.resolve(room?.localParticipant.unpublishTrack(track)).catch(()=>{}); } catch {}
    }
  }
  async function speak() {
    const session=active, generation=++guestGeneration;
    let local;
    try {
      local=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true}});
      if (session!==active || generation!==guestGeneration) return stopTracks(local);
      if (!snapshot?.micOffer) return stopTracks(local);
      const next=await send("acceptMic");
      if (!next?.speaking || session!==active || generation!==guestGeneration) return stopTracks(local);
      const track=local.getAudioTracks()[0];
      speakingTrack=track;
      track.onended=()=>{ if(track===speakingTrack) muteSelf(); };
      await room.localParticipant.publishTrack(track,{source:LivekitClient.Track.Source.Microphone});
      if (speakingTrack!==track) return stopTracks(local);
      audioTimer=setTimeout(muteSelf,Math.max(0,Date.parse(next.until)-Date.parse(next.now)-1000));
    } catch {
      stopTracks(local);
      if (session===active) {muteSelf(); show("Microphone unavailable. Check permission and ask for another invitation.");}
    }
  }
  function muteSelf() {
    stopVoice();
    send("muteSelf").catch(e=>show(e.message));
  }
  function permissions(data) {
    const key = JSON.stringify([data.raised,data.turn,data.boardOffer,data.micOffer,data.speaking]);
    if (permissionKey===key) return;
    permissionKey=key;
    if (!data.speaking && speakingTrack) stopVoice();
    $("handUp").textContent=data.raised ? "Lower hand" : "Raise hand";
    $("guestPad").hidden=$("undoGuest").hidden=!data.turn;
    const box=$("permission");
    box.replaceChildren();
    if (data.turn) {
      node(box,"p","Draw on the video. Your strokes appear for everyone.");
      button(box,"Finish drawing",()=>send("finishBoard",{turn:data.turn}));
    }
    if (data.boardOffer) button(box,"Accept board",()=>send("acceptBoard"),"primary");
    if (data.micOffer) {
      node(box,"p","Everyone will hear you. Your turn lasts up to 3 minutes.");
      button(box,"Turn on my mic",speak,"primary");
    }
    if (data.speaking) button(box,"Mute my mic",muteSelf,"danger");
    if (data.boardOffer || data.micOffer) button(box,"Decline invitations",()=>send("decline"));
  }
  function results(area,a) {
    node(area,"p",a.count+(a.count===1?" response":" responses"));
    a.totals?.forEach((n,i)=>node(area,"div",a.options[i]+" · "+n+(a.correct===i?" ✓":"")));
    for (const entry of a.solutions||[]) {
      const detail=node(area,"details");
      node(detail,"summary",entry.name); node(detail,"pre",entry.code);
    }
  }
  function activity(a) {
    const box=$("activityNow");
    box.replaceChildren();
    if (!a) return;
    const section=node(box,"div","","tile");
    node(section,"strong",a.question);
    const clock=node(section,"p",a.closed?"Closed":"Open","muted");
    if (!a.closed) clock.dataset.ends=a.deadline;
    if (teacher) {
      results(section,a);
      if (!a.closed) button(section,"Close activity",()=>send("close",{id:a.id}));
      else if (!a.shared && a.kind!=="code") button(section,"Share results",()=>send("share",{id:a.id}),"primary");
      else if (a.shared) node(section,"p","Results shared.");
      return;
    }
    if (a.mine!==null) node(section,"p",a.kind==="code"?"Code submitted.":"Your answer · "+a.options[+a.mine]);
    if (a.shared) results(section,a);
    if (a.closed || a.mine!==null) return;
    const submit=value=>send("answer",{id:a.id,value});
    if (a.kind==="code") {
      const code=node(section,"textarea");
      code.maxLength=4000; code.rows=7; code.spellcheck=false;
      code.setAttribute("aria-label","Your code");
      node(section,"p","Only your instructor can review this. Code is never executed.");
      button(section,"Submit code",()=>submit(code.value),"primary");
    } else a.options.forEach((text,i)=>button(section,text,()=>submit(String(i)),"option"));
  }
  setInterval(()=>{
    const clock=document.querySelector("#activityNow [data-ends]");
    if(clock) {
      const left=Math.ceil((Date.parse(clock.dataset.ends)+gap-Date.now())/1000);
      clock.textContent=left>0?left+"s remaining":"Closed";
    }
  },500);
  function openPanel(open) {
    $("side").classList.toggle("classOpen",open);
    $("classToggle").setAttribute("aria-pressed",String(open));
    $("classPanel").hidden=!open;
  }
  function initHost() {
    $("classToggle").onclick=()=>openPanel($("classPanel").hidden);
    $("classBack").onclick=()=>openPanel(false);
    for(const b of document.querySelectorAll("[data-close]")) b.onclick=()=>b.closest("dialog").close();
    for(const b of $("activityButtons").children) b.onclick=()=>{
      const kind=b.dataset.kind;
      $("activityForm").reset();
      $("activityForm").dataset.kind=kind;
      $("activityTitle").textContent="New "+(kind==="code"?"coding challenge":kind);
      $("choiceField").hidden=kind==="code"; $("keyField").hidden=kind!=="quiz";
      $("correct").disabled=kind!=="quiz";
      $("seconds").value=kind==="code"?300:60;
      $("activityError").textContent="";
      $("activityDialog").showModal();
    };
    $("activityForm").onsubmit=async e=>{
      e.preventDefault();
      const b=e.submitter;
      b.disabled=true;
      try {
        await send("launch",{kind:$("activityForm").dataset.kind,question:$("questionText").value,
          options:$("choices").value.split("\n").map(x=>x.trim()).filter(Boolean),
          correct:Number($("correct").value)-1,seconds:Number($("seconds").value)});
        $("activityDialog").close();
      } catch(e) { $("activityError").textContent=e.message; }
      finally {b.disabled=false;}
    };
    $("past").onclick=async()=>{
      const list=$("pastList");list.replaceChildren();
      try {
        const {lessons}=await request("history");
        if(!lessons.length)node(list,"p","Completed lessons appear here.");
        for (const item of lessons) button(list,item.title+" · "+new Date(item.ended).toLocaleDateString("en-GB"),()=>review(item.room));
      } catch(e){show(e.message);}
    };
    $("saveDraft").onclick=()=>saveReview(false);
    $("assign").onclick=()=>saveReview(true);
    $("saveRecap").onclick=()=>download(new Blob([$("summary").value,"\n\nPractice\n",$("exercise").value],{type:"text/plain"}),"Lesson.txt");
  }
  function recipients(result) {
    $("assignmentFields").hidden=$("assign").hidden=!result.canAssign;
    const list=$("recipients");
    list.replaceChildren();
    if (!result.canAssign) return;
    if (!result.people.length) node(list,"p","No eligible members joined this class.");
    for(const p of result.people){
      const label=node(list,"label");
      const cb=node(label,"input"); cb.type="checkbox"; cb.value=p.id; cb.disabled=!!p.task;
      label.append(p.name+(p.task?" · Assigned":""));
    }
    $("assign").disabled=!result.people.some(p=>!p.task);
  }
  async function review(id) {
    try {
      const result=await request("review",{room:id});
      reviewRoom=id;
      $("reviewTitle").textContent=result.title;
      $("summary").value=result.summary; $("exercise").value=result.exercise;
      $("taskDue").value="";
      $("report").replaceChildren();
      for(const a of result.activities){
        node($("report"),"strong",a.question); results($("report"),a);
      }
      recipients(result);
      $("sendState").textContent=result.canAssign?"":"Only managers with Work permission can assign tasks.";
      $("reviewDialog").showModal();
    } catch(e){tell(e.message);}
  }
  async function saveReview(assign) {
    const ids=[...document.querySelectorAll("#recipients input:checked")].map(c=>Number(c.value));
    const status=$("sendState");
    if(assign){
      if(!ids.length || !$("taskDue").value){status.textContent="Select members and enter a WAT deadline.";return;}
      if(!confirm("Assign this work and notify "+ids.length+" selected member(s)?"))return;
    }
    const button=assign?$("assign"):$("saveDraft");
    button.disabled=true;
    try{
      const result=await request(assign?"assign":"save",{room:reviewRoom,confirmed:assign,recipients:ids,
        due:$("taskDue").value,summary:$("summary").value,exercise:$("exercise").value});
      status.textContent=assign?"Work assigned.":"Draft saved.";
      if(assign) recipients(result);
    }catch(e){status.textContent=e.message;button.disabled=false;}
    finally{if(!assign)button.disabled=false;}
  }
  if(teacher)initHost();else initPad();
  reset();
  return {join,reset,draw,departed,review};
})();
