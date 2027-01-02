// Private drafts: save a moment after typing stops, say plainly whether it worked, and never claim a save that failed.
(() => {
  const form = document.querySelector("[data-draft]");
  if (!form) return;
  const status = document.querySelector("[data-draft-status]");
  const retry = form.querySelector("[data-draft-retry]");
  const retryButton = form.querySelector("[data-draft-retry-button]");
  const memory = "draft:" + form.dataset.url;
  let timer = null, dirty = false, busy = false, again = false;

  const say = (text) => {
    if (!status) return;
    status.textContent = text;
    // A small tick that pops in on each save (member.css, illustrations switch). Cleared first so it replays.
    status.dataset.state = "";
    if (text.startsWith("Saved at")) { void status.offsetWidth; status.dataset.state = "saved"; }
  };
  const version = () => form.querySelector("[data-draft-version]").value;
  const setVersion = (value) => document.querySelectorAll("[data-draft-version]").forEach((input) => { input.value = value; });
  const fields = () => Array.from(form.querySelectorAll("textarea, input[type=text], input[type=url], input[type=checkbox]"));
  const snapshot = () => Object.fromEntries(fields().map((el) => [el.name, el.type === "checkbox" ? el.checked : el.value]));

  // A copy kept only in this browser tab, in case the connection drops. It goes once the server has the words.
  try {
    const kept = JSON.parse(sessionStorage.getItem(memory) || "null");
    if (kept && kept.version === version()) {
      fields().forEach((el) => {
        if (!(el.name in kept.data)) return;
        if (el.type === "checkbox") el.checked = kept.data[el.name]; else el.value = kept.data[el.name];
      });
      dirty = true;
      say("Restored words that hadn't saved yet");
      schedule(600);
    } else if (kept) {
      sessionStorage.removeItem(memory);
    }
  } catch (error) { /* private browsing: just save to the server */ }

  function remember() {
    try { sessionStorage.setItem(memory, JSON.stringify({ version: version(), data: snapshot() })); } catch (error) { /* ignore */ }
  }

  function schedule(wait) {
    clearTimeout(timer);
    timer = setTimeout(save, wait);
  }

  async function save() {
    if (!dirty) return;
    if (busy) { again = true; return; }
    if (!navigator.onLine) { failed(); return; }
    busy = true;
    say("Saving…");
    const body = new FormData(form);
    body.set("go", "save");
    try {
      const response = await fetch(form.dataset.url, {
        method: "POST", body, credentials: "same-origin",
        headers: { "X-Draft-Autosave": "1", "X-CSRFToken": body.get("csrfmiddlewaretoken") },
      });
      const data = await response.json().catch(() => ({}));
      if (response.ok && data.ok) {
        setVersion(data.version);
        dirty = false;
        if (retry) retry.hidden = true;
        say("Saved at " + data.saved);
        try { sessionStorage.removeItem(memory); } catch (error) { /* ignore */ }
        const count = document.querySelector(".draft-count");
        if (count && data.total) count.firstChild.textContent = `${data.done} of ${data.total} section${data.total === 1 ? "" : "s"} drafted`;
      } else if (response.status === 409 && data.conflict) {
        say("Saved on another device. Choose a version.");
        form.submit(); // The page that follows shows both versions side by side.
      } else {
        failed();
      }
    } catch (error) {
      failed();
    } finally {
      busy = false;
      if (again) { again = false; schedule(300); }
    }
  }

  function failed() {
    say("Couldn't save. Retry");
    if (retry) retry.hidden = false;
  }

  // Week 1 help: a starter tap puts the first words of a sentence in its box, for the member to finish. Their own words
  // are never replaced: a box changes only when it is empty or still holds just another starter.
  const taps = Array.from(form.querySelectorAll("[data-fill]"));
  const bare = new Set(taps.map((tap) => tap.dataset.text.trim()));
  taps.forEach((tap) => tap.addEventListener("click", () => {
    const box = Array.from(form.elements).find((el) => el.name === tap.dataset.fill && el.type !== "hidden");
    if (!box) return;
    const now = box.value.trim();
    if (!now || bare.has(now)) {
      box.value = tap.dataset.text;
      box.dispatchEvent(new Event("input", { bubbles: true }));
    }
    // A Brain Break suggestion for part 1 also picks its area, as if the member had tapped it.
    if (tap.dataset.area) {
      const radio = Array.from(form.querySelectorAll("fieldset.m-chips input[type=radio]")).find((r) => r.value === tap.dataset.area);
      if (radio && !radio.checked) { radio.checked = true; radio.dispatchEvent(new Event("change", { bubbles: true })); }
    }
    markExamples();
    box.focus();
    box.setSelectionRange(box.value.length, box.value.length);
  }));
  // Week 1 examples (switch first_pick): the example now in the box shows as chosen.
  const examples = taps.filter((tap) => "example" in tap.dataset);
  function markExamples() {
    examples.forEach((tap) => {
      const box = Array.from(form.elements).find((el) => el.name === tap.dataset.fill && el.type !== "hidden");
      tap.setAttribute("aria-pressed", String(Boolean(box) && box.value.trim() === tap.dataset.text.trim()));
    });
  }
  if (examples.length) { form.addEventListener("input", markExamples); markExamples(); }
  // The starts for "Who faces the problem?" follow the area tapped; with no row for that area, the general row shows.
  form.querySelectorAll("fieldset.m-chips input[type=radio]").forEach((radio) => radio.addEventListener("change", () => {
    const rows = Array.from(form.querySelectorAll('[data-starters="who"]'));
    const own = rows.some((row) => row.dataset.area === radio.value);
    rows.forEach((row) => { row.hidden = own ? row.dataset.area !== radio.value : Boolean(row.dataset.area); });
    form.querySelectorAll("[data-examples]").forEach((group) => { group.hidden = group.dataset.area !== radio.value; });
  }));

  form.addEventListener("input", () => { dirty = true; remember(); say("Not saved yet"); schedule(1500); });
  form.addEventListener("change", () => { dirty = true; remember(); schedule(800); });
  form.addEventListener("submit", () => { dirty = false; clearTimeout(timer); });
  if (retryButton) retryButton.addEventListener("click", () => { dirty = true; save(); });
  window.addEventListener("online", () => { if (dirty) save(); });
  window.addEventListener("beforeunload", (event) => { if (dirty) { event.preventDefault(); event.returnValue = ""; } });
  // Signing out clears this tab's copy, so the next person on a shared phone never sees it.
  document.querySelectorAll("form[action*='logout']").forEach((logout) => logout.addEventListener("submit", () => {
    try { Object.keys(sessionStorage).filter((key) => key.startsWith("draft:")).forEach((key) => sessionStorage.removeItem(key)); } catch (error) { /* ignore */ }
  }));
})();
