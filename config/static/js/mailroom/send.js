// DigiNorth Mail: checking, previewing, testing, scheduling and sending.
// What the sender reviews is what goes out: the server compares the review's fingerprint before anything is queued,
// and pressing Send twice queues the message once.
(() => {
  "use strict";
  const {h, esc, icon, api, toast, dialog, plural, when, config} = DN;
  let busy = false;
  const REASONS = {
    groups: "Each person gets their own copy, because you chose a group. Nobody sees anyone else’s address.",
    personal: "Each person gets their own copy, because it has details that are different for each person.",
    size: "Each person gets their own copy, because it goes to more than 50 people.",
    "": "Each person gets their own copy and sees only their own address.",
  };

  const blocked = (r) => !!(r.problems.length || r.issues.length || r.invalid.length);

  async function ready(c) {
    if (c.uploads) throw new DN.Problem("Wait for the files to finish uploading.");
    if (c.files.some((f) => f.error)) throw new DN.Problem("A file could not be uploaded. Remove it or try it again.");
    return c.flush();
  }

  // datetime-local wants the computer's own time, written without a zone.
  const local = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  function soon(kind) {
    const d = new Date();
    if (kind === "hour") { d.setMinutes(0, 0, 0); d.setHours(d.getHours() + 2); }
    if (kind === "tomorrow") { d.setDate(d.getDate() + 1); d.setHours(8, 0, 0, 0); }
    if (kind === "monday") { d.setDate(d.getDate() + (((8 - d.getDay()) % 7) || 7)); d.setHours(9, 0, 0, 0); }
    return d;
  }

  // The Send button. A normal conversation goes straight away; anything bigger is checked with the sender first.
  async function send(c) {
    if (busy) return;
    busy = true;
    const button = document.querySelector(".mr-send");
    if (button) { button.disabled = true; button.classList.add("is-busy"); }
    let report = null;
    try {
      const id = await ready(c);
      report = await api(`/dashboard/mail/api/draft/${id}/review/`, {body: {}});
      if (!report.total) {
        toast("Add at least one recipient.", {tone: "bad"});
        document.querySelector("#mr-to-to")?.focus();
        return;
      }
      if (report.mode === "conversation" && !blocked(report) && !report.needs_confirm && report.total <= 10) {
        const result = await api(`/dashboard/mail/api/draft/${id}/send/`, {body: {fingerprint: report.fingerprint}});
        report = null;
        c.sent(result);
      }
    } catch (error) {
      report = error.data?.review || null;
      if (!report) toast(error.message, {tone: "bad"});
    } finally {
      busy = false;
      if (button) { button.disabled = false; button.classList.remove("is-busy"); }
    }
    if (report) open(c, {report});
  }

  async function test(c, email = "", button = null) {
    if (!config.sending) { toast("Mail sending is not set up on this server, so no test was sent.", {tone: "bad"}); return; }
    if (button) button.disabled = true;
    try {
      const id = await ready(c);
      const result = await api(`/dashboard/mail/api/draft/${id}/test/`, {body: {email}});
      toast(result.done);
    } catch (error) {
      toast(error.message, {tone: "bad"});
    } finally {
      if (button) button.disabled = false;
    }
  }

  // Check and send: who gets it, anything to fix, a preview as any one person, and when it goes.
  async function open(c, {mode = "review", device = "desktop", report = null} = {}) {
    let id;
    try { id = await ready(c); } catch (error) { toast(error.message, {tone: "bad"}); return; }
    const state = {report, email: "", device, scheduling: mode === "schedule", when: local(soon("tomorrow")), confirmed: false, sending: false, seq: 0, people: []};
    const summary = h("div", {class: "mr-review-summary", "aria-live": "polite"});
    const notice = h("p", {class: "mr-form-error", role: "alert", hidden: true});
    const frame = h("iframe", {class: "mr-preview-frame", sandbox: "allow-popups allow-popups-to-escape-sandbox", title: "The email as this person will see it", referrerpolicy: "no-referrer"});
    const headLines = h("dl", {class: "mr-preview-head"});
    const who = h("select", {class: "mr-preview-who", "aria-label": "Preview the email as"});
    const position = h("span", {class: "mr-preview-position"});
    const missing = h("p", {class: "mr-preview-missing", hidden: true});
    const stage = h("div", {class: "mr-preview-stage"}, frame);
    const step = (delta) => {
      const people = state.people;
      const index = people.findIndex((p) => p.email === state.email);
      const next = people[(index + delta + people.length) % people.length];
      if (next) { state.email = next.email; loadPreview(); }
    };
    const back = h("button", {type: "button", class: "mr-icon-button", "aria-label": "Previous person", html: icon("chevron-left"), onclick: () => step(-1)});
    const forward = h("button", {type: "button", class: "mr-icon-button", "aria-label": "Next person", html: icon("chevron-right"), onclick: () => step(1)});
    who.addEventListener("change", () => { state.email = who.value; loadPreview(); });
    who.hidden = back.hidden = forward.hidden = true;
    const devices = h("div", {class: "mr-mode-switch", role: "radiogroup", "aria-label": "Preview on"},
      ...[["desktop", "Computer", "monitor"], ["mobile", "Phone", "smartphone"]].map(([value, label, name]) => h("button", {type: "button", role: "radio", "aria-checked": String(state.device === value),
        html: `${icon(name)}<span>${label}</span>`, onclick: (event) => {
          state.device = value;
          devices.querySelectorAll("button").forEach((b) => b.setAttribute("aria-checked", String(b === event.currentTarget)));
          stage.classList.toggle("is-mobile", value === "mobile");
        }})));
    stage.classList.toggle("is-mobile", state.device === "mobile");
    const previewPanel = h("section", {class: "mr-review-preview", "aria-label": "Preview"},
      h("div", {class: "mr-preview-bar"}, h("div", {class: "mr-preview-people"}, back, who, forward, position), devices),
      headLines, missing, stage);
    let sendButton = null, testButton = null, finish = () => {};

    function say(text, bad = true) {
      notice.hidden = !text;
      notice.textContent = text || "";
      notice.classList.toggle("is-good", !bad);
    }

    async function refresh(message = "") {
      summary.classList.add("is-busy");
      try {
        await c.flush();
        state.report = await api(`/dashboard/mail/api/draft/${id}/review/`, {body: {}});
        drawSummary();
        loadPreview();
        if (message) say(message, false);
      } catch (error) {
        say(error.message);
      } finally {
        summary.classList.remove("is-busy");
      }
    }

    function label() {
      const r = state.report;
      if (!r || !sendButton) return;
      const count = r.mode === "individual" ? ` ${plural(r.emails, "email")}` : "";
      sendButton.querySelector("span:last-child").textContent = state.sending ? (state.scheduling ? "Scheduling…" : "Sending…") : `${state.scheduling ? "Schedule" : "Send"}${count}`;
      sendButton.disabled = state.sending || blocked(r) || !r.total;
    }

    function drawSummary() {
      const r = state.report;
      if (!r) { summary.replaceChildren(h("p", {class: "mr-loading", html: `${icon("loader")}<span>Checking…</span>`})); return; }
      const parts = [];
      parts.push(h("div", {class: "mr-review-headline"},
        h("strong", {text: r.mode === "individual" ? `${plural(r.emails, "private email")} to ${plural(r.total, "person", "people")}` : `One email to ${plural(r.total, "person", "people")}`}),
        h("p", {text: r.mode === "individual" ? REASONS[r.reason] || REASONS[""] : "Everyone sees who is in To and Cc. People in Bcc stay hidden."})));
      const groups = r.groups.filter((g) => g.kind === "group");
      if (groups.length) {
        parts.push(h("ul", {class: "mr-review-groups"}, ...groups.map((g) => h("li", {html: `${icon("users-round")}<span><strong>${esc(g.label)}</strong>${g.detail ? `<small>${esc(g.detail)}</small>` : ""}</span><b class="mr-count-pill">${g.count}</b>`}))));
      }
      const facts = [r.duplicates && `${plural(r.duplicates, "duplicate")} counted once`, r.excluded && `${r.excluded} left out by you`].filter(Boolean);
      if (facts.length) parts.push(h("p", {class: "mr-hint", text: `${facts.join(" · ")}.`}));
      const fixes = [];
      for (const problem of r.problems) fixes.push(h("li", {class: "mr-fix"}, h("span", {html: `${icon("circle-alert")}<span>${esc(problem)}</span>`})));
      if (r.invalid.length) {
        fixes.push(h("li", {class: "mr-fix"}, h("span", {html: `${icon("circle-alert")}<span>${esc(plural(r.invalid.length, "address is", "addresses are"))} not valid: ${esc(r.invalid.join(", "))}</span>`}),
          h("button", {type: "button", class: "button quiet small", text: r.invalid.length === 1 ? "Remove it" : "Remove them", onclick: () => { c.removeAddresses(r.invalid); refresh("Removed. Everything else is unchanged."); }})));
      }
      for (const issue of r.issues) {
        const names = issue.people.filter((p) => p.email).map((p) => p.name || p.email);
        const fallback = h("input", {type: "text", placeholder: "Use this instead", "aria-label": `Use this instead of ${issue.label}`, value: c.compose.fallbacks[issue.field] || ""});
        const words = issue.problem === "ambiguous"
          ? `${issue.label}: ${plural(issue.count, "person has", "people have")} more than one, so DigiNorth cannot tell which to use.`
          : `${issue.label} is missing for ${r.mode === "individual" ? plural(issue.count, "person", "people") : "this message"}.`;
        const category = DN.fields[issue.field]?.category;
        const pickable = config.fields.find((g) => g.category === category)?.pickable;
        fixes.push(h("li", {class: "mr-fix"},
          h("span", {html: `${icon("circle-alert")}<span>${esc(words)}${names.length ? `<small>${esc(names.slice(0, 6).join(", "))}${names.length > 6 ? ` and ${names.length - 6} more` : ""}</small>` : ""}</span>`}),
          h("div", {class: "mr-fix-actions"},
            r.mode === "individual" && names.length ? h("button", {type: "button", class: "button quiet small", text: `Leave ${issue.count === 1 ? "them" : "these people"} out`,
              onclick: () => { c.leaveOut(issue.people.map((p) => p.email)); refresh(`Left out ${plural(issue.count, "person", "people")}.`); }}) : "",
            pickable ? h("button", {type: "button", class: "button quiet small", text: `Choose one ${DN.fields[issue.field].group.toLowerCase()}`, onclick: () => { finish(null); c.showFields(); }}) : "",
            h("form", {class: "mr-fallback", onsubmit: (event) => {
              event.preventDefault();
              c.setFallback(issue.field, fallback.value.trim());
              refresh(fallback.value.trim() ? `${issue.label} will say “${fallback.value.trim()}” where it is missing.` : "");
            }}, fallback, h("button", {type: "submit", class: "button quiet small", text: "Use"})))));
      }
      if (fixes.length) parts.push(h("section", {class: "mr-review-fixes"}, h("h3", {text: `Fix ${fixes.length === 1 ? "this" : `these ${fixes.length} things`} before sending`}), h("ul", {}, ...fixes)));
      if (r.files.length) parts.push(h("p", {class: "mr-hint", html: `${icon("paperclip")}<span>${r.files.map((f) => `${esc(f.name)} (${DN.size(f.size)})`).join(", ")}</span>`}));
      if (r.needs_confirm) {
        const box = h("input", {type: "checkbox", checked: state.confirmed, id: "mr-confirm-all"});
        box.addEventListener("change", () => { state.confirmed = box.checked; label(); });
        parts.push(h("label", {class: "mr-check mr-confirm", for: "mr-confirm-all"}, box, h("span", {text: r.needs_confirm})));
      }
      parts.push(timing());
      summary.replaceChildren(...parts);
      label();
    }

    function timing() {
      const now = h("input", {type: "radio", name: "mr-when", id: "mr-when-now", checked: !state.scheduling});
      const later = h("input", {type: "radio", name: "mr-when", id: "mr-when-later", checked: state.scheduling});
      const at = h("input", {type: "datetime-local", value: state.when, min: local(new Date()), "aria-label": "Date and time to send", disabled: !state.scheduling});
      const picks = h("div", {class: "mr-quick-times"}, ...[["hour", "In about 2 hours"], ["tomorrow", "Tomorrow, 8 am"], ["monday", "Monday, 9 am"]].map(([kind, text]) =>
        h("button", {type: "button", class: "mr-filter", text, onclick: () => { state.scheduling = true; state.when = local(soon(kind)); drawSummary(); }})));
      const update = () => { state.scheduling = later.checked; at.disabled = !state.scheduling; label(); picks.hidden = zone.hidden = row.hidden = !state.scheduling; };
      now.addEventListener("change", update);
      later.addEventListener("change", update);
      at.addEventListener("input", () => { state.when = at.value; });
      const row = h("div", {class: "mr-when-row"}, at);
      const mine = -new Date().getTimezoneOffset();
      const zone = h("p", {class: "mr-hint", text: `${mine !== config.offset ? `Times are in your computer’s time. DigiNorth uses ${config.zone}. ` : ""}When it is time, groups are checked again: people who no longer belong are skipped, and nobody new is added.`});
      const box = h("fieldset", {class: "mr-timing"}, h("legend", {text: "When"}),
        h("label", {class: "mr-check", for: "mr-when-now"}, now, h("span", {text: "Send now"})),
        h("label", {class: "mr-check", for: "mr-when-later"}, later, h("span", {text: "Schedule for later"})),
        row, picks, zone);
      picks.hidden = zone.hidden = row.hidden = !state.scheduling;
      return box;
    }

    async function loadPreview() {
      const seq = ++state.seq;
      stage.classList.add("is-busy");
      try {
        const p = await api(`/dashboard/mail/api/draft/${id}/preview/`, {body: {email: state.email}});
        if (seq !== state.seq) return;
        state.email = p.email;
        state.people = p.mode === "individual" ? p.people : [];
        const many = state.people.length > 1;
        who.hidden = back.hidden = forward.hidden = !many;
        if (many) {
          who.replaceChildren(...state.people.map((person) => h("option", {value: person.email, text: person.name ? `${person.name} (${person.email})` : person.email, selected: person.email === p.email})));
          position.textContent = `${p.index} of ${p.of}${p.of > state.people.length ? `, showing the first ${state.people.length}` : ""}`;
        } else position.textContent = p.mode === "individual" ? "" : "Everyone gets the same email";
        const line = (term, value) => (value ? [h("dt", {text: term}), h("dd", {text: value})] : []);
        headLines.replaceChildren(...line("From", p.from), ...line("To", p.to.join(", ") || "No one yet"), ...line("Cc", (p.cc || []).join(", ")), ...line("Subject", p.subject || "(no subject)"));
        missing.hidden = !p.missing.length;
        missing.innerHTML = p.missing.length ? `${icon("circle-alert")}<span>Missing for this person: ${esc(p.missing.join(", "))}. The preview shows the field name in brackets.</span>` : "";
        frame.srcdoc = p.html.replace("<head>", '<head><base target="_blank">');
      } catch (error) {
        if (seq !== state.seq) return;
        headLines.replaceChildren();
        frame.srcdoc = `<p style="font:15px Arial;color:#b3261e;padding:20px">${esc(error.message)}</p>`;
      } finally {
        if (seq === state.seq) stage.classList.remove("is-busy");
      }
    }

    async function go(button) {
      const r = state.report;
      if (state.sending || !r) return false;
      if (blocked(r)) { say("Fix the things listed first."); return false; }
      if (r.needs_confirm && !state.confirmed) { say("Tick the box to confirm who this goes to."); summary.querySelector("#mr-confirm-all")?.focus(); return false; }
      let at = "";
      if (state.scheduling) {
        const moment = new Date(state.when);
        if (!state.when || Number.isNaN(moment.getTime())) { say("Choose a date and time."); return false; }
        if (moment <= new Date(Date.now() + 60000)) { say("Choose a time at least a minute from now."); return false; }
        at = moment.toISOString();
      }
      state.sending = true;
      label();
      say("");
      try {
        const result = await api(`/dashboard/mail/api/draft/${id}/send/`, {body: {fingerprint: r.fingerprint, confirmed: state.confirmed, when: at}});
        c.sent(state.scheduling && !result.repeat ? {...result, done: `${result.done} It goes out ${when(at).replace(/^(Today|Tomorrow)/, (m) => m.toLowerCase())}.`} : result);
        return true;
      } catch (error) {
        if (error.data?.review) {
          state.report = error.data.review;
          state.confirmed = state.confirmed && !!state.report.needs_confirm;
          drawSummary();
          loadPreview();
        }
        say(error.message);
        return false;
      } finally {
        state.sending = false;
        if (button.isConnected) label();
      }
    }

    const titles = {review: "Check and send", preview: "Preview", schedule: "Schedule send"};
    const shown = dialog({title: titles[mode] || titles.review, size: "large", className: "mr-review",
      body: h("div", {class: "mr-review-body"}, h("div", {class: "mr-review-side"}, summary, notice), previewPanel),
      actions: [
        {label: "Send a test to me", icon: "mail", left: true, run: (node, button) => { test(c, state.email, button); return false; }},
        {label: "Close", value: null},
        {label: "Send", icon: "send", primary: true, id: "mr-review-send", run: (node, button) => go(button)},
      ],
      onOpen: (node, done) => {
        finish = done;
        sendButton = node.querySelector("#mr-review-send");
        testButton = node.querySelector(".mr-dialog-foot .is-left");
        if (testButton && !config.sending) testButton.title = "Sending is not set up on this server";
      }});
    drawSummary();
    if (!state.report) refresh(); else loadPreview();
    await shown;
  }

  DN.sender = {
    send,
    test: (c) => test(c),
    review: (c) => open(c, {mode: "review"}),
    preview: (c, {device = "desktop"} = {}) => open(c, {mode: "preview", device}),
    schedule: (c) => open(c, {mode: "schedule"}),
  };
})();
