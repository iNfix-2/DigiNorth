// DigiNorth Mail: Compose. Recipients, the subject, the editor with its menus and toolbar, files, the side panel,
// layouts, find and replace, document view, and saving in the background. Sending itself is in send.js.
(() => {
  "use strict";
  const {h, esc, icon, api, toast, dialog, confirm, ask, menu, popover, closeMenus, place, when, size, debounce, plural, config, fields} = DN;
  const {FONTS, SIZES, STYLES, key, mac, ZW} = DN.editorConstants;
  const root = document.getElementById("mailroom");
  const pane = document.getElementById("mr-compose");
  const side = document.getElementById("mr-side");
  const dock = document.getElementById("mr-dock");
  const BACKUP = "dn-mail-unsaved";
  const PART = 512 * 1024;
  const FILE_LIMIT = 10 * 1024 * 1024, TOTAL_LIMIT = 20 * 1024 * 1024;
  const BLOCKED = /\.(exe|bat|cmd|com|js|msi|scr|vbs|jar|ps1|sh|dll)$/i;
  const PERSONAL = new Set(["person", "application", "task"]);
  const NAMES = {to: "To", cc: "Cc", bcc: "Bcc"};
  const EMAIL = /^[^\s@<>(),;:"]+@[^\s@<>(),;:"]+\.[a-z]{2,}$/i;
  const CATEGORY = Object.fromEntries(config.fields.map((g) => [g.category, g]));
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const stack = (font) => `${/\s/.test(font) ? `'${font}'` : font}, Arial, sans-serif`;
  const store = {get: (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } }, set: (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* Private browsing: settings last for this visit. */ } }};

  // Files go up in small pieces, so no server in between refuses them, and a dropped piece is simply sent again.
  DN.uploader = {
    async send(file, {inline = false, mail = "", onProgress, signal} = {}) {
      if (!file.size) throw new DN.Problem("That file is empty.");
      const count = Math.ceil(file.size / PART);
      let result = null;
      for (let index = 0; index < count; index++) {
        for (let attempt = 1; ; attempt++) {
          const form = new FormData();
          form.append("chunk", file.slice(index * PART, (index + 1) * PART), "part");
          const values = {size: file.size, index, name: file.name || "file", type: file.type || "", inline: inline ? "1" : "0", mail, file: result?.key || ""};
          for (const [k, v] of Object.entries(values)) form.append(k, v);
          try {
            result = await api("/dashboard/mail/api/upload/", {form, signal});
            break;
          } catch (error) {
            if (error.name === "AbortError" || (error.status && error.status < 500) || attempt >= 3) throw error;
            await sleep(800 * attempt);
          }
        }
        onProgress?.((index + 1) / count, result);
      }
      return result;
    },
  };

  // The page a message is shown on, for thumbnails and printing. Previews of what people receive come from the server.
  DN.frameDoc = (html, design = {}, {page = null, title = ""} = {}) => {
    const d = {...config.design, ...(design || {})};
    const pageCss = page ? `@page{size:${page.size === "Letter" ? "letter" : "A4"} ${page.orientation === "landscape" ? "landscape" : "portrait"};margin:${Number(page.margin) || 20}mm}` : "";
    return `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${esc(title)}</title><base target="_blank"><style>${pageCss}
html{background:${page ? "#fff" : d.background}}body{margin:0;padding:${page ? "0" : "24px 12px"};font:${d.size}px/1.6 ${stack(d.font)};color:${d.text}}
.paper{max-width:${page ? "none" : `${d.width}px`};margin:0 auto;background:${page ? "#fff" : d.paper};padding:${page ? "0" : "32px"};border-radius:${page ? 0 : 8}px;box-sizing:border-box}
img{max-width:100%;height:auto}a{color:${d.accent}}table{border-collapse:collapse}h1{font-size:1.9em;line-height:1.25;margin:0 0 .5em}h2{font-size:1.45em;line-height:1.3;margin:1em 0 .45em}
h3{font-size:1.18em;margin:1em 0 .4em}p{margin:0 0 .9em}blockquote{margin:0 0 14px;padding:4px 0 4px 14px;border-left:3px solid #d8e1ed;color:#475873}
.dn-field{background:#e9f2ff;color:#0047b3;border-radius:4px;padding:0 4px;font-size:.92em}.dn-note{display:none}
.dn-pagebreak{${page ? "break-after:page" : "border-top:1px dashed #c5d0de;margin:18px 0"}}.page-head,.page-foot{color:#475873;font-size:12px}.page-head{margin-bottom:18px}.page-foot{margin-top:24px}
ul[data-type=checklist]{list-style:none;padding-left:4px}ul[data-type=checklist] li::before{content:"\\2610  "}ul[data-type=checklist] li[data-checked=true]::before{content:"\\2611  "}
@media (max-width:480px){body{padding:0}.paper{border-radius:0;padding:20px 16px}.dn-columns td{display:block;width:100%!important}}</style></head>
<body><div class="paper">${page?.header ? `<div class="page-head">${esc(page.header)}</div>` : ""}${html}${page?.footer ? `<div class="page-foot">${esc(page.footer)}</div>` : ""}</div></body></html>`;
  };

  // What is open in Compose
  const C = {
    open: false, mode: "closed", seq: 0, key: "", id: null, version: null, replyMode: "", touched: false, dirty: false, saving: null, again: false,
    sent: false, failures: 0, uploads: 0, files: [], labels: {}, recordLabels: {}, summary: null, audienceSeq: 0, lastFocus: "body", subjectRange: null,
    compose: null, docMode: false, templateEdit: null, tab: store.get("dn-mail-tab", "fields"), sideClosed: store.get("dn-mail-side", innerWidth < 1200),
    zoom: 100, savedAt: null, state: "",
  };
  const ed = () => C.editor;

  function blankCompose(compose = {}) {
    const r = compose.recipients || {};
    return {
      recipients: {to: [...(r.to || [])], cc: [...(r.cc || [])], bcc: [...(r.bcc || [])]},
      exclude: [...(compose.exclude || [])], records: {...(compose.records || {})}, fallbacks: {...(compose.fallbacks || {})},
      design: {...config.design, ...(compose.design || {})}, individual: compose.individual ?? false,
      document: {size: "A4", orientation: "portrait", margin: 20, header: "", footer: "", numbers: true, ...(compose.document || {})},
      template: compose.template || "", reply_to: compose.reply_to || null, in_reply_to: compose.in_reply_to || "", thread: compose.thread || "",
    };
  }

  function iconButton(name, label, run, attrs = {}) {
    const b = h("button", {type: "button", class: "mr-icon-button", "aria-label": label, title: label, html: icon(name), ...attrs});
    b.addEventListener("mousedown", (event) => { if (!attrs.focus) event.preventDefault(); });
    b.addEventListener("click", run);
    return b;
  }

  // Recipients: people and groups in To, Cc and Bcc, with a search that offers both.
  const picker = {box: h("div", {class: "mr-picker", id: "mr-picker", role: "listbox", "aria-label": "Suggestions", hidden: true}), owner: null, items: [], active: -1, seq: 0, abort: null};
  document.body.append(picker.box);

  function guess(token) {
    const [kind, ...rest] = token.split(":");
    if (kind === "e") return {label: rest.join(":"), detail: "Email address", kind: "address", invalid: !EMAIL.test(rest.join(":"))};
    if (kind === "p") return {label: "Someone in DigiNorth", detail: "", kind: "person"};
    return {label: "Group", detail: "", kind: "group"};
  }

  class Recipients {
    constructor(name) {
      this.name = name;
      this.tokens = [];
      const id = `mr-to-${name}`;
      this.input = h("input", {type: "text", id, class: "mr-recipient-input", autocomplete: "off", spellcheck: "false", role: "combobox", "aria-autocomplete": "list",
        "aria-expanded": "false", "aria-controls": "mr-picker", placeholder: name === "to" ? "Type a name, email, cohort, task or group" : ""});
      this.chips = h("ul", {class: "mr-chips", "aria-label": `${NAMES[name]} recipients`});
      this.box = h("div", {class: "mr-chip-box"}, this.chips, this.input);
      this.box.addEventListener("click", (event) => { if (event.target === this.box || event.target === this.chips) this.input.focus(); });
      this.row = h("div", {class: "mr-env-row mr-recipients", dataset: {field: name}}, h("label", {for: id, class: "mr-env-label", text: NAMES[name]}), this.box);
      this.input.addEventListener("input", () => {
        if (/[,;\n]/.test(this.input.value)) this.addMany(this.input.value);
        else search(this, this.input.value);
      });
      this.input.addEventListener("keydown", (event) => this.keydown(event));
      this.input.addEventListener("paste", (event) => {
        const text = event.clipboardData.getData("text/plain");
        if (/[,;\n]/.test(text) || (text.match(/@/g) || []).length > 1) { event.preventDefault(); this.addMany(this.input.value + text); }
      });
      this.input.addEventListener("focus", () => { C.lastRecipients = this; });
      this.input.addEventListener("blur", () => setTimeout(() => {
        if (document.activeElement === this.input || picker.box.contains(document.activeElement)) return;
        if (picker.owner === this) closePicker();
        if (this.input.value.includes("@")) this.addMany(this.input.value);
      }, 160));
      this.render();
    }

    keydown(event) {
      const open = picker.owner === this && !picker.box.hidden;
      if ((event.key === "ArrowDown" || event.key === "ArrowUp") && open) {
        event.preventDefault();
        movePicker(event.key === "ArrowDown" ? 1 : -1);
      } else if (event.key === "ArrowDown" && !open) {
        event.preventDefault();
        search(this, this.input.value, true);
      } else if (event.key === "Enter") {
        event.preventDefault();
        if (open && picker.active >= 0) choosePicker(picker.active);
        else if (this.input.value.includes("@")) this.addMany(this.input.value);
        else if (this.input.value.trim()) search(this, this.input.value, true);
      } else if (event.key === "Tab" && !event.shiftKey && this.input.value.trim()) {
        if (open && picker.active >= 0) { event.preventDefault(); choosePicker(picker.active); } else this.addMany(this.input.value);
      } else if (event.key === "Escape" && open) {
        event.preventDefault();
        event.stopPropagation();
        closePicker();
      } else if (event.key === "Backspace" && !this.input.value && this.tokens.length) {
        event.preventDefault();
        this.chips.lastElementChild?.querySelector(".mr-chip-main")?.focus();
      }
    }

    addMany(text) {
      const parts = text.split(/[,;\n]+/).map((part) => part.trim()).filter(Boolean);
      for (const part of parts) {
        const match = part.match(/<([^>]+)>/);
        const address = (match ? match[1] : part).trim().replace(/^mailto:/i, "").toLowerCase();
        const name = match ? part.slice(0, match.index).replace(/["']/g, "").trim() : "";
        const contact = config.contacts.find((c) => c.email.toLowerCase() === address);
        this.add({token: `e:${address}`, label: name || contact?.name || address, detail: address, kind: "address", icon: "mail", invalid: !EMAIL.test(address)}, {quiet: true});
      }
      this.input.value = "";
      closePicker();
      recipientsChanged();
    }

    add(item, {quiet = false} = {}) {
      if (!item.token) return;
      C.labels[item.token] = {...(C.labels[item.token] || {}), ...item};
      if (this.tokens.includes(item.token)) {
        if (!quiet) toast(`${item.label} is already in ${NAMES[this.name]}.`);
      } else this.tokens.push(item.token);
      this.render();
      if (!quiet) { this.input.value = ""; closePicker(); recipientsChanged(); }
    }

    remove(token, {focus = true} = {}) {
      this.tokens = this.tokens.filter((t) => t !== token);
      this.render();
      recipientsChanged();
      if (focus) this.input.focus();
    }

    render() {
      this.chips.replaceChildren(...this.tokens.map((token, index) => {
        const info = {...guess(token), ...(C.labels[token] || {})};
        const group = info.kind === "group";
        const bad = info.invalid;
        const main = h("button", {type: "button", class: "mr-chip-main", "aria-haspopup": "menu",
          title: bad ? `${info.label} is not a valid email address` : [info.label, info.detail].filter(Boolean).join(" · "),
          html: `${icon(bad ? "circle-alert" : info.icon || (group ? "users-round" : "user-round"))}<span>${esc(info.label)}</span>` +
            (group && info.count != null ? `<b>${info.count}</b>` : "") + (bad ? '<span class="visually-hidden"> (not a valid address)</span>' : "")});
        main.addEventListener("click", () => this.chipMenu(token, main));
        main.addEventListener("keydown", (event) => {
          const chips = [...this.chips.querySelectorAll(".mr-chip-main")];
          if (event.key === "Backspace" || event.key === "Delete") { event.preventDefault(); this.remove(token, {focus: false}); (this.chips.querySelectorAll(".mr-chip-main")[Math.max(0, index - 1)] || this.input).focus(); }
          else if (event.key === "ArrowLeft") { event.preventDefault(); chips[index - 1]?.focus(); }
          else if (event.key === "ArrowRight") { event.preventDefault(); (chips[index + 1] || this.input).focus(); }
        });
        return h("li", {class: `mr-chip${group ? " is-group" : ""}${bad ? " is-invalid" : ""}`}, main,
          h("button", {type: "button", class: "mr-chip-x", tabindex: "-1", "aria-label": `Remove ${info.label}`, html: icon("x"), onclick: () => this.remove(token)}));
      }));
      this.row.hidden = this.name !== "to" && !this.tokens.length && !this.shown;
    }

    chipMenu(token, anchor) {
      const info = {...guess(token), ...(C.labels[token] || {})};
      const others = Object.keys(NAMES).filter((n) => n !== this.name);
      menu(anchor, [
        {heading: info.detail ? `${info.label} · ${info.detail}` : info.label},
        ...(info.kind === "group" ? [{label: "See who is in it, and leave people out…", icon: "users-round", run: () => members(token)}] : []),
        ...(info.invalid ? [{label: "Change this address", icon: "pencil", run: () => { this.remove(token); this.input.value = info.label; this.input.focus(); }}] : []),
        ...(token.startsWith("e:") && !info.invalid ? [{label: "Copy the address", icon: "copy", run: () => navigator.clipboard?.writeText(token.slice(2)).then(() => toast("Address copied."))}] : []),
        {separator: true},
        ...others.map((n) => ({label: `Move to ${NAMES[n]}`, icon: "arrow-right", run: () => { this.remove(token, {focus: false}); recipientsUI[n].show(); recipientsUI[n].add({token, ...info}); }})),
        {label: "Remove", icon: "x", run: () => this.remove(token)},
      ], {label: info.label});
    }

    show() {
      this.shown = true;
      this.row.hidden = false;
      if (this.name === "cc") ccToggle.hidden = true;
      if (this.name === "bcc") bccToggle.hidden = true;
    }
  }

  function search(owner, q, force = false) {
    picker.owner = owner;
    q = q.trim();
    if (!q && !force) { closePicker(); return; }
    const words = q.toLowerCase();
    picker.local = [
      ...(EMAIL.test(q) ? [{token: `e:${words}`, label: q, detail: "Add this address", icon: "mail", kind: "address"}] : []),
      ...config.contacts.filter((c) => q && `${c.name} ${c.email}`.toLowerCase().includes(words)).slice(0, 4)
        .map((c) => ({token: `e:${c.email.toLowerCase()}`, label: c.name || c.email, detail: c.email, icon: "contact", kind: "address"})),
    ];
    picker.remote = null;
    picker.error = null;
    picker.q = q;
    drawPicker(q ? "loading" : "");
    if (q) remote(owner, q);
  }

  const remote = debounce(async (owner, q) => {
    const seq = ++picker.seq;
    picker.abort?.abort();
    picker.abort = new AbortController();
    try {
      const data = await api(`/dashboard/mail/api/people/?q=${encodeURIComponent(q)}`, {signal: picker.abort.signal});
      if (seq !== picker.seq || picker.owner !== owner) return;
      const known = new Set(picker.local.map((i) => i.token));
      picker.remote = {groups: data.groups.map((g) => ({...g, kind: "group"})), people: data.people.filter((p) => !known.has(p.token)).map((p) => ({...p, kind: p.token.startsWith("p:") ? "person" : "address"}))};
      drawPicker();
    } catch (error) {
      if (error.name === "AbortError" || seq !== picker.seq) return;
      picker.error = error.message;
      drawPicker();
    }
  }, 180);

  function drawPicker(state = "") {
    const owner = picker.owner;
    if (!owner) return;
    const sections = [];
    const groups = picker.remote?.groups || [];
    const people = [...picker.local, ...(picker.remote?.people || [])];
    picker.items = [];
    const option = (item) => {
      const index = picker.items.push(item) - 1;
      const node = h("div", {class: "mr-picker-item", role: "option", id: `mr-picker-${index}`, "aria-selected": "false",
        html: `${icon(item.icon || (item.kind === "group" ? "users-round" : "user-round"))}<span><strong>${esc(item.label)}</strong>${item.detail ? `<small>${esc(item.detail)}</small>` : ""}</span>` +
          (item.count != null ? `<b class="mr-count-pill">${item.count}</b>` : "")});
      node.addEventListener("mousedown", (event) => { event.preventDefault(); choosePicker(index); });
      return node;
    };
    if (groups.length) sections.push(h("div", {class: "mr-picker-head", text: "Groups"}), ...groups.map(option));
    if (people.length) sections.push(h("div", {class: "mr-picker-head", text: "People"}), ...people.map(option));
    if (state === "loading" && !people.length) sections.push(h("div", {class: "mr-picker-note", html: `${icon("loader")}<span>Searching…</span>`}));
    if (picker.error) {
      const again = h("button", {type: "button", class: "mr-link", text: "Try again"});
      again.addEventListener("mousedown", (event) => { event.preventDefault(); search(owner, owner.input.value); });
      sections.push(h("div", {class: "mr-picker-note is-bad"}, h("span", {text: picker.error}), " ", again));
    } else if (picker.remote && !groups.length && !people.length) {
      sections.push(h("div", {class: "mr-picker-note", text: `Nothing matches “${picker.q}”. Type a full email address to add it.`}));
    }
    sections.push(option({label: "Browse all groups…", detail: "Cohorts, tracks, tasks, projects, meetings and more", icon: "layers", action: () => browseGroups(owner.name)}));
    picker.box.replaceChildren(...sections);
    picker.active = picker.items.findIndex((item) => !item.action);
    picker.box.hidden = false;
    owner.input.setAttribute("aria-expanded", "true");
    place(picker.box, owner.box);
    picker.box.style.width = `${Math.min(owner.box.getBoundingClientRect().width, 520)}px`;
    if (innerWidth < 640) { picker.box.style.left = "8px"; picker.box.style.width = `${innerWidth - 16}px`; }
    markPicker();
  }

  function markPicker() {
    picker.box.querySelectorAll(".mr-picker-item").forEach((node, i) => node.setAttribute("aria-selected", String(i === picker.active)));
    const current = picker.box.querySelector(`#mr-picker-${picker.active}`);
    current?.scrollIntoView({block: "nearest"});
    if (picker.owner) {
      if (current) picker.owner.input.setAttribute("aria-activedescendant", current.id);
      else picker.owner.input.removeAttribute("aria-activedescendant");
    }
  }

  function movePicker(step) {
    if (!picker.items.length) return;
    picker.active = (picker.active + step + picker.items.length) % picker.items.length;
    markPicker();
  }

  function choosePicker(index) {
    const item = picker.items[index];
    const owner = picker.owner;
    if (!item || !owner) return;
    if (item.action) { closePicker(); owner.input.value = ""; item.action(); return; }
    owner.add(item);
    owner.input.focus();
  }

  function closePicker() {
    picker.box.hidden = true;
    picker.abort?.abort();
    picker.seq++;
    if (picker.owner) { picker.owner.input.setAttribute("aria-expanded", "false"); picker.owner.input.removeAttribute("aria-activedescendant"); }
    picker.owner = null;
  }
  window.addEventListener("resize", closePicker);

  const recipientsUI = {to: new Recipients("to"), cc: new Recipients("cc"), bcc: new Recipients("bcc")};
  const recipients = () => Object.fromEntries(Object.entries(recipientsUI).map(([n, f]) => [n, [...f.tokens]]));

  function recipientsChanged() {
    for (const [name, field] of Object.entries(recipientsUI)) C.compose.recipients[name] = [...field.tokens];
    countSoon();
    changed();
  }

  // Browse every group a level at a time: Programmes, then Software Development, then Cohort A, then Members with unfinished work.
  async function browseGroups(target = "to") {
    const trail = [{label: "All groups", parent: ""}];
    const crumbs = h("nav", {class: "mr-crumbs", "aria-label": "Where you are"});
    const rows = h("ul", {class: "mr-group-list", "aria-busy": "true"});
    const where = h("select", {"aria-label": "Add to"}, ...Object.entries(NAMES).map(([v, l]) => h("option", {value: v, text: `Add to ${l}`, selected: v === target})));
    const total = h("p", {class: "mr-group-total", "aria-live": "polite"});
    const showTotal = () => { total.textContent = C.summary ? `${plural(C.summary.total, "person", "people")} in total so far.` : ""; };
    C.onSummary = showTotal;
    showTotal();
    let seq = 0;
    const load = async () => {
      const mine = ++seq;
      const level = trail[trail.length - 1];
      crumbs.replaceChildren(...trail.map((step, i) => i === trail.length - 1
        ? h("span", {"aria-current": "location", text: step.label})
        : h("button", {type: "button", class: "mr-link", text: step.label, onclick: () => { trail.splice(i + 1); load(); }})));
      rows.setAttribute("aria-busy", "true");
      rows.replaceChildren(...Array.from({length: 4}, () => h("li", {class: "mr-skeleton", "aria-hidden": "true"}, h("span"), h("span"))));
      try {
        const data = await api(`/dashboard/mail/api/groups/?parent=${encodeURIComponent(level.parent)}`);
        if (mine !== seq) return;
        rows.setAttribute("aria-busy", "false");
        if (!data.rows.length) { rows.replaceChildren(h("li", {class: "mr-hint", text: "Nothing here yet."})); return; }
        rows.replaceChildren(...data.rows.map((row) => {
          const added = row.token && Object.values(recipientsUI).some((f) => f.tokens.includes(row.token));
          const open = row.open ? () => { trail.push({label: row.label, parent: row.open}); load(); } : null;
          return h("li", {class: "mr-group-row"},
            h(open ? "button" : "span", {type: open ? "button" : null, class: "mr-group-label", onclick: open,
              html: `${icon(row.icon || "users-round")}<span><strong>${esc(row.label)}</strong>${row.detail ? `<small>${esc(row.detail)}</small>` : ""}</span>${row.count != null ? `<b class="mr-count-pill">${row.count}</b>` : ""}`}),
            row.token ? h("button", {type: "button", class: `button small ${added ? "quiet" : ""}`, disabled: added, html: added ? `${icon("check")}<span>Added</span>` : `${icon("plus")}<span>Add</span>`,
              "aria-label": `Add ${row.label}${row.detail ? `, ${row.detail}` : ""}`, onclick: (event) => {
                recipientsUI[where.value].show();
                const generic = /^(All members|Members with|People who|All applicants)/.test(row.label);
                recipientsUI[where.value].add({token: row.token, label: generic && row.detail ? `${row.detail}: ${row.label.toLowerCase()}` : row.label,
                  detail: row.detail, count: row.count, icon: row.icon, kind: row.token.startsWith("p:") ? "person" : "group"}, {quiet: true});
                recipientsChanged();
                event.currentTarget.disabled = true;
                event.currentTarget.innerHTML = `${icon("check")}<span>Added</span>`;
              }}) : "",
            open ? h("button", {type: "button", class: "mr-icon-button", "aria-label": `Open ${row.label}`, html: icon("chevron-right"), onclick: open}) : "");
        }));
      } catch (error) {
        if (mine !== seq) return;
        rows.replaceChildren(h("li", {class: "mr-failed"}, h("p", {text: error.message}), h("button", {type: "button", class: "button quiet small", text: "Try again", onclick: load})));
      }
    };
    load();
    await dialog({title: "Choose people by group", size: "large", body: h("div", {class: "mr-groups"}, h("div", {class: "mr-groups-top"}, crumbs, where), rows, total),
      actions: [{label: "Done", primary: true, value: true}]});
    C.onSummary = null;
  }

  // The people in one group, to leave some of them out.
  async function members(token) {
    const body = h("div", {class: "mr-people"}, h("p", {class: "mr-loading", html: `${icon("loader")}<span>Loading the group…</span>`}));
    let rows = [];
    const finished = dialog({title: C.labels[token]?.label || "Group", body, wide: true, actions: [{label: "Cancel", value: null}, {label: "Save", primary: true, run: () => rows}]});
    try {
      const data = await api("/dashboard/mail/api/audience/", {body: {expand: token, exclude: C.compose.exclude}});
      rows = data.people.map((person) => ({...person, keep: !person.excluded}));
      const filter = h("input", {type: "search", placeholder: "Find someone in this group", "aria-label": "Find someone in this group", autocomplete: "off"});
      const list = h("ul", {class: "mr-people-list"});
      const count = h("p", {class: "mr-people-count", "aria-live": "polite"});
      const recount = () => { count.textContent = `${rows.filter((r) => r.keep).length} of ${plural(data.count, "person", "people")} will get this.`; };
      const draw = () => {
        const q = filter.value.toLowerCase().trim();
        list.replaceChildren(...rows.filter((r) => !q || `${r.name} ${r.email}`.toLowerCase().includes(q)).map((row) => {
          const box = h("input", {type: "checkbox", checked: row.keep, "aria-label": `Send to ${row.name || row.email}`});
          box.addEventListener("change", () => { row.keep = box.checked; recount(); });
          return h("li", {}, h("label", {class: "mr-check"}, box, h("span", {html: `<strong>${esc(row.name || row.email)}</strong><small>${esc(row.email)}</small>`})));
        }));
      };
      filter.addEventListener("input", draw);
      body.replaceChildren(h("p", {class: "mr-form-intro", text: `${data.detail || ""}. Untick anyone who should not get this message. If they are also in another group you chose, they are left out there too.`.replace(/^\. /, "")}),
        h("div", {class: "mr-people-tools"}, filter,
          h("button", {type: "button", class: "button quiet small", text: "Everyone", onclick: () => { rows.forEach((r) => { r.keep = true; }); draw(); recount(); }}),
          h("button", {type: "button", class: "button quiet small", text: "No one", onclick: () => { rows.forEach((r) => { r.keep = false; }); draw(); recount(); }})),
        count, list);
      draw();
      recount();
    } catch (error) {
      body.replaceChildren(h("p", {class: "mr-form-error", text: error.message}));
    }
    const result = await finished;
    if (!result) return;
    const left = new Set(C.compose.exclude);
    for (const row of result) row.keep ? left.delete(row.email) : left.add(row.email);
    C.compose.exclude = [...left];
    countSoon();
    changed();
  }

  // Everyone the message goes to, after duplicates and people left out.
  async function everyone() {
    const body = h("div", {class: "mr-people"}, h("p", {class: "mr-loading", html: `${icon("loader")}<span>Loading everyone…</span>`}));
    const finished = dialog({title: "Everyone who gets this", body, wide: true, actions: [{label: "Done", primary: true, value: true}]});
    const load = async () => {
      try {
        const data = await api("/dashboard/mail/api/audience/", {body: {recipients: recipients(), exclude: C.compose.exclude, people: 1}});
        const out = new Set(C.compose.exclude);
        const filter = h("input", {type: "search", placeholder: "Find a person", "aria-label": "Find a person", autocomplete: "off"});
        const list = h("ul", {class: "mr-people-list"});
        const draw = () => {
          const q = filter.value.toLowerCase().trim();
          const shown = [...data.people, ...[...out].filter((e) => !data.people.some((p) => p.email === e)).map((email) => ({email, name: "", field: "", wasOut: true}))];
          list.replaceChildren(...shown.filter((r) => !q || `${r.name} ${r.email}`.toLowerCase().includes(q)).map((person) => {
            const isOut = out.has(person.email);
            const toggle = h("button", {type: "button", class: "button quiet small", text: isOut ? "Put back" : "Leave out", onclick: () => {
              isOut ? out.delete(person.email) : out.add(person.email);
              C.compose.exclude = [...out];
              countSoon();
              changed();
              draw();
            }});
            return h("li", {class: isOut ? "is-out" : ""}, h("span", {html: `<strong>${esc(person.name || person.email)}</strong><small>${esc(person.email)}${person.field ? ` · ${NAMES[person.field]}` : ""}${isOut ? " · left out" : ""}</small>`}), toggle);
          }));
        };
        filter.addEventListener("input", draw);
        body.replaceChildren(h("p", {class: "mr-form-intro", text: `${plural(data.total, "person", "people")}${data.duplicates ? `. ${plural(data.duplicates, "duplicate")} counted once` : ""}${data.excluded ? `. ${data.excluded} left out` : ""}.` +
          (data.total > data.people.length ? ` Showing the first ${data.people.length}.` : "")}), filter, list);
        draw();
      } catch (error) {
        body.replaceChildren(h("p", {class: "mr-form-error", text: error.message}), h("button", {type: "button", class: "button quiet small", text: "Try again", onclick: load}));
      }
    };
    load();
    await finished;
  }

  // The count under the recipients: unique people, duplicates, people left out, and how it will be sent.
  const audienceLine = h("div", {class: "mr-audience", "aria-live": "polite", hidden: true});
  const countSoon = debounce(() => countAudience(), 280);

  async function countAudience() {
    const seq = ++C.audienceSeq;
    const tokens = recipients();
    if (!tokens.to.length && !tokens.cc.length && !tokens.bcc.length) { C.summary = null; drawAudience(); C.onSummary?.(); return; }
    audienceLine.classList.add("is-busy");
    try {
      const data = await api("/dashboard/mail/api/audience/", {body: {recipients: tokens, exclude: C.compose.exclude}});
      if (seq !== C.audienceSeq) return;
      C.summary = data;
      const invalid = new Set(data.invalid);
      for (const g of data.groups) {
        const address = g.token.startsWith("e:") ? g.token.slice(2) : "";
        C.labels[g.token] = {...(C.labels[g.token] || {}), label: g.kind === "address" ? (C.labels[g.token]?.label || g.label) : g.label, detail: g.detail, count: g.count, kind: g.kind,
          invalid: !!address && invalid.has(address), icon: g.kind === "group" ? C.labels[g.token]?.icon : g.kind === "person" ? "user-round" : C.labels[g.token]?.icon};
      }
      Object.values(recipientsUI).forEach((f) => f.render());
      drawAudience();
      C.onSummary?.();
    } catch (error) {
      if (seq !== C.audienceSeq) return;
      audienceLine.hidden = false;
      audienceLine.replaceChildren(h("span", {class: "mr-audience-bad", html: `${icon("circle-alert")}<span>${esc(error.message)}</span>`}),
        h("button", {type: "button", class: "mr-link", text: "Try again", onclick: countAudience}));
    } finally {
      if (seq === C.audienceSeq) audienceLine.classList.remove("is-busy");
    }
  }

  function personalFields() {
    const names = new Set([...ed().root.querySelectorAll(".dn-field[data-field]"), ...subject.querySelectorAll(".dn-field[data-field]")].map((n) => n.dataset.field));
    return [...names].filter((n) => fields[n] && (PERSONAL.has(fields[n].category) || (fields[n].category === "cohort" && !C.compose.records.cohort)));
  }

  function forcedReason() {
    const s = C.summary;
    if (!s) return "";
    if (s.has_groups) return "you chose a group";
    const personal = personalFields();
    if (personal.length) return `the message uses ${fields[personal[0]].label}, which is different for each person`;
    if (s.total > 50) return "it goes to more than 50 people";
    return "";
  }

  function drawAudience() {
    const s = C.summary;
    audienceLine.hidden = !s;
    if (!s) return;
    const forced = forcedReason();
    const individual = forced ? true : C.compose.individual;
    const bits = [s.duplicates && `${plural(s.duplicates, "duplicate")} counted once`, s.excluded && `${s.excluded} left out`].filter(Boolean);
    const mode = forced
      ? h("span", {class: "mr-mode", html: `${icon("lock")}<span>Each person gets a private copy, because ${esc(forced)}.</span>`})
      : h("div", {class: "mr-mode-switch", role: "radiogroup", "aria-label": "How it is sent"},
        ...[[false, "One conversation", "Everyone sees who is in To and Cc, like a normal email"], [true, "Private copies", "Each person gets their own email and sees only their own address"]].map(([value, label, hint]) =>
          h("button", {type: "button", role: "radio", "aria-checked": String(individual === value), title: hint, text: label, onclick: () => { C.compose.individual = value; drawAudience(); changed(); }})));
    audienceLine.replaceChildren(
      h("span", {class: "mr-audience-count", html: `${icon("users-round")}<strong>${esc(plural(s.total, "person", "people"))}</strong>${bits.length ? `<small>${esc(bits.join(" · "))}</small>` : ""}`}),
      s.invalid.length ? h("span", {class: "mr-audience-bad", html: `${icon("circle-alert")}<span>${esc(plural(s.invalid.length, "address", "addresses"))} to fix</span>`}) : "",
      mode,
      s.total ? h("button", {type: "button", class: "mr-link", text: "See everyone", onclick: everyone}) : "");
  }

  // Subject: words and fields on one line.
  const subject = h("div", {class: "mr-subject", contenteditable: "true", role: "textbox", "aria-label": "Subject", "aria-multiline": "false", spellcheck: "true", "data-placeholder": "Subject"});
  const subjectText = () => {
    const copy = subject.cloneNode(true);
    copy.querySelectorAll(".dn-field[data-field]").forEach((chip) => chip.replaceWith(`{{${chip.dataset.field}}}`));
    return copy.textContent.replaceAll(ZW, "").replace(/\s+/g, " ").trim();
  };
  function setSubject(text) {
    subject.innerHTML = esc(text || "").replace(/\{\{\s*([a-z_]+)\s*\}\}/g, (match, name) => (fields[name] ? DN.chip(name) : match));
  }
  subject.addEventListener("keydown", (event) => {
    if (event.key === "Enter") { event.preventDefault(); ed().focus(); }
  });
  subject.addEventListener("paste", (event) => {
    event.preventDefault();
    document.execCommand("insertText", false, event.clipboardData.getData("text/plain").replace(/\s+/g, " "));
  });
  subject.addEventListener("input", (event) => {
    if (!subject.textContent && !subject.querySelector(".dn-field")) subject.innerHTML = "";
    if (event.data === "@") {
      document.execCommand("delete");
      fieldPicker(subject, (name) => insertField(name, "subject"));
    }
    updateTitle();
    changed();
  });
  subject.addEventListener("focus", () => { C.lastFocus = "subject"; });
  document.addEventListener("selectionchange", () => {
    const selection = getSelection();
    if (selection.rangeCount && subject.contains(selection.anchorNode)) C.subjectRange = selection.getRangeAt(0).cloneRange();
  });

  function insertField(name, where = C.lastFocus) {
    if (where === "subject") {
      subject.focus();
      const selection = getSelection();
      if (C.subjectRange && subject.contains(C.subjectRange.startContainer)) { selection.removeAllRanges(); selection.addRange(C.subjectRange); }
      else { const range = document.createRange(); range.selectNodeContents(subject); range.collapse(false); selection.removeAllRanges(); selection.addRange(range); }
      document.execCommand("insertHTML", false, DN.chip(name) + ZW);
      changed();
      countSoon();
    } else {
      ed().insertField(name);
      drawAudience();
    }
  }

  // A searchable list of fields, for the toolbar, the subject and the side panel.
  function fieldPicker(anchor, onPick) {
    const input = h("input", {type: "search", placeholder: "Search fields", "aria-label": "Search fields", autocomplete: "off"});
    const list = h("div", {class: "mr-field-list", role: "listbox", "aria-label": "Fields"});
    let items = [], active = 0;
    const mark = () => items.forEach((b, i) => { b.setAttribute("aria-selected", String(i === active)); if (i === active) b.scrollIntoView({block: "nearest"}); });
    const draw = () => {
      const q = input.value.toLowerCase().trim();
      list.replaceChildren();
      items = [];
      for (const group of config.fields) {
        const found = group.fields.filter((f) => !q || f.label.toLowerCase().includes(q) || group.label.toLowerCase().includes(q) || f.name.includes(q));
        if (!found.length) continue;
        list.append(h("p", {class: "mr-menu-heading", text: group.label}));
        for (const f of found) {
          const b = h("button", {type: "button", class: "mr-menu-item", role: "option", tabindex: "-1", html: `<span class="mr-menu-icon">${icon("braces")}</span><span class="mr-menu-label">${esc(f.label)}<small>{{${f.name}}}</small></span>`});
          b.addEventListener("mousedown", (event) => event.preventDefault());
          b.addEventListener("click", () => { closeMenus(0); onPick(f.name); });
          items.push(b);
          list.append(b);
        }
      }
      if (!items.length) list.append(h("p", {class: "mr-hint", text: "No field matches."}));
      active = 0;
      mark();
    };
    input.addEventListener("input", draw);
    input.addEventListener("keydown", (event) => {
      if (event.key === "ArrowDown" || event.key === "ArrowUp") { event.preventDefault(); active = (active + (event.key === "ArrowDown" ? 1 : -1) + items.length) % Math.max(1, items.length); mark(); }
      else if (event.key === "Enter") { event.preventDefault(); items[active]?.click(); }
    });
    popover(anchor, h("div", {class: "mr-field-picker"}, input, list));
    draw();
  }

  // Building Compose
  const title = h("h2", {class: "mr-compose-title", id: "mr-compose-title", text: "New message"});
  const saveState = h("span", {class: "mr-save-state", "aria-live": "polite"});
  const fullButton = iconButton("maximize", "Full screen", () => show(C.mode === "full" ? "normal" : "full"));
  const sideButton = iconButton("panel-right", "Show or hide the side panel", () => toggleSide(), {"aria-controls": "mr-side"});
  const menubar = h("div", {class: "mr-menubar", role: "menubar", "aria-label": "Compose menu"});
  const toolbar = h("div", {class: "mr-toolbar", role: "toolbar", "aria-label": "Formatting"});
  const toolsBox = h("div", {class: "mr-tools"});
  const banner = h("div", {class: "mr-banner", role: "status", hidden: true});
  const findBar = h("div", {class: "mr-findbar", role: "search", hidden: true});
  const docBar = h("div", {class: "mr-docbar", hidden: true});
  const desk = h("div", {class: "mr-desk"});
  const zoomBox = h("div", {class: "mr-zoom"});
  const paper = h("div", {class: "mr-paper"});
  const pageHead = h("div", {class: "mr-page-head", "aria-hidden": "true"});
  const pageFoot = h("div", {class: "mr-page-foot", "aria-hidden": "true"});
  const body = h("div", {class: "mr-editor", contenteditable: "true", role: "textbox", "aria-multiline": "true", "aria-label": "Message", "data-placeholder": "Write your message. Type @ for a field or a DigiNorth record, or / for a block."});
  const filesBox = h("ul", {class: "mr-attachments", "aria-label": "Attached files", hidden: true});
  const wordCount = h("span", {class: "mr-word-count", "aria-live": "off"});
  const loading = h("div", {class: "mr-compose-loading", hidden: true});
  const filePicker = h("input", {type: "file", multiple: true, hidden: true});
  paper.append(pageHead, body, pageFoot);
  zoomBox.append(paper);
  desk.append(zoomBox);

  const sendButton = h("button", {type: "button", class: "button mr-send", html: `${icon("send")}<span>Send</span>`, title: `Send (${key("Mod+Enter")})`});
  const sendMore = h("button", {type: "button", class: "button mr-send-more", "aria-label": "More ways to send", "aria-haspopup": "menu", html: icon("chevron-down")});
  sendButton.addEventListener("click", () => DN.sender.send(api_));
  sendMore.addEventListener("click", () => menu(sendMore, [
    {label: "Schedule send…", icon: "calendar-clock", run: () => DN.sender.schedule(api_)},
    {label: "Check and preview…", icon: "eye", run: () => DN.sender.review(api_)},
    {label: "Send a test to me", icon: "mail", run: () => DN.sender.test(api_)},
  ], {side: "below", align: "start", label: "Send options"}));

  function footTool(name, label, run, extra = "") {
    const b = iconButton(name, label, run, {dataset: {extra}});
    b.classList.add("mr-foot-tool");
    b._item = {label, icon: name, run};
    return b;
  }
  const footMore = iconButton("ellipsis", "More options", () => overflow(foot, footMore, []), {"aria-haspopup": "menu"});
  const foot = h("footer", {class: "mr-compose-foot"},
    h("div", {class: "mr-send-group"}, sendButton, sendMore),
    footTool("paperclip", "Attach files", () => filePicker.click()),
    footTool("braces", "Insert a field", (event) => fieldPicker(event.currentTarget, (n) => insertField(n))),
    footTool("layout", "Layouts", () => T.gallery(), "1"),
    footTool("eye", "Preview as a recipient", () => DN.sender.preview(api_), "1"),
    footTool("file-text", "Document view and PDF", () => setDocument(!C.docMode), "2"),
    footMore,
    h("span", {class: "mr-foot-gap"}),
    wordCount,
    footTool("trash-2", "Discard draft", () => discard()));
  filePicker.addEventListener("change", () => { attach([...filePicker.files]); filePicker.value = ""; });

  const ccToggle = h("button", {type: "button", class: "mr-link", text: "Cc", onclick: () => { recipientsUI.cc.show(); ccToggle.hidden = true; recipientsUI.cc.input.focus(); }});
  const bccToggle = h("button", {type: "button", class: "mr-link", text: "Bcc", onclick: () => { recipientsUI.bcc.show(); bccToggle.hidden = true; recipientsUI.bcc.input.focus(); }});
  const groupsButton = h("button", {type: "button", class: "mr-link mr-groups-button", html: `${icon("layers")}<span>Groups</span>`, onclick: () => browseGroups("to")});
  recipientsUI.to.row.append(h("span", {class: "mr-env-extra"}, groupsButton, ccToggle, bccToggle));
  const subjectRow = h("div", {class: "mr-env-row mr-subject-row"}, h("span", {class: "mr-env-label", id: "mr-subject-label", text: "Subject"}), subject,
    iconButton("braces", "Insert a field in the subject", (event) => fieldPicker(event.currentTarget, (n) => insertField(n, "subject"))));
  subject.setAttribute("aria-labelledby", "mr-subject-label");
  const envelope = h("div", {class: "mr-envelope"}, recipientsUI.to.row, recipientsUI.cc.row, recipientsUI.bcc.row, audienceLine, subjectRow);
  const scroller = h("div", {class: "mr-compose-scroll"}, envelope, banner, desk, filesBox);
  scroller.addEventListener("scroll", () => { if (!picker.box.hidden) closePicker(); }, {passive: true});

  pane.append(
    h("header", {class: "mr-compose-head"}, title, saveState,
      h("div", {class: "mr-compose-tools"}, sideButton, iconButton("minus", "Minimise", () => { show("minimised"); DN.remember(); }), fullButton,
        iconButton("x", "Save and close", () => close()))),
    menubar, toolbar, findBar, docBar, scroller, foot, loading, filePicker,
    h("div", {class: "mr-drop", "aria-hidden": "true", html: `${icon("paperclip")}<span>Drop files to attach them</span>`}));

  C.editor = new DN.Editor(body, {onChange: () => changed(), hooks: {
    selection: () => scheduleState(),
    history: () => scheduleState(),
    link: (image) => DN.inserts.link(ed(), image),
    find: (replace) => finder.open(replace),
    shortcuts: () => shortcuts(),
    image: (file) => DN.inserts.picture(ed(), file),
    attach: (file) => attach([file]),
  }});
  body.addEventListener("focus", () => { C.lastFocus = "body"; });
  body.spellcheck = subject.spellcheck = store.get("dn-mail-spell", true);

  // The toolbar. Narrow windows move the less used tools under More.
  function tool(spec) {
    const b = h("button", {type: "button", class: "mr-tool", "aria-label": spec.label + (spec.key ? ` (${key(spec.key)})` : ""), title: spec.label + (spec.key ? ` (${key(spec.key)})` : ""),
      html: icon(spec.icon) + (spec.menu ? `<span class="mr-tool-caret">${icon("chevron-down")}</span>` : "") + (spec.swatch ? `<span class="mr-tool-swatch" style="background:${spec.swatch}"></span>` : ""),
      dataset: {id: spec.id, extra: spec.extra || ""}});
    if (spec.pressed) b.setAttribute("aria-pressed", "false");
    if (spec.menu) b.setAttribute("aria-haspopup", "menu");
    b.addEventListener("mousedown", (event) => event.preventDefault());
    b.addEventListener("click", () => (spec.menu ? menu(b, spec.menu(), {label: spec.label}) : spec.popover ? spec.popover(b) : spec.run()));
    b._item = {label: spec.label, icon: spec.icon, shortcut: spec.key && key(spec.key), run: spec.popover ? () => spec.popover(toolMore) : spec.run, children: spec.menu};
    b._spec = spec;
    return b;
  }

  function select(spec) {
    const node = h("select", {class: "mr-tool-select", "aria-label": spec.label, title: spec.label, dataset: {id: spec.id, extra: spec.extra || ""}},
      ...spec.options.map(([value, label]) => h("option", {value, text: label})));
    node.addEventListener("change", () => { spec.run(node.value); });
    node._item = {label: spec.label, icon: spec.icon, children: () => spec.options.map(([value, label]) => ({label, checked: node.value === String(value), style: spec.style?.(value), run: () => { node.value = value; spec.run(value); }}))};
    return node;
  }

  const sep = (extra = "") => h("span", {class: "mr-tool-sep", dataset: {extra}, "aria-hidden": "true"});
  const exec = (command, value) => () => ed().exec(command, value);
  const ALIGN = [["Left", "align-left", "justifyLeft", "Mod+Shift+L"], ["Centre", "align-center", "justifyCenter", "Mod+Shift+E"], ["Right", "align-right", "justifyRight", "Mod+Shift+R"], ["Justify", "align-justify", "justifyFull", "Mod+Shift+J"]];
  const alignItems = () => ALIGN.map(([label, name, command, k]) => ({label, icon: name, shortcut: key(k), run: exec(command)}));
  const spacingItems = () => [
    ...[["Single", "1.3"], ["1.15", "1.45"], ["1.5", "1.8"], ["Double", "2.3"]].map(([label, value]) => ({label, run: () => ed().setBlockStyle("lineHeight", value)})),
    {separator: true},
    {label: "Add space before paragraph", run: () => ed().setBlockStyle("marginTop", "14px")},
    {label: "Remove space before paragraph", run: () => ed().setBlockStyle("marginTop", "0")},
    {label: "Add space after paragraph", run: () => ed().setBlockStyle("marginBottom", "18px")},
    {label: "Remove space after paragraph", run: () => ed().setBlockStyle("marginBottom", "0")},
  ];
  const textColour = (anchor) => DN.colours(anchor, {title: "Text colour", none: "Default colour", onPick: (c) => ed().exec("foreColor", c || C.compose.design.text)});
  const highlight = (anchor) => DN.colours(anchor, {title: "Highlight colour", none: "No highlight", onPick: (c) => ed().exec("hiliteColor", c || "transparent")});
  const zoomSelect = select({id: "zoom", label: "Zoom", icon: "zoom-in", extra: "3", options: [[75, "75%"], [90, "90%"], [100, "100%"], [125, "125%"], [150, "150%"]], run: (v) => setZoom(Number(v))});
  zoomSelect.value = "100";
  const styleSelect = select({id: "style", label: "Paragraph style", icon: "pilcrow", options: STYLES, run: (v) => ed().formatBlock(v)});
  const fontSelect = select({id: "font", label: "Font", icon: "type", extra: "1", options: [["", "Font"], ...FONTS.map((f) => [f, f])], style: (v) => (v ? `font-family:${stack(v)}` : ""), run: (v) => v && ed().exec("fontName", v)});
  const sizeInput = h("input", {type: "text", inputmode: "numeric", class: "mr-size-input", "aria-label": "Font size in points", value: "11", maxlength: "2"});
  const stepSize = (step) => {
    const current = Number(sizeInput.value) || 11;
    const next = step > 0 ? SIZES.find((s) => s > current) || current + 2 : [...SIZES].reverse().find((s) => s < current) || Math.max(6, current - 1);
    sizeInput.value = next;
    ed().fontSize(next);
  };
  sizeInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter") { event.preventDefault(); ed().fontSize(sizeInput.value); }
    if (event.key === "ArrowUp" || event.key === "ArrowDown") { event.preventDefault(); stepSize(event.key === "ArrowUp" ? 1 : -1); }
  });
  sizeInput.addEventListener("change", () => ed().fontSize(sizeInput.value));
  const sizeBox = h("div", {class: "mr-size", dataset: {extra: "1"}, role: "group", "aria-label": "Font size"},
    iconButton("minus", "Smaller text", () => stepSize(-1)), sizeInput, iconButton("plus", "Larger text", () => stepSize(1)));
  sizeBox._item = {label: "Text size", icon: "type", children: () => SIZES.map((s) => ({label: `${s} pt`, checked: Number(sizeInput.value) === s, run: () => { sizeInput.value = s; ed().fontSize(s); }}))};
  const toolMore = h("button", {type: "button", class: "mr-tool mr-tool-more", "aria-label": "More tools", title: "More tools", "aria-haspopup": "menu", html: icon("ellipsis")});
  toolMore.addEventListener("mousedown", (event) => event.preventDefault());
  toolMore.addEventListener("click", () => overflow(toolsBox, toolMore, [
    {label: "Strikethrough", icon: "strikethrough", shortcut: key("Mod+Shift+X"), run: exec("strikeThrough")},
    {label: "Superscript", icon: "superscript", run: exec("superscript")},
    {label: "Subscript", icon: "subscript", run: exec("subscript")},
    {label: "Button", icon: "button", run: () => DN.inserts.button(ed())},
    {label: "Symbols", icon: "omega", run: () => DN.inserts.symbols(ed(), toolMore)},
    {label: "Equation", icon: "sigma", run: () => DN.inserts.equation(ed())},
    {label: "Chart", icon: "chart", run: () => DN.inserts.chart(ed())},
    {label: "Drawing", icon: "pen-tool", run: () => DN.inserts.drawing(ed())},
    {label: "Horizontal line", icon: "divider", run: insertRule},
    {label: "Page break", icon: "page-break", run: insertPageBreak},
  ]));

  const tools = {
    bold: tool({id: "bold", icon: "bold", label: "Bold", key: "Mod+B", pressed: () => ed().state("bold"), run: exec("bold")}),
    italic: tool({id: "italic", icon: "italic", label: "Italic", key: "Mod+I", pressed: () => ed().state("italic"), run: exec("italic")}),
    underline: tool({id: "underline", icon: "underline", label: "Underline", key: "Mod+U", pressed: () => ed().state("underline"), run: exec("underline")}),
    ul: tool({id: "ul", icon: "list", label: "Bulleted list", key: "Mod+Shift+8", pressed: () => listKind() === "ul", run: () => ed().list("ul")}),
    ol: tool({id: "ol", icon: "list-ordered", label: "Numbered list", key: "Mod+Shift+7", extra: "1", pressed: () => listKind() === "ol", run: () => ed().list("ol")}),
    check: tool({id: "check", icon: "list-checks", label: "Checklist", key: "Mod+Shift+9", extra: "2", pressed: () => listKind() === "check", run: () => ed().list("check")}),
    undo: tool({id: "undo", icon: "undo", label: "Undo", key: "Mod+Z", run: () => ed().undo()}),
    redo: tool({id: "redo", icon: "redo", label: "Redo", key: "Mod+Y", run: () => ed().redo()}),
  };
  toolsBox.append(
    tools.undo, tools.redo,
    tool({id: "print", icon: "printer", label: "Print", key: "Mod+P", extra: "3", run: () => print()}),
    tool({id: "spell", icon: "spell-check", label: "Spell check", extra: "3", run: () => spellcheck(!body.spellcheck)}),
    tool({id: "paint", icon: "paintbrush", label: "Copy formatting", extra: "2", run: () => ed().startPaint()}),
    sep("3"), zoomSelect, sep("3"), styleSelect, sep("1"), fontSelect, sep("1"), sizeBox, sep(),
    tools.bold, tools.italic, tools.underline,
    tool({id: "colour", icon: "baseline", label: "Text colour", extra: "1", popover: textColour}),
    tool({id: "highlight", icon: "highlighter", label: "Highlight colour", extra: "2", popover: highlight}),
    sep(),
    tool({id: "link", icon: "link", label: "Insert link", key: "Mod+K", run: () => DN.inserts.link(ed())}),
    tool({id: "image", icon: "image", label: "Insert picture", extra: "1", run: () => DN.inserts.picture(ed())}),
    tool({id: "table", icon: "table", label: "Insert table", extra: "2", popover: (anchor) => DN.tables.picker(ed(), anchor)}),
    tool({id: "field", icon: "braces", label: "Insert a field", run: () => fieldPicker(toolbar.querySelector('[data-id="field"]'), (n) => insertField(n, "body"))}),
    sep(),
    tool({id: "align", icon: "align-left", label: "Align", extra: "1", menu: alignItems}),
    tool({id: "spacing", icon: "line-height", label: "Line and paragraph spacing", extra: "2", menu: spacingItems}),
    tools.check, tools.ul, tools.ol,
    tool({id: "outdent", icon: "outdent", label: "Decrease indent", key: "Mod+[", extra: "3", run: exec("outdent")}),
    tool({id: "indent", icon: "indent", label: "Increase indent", key: "Mod+]", extra: "3", run: exec("indent")}),
    sep("2"),
    tool({id: "clear", icon: "remove-formatting", label: "Clear formatting", key: "Mod+\\", extra: "2", run: () => ed().clearFormatting()}));
  toolbar.append(toolsBox, toolMore);

  // More: whatever the window has no room for (hidden, or cut off at the edge), then the extras.
  function overflow(container, anchor, extras) {
    const edge = container.getBoundingClientRect().right + 1;
    const hidden = [...container.querySelectorAll("[data-extra]")].filter((node) => node._item && (!node.getClientRects().length || node.getBoundingClientRect().right > edge));
    menu(anchor, [...hidden.map((node) => node._item), ...(hidden.length && extras.length ? [{separator: true}] : []), ...extras], {label: "More", align: "end"});
  }

  function listKind() {
    const list = ed().currentBlock()?.closest("ul,ol");
    if (!list || !ed().root.contains(list)) return "";
    return list.dataset.type === "checklist" ? "check" : list.tagName.toLowerCase();
  }

  let stateFrame = 0;
  function scheduleState() {
    cancelAnimationFrame(stateFrame);
    stateFrame = requestAnimationFrame(updateState);
  }
  function updateState() {
    if (!C.open) return;
    const editor = ed();
    Object.values(tools).forEach((b) => { if (b._spec.pressed) b.setAttribute("aria-pressed", String(!!b._spec.pressed())); });
    tools.undo.disabled = editor.index <= 0 && editor.stack[editor.index]?.html === editor.root.innerHTML;
    tools.redo.disabled = editor.index >= editor.stack.length - 1;
    const block = editor.currentBlock();
    const tag = block?.closest("h1,h2,h3,blockquote,pre")?.tagName.toLowerCase() || "p";
    styleSelect.value = STYLES.some(([t]) => t === tag) ? tag : "p";
    const node = editor.range?.startContainer?.nodeType === 3 ? editor.range.startContainer.parentElement : editor.range?.startContainer;
    if (node && editor.root.contains(node)) {
      const style = getComputedStyle(node);
      const font = style.fontFamily.split(",")[0].replace(/["']/g, "").trim();
      fontSelect.value = FONTS.includes(font) ? font : "";
      if (document.activeElement !== sizeInput) sizeInput.value = Math.round(parseFloat(style.fontSize) * 0.75);
      const align = getComputedStyle(block || node).textAlign;
      const alignTool = toolbar.querySelector('[data-id="align"]');
      const name = {center: "align-center", right: "align-right", justify: "align-justify"}[align] || "align-left";
      alignTool.innerHTML = icon(name) + `<span class="mr-tool-caret">${icon("chevron-down")}</span>`;
    }
  }

  // The menu bar, as in a document editor.
  const MENUS = ["File", "Edit", "View", "Insert", "Format", "Tools", "Help"];
  const menuButtons = {};
  for (const name of MENUS) {
    const b = h("button", {type: "button", class: "mr-menubar-item", role: "menuitem", "aria-haspopup": "menu", "aria-expanded": "false", text: name, tabindex: name === "File" ? "0" : "-1"});
    b.addEventListener("mousedown", (event) => event.preventDefault());
    b.addEventListener("click", () => openMenu(name));
    b.addEventListener("mouseenter", () => { if (document.querySelector(".mr-menu") && Object.values(menuButtons).some((x) => x.getAttribute("aria-expanded") === "true") && b.getAttribute("aria-expanded") !== "true") openMenu(name); });
    b.addEventListener("keydown", (event) => {
      const i = MENUS.indexOf(name);
      if (event.key === "ArrowRight" || event.key === "ArrowLeft") { event.preventDefault(); const next = menuButtons[MENUS[(i + (event.key === "ArrowRight" ? 1 : -1) + MENUS.length) % MENUS.length]]; next.focus(); }
      if (event.key === "ArrowDown") { event.preventDefault(); openMenu(name); }
    });
    menuButtons[name] = b;
    menubar.append(b);
  }

  function openMenu(name) {
    const node = menu(menuButtons[name], menuItems(name), {label: name});
    node.addEventListener("keydown", (event) => {
      if ((event.key === "ArrowRight" && !document.activeElement?.getAttribute("aria-haspopup")) || event.key === "ArrowLeft") {
        event.preventDefault();
        const i = MENUS.indexOf(name);
        openMenu(MENUS[(i + (event.key === "ArrowRight" ? 1 : -1) + MENUS.length) % MENUS.length]);
      }
    });
  }

  function fieldMenu() {
    return config.fields.map((group) => ({label: group.label, icon: "braces", children: group.fields.map((f) => ({label: f.label, detail: `{{${f.name}}}`, run: () => insertField(f.name)}))}));
  }

  function blockMenu() {
    return config.blocks.map((b) => ({label: b.name, icon: b.icon, run: () => ed().insertHtml(b.html, {block: true})}));
  }

  const insertRule = () => ed().insertHtml('<hr style="border:0;border-top:1px solid #d8e1ed;margin:22px 0"><p><br></p>', {block: true});
  const insertPageBreak = () => ed().insertHtml('<div class="dn-pagebreak" data-pagebreak="1"></div><p><br></p>', {block: true});
  const columns = (count) => ed().insertHtml(config.blocks.find((b) => b.id === (count === 3 ? "columns3" : "columns")).html, {block: true});
  const listStyle = (value) => () => {
    const list = ed().currentBlock()?.closest("ul,ol");
    if (!list) { toast("Put the cursor in a list first.", {tone: "bad"}); return; }
    ed().snapshot();
    list.style.listStyleType = value;
    ed().changed();
  };

  function menuItems(name) {
    const e = ed();
    const inTable = !!DN.tables.cell(e);
    const anchor = menuButtons[name];
    const items = {
      File: [
        {label: "New message", icon: "square-pen", run: () => start()},
        {label: "Layouts…", icon: "layout", run: () => T.gallery()},
        {label: "Save as a template…", icon: "layers", run: () => T.saveCurrent()},
        {separator: true},
        {label: "Save now", icon: "save", shortcut: key("Mod+S"), run: saveNow},
        {label: "Attach files…", icon: "paperclip", run: () => filePicker.click()},
        {separator: true},
        {label: "Document view", checked: C.docMode, run: () => setDocument(!C.docMode)},
        {label: "Download as PDF", icon: "file-down", run: () => makePdf("download")},
        {label: "Attach as PDF", icon: "paperclip", run: () => makePdf("attach")},
        {label: "Print", icon: "printer", shortcut: key("Mod+P"), run: print},
        {separator: true},
        {label: "Preview as a recipient", icon: "eye", run: () => DN.sender.preview(api_)},
        {label: "Send a test to me", icon: "mail", run: () => DN.sender.test(api_)},
        {label: "Schedule send…", icon: "calendar-clock", run: () => DN.sender.schedule(api_)},
        {separator: true},
        {label: "Discard draft", icon: "trash-2", run: () => discard()},
      ],
      Edit: [
        {label: "Undo", icon: "undo", shortcut: key("Mod+Z"), run: () => e.undo()},
        {label: "Redo", icon: "redo", shortcut: key("Mod+Y"), run: () => e.redo()},
        {separator: true},
        {label: "Cut", shortcut: key("Mod+X"), run: () => { e.focus(); document.execCommand("cut"); }},
        {label: "Copy", icon: "copy", shortcut: key("Mod+C"), run: () => { e.focus(); document.execCommand("copy"); }},
        {label: "Paste", shortcut: key("Mod+V"), run: () => toast(`Press ${key("Mod+V")} to paste. Browsers only let the keyboard paste.`)},
        {label: "Select all", shortcut: key("Mod+A"), run: () => { e.focus(); document.execCommand("selectAll"); }},
        {separator: true},
        {label: "When pasting", children: [
          {label: "Keep the structure, drop odd styles", checked: e.cleanPaste === true, run: () => setPaste(true)},
          {label: "Keep colours and emphasis too", checked: e.cleanPaste === false, run: () => setPaste(false)},
          {label: "Plain text only", checked: e.cleanPaste === "plain", run: () => setPaste("plain")},
        ]},
        {separator: true},
        {label: "Find and replace", icon: "replace", shortcut: key("Mod+H"), run: () => finder.open(true)},
      ],
      View: [
        {label: "Full screen", checked: C.mode === "full", run: () => show(C.mode === "full" ? "normal" : "full")},
        {label: "Side panel", checked: !C.sideClosed, run: () => toggleSide()},
        {label: "Folders", checked: !root.classList.contains("is-folders-closed"), run: () => root.querySelector("[data-action=toggle-folders]").click()},
        {separator: true},
        {label: "Zoom", icon: "zoom-in", children: [75, 90, 100, 125, 150].map((z) => ({label: `${z}%`, checked: C.zoom === z, run: () => setZoom(z)}))},
        {label: "Word count while typing", checked: store.get("dn-mail-words", false), run: () => { store.set("dn-mail-words", !store.get("dn-mail-words", false)); countWords(); }},
        {label: "Document view", checked: C.docMode, run: () => setDocument(!C.docMode)},
        {separator: true},
        {label: "Preview on a computer", icon: "monitor", run: () => DN.sender.preview(api_, {device: "desktop"})},
        {label: "Preview on a phone", icon: "smartphone", run: () => DN.sender.preview(api_, {device: "mobile"})},
      ],
      Insert: [
        {label: "Picture", icon: "image", children: [
          {label: "Upload from this computer", icon: "upload", run: () => DN.inserts.picture(e)},
          {label: "From a web address", icon: "globe", run: () => DN.inserts.webPicture(e)}]},
        {label: "Table…", icon: "table", run: () => DN.tables.picker(e, anchor)},
        {label: "Link", icon: "link", shortcut: key("Mod+K"), run: () => DN.inserts.link(e)},
        {label: "Button", icon: "button", run: () => DN.inserts.button(e)},
        {label: "Field", icon: "braces", children: fieldMenu},
        {label: "Block", icon: "blocks", children: blockMenu},
        {label: "Columns", icon: "columns", children: [{label: "Two columns", run: () => columns(2)}, {label: "Three columns", run: () => columns(3)}]},
        {label: "Horizontal line", icon: "divider", run: insertRule},
        {separator: true},
        {label: "Chart…", icon: "chart", run: () => DN.inserts.chart(e)},
        {label: "Drawing…", icon: "pen-tool", run: () => DN.inserts.drawing(e)},
        {label: "Equation…", icon: "sigma", run: () => DN.inserts.equation(e)},
        {label: "Symbol", icon: "omega", run: () => DN.inserts.symbols(e, anchor)},
        {separator: true},
        {label: "Signature", icon: "signature", run: () => DN.inserts.signature(e, anchor)},
        {label: "Signature request…", icon: "file-signature", run: () => DN.inserts.esign(e)},
        {label: "Internal note…", icon: "sticky-note", run: () => DN.inserts.note(e)},
        {label: "Page break", icon: "page-break", run: insertPageBreak},
        {label: "Space", icon: "spacer", run: () => e.insertHtml('<div data-block="spacer" style="height:24px"></div>', {block: true})},
      ],
      Format: [
        {label: "Text", icon: "bold", children: [
          {label: "Bold", icon: "bold", shortcut: key("Mod+B"), run: exec("bold")},
          {label: "Italic", icon: "italic", shortcut: key("Mod+I"), run: exec("italic")},
          {label: "Underline", icon: "underline", shortcut: key("Mod+U"), run: exec("underline")},
          {label: "Strikethrough", icon: "strikethrough", shortcut: key("Mod+Shift+X"), run: exec("strikeThrough")},
          {label: "Superscript", icon: "superscript", run: exec("superscript")},
          {label: "Subscript", icon: "subscript", run: exec("subscript")},
          {separator: true},
          {label: "Text colour…", icon: "baseline", run: () => textColour(anchor)},
          {label: "Highlight colour…", icon: "highlighter", run: () => highlight(anchor)}]},
        {label: "Paragraph styles", icon: "pilcrow", children: STYLES.map(([tag, label]) => ({label, shortcut: {p: key("Mod+Alt+0"), h1: key("Mod+Alt+1"), h2: key("Mod+Alt+2"), h3: key("Mod+Alt+3")}[tag], run: () => e.formatBlock(tag)}))},
        {label: "Align and indent", icon: "align-left", children: () => [...alignItems(), {separator: true},
          {label: "Increase indent", icon: "indent", shortcut: key("Mod+]"), run: exec("indent")}, {label: "Decrease indent", icon: "outdent", shortcut: key("Mod+["), run: exec("outdent")}]},
        {label: "Line and paragraph spacing", icon: "line-height", children: spacingItems},
        {label: "Bullets and numbering", icon: "list", children: [
          {label: "Bulleted list", icon: "list", run: () => e.list("ul")}, {label: "Numbered list", icon: "list-ordered", run: () => e.list("ol")}, {label: "Checklist", icon: "list-checks", run: () => e.list("check")},
          {separator: true},
          {label: "Bullet style", children: [["Filled circle", "disc"], ["Open circle", "circle"], ["Square", "square"]].map(([l, v]) => ({label: l, run: listStyle(v)}))},
          {label: "Number style", children: [["1, 2, 3", "decimal"], ["a, b, c", "lower-alpha"], ["A, B, C", "upper-alpha"], ["i, ii, iii", "lower-roman"], ["I, II, III", "upper-roman"]].map(([l, v]) => ({label: l, run: listStyle(v)}))}]},
        {label: "Columns", icon: "columns", children: [{label: "Two columns", run: () => columns(2)}, {label: "Three columns", run: () => columns(3)}]},
        {label: "Borders and shading", icon: "square-dashed", children: [
          {label: "Box around the paragraph", run: () => { e.setBlockStyle("border", "1px solid #d8e1ed"); e.setBlockStyle("padding", "10px 14px"); e.setBlockStyle("borderRadius", "6px"); }},
          {label: "Line on the left", run: () => { e.setBlockStyle("borderLeft", `4px solid ${C.compose.design.accent}`); e.setBlockStyle("paddingLeft", "12px"); }},
          {label: "Remove borders", run: () => { e.setBlockStyle("border", ""); e.setBlockStyle("borderLeft", ""); e.setBlockStyle("padding", ""); }},
          {separator: true},
          {label: "Shade the paragraph…", icon: "palette", run: () => DN.colours(anchor, {title: "Paragraph shading", none: "No shading", onPick: (c) => { e.setBlockStyle("backgroundColor", c); e.setBlockStyle("padding", c ? "10px 14px" : ""); }})}]},
        {label: "Table", icon: "table", disabled: !inTable, children: () => [
          {label: "Add a row above", run: () => DN.tables.addRow(e, "above")}, {label: "Add a row below", run: () => DN.tables.addRow(e, "below")},
          {label: "Add a column to the left", run: () => DN.tables.addColumn(e, "left")}, {label: "Add a column to the right", run: () => DN.tables.addColumn(e, "right")},
          {separator: true},
          {label: "Shade this cell…", icon: "palette", run: () => DN.colours(anchor, {title: "Cell shading", none: "No shading", onPick: (c) => DN.tables.shade(e, c)})},
          {label: "Show borders", run: () => DN.tables.borders(e, true)}, {label: "Hide borders", run: () => DN.tables.borders(e, false)},
          {separator: true},
          {label: "Delete this row", run: () => DN.tables.removeRow(e)}, {label: "Delete this column", run: () => DN.tables.removeColumn(e)}, {label: "Delete the table", icon: "trash-2", run: () => DN.tables.removeTable(e)}]},
        {separator: true},
        {label: "Clear formatting", icon: "remove-formatting", shortcut: key("Mod+\\"), run: () => e.clearFormatting()},
      ],
      Tools: [
        {label: "Spell check", checked: body.spellcheck, run: () => spellcheck(!body.spellcheck)},
        {label: "Word count", icon: "type", shortcut: key("Mod+Shift+C"), run: wordCountDialog},
        {label: "Find and replace", icon: "replace", shortcut: key("Mod+H"), run: () => finder.open(true)},
        {separator: true},
        {label: "Check before sending…", icon: "circle-check", run: () => DN.sender.review(api_)},
        {label: "Preview as a recipient", icon: "eye", run: () => DN.sender.preview(api_)},
        {label: "Send a test to me", icon: "mail", run: () => DN.sender.test(api_)},
        {separator: true},
        {label: "Save the selection as a block…", icon: "blocks", run: () => DN.inserts.saveBlock(e)},
        {label: "Your saved blocks…", icon: "blocks", run: () => DN.inserts.manageSnippets("block")},
        {label: "Your signatures…", icon: "signature", run: () => DN.inserts.manageSnippets("signature")},
      ],
      Help: [
        {label: "Keyboard shortcuts", icon: "keyboard", shortcut: key("Mod+/"), run: shortcuts},
        {label: "How fields work", icon: "braces", run: helpFields},
        {label: "Sending to groups", icon: "users-round", run: helpGroups},
      ],
    };
    return items[name];
  }

  function setPaste(mode) {
    ed().cleanPaste = mode;
    store.set("dn-mail-paste", mode);
    toast({true: "Pasting keeps the structure and drops odd styles.", false: "Pasting keeps colours and emphasis.", plain: "Pasting brings in plain text only."}[String(mode)]);
  }
  ed().cleanPaste = store.get("dn-mail-paste", true);

  function spellcheck(on) {
    body.spellcheck = subject.spellcheck = on;
    store.set("dn-mail-spell", on);
    // Browsers only redraw spelling marks when the text is touched again.
    body.innerHTML = body.innerHTML;
    DN.dress(body);
    toast(on ? "Spell check is on." : "Spell check is off.");
  }

  function setZoom(value) {
    C.zoom = value;
    zoomBox.style.zoom = value / 100;
    zoomSelect.value = String(value);
  }

  function countWords() {
    const on = store.get("dn-mail-words", false);
    wordCount.hidden = !on;
    if (on && C.open) {
      const count = ed().wordCount();
      wordCount.textContent = plural(count.words, "word");
    }
  }
  const countWordsSoon = debounce(countWords, 400);

  function wordCountDialog() {
    const count = ed().wordCount();
    const words = ed().selectedText() ? (ed().selectedText().match(/[\p{L}\p{N}'’-]+/gu) || []).length : null;
    dialog({title: "Word count", body: h("dl", {class: "mr-facts"},
      ...(words !== null ? [h("dt", {text: "Words selected"}), h("dd", {text: String(words)})] : []),
      h("dt", {text: "Words"}), h("dd", {text: String(count.words)}),
      h("dt", {text: "Characters, without spaces"}), h("dd", {text: String(count.characters)}),
      h("dt", {text: "Paragraphs"}), h("dd", {text: String(count.paragraphs)}),
      h("dt", {text: "Subject"}), h("dd", {text: `${subjectText().length} characters${subjectText().length > 70 ? ". Phones may cut it short." : ""}`}))});
  }

  function shortcuts() {
    const rows = [
      ["Bold, italic, underline", "Mod+B · Mod+I · Mod+U"], ["Insert a link", "Mod+K"], ["Undo, redo", "Mod+Z · Mod+Y"],
      ["Find, find and replace", "Mod+F · Mod+H"], ["Numbered, bulleted list, checklist", "Mod+Shift+7 · 8 · 9"],
      ["Align left, centre, right, justify", "Mod+Shift+L · E · R · J"], ["Normal text, heading 1 to 3", "Mod+Alt+0 · 1 · 2 · 3"],
      ["Indent, outdent", "Mod+] · Mod+["], ["Clear formatting", "Mod+\\"], ["Insert a field or a DigiNorth record", "@"], ["Insert a block", "/"],
      ["Save now", "Mod+S"], ["Send", "Mod+Enter"], ["Leave full screen", "Escape"], ["New message, from the mailbox", "C"], ["Search mail, from the mailbox", "/"],
    ];
    dialog({title: "Keyboard shortcuts", wide: true, body: h("table", {class: "mr-shortcuts"}, h("tbody", {}, ...rows.map(([what, combo]) =>
      h("tr", {}, h("th", {scope: "row", text: what}), h("td", {}, ...combo.split(" · ").map((c, i) => [i ? " · " : "", h("kbd", {text: key(c)})])))))) });
  }

  function helpFields() {
    dialog({title: "How fields work", wide: true, body: `<div class="mr-prose"><p>A field is a blue label such as <span class="dn-field">First name</span>. When the email goes out, each person sees their own details in its place.</p>
      <ul><li><strong>Recipient, task, cohort and application</strong> fields are worked out for each person. Writing to “people who still need to submit” a task fills in each person’s own task, due date and link.</li>
      <li><strong>Project, meeting and announcement</strong> fields come from the group you chose, or from the record you pick under Fields in the side panel. Green labels are fields from a record.</li>
      <li>Type <kbd>@</kbd> in the message to insert a field or pick a record, and <kbd>/</kbd> for a block.</li>
      <li>Before sending, the check lists anyone missing a detail. Leave them out, or give a value to use instead.</li></ul></div>`});
  }

  function helpGroups() {
    dialog({title: "Sending to groups", wide: true, body: `<div class="mr-prose"><p>Type a cohort, task, project or meeting in To, or choose <strong>Groups</strong> to browse, for example Programmes, then Software Development, then Cohort A, then Members with unfinished work.</p>
      <ul><li>Everyone is counted once, even if they are in several groups or you typed their address too.</li>
      <li>Click a group to see who is in it and leave people out.</li><li>Messages to groups always go as private copies, so nobody sees anyone else’s address.</li>
      <li>A scheduled message checks its groups again when it is time, and skips people who no longer belong. Nobody new is added.</li></ul></div>`});
  }

  // Find and replace
  const finder = (() => {
    const input = h("input", {type: "search", placeholder: "Find in the message", "aria-label": "Find", autocomplete: "off"});
    const replaceInput = h("input", {type: "text", placeholder: "Replace with", "aria-label": "Replace with", autocomplete: "off"});
    const matchCase = h("input", {type: "checkbox", "aria-label": "Match case"});
    const count = h("span", {class: "mr-find-count", "aria-live": "polite"});
    const replaceRow = h("span", {class: "mr-find-replace"}, replaceInput,
      h("button", {type: "button", class: "button quiet small", text: "Replace", onclick: () => self.replace()}),
      h("button", {type: "button", class: "button quiet small", text: "Replace all", onclick: () => self.replaceAll()}));
    findBar.append(h("span", {class: "mr-find-icon", html: icon("search")}), input, count,
      iconButton("arrow-up", "Previous match", () => self.go(-1)), iconButton("arrow-down", "Next match", () => self.go(1)),
      h("label", {class: "mr-check small"}, matchCase, h("span", {text: "Match case"})), replaceRow,
      iconButton("x", "Close find", () => self.close()));
    const supported = typeof Highlight !== "undefined" && CSS.highlights;
    const self = {
      matches: [], index: -1,
      open(replace) {
        findBar.hidden = false;
        replaceRow.hidden = !replace;
        const selected = ed().selectedText();
        if (selected && selected.length < 80 && !selected.includes("\n")) input.value = selected;
        input.focus();
        input.select();
        this.search();
      },
      close() {
        findBar.hidden = true;
        if (supported) { CSS.highlights.delete("mr-find"); CSS.highlights.delete("mr-find-current"); }
        ed().focus();
      },
      search() {
        this.matches = [];
        const q = input.value;
        if (q) {
          const pattern = new RegExp(q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), matchCase.checked ? "g" : "gi");
          const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT, {acceptNode: (n) => (n.parentElement.closest(".dn-field,.dn-note") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT)});
          for (let node = walker.nextNode(); node; node = walker.nextNode()) {
            for (const m of node.data.matchAll(pattern)) {
              const range = document.createRange();
              range.setStart(node, m.index);
              range.setEnd(node, m.index + m[0].length);
              this.matches.push(range);
            }
          }
        }
        this.index = this.matches.length ? 0 : -1;
        this.paint();
      },
      paint() {
        count.textContent = input.value ? (this.matches.length ? `${this.index + 1} of ${this.matches.length}` : "No matches") : "";
        if (!supported) return;
        CSS.highlights.set("mr-find", new Highlight(...this.matches));
        if (this.matches[this.index]) CSS.highlights.set("mr-find-current", new Highlight(this.matches[this.index]));
        else CSS.highlights.delete("mr-find-current");
        this.matches[this.index]?.startContainer.parentElement?.scrollIntoView({block: "center", behavior: "smooth"});
      },
      go(step) {
        if (!this.matches.length) return;
        this.index = (this.index + step + this.matches.length) % this.matches.length;
        this.paint();
        if (!supported) {
          const range = this.matches[this.index];
          getSelection().removeAllRanges();
          getSelection().addRange(range);
        }
      },
      replace() {
        const range = this.matches[this.index];
        if (!range) return;
        ed().snapshot();
        range.deleteContents();
        range.insertNode(document.createTextNode(replaceInput.value));
        const at = this.index;
        ed().changed();
        this.search();
        this.index = Math.min(at, this.matches.length - 1);
        this.paint();
      },
      replaceAll() {
        if (!this.matches.length) return;
        const total = this.matches.length;
        ed().snapshot();
        for (const range of [...this.matches].reverse()) { range.deleteContents(); range.insertNode(document.createTextNode(replaceInput.value)); }
        body.normalize();
        ed().changed();
        this.search();
        toast(`Replaced ${plural(total, "match", "matches")}.`, {action: {label: "Undo", run: () => { ed().undo(); this.search(); }}});
      },
    };
    input.addEventListener("input", () => self.search());
    matchCase.addEventListener("change", () => self.search());
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter") { event.preventDefault(); self.go(event.shiftKey ? -1 : 1); }
      if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); self.close(); }
    });
    replaceInput.addEventListener("keydown", (event) => {
      if (event.key === "Enter") { event.preventDefault(); self.replace(); }
      if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); self.close(); }
    });
    return self;
  })();

  // Document view: a page with its size, margins, header and footer, made into a PDF on the server.
  const PAGES = {A4: [794, 1123], Letter: [816, 1056]};
  const docControls = (() => {
    const pick = (label, name, options) => {
      const node = h("select", {"aria-label": label}, ...options.map(([v, l]) => h("option", {value: v, text: l})));
      node.addEventListener("change", () => { C.compose.document[name] = name === "margin" ? Number(node.value) : node.value; applyPage(); changed(); });
      return node;
    };
    const sizeSel = pick("Page size", "size", [["A4", "A4"], ["Letter", "Letter"]]);
    const orientation = pick("Orientation", "orientation", [["portrait", "Portrait"], ["landscape", "Landscape"]]);
    const margin = pick("Margins", "margin", [[12, "Narrow margins"], [20, "Normal margins"], [30, "Wide margins"]]);
    const headerInput = h("input", {type: "text", placeholder: "Header", "aria-label": "Header text", maxlength: "200"});
    const footerInput = h("input", {type: "text", placeholder: "Footer", "aria-label": "Footer text", maxlength: "200"});
    const numbers = h("input", {type: "checkbox"});
    headerInput.addEventListener("input", () => { C.compose.document.header = headerInput.value; applyPage(); changed(); });
    footerInput.addEventListener("input", () => { C.compose.document.footer = footerInput.value; applyPage(); changed(); });
    numbers.addEventListener("change", () => { C.compose.document.numbers = numbers.checked; applyPage(); changed(); });
    docBar.append(h("span", {class: "mr-docbar-title", html: `${icon("file-text")}<span>Document</span>`}), sizeSel, orientation, margin, headerInput, footerInput,
      h("label", {class: "mr-check small"}, numbers, h("span", {text: "Page numbers"})),
      h("span", {class: "mr-docbar-actions"},
        h("button", {type: "button", class: "button quiet small", html: `${icon("eye")}<span>Preview PDF</span>`, onclick: () => makePdf("preview")}),
        h("button", {type: "button", class: "button quiet small", html: `${icon("file-down")}<span>Download</span>`, onclick: () => makePdf("download")}),
        h("button", {type: "button", class: "button small", html: `${icon("paperclip")}<span>Attach PDF</span>`, onclick: () => makePdf("attach")}),
        h("button", {type: "button", class: "button quiet small", html: `${icon("printer")}<span>Print</span>`, onclick: print}),
        iconButton("x", "Back to the email view", () => setDocument(false))),
      h("p", {class: "mr-docbar-note", text: "The PDF is the same for everyone, so fields show their names. Page breaks show as dashed lines."}));
    return {fill() { const d = C.compose.document; sizeSel.value = d.size; orientation.value = d.orientation; margin.value = String(d.margin); headerInput.value = d.header || ""; footerInput.value = d.footer || ""; numbers.checked = d.numbers !== false; }};
  })();

  function setDocument(on) {
    C.docMode = on;
    pane.classList.toggle("is-document", on);
    docBar.hidden = !on;
    if (on) docControls.fill();
    applyPage();
  }

  function applyPage() {
    if (!C.compose) return;
    const d = C.compose.document;
    if (!C.docMode) {
      paper.style.width = paper.style.minHeight = paper.style.padding = "";
      pageHead.textContent = pageFoot.textContent = "";
      applyDesign();
      return;
    }
    const [w, hgt] = PAGES[d.size] || PAGES.A4;
    const [width, height] = d.orientation === "landscape" ? [hgt, w] : [w, hgt];
    const margin = Math.round((Number(d.margin) || 20) * 3.78);
    paper.style.maxWidth = "none";
    paper.style.width = `${width}px`;
    paper.style.minHeight = `${height}px`;
    paper.style.padding = `${margin}px`;
    paper.style.background = "#ffffff";
    desk.style.background = "#e8edf4";
    pageHead.textContent = d.header || "";
    pageFoot.textContent = [d.footer, d.numbers !== false ? "Page 1" : ""].filter(Boolean).join("   ·   ");
  }

  async function makePdf(action) {
    const options = {...C.compose.document, title: subjectText() || "Document", filename: (subjectText() || "document").replace(/\{\{[a-z_]+\}\}/g, "").trim() || "document"};
    const html = ed().html();
    const working = toast(action === "attach" ? "Making the PDF and attaching it…" : "Making the PDF…", {timeout: 0});
    try {
      if (action === "attach") {
        await flush();
        const item = await api("/dashboard/mail/api/pdf/", {body: {html, options, attach: true, mail: C.key}});
        C.files.push({key: item.key, name: item.name, size: item.size, done: true});
        renderFiles();
        changed();
        working.remove();
        toast(`Attached ${item.name}.`);
        return;
      }
      const response = await api("/dashboard/mail/api/pdf/", {body: {html, options}});
      const url = URL.createObjectURL(await response.blob());
      working.remove();
      const download = () => { const a = h("a", {href: url, download: `${options.filename}.pdf`}); document.body.append(a); a.click(); a.remove(); };
      if (action === "download") { download(); setTimeout(() => URL.revokeObjectURL(url), 60000); return; }
      await dialog({title: "PDF preview", size: "large", body: h("iframe", {class: "mr-pdf-frame", src: url, title: "PDF preview"}), actions: [
        {label: "Close", value: null}, {label: "Download", icon: "file-down", run: () => { download(); return false; }},
        {label: "Attach to this message", icon: "paperclip", primary: true, run: () => { makePdf("attach"); return true; }}]});
      URL.revokeObjectURL(url);
    } catch (error) {
      working.remove();
      toast(error.message, {tone: "bad"});
    }
  }

  function print() {
    const frame = h("iframe", {class: "mr-print-frame", title: "Print", "aria-hidden": "true", tabindex: "-1"});
    document.body.append(frame);
    frame.srcdoc = DN.frameDoc(ed().html(), C.compose.design, {page: C.compose.document, title: subjectText()});
    frame.addEventListener("load", () => {
      const win = frame.contentWindow;
      win.addEventListener("afterprint", () => frame.remove());
      setTimeout(() => frame.remove(), 120000);
      win.focus();
      win.print();
    }, {once: true});
  }

  // Design: the colours, font and width of the email.
  function applyDesign() {
    if (!C.compose || C.docMode) return;
    const d = C.compose.design;
    desk.style.background = d.background;
    paper.style.background = d.paper;
    paper.style.maxWidth = `${d.width}px`;
    paper.style.color = d.text;
    paper.style.fontFamily = stack(d.font);
    paper.style.fontSize = `${d.size}px`;
    paper.style.setProperty("--accent", d.accent);
  }

  // Attachments
  function renderFiles() {
    filesBox.hidden = !C.files.length;
    const total = C.files.reduce((sum, f) => sum + (f.error ? 0 : f.size), 0);
    filesBox.replaceChildren(...C.files.map((item) => h("li", {class: `mr-attachment${item.error ? " is-bad" : ""}${item.done ? "" : " is-loading"}`},
      h("span", {class: "mr-attachment-icon", html: icon(item.error ? "circle-alert" : "paperclip")}),
      h("span", {class: "mr-attachment-name", title: item.name, text: item.name}),
      h("small", {text: item.error || (item.done ? size(item.size) : `${Math.round((item.progress || 0) * 100)}% of ${size(item.size)}`)}),
      !item.done && !item.error ? h("progress", {max: 1, value: item.progress || 0, "aria-label": `Uploading ${item.name}`}) : "",
      item.error && item.file ? h("button", {type: "button", class: "mr-link", text: "Try again", onclick: () => { C.files = C.files.filter((f) => f !== item); attach([item.file]); }}) : "",
      item.done ? h("a", {class: "mr-icon-button", href: `/dashboard/mail/api/file/${item.key}/`, "aria-label": `Download ${item.name}`, title: "Download", html: icon("download")}) : "",
      h("button", {type: "button", class: "mr-icon-button", "aria-label": `${item.done || item.error ? "Remove" : "Stop uploading"} ${item.name}`, title: "Remove", html: icon("x"), onclick: () => removeFile(item)}))),
    total > 0 ? h("li", {class: "mr-attachment-total", text: `${size(total)} of 20 MB`}) : "");
  }

  function attach(list) {
    for (const file of list) {
      const total = C.files.reduce((sum, f) => sum + (f.error ? 0 : f.size), 0);
      let problem = "";
      if (!file.size) problem = "This file is empty.";
      else if (BLOCKED.test(file.name)) problem = "Mail services refuse this kind of file. Put it in a zip file or share a link.";
      else if (file.size > FILE_LIMIT) problem = "Each file can be up to 10 MB. Share a link for larger files.";
      else if (total + file.size > TOTAL_LIMIT) problem = "Attachments can add up to 20 MB. Remove one or share a link.";
      if (problem) { toast(`${file.name}: ${problem}`, {tone: "bad"}); continue; }
      const item = {name: file.name, size: file.size, progress: 0, done: false, file, controller: new AbortController()};
      C.files.push(item);
      C.uploads++;
      renderFiles();
      const owner = C.key;
      DN.uploader.send(file, {mail: owner, signal: item.controller.signal, onProgress: (progress, result) => { item.progress = progress; item.key = result?.key || item.key; if (C.key === owner) renderFiles(); }})
        .then((result) => {
          item.key = result.key;
          item.done = true;
          delete item.file;
          if (C.key === owner) { renderFiles(); changed(); }
        })
        .catch((error) => {
          if (error.name === "AbortError") return;
          item.error = error.message;
          if (C.key === owner) renderFiles();
        })
        .finally(() => { C.uploads--; });
    }
  }

  async function removeFile(item) {
    item.controller?.abort();
    C.files = C.files.filter((f) => f !== item);
    renderFiles();
    if (item.key) {
      try { await api(`/dashboard/mail/api/file/${item.key}/remove/`, {body: {}}); }
      catch (error) { if (error.status !== 404) toast(error.message, {tone: "bad"}); }
    }
    changed();
  }

  pane.addEventListener("dragover", (event) => {
    if (![...(event.dataTransfer?.types || [])].includes("Files")) return;
    event.preventDefault();
    pane.classList.add("is-dropping");
  });
  pane.addEventListener("dragleave", (event) => { if (!pane.contains(event.relatedTarget)) pane.classList.remove("is-dropping"); });
  pane.addEventListener("drop", () => pane.classList.remove("is-dropping"), true);
  pane.addEventListener("drop", (event) => {
    const files = [...(event.dataTransfer?.files || [])];
    if (!files.length) return;
    event.preventDefault();
    attach(files);
  });
  // A file dropped beside Compose should not replace the whole page.
  document.addEventListener("dragover", (event) => { if (C.open && [...(event.dataTransfer?.types || [])].includes("Files")) event.preventDefault(); });
  document.addEventListener("drop", (event) => { if (C.open && event.dataTransfer?.files?.length && !pane.contains(event.target)) event.preventDefault(); });

  // The side panel: fields and records, layouts, blocks and design.
  const SIDE_TABS = [["fields", "Fields", "braces"], ["layouts", "Layouts", "layout"], ["blocks", "Blocks", "blocks"], ["design", "Design", "palette"]];
  const sideTabs = h("div", {class: "mr-side-tabs", role: "tablist", "aria-label": "Side panel"});
  const sideBody = h("div", {class: "mr-side-body", role: "tabpanel", tabindex: "0"});
  for (const [id, label, name] of SIDE_TABS) {
    const tab = h("button", {type: "button", role: "tab", id: `mr-tab-${id}`, "aria-controls": "mr-side-body", html: `${icon(name)}<span>${label}</span>`});
    tab.addEventListener("click", () => { C.tab = id; store.set("dn-mail-tab", id); renderSide(); });
    tab.addEventListener("keydown", (event) => {
      const i = SIDE_TABS.findIndex(([t]) => t === id);
      if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
        event.preventDefault();
        const next = SIDE_TABS[(i + (event.key === "ArrowRight" ? 1 : -1) + SIDE_TABS.length) % SIDE_TABS.length][0];
        C.tab = next;
        renderSide();
        sideTabs.querySelector(`#mr-tab-${next}`).focus();
      }
    });
    sideTabs.append(tab);
  }
  sideBody.id = "mr-side-body";
  side.append(h("div", {class: "mr-side-head"}, sideTabs, iconButton("x", "Close the side panel", () => toggleSide(false))), sideBody);

  function toggleSide(open = C.sideClosed) {
    C.sideClosed = !open;
    store.set("dn-mail-side", C.sideClosed);
    side.hidden = C.sideClosed || !(C.mode === "normal" || C.mode === "full");
    root.classList.toggle("is-side-open", !side.hidden);
    sideButton.setAttribute("aria-expanded", String(!side.hidden));
    if (!side.hidden) renderSide();
  }

  function section(titleText, ...children) {
    return h("section", {class: "mr-side-section"}, h("h3", {text: titleText}), ...children);
  }

  function renderSide() {
    if (side.hidden || !C.open || !C.compose) return;
    sideTabs.querySelectorAll("[role=tab]").forEach((tab) => {
      const on = tab.id === `mr-tab-${C.tab}`;
      tab.setAttribute("aria-selected", String(on));
      tab.tabIndex = on ? 0 : -1;
    });
    sideBody.setAttribute("aria-labelledby", `mr-tab-${C.tab}`);
    ({fields: sideFields, layouts: sideLayouts, blocks: sideBlocks, design: sideDesign}[C.tab] || sideFields)();
  }

  const RECORD_WORDS = {
    task: "Each person’s own task when you write to a task group. Choose one to use the same task for everyone.",
    cohort: "Each person’s own cohort, unless you choose one.",
    project: "From the project team you wrote to, or choose one.",
    meeting: "From the meeting you wrote to, or choose one.",
    announcement: "From the announcement audience you wrote to, or choose one.",
  };

  function sideFields() {
    const filter = h("input", {type: "search", placeholder: "Search fields", "aria-label": "Search fields", autocomplete: "off"});
    const groups = h("div", {class: "mr-side-fields"});
    const draw = () => {
      const q = filter.value.toLowerCase().trim();
      groups.replaceChildren(...config.fields.map((group) => {
        const found = group.fields.filter((f) => !q || f.label.toLowerCase().includes(q) || group.label.toLowerCase().includes(q));
        if (!found.length) return "";
        const chosen = C.compose.records[group.category];
        return h("div", {class: "mr-field-group"},
          h("h4", {text: group.label}),
          group.pickable ? h("div", {class: "mr-record-line"},
            h("p", {class: "mr-hint", text: chosen ? `Using “${C.recordLabels[group.category] || "the record you chose"}”` : RECORD_WORDS[group.category]}),
            h("button", {type: "button", class: "mr-link", text: chosen ? "Change" : `Choose a ${group.label.toLowerCase()}`, onclick: (event) => recordPicker(group.category, event.currentTarget)}),
            chosen ? h("button", {type: "button", class: "mr-link", text: "Clear", onclick: () => { delete C.compose.records[group.category]; renderSide(); drawAudience(); changed(); }}) : "") : "",
          h("div", {class: "mr-field-chips"}, ...found.map((f) => {
            const b = h("button", {type: "button", class: `mr-field-chip${["task", "cohort", "project", "meeting", "announcement"].includes(group.category) ? " is-record" : ""}`, draggable: "true",
              title: `Insert ${f.label}. You can also drag it into the message.`, html: `${icon("braces")}<span>${esc(f.label)}</span>`});
            b.addEventListener("mousedown", (event) => event.preventDefault());
            b.addEventListener("click", () => insertField(f.name));
            b.addEventListener("dragstart", (event) => { event.dataTransfer.setData("text/html", DN.chip(f.name) + ZW); event.dataTransfer.setData("text/plain", `{{${f.name}}}`); });
            return b;
          })));
      }));
    };
    filter.addEventListener("input", draw);
    sideBody.replaceChildren(h("p", {class: "mr-side-intro", text: "Fields fill in each person’s own details when the email goes out. Click one to put it where your cursor is, or in the subject if you were last there."}),
      filter, groups);
    draw();
  }

  function recordPicker(category, anchor) {
    const input = h("input", {type: "search", placeholder: `Search ${CATEGORY[category].label.toLowerCase()}s`, "aria-label": `Search ${CATEGORY[category].label.toLowerCase()}s`, autocomplete: "off"});
    const list = h("div", {class: "mr-field-list", role: "listbox"});
    let seq = 0;
    const run = DN.debounce(async () => {
      const mine = ++seq;
      list.replaceChildren(h("p", {class: "mr-hint", text: "Searching…"}));
      try {
        const data = await api(`/dashboard/mail/api/records/?category=${category}&q=${encodeURIComponent(input.value)}`);
        if (mine !== seq) return;
        list.replaceChildren(...(data.rows.length ? data.rows.map((row) => {
          const b = h("button", {type: "button", class: "mr-menu-item", role: "option", html: `<span class="mr-menu-label">${esc(row.label)}<small>${esc(row.detail)}</small></span>`});
          b.addEventListener("click", () => { closeMenus(0); chooseRecord(category, row); });
          return b;
        }) : [h("p", {class: "mr-hint", text: "Nothing matches."})]));
      } catch (error) {
        if (mine === seq) list.replaceChildren(h("p", {class: "mr-hint"}, error.message, " ", h("button", {type: "button", class: "mr-link", text: "Try again", onclick: run})));
      }
    }, 220);
    input.addEventListener("input", run);
    input.addEventListener("keydown", (event) => {
      const items = [...list.querySelectorAll("button.mr-menu-item")];
      if (event.key === "ArrowDown" && items.length) { event.preventDefault(); items[0].focus(); }
    });
    list.addEventListener("keydown", (event) => {
      const items = [...list.querySelectorAll("button.mr-menu-item")];
      const i = items.indexOf(document.activeElement);
      if (event.key === "ArrowDown") { event.preventDefault(); items[Math.min(items.length - 1, i + 1)]?.focus(); }
      if (event.key === "ArrowUp") { event.preventDefault(); (i <= 0 ? input : items[i - 1]).focus(); }
    });
    popover(anchor, h("div", {class: "mr-field-picker"}, input, list));
    run();
  }

  function chooseRecord(category, row) {
    if (!CATEGORY[category]?.pickable) return;
    C.compose.records[category] = row.id;
    C.recordLabels[category] = row.label;
    renderSide();
    drawAudience();
    changed();
    toast(`${CATEGORY[category].label} fields will use “${row.label}”.`);
  }

  async function loadRecordLabels() {
    for (const [category, id] of Object.entries(C.compose.records)) {
      if (C.recordLabels[category]) continue;
      try {
        const data = await api(`/dashboard/mail/api/records/?category=${category}&id=${id}`);
        C.recordLabels[category] = data.rows[0]?.label || "a record you can no longer see";
      } catch { /* The label is only for show. */ }
    }
    if (C.tab === "fields") renderSide();
  }

  async function sideLayouts() {
    sideBody.replaceChildren(h("div", {class: "mr-side-actions"},
      h("button", {type: "button", class: "button small", html: `${icon("layout")}<span>Open the gallery</span>`, onclick: () => T.gallery()}),
      h("button", {type: "button", class: "button quiet small", html: `${icon("save")}<span>Save as a template</span>`, onclick: () => T.saveCurrent()})),
    h("p", {class: "mr-loading", html: `${icon("loader")}<span>Loading layouts…</span>`}));
    try {
      const data = await T.load();
      if (C.tab !== "layouts") return;
      const card = (t) => h("button", {type: "button", class: `mr-layout-card${C.compose.template === t.id ? " is-current" : ""}`, onclick: () => T.apply(t)},
        T.thumb(t, 0.2), h("span", {html: `<strong>${esc(t.name)}</strong><small>${esc(t.purpose || t.category || "")}</small>`}));
      sideBody.replaceChildren(sideBody.firstElementChild,
        ...(data.saved.length ? [section("Saved", h("div", {class: "mr-layout-grid"}, ...data.saved.map(card)))] : []),
        section("DigiNorth layouts", h("div", {class: "mr-layout-grid"}, ...data.builtin.map(card))));
    } catch (error) {
      sideBody.lastElementChild.replaceWith(h("p", {class: "mr-form-error"}, error.message, " ", h("button", {type: "button", class: "mr-link", text: "Try again", onclick: sideLayouts})));
    }
  }

  async function sideBlocks() {
    const tile = (b, saved = false) => {
      const node = h("button", {type: "button", class: "mr-block-tile", draggable: "true", title: `Insert ${b.name}. You can also drag it between sections.`,
        html: `${icon(saved ? "blocks" : b.icon)}<span>${esc(b.name)}</span>`});
      node.addEventListener("mousedown", (event) => event.preventDefault());
      node.addEventListener("click", () => ed().insertHtml(b.html, {block: true}));
      node.addEventListener("dragstart", (event) => { event.dataTransfer.setData("text/dn-block", b.html); event.dataTransfer.effectAllowed = "copy"; });
      return node;
    };
    const savedBox = h("div", {class: "mr-block-grid"}, h("p", {class: "mr-hint", text: "Loading…"}));
    const signatures = h("div", {class: "mr-sign-list"});
    sideBody.replaceChildren(
      h("p", {class: "mr-side-intro", text: "Click a block to add it under the cursor, or drag it into place. Use the handle beside each section to move it."}),
      section("Blocks", h("div", {class: "mr-block-grid"}, ...config.blocks.map((b) => tile(b)))),
      section("Your saved blocks", savedBox, h("button", {type: "button", class: "mr-link", text: "Save the selected part of the message as a block", onclick: () => DN.inserts.saveBlock(ed())})),
      section("Signatures", signatures, h("button", {type: "button", class: "mr-link", text: "Create a signature", onclick: () => DN.inserts.newSignature(ed())})));
    try {
      const data = await DN.snippets();
      if (C.tab !== "blocks") return;
      const blocks = data.rows.filter((r) => r.kind === "block");
      savedBox.replaceChildren(...(blocks.length ? blocks.map((b) => tile(b, true)) : [h("p", {class: "mr-hint", text: "Nothing saved yet. Select part of a message and save it to use it again."})]));
      const signs = data.rows.filter((r) => r.kind === "signature");
      signatures.replaceChildren(...(signs.length ? signs.map((s) => h("button", {type: "button", class: "mr-sign", onclick: () => ed().insertHtml(`<div class="dn-signature">${s.html}</div>`, {block: true}),
        html: `${icon("signature")}<span><strong>${esc(s.name)}</strong>${s.default ? "<small>Starts every new message</small>" : ""}</span>`})) : [h("p", {class: "mr-hint", text: "No signatures yet."})]));
    } catch (error) {
      savedBox.replaceChildren(h("p", {class: "mr-form-error", text: error.message}));
    }
  }

  function sideDesign() {
    const d = C.compose.design;
    const set = (name, value) => { C.compose.design[name] = value; applyDesign(); changed(); };
    const colour = (name, label) => {
      const input = h("input", {type: "color", value: d[name], "aria-label": label});
      input.addEventListener("input", () => set(name, input.value));
      return h("label", {class: "mr-design-row"}, h("span", {text: label}), input);
    };
    const fontPick = h("select", {"aria-label": "Font"}, ...FONTS.map((f) => h("option", {value: f, text: f, selected: f === d.font})));
    fontPick.addEventListener("change", () => set("font", fontPick.value));
    const sizePick = h("select", {"aria-label": "Text size"}, ...[13, 14, 15, 16, 17, 18].map((s) => h("option", {value: s, text: `${s} px`, selected: s === Number(d.size)})));
    sizePick.addEventListener("change", () => set("size", Number(sizePick.value)));
    const width = h("input", {type: "range", min: 480, max: 760, step: 20, value: d.width, "aria-label": "Width of the message"});
    const widthLabel = h("output", {text: `${d.width} px`});
    width.addEventListener("input", () => { widthLabel.textContent = `${width.value} px`; set("width", Number(width.value)); });
    const pre = h("textarea", {rows: 2, maxlength: 150, placeholder: "For example: Your task is due on Friday", "aria-label": "Preview text"});
    pre.value = d.preheader || "";
    pre.addEventListener("input", () => set("preheader", pre.value));
    sideBody.replaceChildren(
      section("Colours", colour("background", "Background"), colour("paper", "Message"), colour("text", "Text"), colour("accent", "Links and buttons")),
      section("Text", h("label", {class: "mr-design-row"}, h("span", {text: "Font"}), fontPick), h("label", {class: "mr-design-row"}, h("span", {text: "Size"}), sizePick)),
      section("Width", h("div", {class: "mr-design-row"}, width, widthLabel)),
      section("Preview text", h("p", {class: "mr-hint", text: "Shown after the subject in most inboxes."}), pre),
      section("Preview",
        h("div", {class: "mr-side-actions"},
          h("button", {type: "button", class: "button quiet small", html: `${icon("monitor")}<span>Computer</span>`, onclick: () => DN.sender.preview(api_, {device: "desktop"})}),
          h("button", {type: "button", class: "button quiet small", html: `${icon("smartphone")}<span>Phone</span>`, onclick: () => DN.sender.preview(api_, {device: "mobile"})}))),
      h("button", {type: "button", class: "mr-link", text: "Go back to the DigiNorth design", onclick: () => { C.compose.design = {...config.design}; applyDesign(); changed(); sideDesign(); }}));
  }

  // Layouts: DigiNorth's own and the ones the team saved.
  const T = DN.templates = {
    data: null,
    async load(force = false) {
      if (!this.data || force) this.data = await api("/dashboard/mail/api/templates/");
      return this.data;
    },
    thumb(t, scale = 0.34) {
      const box = h("span", {class: "mr-thumb", style: `--scale:${scale}`, "aria-hidden": "true"});
      const frame = h("iframe", {sandbox: "", loading: "lazy", tabindex: "-1", title: ""});
      frame.srcdoc = DN.frameDoc(t.html || "<p></p>", t.design);
      box.append(frame);
      return box;
    },
    async gallery({manage = false} = {}) {
      const search = h("input", {type: "search", placeholder: "Search layouts", "aria-label": "Search layouts", autocomplete: "off"});
      const filters = h("div", {class: "mr-gallery-filters", role: "group", "aria-label": "Show"});
      const grid = h("div", {class: "mr-gallery-grid", "aria-live": "polite"}, h("p", {class: "mr-loading", html: `${icon("loader")}<span>Loading layouts…</span>`}));
      let filter = "All";
      let close = () => {};
      const draw = () => {
        const data = this.data;
        const all = [...data.saved.map((t) => ({...t, group: t.mine ? "Yours" : "Shared"})), ...data.builtin.map((t) => ({...t, group: t.category}))];
        const names = ["All", ...new Set([...(data.saved.some((t) => t.mine) ? ["Yours"] : []), ...(data.saved.some((t) => !t.mine) ? ["Shared"] : []), ...data.builtin.map((t) => t.category)])];
        filters.replaceChildren(...names.map((name) => h("button", {type: "button", class: "mr-filter", "aria-pressed": String(filter === name), text: name, onclick: () => { filter = name; draw(); }})));
        const q = search.value.toLowerCase().trim();
        const shown = all.filter((t) => (filter === "All" || t.group === filter) && (!q || `${t.name} ${t.purpose} ${t.category}`.toLowerCase().includes(q)));
        grid.replaceChildren(...(shown.length ? shown.map((t) => {
          const more = t.builtin ? [{label: "Duplicate and save as yours", icon: "copy", run: () => this.duplicate(t)}] : [
            {label: "Duplicate", icon: "copy", run: () => this.duplicate(t)},
            ...(t.mine ? [{label: "Change it in Compose", icon: "pencil", run: () => { close(); this.edit(t); }},
              {label: "Rename or share…", icon: "settings", run: () => this.details(t)},
              {label: "Delete", icon: "trash-2", run: () => this.remove(t)}] : []),
          ];
          const moreButton = h("button", {type: "button", class: "mr-icon-button", "aria-label": `More for ${t.name}`, "aria-haspopup": "menu", html: icon("ellipsis")});
          moreButton.addEventListener("click", () => menu(moreButton, more, {align: "end"}));
          return h("article", {class: `mr-gallery-card${C.compose?.template === t.id && C.open ? " is-current" : ""}`},
            h("button", {type: "button", class: "mr-gallery-thumb", "aria-label": `Preview ${t.name}`, onclick: () => this.preview(t, () => close())}, this.thumb(t)),
            h("div", {class: "mr-gallery-text", html: `<h3>${esc(t.name)}</h3><p>${esc(t.purpose || "")}</p>${t.builtin ? "" : `<small>${t.mine ? (t.shared ? "Yours, shared with the team" : "Yours") : `Shared by ${esc(t.owner)}`}</small>`}`}),
            h("div", {class: "mr-gallery-actions"},
              h("button", {type: "button", class: "button small", text: manage && !C.open ? "Write with it" : "Use", onclick: () => { close(); this.apply(t); }}),
              h("button", {type: "button", class: "button quiet small", text: "Preview", onclick: () => this.preview(t, () => close())}), moreButton));
        }) : [h("p", {class: "mr-hint", text: "No layout matches."})]));
      };
      search.addEventListener("input", () => this.data && draw());
      const shown = dialog({title: manage ? "Templates" : "Choose a layout", size: "large", className: "mr-gallery",
        body: h("div", {}, h("div", {class: "mr-gallery-top"}, search, filters), grid),
        actions: [...(C.open ? [{label: "Save this message as a template", icon: "save", left: true, run: () => { this.saveCurrent(); return true; }}] : []), {label: "Close", value: null}],
        onOpen: (node, finish) => { close = () => finish(null); }});
      try {
        await this.load(true);
        draw();
        this.redraw = draw;
      } catch (error) {
        grid.replaceChildren(h("p", {class: "mr-form-error"}, error.message, " ", h("button", {type: "button", class: "mr-link", text: "Try again", onclick: () => { close(); this.gallery({manage}); }})));
      }
      await shown;
      this.redraw = null;
    },
    manage() { return this.gallery({manage: true}); },
    async preview(t, closeGallery) {
      let device = "desktop";
      const frame = h("iframe", {class: "mr-preview-frame", sandbox: "allow-popups", title: `${t.name} preview`});
      frame.srcdoc = DN.frameDoc(t.html, t.design);
      const switcher = h("div", {class: "mr-mode-switch", role: "radiogroup", "aria-label": "Preview on"},
        ...[["desktop", "Computer", "monitor"], ["mobile", "Phone", "smartphone"]].map(([value, label, name]) => h("button", {type: "button", role: "radio", "aria-checked": String(device === value), html: `${icon(name)}<span>${label}</span>`, onclick: (event) => {
          device = value;
          switcher.querySelectorAll("button").forEach((b) => b.setAttribute("aria-checked", String(b === event.currentTarget)));
          frame.classList.toggle("is-mobile", value === "mobile");
        }})));
      const use = await dialog({title: t.name, size: "large", body: h("div", {class: "mr-preview"}, h("div", {class: "mr-preview-bar"}, h("span", {html: t.subject ? `<small>Subject</small> ${esc(t.subject)}` : ""}), switcher), h("div", {class: "mr-preview-stage"}, frame)),
        actions: [{label: "Close", value: false}, {label: "Use this layout", primary: true, value: true}]});
      if (use) { closeGallery?.(); this.apply(t); }
    },
    async apply(t) {
      if (!C.open) { await start({template: t}); return; }
      if (C.mode === "minimised") show("normal");
      const editor = ed();
      const work = !editor.isEmpty() && editor.html() !== C.startHtml;
      if ((work || subjectText()) && !(await confirm(`Your message will be replaced with the “${t.name}” layout. You can undo this straight after.`, {title: "Replace your message?", ok: "Replace it"}))) return;
      const before = {html: editor.root.innerHTML, subject: subjectText(), design: {...C.compose.design}, template: C.compose.template};
      editor.snapshot();
      editor.root.innerHTML = t.html || "<p><br></p>";
      DN.dress(editor.root);
      editor.snapshot();
      if (t.subject || !before.subject) setSubject(t.subject || before.subject);
      if (t.design && Object.keys(t.design).length) C.compose.design = {...config.design, ...t.design};
      C.compose.template = t.id;
      applyDesign();
      changed();
      updateTitle();
      drawAudience();
      if (C.tab === "layouts") renderSide();
      toast(`Using the “${t.name}” layout.`, {action: {label: "Undo", run: () => {
        editor.snapshot();
        editor.root.innerHTML = before.html;
        DN.dress(editor.root);
        editor.snapshot();
        setSubject(before.subject);
        C.compose.design = before.design;
        C.compose.template = before.template;
        applyDesign();
        changed();
        updateTitle();
      }}});
    },
    async saveCurrent() {
      if (!C.open) { toast("Open a message first.", {tone: "bad"}); return; }
      const categories = ["Updates", "Notices", "Work", "Meetings", "Applications", "People", "Projects", "Other"];
      const values = await ask({title: "Save as a template", intro: "Saves the subject, the message and its design. Recipients and the values you set for missing details are not saved.", fields: [
        {name: "name", label: "Name", required: true, value: subjectText().replace(/\{\{[a-z_]+\}\}/g, "").trim().slice(0, 80)},
        {name: "description", label: "What it is for", placeholder: "For example: Monthly cohort newsletter"},
        {name: "category", label: "Kind", type: "select", options: categories.map((c) => [c, c]), value: "Other"},
        {name: "shared", label: "Share with the mail team", type: "checkbox", value: false}], submit: "Save template"});
      if (!values) return;
      try {
        const result = await api("/dashboard/mail/api/templates/", {body: {...values, subject: subjectText(), html: ed().html(), design: C.compose.design}});
        toast(result.done);
        await this.load(true);
        if (C.tab === "layouts") renderSide();
      } catch (error) { toast(error.message, {tone: "bad"}); }
    },
    async duplicate(t) {
      try {
        const result = t.builtin
          ? await api("/dashboard/mail/api/templates/", {body: {name: `${t.name} (copy)`, description: t.purpose, category: t.category, subject: t.subject, html: t.html, design: t.design || {}}})
          : await api(`/dashboard/mail/api/templates/${t.id.split(":")[1]}/`, {body: {action: "duplicate"}});
        toast(result.done.startsWith("Saved") ? "Copied. The copy is yours to change." : result.done);
        await this.load(true);
        this.redraw?.();
      } catch (error) { toast(error.message, {tone: "bad"}); }
    },
    async details(t) {
      const values = await ask({title: "Rename or share", fields: [
        {name: "name", label: "Name", value: t.name, required: true}, {name: "description", label: "What it is for", value: t.purpose},
        {name: "shared", label: "Share with the mail team", type: "checkbox", value: t.shared}], submit: "Save"});
      if (!values) return;
      try {
        const result = await api(`/dashboard/mail/api/templates/${t.id.split(":")[1]}/`, {body: {action: "update", ...values}});
        toast(result.done);
        await this.load(true);
        this.redraw?.();
      } catch (error) { toast(error.message, {tone: "bad"}); }
    },
    async remove(t) {
      if (!(await confirm(`“${t.name}” will be deleted${t.shared ? " for the whole team" : ""}. Messages already sent with it are not changed.`, {title: "Delete this template?", ok: "Delete", danger: true}))) return;
      try {
        const result = await api(`/dashboard/mail/api/templates/${t.id.split(":")[1]}/`, {body: {action: "delete"}});
        toast(result.done);
        await this.load(true);
        this.redraw?.();
        if (C.tab === "layouts") renderSide();
      } catch (error) { toast(error.message, {tone: "bad"}); }
    },
    async edit(t) {
      await start({template: t, editTemplate: t});
    },
  };

  function drawBanner() {
    const t = C.templateEdit;
    if (t) {
      banner.hidden = false;
      banner.className = "mr-banner";
      banner.replaceChildren(h("span", {html: `${icon("layers")}<span>You are changing the template <strong>${esc(t.name)}</strong>. Sending is still possible, and does not change it.</span>`}),
        h("button", {type: "button", class: "button small", text: "Save the template", onclick: async () => {
          try {
            const result = await api(`/dashboard/mail/api/templates/${t.id.split(":")[1]}/`, {body: {action: "update", html: ed().html(), subject: subjectText(), design: C.compose.design}});
            toast(result.done);
            T.data = null;
          } catch (error) { toast(error.message, {tone: "bad"}); }
        }}),
        h("button", {type: "button", class: "button quiet small", text: "Stop changing it", onclick: () => { C.templateEdit = null; drawBanner(); }}));
    } else if (C.conflict) {
      banner.hidden = false;
      banner.className = "mr-banner is-bad";
      banner.replaceChildren(h("span", {html: `${icon("circle-alert")}<span>This draft was changed in another window. Your changes here are not saved yet.</span>`}),
        h("button", {type: "button", class: "button small", text: "Keep mine as a new draft", onclick: () => { C.key = crypto.randomUUID?.() || uuid(); C.id = null; C.version = null; C.conflict = false; drawBanner(); changed(); }}),
        h("button", {type: "button", class: "button quiet small", text: "Open the latest version", onclick: () => { const id = C.id; C.dirty = false; clearBackup(); reset(); openDraft(id); }}));
    } else banner.hidden = true;
  }

  function uuid() {
    return "10000000-1000-4000-8000-100000000000".replace(/[018]/g, (c) => (c ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (c / 4)))).toString(16));
  }

  // Saving in the background
  function status(text, tone = "") {
    C.state = text;
    saveState.textContent = text;
    saveState.dataset.tone = tone;
    renderDock();
  }

  function changed() {
    if (!C.open || C.loadingData) return;
    C.touched = true;
    C.dirty = true;
    status("Unsaved changes");
    backupSoon();
    autosave();
    countWordsSoon();
    drawSoon();
    updateTitle();
  }

  const autosave = debounce(() => save(), 1200);
  const drawSoon = debounce(() => { if (C.open) drawAudience(); }, 350);

  function payload() {
    const c = C.compose;
    return {key: C.key, version: C.version, subject: subjectText(), html: ed().html(), compose: {
      recipients: recipients(), exclude: c.exclude, records: c.records, fallbacks: c.fallbacks, design: c.design, individual: !!c.individual,
      document: c.document, template: c.template, reply_to: c.reply_to, in_reply_to: c.in_reply_to, thread: c.thread}};
  }

  async function save() {
    if (!C.open || C.sent || C.conflict) return true;
    if (C.saving) { C.again = true; return C.saving; }
    if (!C.dirty && C.id) return true;
    const key = C.key;
    const data = payload();
    C.dirty = false;
    status("Saving…");
    C.saving = (async () => {
      try {
        const result = await api("/dashboard/mail/api/draft/", {body: data});
        if (C.key !== key) return true;
        const first = !C.id;
        C.id = result.id;
        C.version = result.version;
        C.savedAt = new Date();
        C.failures = 0;
        if (!C.dirty) { clearBackup(); status(`Saved ${DN.when(result.saved).replace(/^Today, /, "at ")}`); }
        if (first) { DN.remember(true); if (DN.state.folder === "drafts") DN.loadList({quiet: true}); DN.refreshFolders(); }
        return true;
      } catch (error) {
        if (C.key !== key) return false;
        C.dirty = true;
        if (error.status === 409 && error.data?.conflict) { C.conflict = true; drawBanner(); status("Not saved", "bad"); return false; }
        if (error.status === 409) {
          C.sent = true;
          clearBackup();
          toast("This message has already gone out, so it cannot be changed.", {tone: "bad"});
          const id = error.data?.id || C.id;
          reset();
          if (id) DN.openMessage(id);
          return false;
        }
        C.failures++;
        const wait = Math.min(60, 4 * 2 ** (C.failures - 1));
        status(navigator.onLine === false ? "Offline. Kept on this computer" : `Not saved. Trying again in ${wait} s`, "bad");
        setTimeout(() => { if (C.key === key && C.dirty) save(); }, wait * 1000);
        return false;
      } finally {
        if (C.key === key) {
          C.saving = null;
          if (C.again) { C.again = false; autosave(); }
        }
      }
    })();
    return C.saving;
  }

  async function flush() {
    autosave.cancel();
    while (C.saving) await C.saving;
    if (C.dirty || !C.id) {
      const ok = await save();
      if (!ok || !C.id) throw new DN.Problem(C.conflict ? "This draft was changed in another window. Choose which version to keep first." : "The draft could not be saved. Check your connection and try again.");
    }
    return C.id;
  }

  async function saveNow() {
    try { await flush(); toast("Saved to Drafts."); } catch (error) { toast(error.message, {tone: "bad"}); }
  }

  // A copy on this computer until the server has it, in case the connection or the browser fails.
  const backupSoon = debounce(() => {
    if (!C.open || C.sent) return;
    store.set(BACKUP, {...payload(), id: C.id, at: Date.now(), files: C.files.filter((f) => f.done).map((f) => ({key: f.key, name: f.name, size: f.size}))});
  }, 400);
  function readBackup() {
    const b = store.get(BACKUP, null);
    return b && b.key && Date.now() - b.at < 7 * 864e5 ? b : null;
  }
  function clearBackup() {
    backupSoon.cancel();
    try { localStorage.removeItem(BACKUP); } catch { /* nothing to clear */ }
  }

  addEventListener("beforeunload", (event) => {
    if (C.open && (C.dirty || C.saving || C.uploads)) {
      backupSoon.now();
      event.preventDefault();
      event.returnValue = "";
    }
  });
  // Switching tabs saves straight away rather than after the usual pause.
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && C.open && C.dirty) {
      backupSoon.now();
      autosave.cancel();
      save();
    }
  });

  // Opening, minimising and closing
  function updateTitle() {
    const text = subjectText().replace(/\{\{([a-z_]+)\}\}/g, (m, n) => fields[n]?.label || n);
    title.textContent = text || {reply: "Reply", replyall: "Reply to all", forward: "Forward"}[C.replyMode] || "New message";
    pane.setAttribute("aria-label", title.textContent);
    if (C.mode === "minimised") renderDock();
  }

  function renderDock() {
    dock.hidden = C.mode !== "minimised";
    if (dock.hidden) return;
    dock.replaceChildren(h("div", {class: "mr-dock-item", role: "region", "aria-label": "Message you are writing"},
      h("button", {type: "button", class: "mr-dock-title", onclick: () => { show("normal"); DN.remember(); }, html: `${icon("square-pen")}<span>${esc(title.textContent)}</span>`, title: "Open it again"}),
      h("small", {class: "mr-dock-state", text: C.state}),
      iconButton("maximize", "Open in full screen", () => { show("full"); DN.remember(); }),
      iconButton("x", "Save and close", () => close())));
  }

  function show(mode) {
    C.mode = mode;
    const visible = mode === "normal" || mode === "full";
    pane.hidden = !visible;
    root.classList.toggle("is-composing", visible);
    root.classList.toggle("is-compose-full", mode === "full");
    side.hidden = !visible || C.sideClosed;
    root.classList.toggle("is-side-open", !side.hidden);
    sideButton.setAttribute("aria-expanded", String(!side.hidden));
    fullButton.innerHTML = icon(mode === "full" ? "minimize" : "maximize");
    fullButton.setAttribute("aria-label", mode === "full" ? "Leave full screen" : "Full screen");
    fullButton.title = fullButton.getAttribute("aria-label");
    if (!visible) { closePicker(); closeMenus(0); }
    renderDock();
    if (visible) { renderSide(); scheduleState(); }
  }

  function reset() {
    autosave.cancel();
    C.seq++;
    C.open = false;
    C.id = null;
    C.key = "";
    C.version = null;
    C.dirty = C.touched = C.conflict = C.sent = false;
    C.saving = null;
    C.files.forEach((f) => f.controller?.abort());
    C.files = [];
    C.summary = null;
    C.templateEdit = null;
    C.recordLabels = {};
    if (!findBar.hidden) finder.close();
    setDocument(false);
    show("closed");
  }

  function load(data, {template = null, editTemplate = null, replyMode = ""} = {}) {
    C.loadingData = true;
    const backup = readBackup();
    const restore = backup && backup.key === data.key && (!data.updated || backup.at > Date.parse(data.updated) + 1000) ? backup : null;
    const source = restore ? {...data, subject: restore.subject, html: restore.html, compose: {...(data.compose || {}), ...restore.compose}} : data;
    C.key = data.key;
    C.id = data.id || null;
    C.version = restore ? null : data.version ?? null;
    C.replyMode = replyMode;
    C.compose = blankCompose(source.compose || {});
    C.files = (data.files || restore?.files || []).map((f) => ({...f, done: f.received === undefined || f.received >= f.size}));
    C.recordLabels = {};
    for (const [token, info] of Object.entries(data.compose?.labels || {})) C.labels[token] = {...(C.labels[token] || {}), ...info};
    C.templateEdit = editTemplate;
    C.conflict = false;
    C.sent = false;
    for (const [name, field] of Object.entries(recipientsUI)) { field.tokens = [...C.compose.recipients[name]]; field.shown = false; field.input.value = ""; field.render(); }
    ccToggle.hidden = !!C.compose.recipients.cc.length;
    bccToggle.hidden = !!C.compose.recipients.bcc.length;
    setSubject(source.subject || "");
    const editor = ed();
    editor.stack = [];
    editor.index = -1;
    editor.setHtml(source.html || "");
    if (template) {
      const signature = editor.root.querySelector(".dn-signature")?.outerHTML || "";
      editor.setHtml((template.html || "<p><br></p>") + (signature && !/Best regards|Kind regards/i.test(template.html || "") ? signature : ""));
      if (template.subject) setSubject(template.subject);
      if (template.design && Object.keys(template.design).length) C.compose.design = {...config.design, ...template.design};
      C.compose.template = template.id;
    }
    C.startHtml = editor.html();
    setDocument(false);
    applyDesign();
    renderFiles();
    drawBanner();
    C.summary = null;
    drawAudience();
    countAudience();
    loadRecordLabels();
    updateTitle();
    countWords();
    C.loadingData = false;
    C.touched = C.dirty = false;
    status(C.id ? (data.updated ? `Saved ${DN.when(data.updated).replace(/^Today, /, "at ")}` : "Saved") : "Not saved yet");
    if (restore) { toast("Restored the changes that had not been saved."); changed(); }
    if (template && editTemplate) C.touched = false;
  }

  async function begin(loader, options = {}) {
    if (C.open && !(await putAway())) return;
    const seq = ++C.seq;
    C.open = true;
    C.replyMode = options.replyMode || "";
    loading.hidden = false;
    loading.replaceChildren(h("p", {class: "mr-loading", html: `${icon("loader")}<span>Opening…</span>`}));
    pane.classList.add("is-loading");
    show("normal");
    try {
      const data = await loader();
      if (seq !== C.seq) return;
      load(data, options);
      loading.hidden = true;
      pane.classList.remove("is-loading");
      DN.remember(options.push === false);
      if (innerWidth < 1000) root.classList.remove("is-menu");
      if (!recipientsUI.to.tokens.length) recipientsUI.to.input.focus({preventScroll: true});
      else if (!subjectText()) subject.focus({preventScroll: true});
      else ed().focus();
    } catch (error) {
      if (seq !== C.seq) return;
      if (error === "handled") { reset(); return; }
      loading.replaceChildren(h("div", {class: "mr-failed"}, h("p", {text: error.message || "This message could not be opened."}),
        h("button", {type: "button", class: "button small", text: "Try again", onclick: () => { C.open = false; begin(loader, options); }}),
        h("button", {type: "button", class: "button quiet small", text: "Close", onclick: () => { reset(); DN.remember(); }})));
    }
  }

  async function putAway() {
    const had = C.touched || C.files.length;
    try {
      if (had) await flush();
    } catch (error) {
      if (!(await confirm(`${error.message} Leave it anyway? It is kept on this computer.`, {title: "Not saved", ok: "Leave it", danger: true}))) return false;
    }
    if (had && C.id) toast("Your other message is saved in Drafts.");
    clearBackupIfSaved();
    reset();
    return true;
  }

  function clearBackupIfSaved() {
    if (!C.dirty) clearBackup();
  }

  async function close() {
    if (!C.open) return;
    const had = C.touched || (C.files.length && !C.id);
    try {
      if (had) await flush();
    } catch (error) {
      if (!(await confirm(`${error.message} Close it anyway? Your latest changes are kept on this computer.`, {title: "Not saved", ok: "Close anyway", danger: true}))) return;
    }
    const id = C.id;
    clearBackupIfSaved();
    reset();
    DN.remember();
    if (had && id) toast("Saved to Drafts.", {action: {label: "Open", run: () => openDraft(id)}});
    if (DN.state.folder === "drafts") DN.loadList({quiet: true});
    DN.refreshFolders();
  }

  async function discard() {
    if (C.touched && !C.id) { try { await flush(); } catch { /* Not saved, so there is nothing on the server to remove. */ } }
    autosave.cancel();
    while (C.saving) await C.saving;
    const id = C.id;
    if (id) {
      try { await api(`/dashboard/mail/api/draft/${id}/discard/`, {body: {}}); }
      catch (error) { toast(error.message, {tone: "bad"}); return; }
    }
    clearBackup();
    reset();
    DN.remember();
    toast(id ? "Draft moved to Trash." : "Message discarded.", id ? {action: {label: "Undo", run: async () => {
      try { await api(`/dashboard/mail/api/message/${id}/act/`, {body: {action: "restore"}}); openDraft(id); DN.refreshFolders(); }
      catch (error) { toast(error.message, {tone: "bad"}); }
    }}} : {});
    if (DN.state.folder === "drafts") DN.loadList({quiet: true});
    DN.refreshFolders();
  }

  function backupData(b) {
    return {key: b.key, id: b.id || null, subject: b.subject, html: b.html, compose: b.compose, files: (b.files || []).map((f) => ({...f, received: f.size}))};
  }

  async function start({to = "", push = true, template = null, editTemplate = null} = {}) {
    const backup = readBackup();
    if (!push && backup && !backup.id && !template) {
      return begin(async () => backupData(backup), {push});
    }
    return begin(() => api(`/dashboard/mail/api/start/?${new URLSearchParams({to})}`), {push, template, editTemplate});
  }

  async function openDraft(id, {push = true} = {}) {
    if (C.open && C.id === id) { show("normal"); if (push) DN.remember(); return; }
    return begin(async () => {
      try {
        return await api(`/dashboard/mail/api/draft/${id}/`);
      } catch (error) {
        if (error.status === 409) { toast("This message has already gone out."); DN.openMessage(id); throw "handled"; }
        throw error;
      }
    }, {push});
  }

  async function reply(id, mode, {push = true} = {}) {
    return begin(() => api(`/dashboard/mail/api/start/?mode=${encodeURIComponent(mode)}&of=${id}`), {push, replyMode: mode});
  }

  // Keys that work anywhere in Compose
  pane.addEventListener("keydown", (event) => {
    const mod = mac ? event.metaKey : event.ctrlKey;
    const k = event.key.toLowerCase();
    if (mod && event.key === "Enter") { event.preventDefault(); DN.sender.send(api_); }
    else if (mod && !event.shiftKey && k === "s") { event.preventDefault(); saveNow(); }
    else if (mod && !event.shiftKey && k === "p") { event.preventDefault(); print(); }
    else if (mod && event.shiftKey && k === "c") { event.preventDefault(); wordCountDialog(); }
    else if (event.altKey && event.key === "/" ) { event.preventDefault(); menuButtons.File.focus(); }
    else if (event.key === "Escape" && !event.defaultPrevented && C.mode === "full" && !document.querySelector("dialog[open], .mr-menu")) { show("normal"); DN.remember(); }
  });

  // On returning to the page: offer what was never saved.
  document.addEventListener("DOMContentLoaded", () => {
    setTimeout(() => {
      const backup = readBackup();
      if (!backup || C.open) return;
      if (C.key === backup.key) return;
      toast("A message you were writing was not saved.", {timeout: 0, action: {label: "Restore it", run: () => begin(async () => {
        if (backup.id) {
          try { const data = await api(`/dashboard/mail/api/draft/${backup.id}/`); return data; }
          catch (error) { if (error.status !== 409) throw error; }
        }
        return backupData({...backup, id: null, key: backup.id ? (crypto.randomUUID?.() || uuid()) : backup.key});
      })}});
    }, 600);
  });

  // What the rest of the workspace and send.js use.
  const api_ = {
    get open() { return C.open; },
    get mode() { return C.mode; },
    get id() { return C.id; },
    get key() { return C.key; },
    get compose() { return C.compose; },
    get summary() { return C.summary; },
    get editor() { return C.editor; },
    get uploads() { return C.uploads; },
    get files() { return C.files; },
    start, openDraft, reply, close, discard, flush, subjectText, chooseRecord, renderSide, countAudience,
    minimise() { if (C.open) show("minimised"); },
    expand() { if (C.open) show("normal"); },
    routeParams() {
      if (!C.open || C.mode === "minimised") return {};
      if (C.id) return {draft: C.id};
      return {compose: C.replyMode || "new"};
    },
    setFallback(name, value) {
      if (value) C.compose.fallbacks[name] = value; else delete C.compose.fallbacks[name];
      changed();
    },
    removeAddresses(addresses) {
      const gone = new Set(addresses.map((a) => `e:${a.toLowerCase()}`));
      for (const field of Object.values(recipientsUI)) { field.tokens = field.tokens.filter((t) => !gone.has(t)); field.render(); }
      recipientsChanged();
    },
    showFields() {
      C.tab = "fields";
      if (C.sideClosed) toggleSide(true); else renderSide();
      sideBody.focus();
    },
    leaveOut(emails) {
      C.compose.exclude = [...new Set([...C.compose.exclude, ...emails])];
      countSoon();
      changed();
    },
    sent(result) {
      C.sent = true;
      clearBackup();
      reset();
      DN.remember();
      DN.refreshFolders();
      DN.loadList({quiet: true});
      toast(result.done, {action: result.id ? {label: "View", run: () => DN.openMessage(result.id)} : undefined});
    },
  };
  DN.composer = api_;
})();
