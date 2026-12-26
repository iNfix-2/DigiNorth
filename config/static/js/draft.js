// Private drafts: save a moment after typing stops, say plainly whether it worked, and never claim a save that failed.
(() => {
  const form = document.querySelector("[data-draft]");
  if (!form) return;
  const status = document.querySelector("[data-draft-status]");
  const retry = form.querySelector("[data-draft-retry]");
  const retryButton = form.querySelector("[data-draft-retry-button]");
  const memory = "draft:" + form.dataset.url;
  let timer = null, dirty = false, busy = false, again = false;

  const say = (text) => { if (status) status.textContent = text; };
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
