// Brain Break's shared frame for every game: moves, Hint, Undo, Restart, saving (with "Waiting to sync" until the
// server confirms), the time on screen, and the result. The game module draws the board and knows its rules; the
// server replays the moves to judge. Nothing here ever submits work or joins a project.
(() => {
  const root = document.querySelector("[data-bb-play]");
  if (!root) return;
  const data = JSON.parse(document.getElementById("bb-data").textContent);
  const defn = data.stage;
  const game = window.BrainBreakGames[defn.game];
  const api = root.dataset.api;
  const csrf = root.dataset.csrf;
  const keep = `bb:${defn.id}:v${defn.version}`;
  const $ = (sel) => root.querySelector(sel);
  const board = $("[data-board]"), status = $("[data-sync]"), say = $("[data-say]"), progress = $("[data-progress]");
  const hintBox = $("[data-hint-text]"), coach = $("[data-coach]");
  let moves = data.attempt.moves.slice(), revision = data.attempt.revision, hints = data.attempt.hints;
  let seconds = data.attempt.seconds, hinted = [], solved = false, sending = null, dirty = false, finished = null;

  // A copy on this device, in case the connection drops: it's used only if nothing newer reached the server.
  try {
    const kept = JSON.parse(localStorage.getItem(keep) || "null");
    if (kept && kept.revision === revision && kept.moves.length && JSON.stringify(kept.moves) !== JSON.stringify(moves)) {
      moves = kept.moves; seconds = Math.max(seconds, kept.seconds || 0); dirty = true;
    } else if (kept) localStorage.removeItem(keep);
  } catch (error) { /* private browsing: the server copy is enough */ }

  const state = () => moves.reduce((s, m) => game.apply(defn, s, m), game.start(defn));
  const sync = (text, tone) => { status.textContent = text; status.dataset.tone = tone || ""; };
  const tell = (text, tone) => { say.textContent = text; say.dataset.tone = tone || ""; };
  const remember = () => { try { localStorage.setItem(keep, JSON.stringify({ revision, moves, seconds })); } catch (error) { /* ignore */ } };

  // Time counts only while the game is on screen.
  let shownAt = document.visibilityState === "visible" ? Date.now() : null;
  const clock = () => seconds + (shownAt ? Math.round((Date.now() - shownAt) / 1000) : 0);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden" && shownAt) { seconds = clock(); shownAt = null; save(true); }
    else if (document.visibilityState === "visible" && !shownAt) shownAt = Date.now();
  });

  async function call(op, body) {
    const response = await fetch(api + op + "/", {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
      body: JSON.stringify({ moves, revision, seconds: clock(), ...body }),
    });
    const reply = await response.json().catch(() => ({}));
    return { ok: response.ok, status: response.status, reply };
  }

  function adopt(server) {
    // Another device or tab saved later: carry on from the server's copy, never from a stale one.
    if (!server) return;
    moves = server.moves.slice(); revision = server.revision; hints = server.hints;
    try { localStorage.removeItem(keep); } catch (error) { /* ignore */ }
    draw(); tell("This game moved on in another tab or device, so it now shows the latest saved board.", "info");
  }

  let timer = null;
  function save(now) {
    dirty = true; remember();
    sync(navigator.onLine ? "Waiting to sync" : "Offline. Your moves are kept on this device", "wait");
    clearTimeout(timer);
    timer = setTimeout(flush, now ? 0 : 500);
  }

  async function flush() {
    if (sending || !dirty || finished) return sending;
    if (!navigator.onLine) { sync("Offline. Your moves are kept on this device", "wait"); return null; }
    sending = (async () => {
      try {
        const sent = JSON.stringify(moves);
        const { ok, status: code, reply } = await call("save", {});
        if (ok) {
          revision = reply.revision; dirty = JSON.stringify(moves) !== sent;
          if (!dirty) { try { localStorage.removeItem(keep); } catch (error) { /* ignore */ } sync("Saved", "ok"); }
        } else if (code === 409) adopt(reply.attempt);
        else if (code === 422) { tell(reply.error || "That move isn't allowed.", "bad"); sync("Saved", "ok"); dirty = false; }
        else sync("Waiting to sync", "wait");
      } catch (error) { sync("Waiting to sync", "wait"); }
      finally { sending = null; }
      if (dirty) setTimeout(flush, 1500);
    })();
    return sending;
  }
  window.addEventListener("online", () => { if (dirty) flush(); if (solved && !finished) finish(); });

  function move(index) {
    if (solved) return;
    let next;
    try { next = game.apply(defn, state(), index); } catch (error) { tell(error.message, "bad"); return; }
    moves.push(index); hinted = []; if (coach) coach.hidden = true;
    tell("");
    draw(); sound("turn");
    if (game.won(defn, next)) { solved = true; seconds = clock(); finish(); } else save();
  }

  function draw() {
    const now = state();
    game.render(board, defn, now, { move, hint: hinted, teach: defn.teach && !moves.length ? defn.teach.cell : null });
    const p = game.progress(defn, now);
    progress.textContent = p.text;
    progress.dataset.done = String(p.done === p.of);
    $("[data-moves]").textContent = `${moves.length} move${moves.length === 1 ? "" : "s"}`;
    $("[data-undo]").disabled = !moves.length || solved;
    $("[data-restart]").disabled = !moves.length || solved;
  }

  async function finish() {
    sync("Checking your solution…", "wait");
    if (!navigator.onLine) { sync("Solved! Your stars will be recorded when you're back online", "wait"); remember(); return; }
    await (sending || Promise.resolve());
    try {
      const { ok, status: code, reply } = await call("complete", {});
      if (ok) { finished = reply; try { localStorage.removeItem(keep); } catch (error) { /* ignore */ } sync("Saved", "ok"); sound("win"); showResult(reply); }
      else if (code === 409) { solved = false; adopt(reply.attempt); }
      else if (code === 422) { solved = false; tell(reply.error, "bad"); sync("Saved", "ok"); }
      else { sync("Waiting to sync", "wait"); setTimeout(finish, 2000); }
    } catch (error) { sync("Waiting to sync", "wait"); setTimeout(finish, 2000); }
  }

  $("[data-undo]").addEventListener("click", () => { if (!moves.length || solved) return; moves.pop(); hinted = []; tell("Undone."); draw(); save(); });
  $("[data-restart]").addEventListener("click", async () => {
    if (!moves.length || solved) return;
    moves = []; hinted = []; tell("Back to the start. Your best result is kept."); draw(); save(true);
  });
  $("[data-hint]").addEventListener("click", async () => {
    if (solved) return;
    if (!navigator.onLine) { hintBox.textContent = "Hints need a connection. Try following the gold line from the panel."; hintBox.hidden = false; return; }
    await (sending || Promise.resolve());
    try {
      const { ok, status: code, reply } = await call("hint", {});
      if (ok) {
        revision = reply.revision; hints = reply.hints; dirty = false;
        hinted = reply.hint.cells || []; hintBox.textContent = reply.hint.text; hintBox.hidden = false;
        $("[data-hints]").textContent = `${hints} hint${hints === 1 ? "" : "s"} used`;
        draw();
        const first = board.querySelector(".bb-tile.hinted"); if (first) first.focus();
      } else if (code === 409) adopt(reply.attempt);
    } catch (error) { hintBox.textContent = "Couldn't get a hint just now. Try again in a moment."; hintBox.hidden = false; }
  });
  $("[data-replay-rules]").addEventListener("click", () => { const rules = $("[data-rules]"); rules.hidden = !rules.hidden; });

  // Optional sound, off unless the member turned it on.
  let audio = null;
  function sound(kind) {
    if (root.dataset.sound !== "1") return;
    try {
      audio = audio || new (window.AudioContext || window.webkitAudioContext)();
      const tone = audio.createOscillator(), gain = audio.createGain();
      tone.frequency.value = kind === "win" ? 880 : 420; gain.gain.value = 0.04;
      tone.connect(gain); gain.connect(audio.destination); tone.start(); tone.stop(audio.currentTime + (kind === "win" ? 0.35 : 0.06));
    } catch (error) { /* no sound is fine */ }
  }

  const time = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  function showResult(r) {
    const panel = document.querySelector("[data-result]");
    panel.querySelector("[data-result-title]").textContent = r.lit || "Solved!";
    panel.querySelector("[data-stars]").innerHTML = [1, 2, 3].map((n) => `<span class="bb-star${n <= r.stars ? " on" : ""}" aria-hidden="true">${n <= r.stars ? "★" : "☆"}</span>`).join("");
    panel.querySelector("[data-stars-text]").textContent = `${r.stars} of 3 stars` + (r.best > r.stars ? ` (your best is ${r.best})` : "") + (r.added && !r.first ? `. +${r.added} to your total` : "");
    panel.querySelector("[data-facts]").textContent = `Time ${time(r.seconds)} · ${r.hints} hint${r.hints === 1 ? "" : "s"} · ${r.moves} move${r.moves === 1 ? "" : "s"} (target ${r.target.moves})`;
    const why = [];
    if (r.stars < 2) why.push("Solve it without a hint for a second star.");
    else if (r.stars < 3) why.push(`${r.target.label} for the third star.`);
    panel.querySelector("[data-why]").textContent = why.join(" ");
    panel.querySelector("[data-explain]").textContent = r.explain;
    const next = panel.querySelector("[data-next]");
    if (r.nextUrl) { next.href = r.nextUrl; next.querySelector("span").textContent = r.first ? `Keep playing: ${r.nextTitle}` : `Next: ${r.nextTitle}`; next.hidden = false; }
    else { next.href = r.mapUrl; next.querySelector("span").textContent = "You've mastered this game"; next.hidden = false; }
    panel.querySelector("[data-projects]").href = r.projectsUrl;
    const invite = panel.querySelector("[data-invite]");
    let later = false; try { later = sessionStorage.getItem("bb:later") === "1"; } catch (error) { /* ignore */ }
    if (r.week1 && !later && (r.invite || ["start", "resume", "ready", "revision"].includes(r.week1.state))) {
      invite.hidden = false; invite.classList.toggle("compact", !r.first);
      invite.querySelector("[data-question]").textContent = r.question;
      invite.querySelector("[data-week1-title]").textContent = r.week1.title;
      invite.querySelector("[data-week1-detail]").textContent = r.week1.detail;
      const go = invite.querySelector("[data-week1-go]"); go.href = r.week1.url; go.querySelector("span").textContent = r.week1.label;
    }
    panel.hidden = false; panel.focus();
  }
  const later = document.querySelector("[data-later]");
  if (later) later.addEventListener("click", () => { try { sessionStorage.setItem("bb:later", "1"); } catch (error) { /* ignore */ } document.querySelector("[data-invite]").hidden = true; });

  if (data.attempt.solved) { solved = true; }
  draw();
  $("[data-hints]").textContent = `${hints} hint${hints === 1 ? "" : "s"} used`;
  if (dirty) save(true); else sync("Saved", "ok");
  if (coach && defn.teach && !moves.length) coach.hidden = false;
  if (solved) finish();
})();
