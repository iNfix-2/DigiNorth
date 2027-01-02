"use strict";
const $ = (id) => document.getElementById(id);
const demo = document.body.dataset.api === "";
const host = () => document.body.dataset.mode === "host";
const feed = $("feed"),
  ctx = feed.getContext("2d");
const board = document.createElement("canvas");
board.width = feed.width;
board.height = feed.height;
const pen = board.getContext("2d"),
  player = document.createElement("video");
player.muted = true;
player.playsInline = true;
let mode = "code",
  code = $("source").value,
  output = "Class average 86",
  historyStack = [],
  drawing = false;
let room,
  roomID,
  started,
  recording,
  mic,
  capture,
  mixer,
  voice,
  soundOn = false,
  busy = false;
const tell = (message) => {
  $("alert").textContent = message;
  $("alert").hidden = !message;
};
function state(label, active = false) {
  $("state").textContent = label;
  $("state").classList.toggle("active", active);
}
function download(blob, filename) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
}
function paint() {
  if (mode === "board") {
    ctx.drawImage(board, 0, 0);
    return;
  }
  if (mode !== "code") {
    const w = player.videoWidth,
      h = player.videoHeight;
    if (!w || !h) return;
    const scale = Math.min(1280 / w, 720 / h);
    ctx.fillStyle = "#090e18";
    ctx.fillRect(0, 0, 1280, 720);
    ctx.drawImage(
      player,
      (1280 - w * scale) / 2,
      (720 - h * scale) / 2,
      w * scale,
      h * scale,
    );
    return;
  }
  ctx.fillStyle = "#111a2b";
  ctx.fillRect(0, 0, 1280, 720);
  const text = (str, x, y, color, font = "30px monospace") => {
    ctx.font = font;
    ctx.fillStyle = color;
    ctx.fillText(str, x, y);
  };
  ctx.fillStyle = "#fedf66";
  ctx.fillRect(42, 29, 35, 35);
  text("JS", 50, 56, "#101a29", "bold 20px sans-serif");
  text("lesson.js", 94, 56, "#ecf1ff", "bold 27px monospace");
  text("JavaScript", 1050, 56, "#97accd", "24px monospace");
  ctx.fillStyle = "#2b364c";
  ctx.fillRect(0, 88, 1280, 2);
  code.split("\n").forEach((line, i) => {
    let x = 108,
      y = 140 + i * 37;
    text(String(i + 1).padStart(2), 30, y, "#7486a2", "26px monospace");
    for (const word of line.split(
      /(\/\/.*|"[^"]*"|'[^']*'|\b(?:const|let|var|function|return|if|else|for|while|true|false)\b|\b\d+\b|\b\w+(?=\())/g,
    )) {
      const colour = word.startsWith("//")
        ? "#8da1bf"
        : /^["']/.test(word)
          ? "#80e3bb"
          : /^\d/.test(word)
            ? "#ffbd7c"
            : /^(const|let|var|function|return|if|else|for|while|true|false)$/.test(
                  word,
                )
              ? "#c3a2ff"
              : /^\w+$/.test(word)
                ? "#76caff"
                : "#e6edfc";
      text(word, x, y, colour);
      x += ctx.measureText(word).width;
    }
  });
  ctx.fillStyle = "#0b1220";
  ctx.fillRect(0, 549, 1280, 171);
  text("›_   OUTPUT", 42, 592, "#80e3bb", "bold 23px monospace");
  output
    .split("\n")
    .slice(-3)
    .forEach((line, i) =>
      text(line.slice(0, 62), 45, 631 + i * 34, "#f1f4ff", "28px monospace"),
    );
}
function resetBoard() {
  pen.fillStyle = "white";
  pen.fillRect(0, 0, 1280, 720);
  pen.fillStyle = "#dbe4f0";
  for (let x = 20; x < 1280; x += 32)
    for (let y = 20; y < 720; y += 32) pen.fillRect(x, y, 3, 3);
}
function remember() {
  if (historyStack.length >= 10) historyStack.shift();
  historyStack.push(pen.getImageData(0, 0, 1280, 720));
}
function stroke(e) {
  const r = feed.getBoundingClientRect();
  return [
    ((e.clientX - r.left) * 1280) / r.width,
    ((e.clientY - r.top) * 720) / r.height,
  ];
}
feed.onpointerdown = (e) => {
  if (mode !== "board" || !host() || drawing) return;
  remember();
  drawing = true;
  feed.setPointerCapture(e.pointerId);
  pen.lineWidth = +$("size").value;
  pen.strokeStyle = $("ink").value;
  pen.lineCap = pen.lineJoin = "round";
  pen.beginPath();
  pen.moveTo(...stroke(e));
  pen.lineTo(...stroke(e));
  pen.stroke();
  paint();
};
feed.onpointermove = (e) => {
  if (drawing && feed.hasPointerCapture(e.pointerId)) {
    pen.lineTo(...stroke(e));
    pen.stroke();
    paint();
  }
};
feed.onlostpointercapture = () => (drawing = false);
$("undo").onclick = () => {
  if (historyStack.length) {
    pen.putImageData(historyStack.pop(), 0, 0);
    paint();
  }
};
$("clear").onclick = () => {
  remember();
  resetBoard();
  paint();
};
$("save").onclick = $("snap").onclick = () =>
  feed.toBlob((blob) => download(blob, "DigiNorth-" + mode + ".png"));
$("edit").onclick = () => {
  $("source").value = code;
  $("editor").showModal();
};
$("cancel").onclick = () => $("editor").close();
$("source").oninput = () => $("source").setCustomValidity("");
$("apply").onclick = () => {
  const field = $("source"),
    lines = field.value.split("\n");
  if (lines.length > 11 || lines.some((l) => l.length > 54)) {
    field.setCustomValidity("Use at most 11 lines and 54 characters per line.");
    field.reportValidity();
    return;
  }
  code = field.value;
  output = "Press Run to see the result.";
  paint();
  $("editor").close();
};
// Run short instructor examples outside the page origin and outside the UI thread.
$("run").onclick = () => {
  const frame = document.createElement("iframe");
  frame.hidden = true;
  frame.setAttribute("sandbox", "allow-scripts");
  const worker =
    'const log=[];console.log=(...args)=>{if(log.length<30)log.push(args.join(" ").slice(0,200))};try{\n' +
    code +
    '\n;postMessage(log.join("\\n")||"Done")}catch(e){postMessage(String(e))}';
  frame.srcdoc = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; worker-src blob:"><script nonce="${document.body.dataset.runnerNonce}">
 onmessage=e=>{const w=new Worker(URL.createObjectURL(new Blob([e.data],{type:"text/javascript"})));
 w.onmessage=m=>parent.postMessage(String(m.data).slice(0,1000),"*");
 w.onerror=err=>parent.postMessage(err.message||"Check your syntax","*")}</script>`;
  const original = code;
  function finish(msg) {
    clearTimeout(timer);
    window.removeEventListener("message", receive);
    frame.remove();
    $("run").disabled = false;
    if (code === original) {
      output = msg;
      paint();
    }
  }
  function receive(e) {
    if (e.source === frame.contentWindow && typeof e.data === "string")
      finish(e.data);
  }
  const timer = setTimeout(() => finish("Stopped after 2 seconds"), 2000);
  $("run").disabled = true;
  window.addEventListener("message", receive);
  frame.onload = () => frame.contentWindow.postMessage(worker, "*");
  document.body.append(frame);
};
function stopTracks(stream) {
  stream?.getTracks().forEach((t) => t.stop());
}
async function source(next) {
  tell("");
  let stream;
  try {
    if (next === "screen")
      stream = await navigator.mediaDevices.getDisplayMedia({
        video: true,
        audio: false,
      });
    if (next === "camera")
      stream = await navigator.mediaDevices.getUserMedia({
        video: true,
        audio: false,
      });
  } catch {
    tell(
      "Sharing cancelled or unavailable. Check browser permissions and HTTPS.",
    );
    return;
  }
  stopTracks(player.srcObject);
  player.srcObject = stream || null;
  mode = next;
  if (stream) {
    stream.getVideoTracks()[0].onended = () => source("code");
    player
      .play()
      .catch(() => tell("Could not start video. Try sharing again."));
  }
  document
    .querySelectorAll("[data-source]")
    .forEach((b) => b.classList.toggle("selected", b.dataset.source === mode));
  $("boardTools").hidden = mode !== "board";
  $("codeTools").hidden = mode !== "code";
  $("mediaTools").hidden = !stream;
  feed.classList.toggle("drawing", mode === "board");
  paint();
}
document
  .querySelectorAll("[data-source]")
  .forEach((b) => (b.onclick = () => source(b.dataset.source)));
$("stopSource").onclick = () => source("code");
// Keep a static slide available to late joiners without rendering it 24 times a second.
setInterval(() => {
  if (player.srcObject) paint();
}, 1000 / 24);
setInterval(() => {
  if (!player.srcObject && (started || recording)) paint();
}, 1000);
$("expand").onclick = $("full").onclick = async () => {
  try {
    if ($("picture").requestFullscreen) await $("picture").requestFullscreen();
    else $("remote").webkitEnterFullscreen();
  } catch {
    tell("Fullscreen unavailable on this device.");
  }
};
function toggle(id, on) {
  $(id).classList.toggle("on", on);
  $(id).querySelector("b").textContent = on ? "On" : "Off";
}
async function media() {
  if (!mixer) {
    mixer = new AudioContext();
    voice = mixer.createMediaStreamDestination();
  }
  if (mixer.state !== "running") await mixer.resume();
  if (!capture) {
    capture = feed.captureStream(24);
    capture.addTrack(voice.stream.getAudioTracks()[0]);
  }
  return capture;
}
function mute() {
  stopTracks(mic);
  mic = null;
  toggle("mic", false);
}
$("mic").onclick = async () => {
  if (mic) return mute();
  $("mic").disabled = true;
  try {
    await media();
    mic = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true },
    });
    mixer.createMediaStreamSource(mic).connect(voice);
    mic.getAudioTracks()[0].onended = mute;
    toggle("mic", true);
    tell("");
  } catch {
    mute();
    tell("Allow microphone access in your browser to share audio.");
  } finally {
    $("mic").disabled = false;
  }
};
function stopRecord() {
  if (recording) {
    recording.stop();
    recording = null;
    toggle("record", false);
  }
}
$("record").onclick = async () => {
  if (recording) return stopRecord();
  try {
    const stream = await media(),
      chunks = [],
      rec = new MediaRecorder(stream);
    rec.ondataavailable = (e) => {
      if (e.data.size) chunks.push(e.data);
    };
    rec.onstop = () => {
      const a = $("download");
      if (a.href) URL.revokeObjectURL(a.href);
      a.href = URL.createObjectURL(new Blob(chunks, { type: rec.mimeType }));
      a.download =
        "DigiNorth-" +
        Date.now() +
        (rec.mimeType.includes("mp4") ? ".mp4" : ".webm");
      a.hidden = false;
      $("hint").textContent =
        "Save this file before recording again or leaving.";
    };
    rec.start(1000);
    recording = rec;
    toggle("record", true);
    $("hint").textContent =
      "Recording this lesson locally. Stop to save the file.";
  } catch {
    tell("Recording requires a browser with canvas capture and MediaRecorder.");
  }
};
async function access(action, room = "", title = "") {
  const r = await fetch(document.body.dataset.api, {
    method: "POST",
    headers: {
      "X-CSRFToken": document.querySelector("[name=csrfmiddlewaretoken]").value,
    },
    body: new URLSearchParams({ action, room, title }),
    signal: AbortSignal.timeout(10000),
  });
  if (r.redirected || r.status === 403)
    throw Error("Check your sign-in and selected workspace.");
  if (!r.ok)
    throw Error(
      r.status === 404
        ? "Session unavailable. Refresh the list."
        : "Live service unavailable. Try again.",
    );
  return r.json();
}
function elapsed() {
  const s = started ? Math.floor((Date.now() - started) / 1000) : 0;
  $("time").textContent = [Math.floor(s / 60), s % 60]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
}
setInterval(elapsed, 1000);
// A safety net for a viewer whose instructor has stopped publishing without LiveKit saying so. While the instructor is
// here with a picture or sound, LiveKit is the authority and the site is not asked at all. Otherwise the site is asked
// every 20 seconds: at most 45 times in its 15-minute window, under its "check" limit (test_streaming checks this).
const CHECK_EVERY = 20000;
function instructorHere() {
  return [...room.remoteParticipants.values()].some(
    (p) => p.identity.startsWith("teacher-") && p.trackPublications.size > 0,
  );
}
setInterval(async () => {
  if (host() || !room || !roomID || document.hidden || instructorHere()) return;
  const current = room;
  try {
    const result = await access("check", roomID);
    if (!result.active && room === current) {
      leave();
      tell("The instructor has ended this session.");
    }
  } catch {
    // Keep an existing WebRTC connection alive through brief control API outages.
  }
}, CHECK_EVERY);
function views() {
  const n = demo ? (started ? 18 : 0) : room?.remoteParticipants.size || 0;
  $("count").textContent = n + (n === 1 ? " viewer" : " viewers");
}
const goLabel = $("go").innerHTML;
function layout() {
  const teacher = host(),
    watching = teacher ? !!started : !!room;
  $("heading").textContent = teacher
    ? "Live studio"
    : watching
      ? $("title").value
      : "Live sessions";
  $("workspace").hidden = !teacher && !watching;
  $("lobby").hidden = teacher || watching;
  $("go").hidden = !teacher;
  $("title").disabled = !!started;
  $("go").className = started ? "danger" : "primary";
  $("go").innerHTML = started ? "End session" : goLabel;
  $("teacher").classList.toggle("selected", teacher);
  $("student").classList.toggle("selected", !teacher);
  $("remote").hidden = teacher || demo;
  feed.hidden = !$("remote").hidden;
  $("sound").hidden = demo;
  state(watching ? "Live" : teacher ? "Preview" : "Member", watching);
  views();
  elapsed();
}
let audio;
async function playSound() {
  if (!audio) return;
  try {
    await room.startAudio();
    await audio.play();
    soundOn = true;
  } catch {
    soundOn = false;
  }
  $("sound").textContent = soundOn ? "Mute audio" : "Enable audio";
}
$("sound").onclick = () => {
  if (soundOn) {
    audio.pause();
    soundOn = false;
    $("sound").textContent = "Enable audio";
  } else playSound();
};
async function connect(ticket, teacher) {
  if (!window.LivekitClient)
    throw Error(
      "Media client unavailable. Reload or contact DigiNorth support.",
    );
  const { Room, RoomEvent: E } = window.LivekitClient;
  const current = new Room({
    disconnectOnPageLeave: true,
    stopLocalTrackOnUnpublish: false,
  });
  room = current;
  roomID = ticket.room;
  current
    .on(E.ParticipantConnected, views)
    .on(E.ParticipantDisconnected, views)
    .on(E.Reconnecting, () => state("Reconnecting…"))
    .on(E.Reconnected, () => state("Live", true))
    .on(E.Disconnected, () => {
      if (room === current) {
        reset();
        tell(
          "Session disconnected. Check your connection or return to the session list.",
        );
      }
    })
    .on(E.TrackSubscribed, (track, publication, p) => {
      if (teacher || !p.identity.startsWith("teacher-")) return;
      if (track.kind === "video") {
        track.attach($("remote"));
        $("remote")
          .play()
          .catch(() => tell("Tap the video to start playback."));
      }
      if (track.kind === "audio") {
        audio = track.attach();
        playSound();
      }
    })
    .on(E.TrackUnsubscribed, (track) => track.detach())
    .on(E.ParticipantDisconnected, (p) => {
      if (!teacher && p.identity.startsWith("teacher-")) {
        leave();
        tell("The instructor has left.");
      }
    });
  await current.connect(ticket.url, ticket.token);
  if (teacher) {
    const stream = await media();
    await Promise.all(
      stream.getTracks().map((t) =>
        current.localParticipant.publishTrack(t, {
          source:
            t.kind === "video"
              ? LivekitClient.Track.Source.ScreenShare
              : LivekitClient.Track.Source.Microphone,
          simulcast: false,
          screenShareEncoding: { maxBitrate: 2400000, maxFramerate: 24 },
        }),
      ),
    );
  }
}
$("remote").onclick = () => $("remote").play();
function reset() {
  room = null;
  roomID = null;
  if (host()) {
    started = null;
    stopRecord();
    mute();
    source("code");
    stopTracks(capture);
    capture = null;
    mixer?.close();
    mixer = null;
    if ($("download").hidden)
      $("hint").textContent = "Preview only. Turn on your mic to share audio.";
  }
  if (audio) audio.pause();
  audio = null;
  soundOn = false;
  $("remote").srcObject = null;
  layout();
}
function leave() {
  const previous = room;
  reset();
  previous?.disconnect?.();
  if (!host()) list();
}
async function task(fn) {
  if (busy) return;
  busy = true;
  tell("");
  $("go").disabled = true;
  try {
    await fn();
  } catch (e) {
    leave();
    tell(e.message || "Connection failed. Please retry.");
  } finally {
    busy = false;
    $("go").disabled = false;
  }
}
$("go").onclick = () => {
  if (started) return $("confirmEnd").showModal();
  const title = $("title").value.trim();
  if (!title) return tell("Add a session title first.");
  task(async () => {
    state("Connecting…");
    if (!demo) {
      await media();
      await connect(await access("start", "", title), true);
    }
    started = Date.now();
    layout();
    $("hint").textContent = mic
      ? "Your microphone is on."
      : "You are live with the microphone off.";
  });
};
$("stay").onclick = () => $("confirmEnd").close();
$("end").onclick = () => {
  $("confirmEnd").close();
  task(async () => {
    const id = roomID;
    if (!demo) {
      try {
        await access("end", id);
      } catch {
        leave();
        tell("Broadcast stopped locally. Could not confirm room closure.");
        return;
      }
    }
    leave();
    tell("");
  });
};
$("leave").onclick = leave;
async function list() {
  $("refresh").disabled = true;
  $("sessions").textContent = "Looking for sessions…";
  try {
    const sessions = demo
      ? [{ title: $("title").value, id: "demo" }]
      : (await access("list")).sessions;
    $("sessions").textContent = sessions.length
      ? ""
      : "No live sessions in this workspace. Refresh when your instructor starts.";
    for (const session of sessions) {
      const row = document.createElement("div"),
        name = document.createElement("b"),
        join = document.createElement("button");
      row.className = "row";
      name.className = "grow";
      name.textContent = session.title;
      join.className = "primary";
      join.textContent = "Join live";
      join.onclick = () =>
        task(async () => {
          state("Joining…");
          $("title").value = session.title;
          if (demo) room = {};
          else await connect(await access("join", session.id), false);
          layout();
        });
      row.append(name, join);
      $("sessions").append(row);
    }
  } catch (e) {
    $("sessions").textContent = e.message;
  } finally {
    $("refresh").disabled = false;
  }
}
$("refresh").onclick = () => {
  tell("");
  list();
};
$("saveNotes").onclick = () =>
  download(
    new Blob([$("notes").value], { type: "text/plain" }),
    "DigiNorth-notes.txt",
  );
if (demo) {
  $("switch").hidden = $("demo").hidden = false;
  $("back").hidden = true;
  $("teacher").onclick = () => {
    room = null;
    document.body.dataset.mode = "host";
    layout();
    tell("");
  };
  $("student").onclick = () => {
    document.body.dataset.mode = "member";
    room = null;
    layout();
    list();
    tell("");
  };
}
window.addEventListener("beforeunload", (e) => {
  if (started || recording) {
    e.preventDefault();
    e.returnValue = "";
  }
});
window.addEventListener("pagehide", () => {
  stopTracks(mic);
  stopTracks(player.srcObject);
  stopTracks(capture);
});
$("initials").textContent = $("name")
  .textContent.split(" ")
  .slice(0, 2)
  .map((w) => w[0])
  .join("");
resetBoard();
paint();
layout();
if (!host()) list();
