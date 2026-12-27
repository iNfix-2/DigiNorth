// DigiNorth Mail: folders, the list of messages and the open message. Nothing here reloads the page.
(() => {
  "use strict";
  const {api, h, esc, icon, toast, when, plural, paragraphs, menu, confirm, config, size} = DN;
  const root = document.getElementById("mailroom");
  const list = document.getElementById("mr-rows");
  const reader = document.getElementById("mr-reader");
  const pager = document.getElementById("mr-pager");
  const search = document.getElementById("mr-search");
  const S = DN.state;
  Object.assign(S, {folder: "inbox", q: "", page: 1, item: null, rows: [], newest: 0, seq: 0, readSeq: 0, custom: config.custom, folders: config.folders});

  // Addresses in the bar: what is open, so Back, Reload and shared links all work.
  function params() {
    const p = new URLSearchParams();
    if (S.folder !== "inbox") p.set("folder", S.folder);
    if (S.q) p.set("q", S.q);
    if (S.page > 1) p.set("page", S.page);
    if (S.item) p.set("item", S.item);
    if (DN.composer?.open && DN.composer.routeParams) for (const [k, v] of Object.entries(DN.composer.routeParams())) p.set(k, v);
    return p;
  }
  function remember(replace = false) {
    const url = `${location.pathname}${params().toString() ? "?" + params() : ""}`;
    if (url !== location.pathname + location.search) history[replace ? "replaceState" : "pushState"]({}, "", url);
  }
  DN.remember = remember;

  // Folders
  function renderFolders() {
    const box = document.getElementById("mr-folder-list");
    box.replaceChildren(...S.folders.map((f) => h("a", {class: "mr-folder", href: `?folder=${f.key}`, title: f.name, dataset: {folder: f.key}, "aria-current": f.key === S.folder ? "page" : null,
      html: `${icon(f.icon)}<span>${esc(f.name)}</span>${f.count ? `<b class="mr-count">${f.count}<span class="visually-hidden"> ${f.count_label}</span></b>` : ""}`})));
    const inbox = S.folders.find((f) => f.key === "inbox");
    document.title = `${inbox?.count ? `(${inbox.count}) ` : ""}${S.label || "Inbox"} | DigiNorth Mail`;
  }
  document.getElementById("mr-folder-list").addEventListener("click", (event) => {
    const link = event.target.closest("a[data-folder]");
    if (!link || event.metaKey || event.ctrlKey) return;
    event.preventDefault();
    openFolder(link.dataset.folder);
  });

  function openFolder(folder) {
    S.folder = folder;
    S.page = 1;
    S.q = "";
    S.item = null;
    search.q.value = "";
    if (DN.composer?.open && DN.composer.mode !== "minimised") DN.composer.minimise();
    renderFolders();
    showNothing();
    remember();
    loadList();
    root.classList.remove("is-reading", "is-menu");
  }
  DN.openFolder = openFolder;

  // The list
  function skeleton() {
    list.setAttribute("aria-busy", "true");
    list.replaceChildren(...Array.from({length: 7}, () => h("li", {class: "mr-skeleton", "aria-hidden": "true"}, h("span"), h("span"), h("span"))));
  }

  async function loadList({quiet = false} = {}) {
    const seq = ++S.seq;
    if (!quiet) skeleton();
    try {
      const data = await api(`/dashboard/mail/api/list/?${new URLSearchParams({folder: S.folder, q: S.q, page: S.page})}`);
      if (seq !== S.seq) return;
      S.rows = data.rows;
      S.label = data.label;
      document.getElementById("mr-list-title").textContent = data.label;
      search.q.placeholder = `Search ${data.label}`;
      const note = document.getElementById("mr-list-note");
      const words = config.notes[S.folder];
      note.hidden = !(S.q || (words && data.count));
      note.innerHTML = S.q ? `${plural(data.count, "result")} for “${esc(S.q)}” <button type="button" class="mr-link" data-action="clear-search">Clear</button>` : esc(words || "");
      renderRows(data);
      if (S.folder === "inbox" && S.page === 1 && data.rows.length) S.newest = Math.max(S.newest, ...data.rows.map((r) => r.id));
    } catch (error) {
      if (seq !== S.seq) return;
      list.setAttribute("aria-busy", "false");
      list.replaceChildren(h("li", {class: "mr-failed"}, h("p", {text: error.message}),
        h("button", {type: "button", class: "button quiet small", text: "Try again", onclick: () => loadList()})));
    }
  }
  DN.loadList = loadList;

  function renderRows(data) {
    list.setAttribute("aria-busy", "false");
    if (!data.rows.length) {
      list.replaceChildren(h("li", {class: "mr-empty", html: `${icon(S.q ? "search" : "inbox")}<span>${S.q ? "Nothing matches. Try a different word." : "No messages here."}</span>`}));
    } else {
      list.replaceChildren(...data.rows.map((row) => h("li", {class: row.unread ? "is-unread" : ""},
        h("a", {class: "mr-row", href: `?folder=${S.folder}&item=${row.id}`, dataset: {id: row.id, draft: row.draft ? "1" : ""}, "aria-current": String(row.id) === String(S.item) ? "true" : null,
          html: `<span class="mr-row-line"><strong>${row.unread ? '<span class="visually-hidden">Unread: </span>' : ""}${esc(row.who)}</strong><time datetime="${row.when}">${esc(when(row.when, {short: true}))}</time></span>` +
            `<span class="mr-row-subject">${row.draft ? '<em class="mr-draft-tag">Draft</em> ' : ""}${esc(row.subject || "No subject")}${row.flagged ? icon("flag", "Flagged") : ""}${row.files ? icon("paperclip", "Has a file") : ""}</span>` +
            (row.snippet ? `<small>${esc(row.snippet)}</small>` : "")}))));
    }
    pager.hidden = data.pages < 2;
    pager.replaceChildren(
      h("button", {type: "button", class: "mr-icon-button", disabled: data.page <= 1, "aria-label": "Newer messages", html: icon("chevron-left"), onclick: () => { S.page--; remember(); loadList(); }}),
      h("span", {text: `${data.page} of ${data.pages}`}),
      h("button", {type: "button", class: "mr-icon-button", disabled: data.page >= data.pages, "aria-label": "Older messages", html: icon("chevron-right"), onclick: () => { S.page++; remember(); loadList(); }}));
  }

  list.addEventListener("click", (event) => {
    const link = event.target.closest("a.mr-row");
    if (!link || event.metaKey || event.ctrlKey) return;
    event.preventDefault();
    if (link.dataset.draft) DN.composer.openDraft(Number(link.dataset.id));
    else openMessage(Number(link.dataset.id));
  });
  list.addEventListener("keydown", (event) => {
    if (!["ArrowDown", "ArrowUp", "j", "k"].includes(event.key)) return;
    const links = [...list.querySelectorAll("a.mr-row")];
    const index = links.indexOf(document.activeElement);
    const next = links[index + (event.key === "ArrowDown" || event.key === "j" ? 1 : -1)];
    if (next) { event.preventDefault(); next.focus(); }
  });

  search.addEventListener("submit", (event) => event.preventDefault());
  search.q.addEventListener("input", DN.debounce(() => {
    S.q = search.q.value.trim();
    S.page = 1;
    remember(true);
    loadList();
  }, 300));
  document.getElementById("mr-list-note").addEventListener("click", (event) => {
    if (event.target.matches("[data-action=clear-search]")) { search.q.value = ""; S.q = ""; remember(); loadList(); }
  });

  // The open message
  function showNothing() {
    reader.replaceChildren(h("p", {class: "mr-nothing", html: `${icon("mail-open")}<span>Choose a message to read it.</span>`}));
  }

  async function openMessage(id, {push = true} = {}) {
    const seq = ++S.readSeq;
    S.item = id;
    if (push) remember();
    list.querySelectorAll("a.mr-row").forEach((a) => a.toggleAttribute("aria-current", String(a.dataset.id) === String(id)));
    root.classList.add("is-reading");
    if (DN.composer?.open && DN.composer.mode !== "minimised") DN.composer.minimise();
    reader.replaceChildren(h("p", {class: "mr-loading", html: `${icon("loader")}<span>Opening…</span>`}));
    try {
      const mail = await api(`/dashboard/mail/api/message/${id}/`);
      if (seq !== S.readSeq) return;
      renderMessage(mail);
      const row = list.querySelector(`a.mr-row[data-id="${id}"]`)?.parentElement;
      if (row?.classList.contains("is-unread")) { row.classList.remove("is-unread"); refreshFolders(); }
    } catch (error) {
      if (seq !== S.readSeq) return;
      reader.replaceChildren(h("div", {class: "mr-failed"}, h("p", {text: error.message}),
        h("button", {type: "button", class: "button quiet small", text: "Try again", onclick: () => openMessage(id, {push: false})})));
    }
  }
  DN.openMessage = openMessage;

  function renderMessage(mail) {
    S.open = mail;
    const back = h("button", {type: "button", class: "mr-back", html: `${icon("arrow-left")}<span>${esc(S.label || "Back")}</span>`, onclick: () => { S.item = null; remember(); root.classList.remove("is-reading"); showNothing(); }});
    const toLine = mail.mine ? `To ${mail.individual ? `${esc(mail.who)} · each person got a private copy` : esc([...mail.to, ...(mail.more ? [`${mail.more} more`] : [])].join(", "))}` : esc(mail.address);
    const head = h("div", {class: "mr-msg-head"},
      h("h2", {text: mail.subject || "No subject"}),
      h("div", {class: "mr-from", html: `<span class="avatar" aria-hidden="true">${icon(mail.mine ? "send" : "user-round")}</span><div><strong>${esc(mail.mine ? "DigiNorth (" + config.address + ")" : mail.who)}</strong>` +
        `<small>${toLine}${mail.cc.length && !mail.individual ? ` · Cc ${esc(mail.cc.join(", "))}` : ""}${mail.bcc.length && !mail.individual ? ` · Bcc ${esc(mail.bcc.join(", "))}` : ""}</small></div>` +
        `<time datetime="${mail.created}">${mail.folder === "scheduled" && mail.scheduled ? "Goes out " + esc(when(mail.scheduled)) : esc(when(mail.created))}</time>`}));
    const actions = h("div", {class: "mr-actions", role: "toolbar", "aria-label": "Message actions"});
    const button = (label, iconName, run, cls = "quiet") => actions.appendChild(h("button", {type: "button", class: `button ${cls} small`, html: `${icon(iconName)}<span>${label}</span>`, onclick: run}));
    if (mail.folder === "scheduled" && mail.delivery) {
      button("Stop and edit", "pencil", () => cancelSchedule(mail), "");
    } else if (!["drafts", "outbox", "scheduled"].includes(mail.folder)) {
      button("Reply", "reply", () => DN.composer.reply(mail.id, "reply"), "");
      if (mail.others.length) button("Reply all", "reply-all", () => DN.composer.reply(mail.id, "replyall"));
      button("Forward", "forward", () => DN.composer.reply(mail.id, "forward"));
    }
    if (mail.legacy_outbox) button("Try sending again", "send", () => retry(mail), "");
    if (mail.folder === "archive" || mail.folder === "trash") button("Move back", "undo-2", () => act(mail, "restore"));
    else if (!["outbox", "scheduled", "drafts"].includes(mail.folder)) button("Archive", "archive", () => act(mail, "archive"));
    const more = h("button", {type: "button", class: "button quiet small", "aria-haspopup": "menu", html: `<span>More</span>${icon("chevron-down")}`});
    more.addEventListener("click", () => menu(more, [
      {label: mail.flagged ? "Remove the flag" : "Flag this message", icon: "flag", run: () => act(mail, "flag")},
      {label: mail.unread ? "Mark as read" : "Mark as unread", icon: "mail", run: () => act(mail, "read")},
      ...(!["outbox", "scheduled", "drafts"].includes(mail.folder) && S.custom.length ? [{separator: true}, ...S.custom.map((f) => ({label: `Move to ${f.name}`, icon: "folder", run: () => act(mail, "move", f.key)}))] : []),
      ...(!["outbox", "scheduled", "trash"].includes(mail.folder) ? [{separator: true}, {label: "Move to Trash", icon: "trash-2", run: () => act(mail, "trash")}] : []),
    ], {align: "end"}));
    actions.append(more);
    const body = h("div", {class: "mr-letter"});
    if (mail.designed) {
      const frame = h("iframe", {class: "mr-frame", sandbox: "allow-popups allow-popups-to-escape-sandbox", title: "The message as designed", referrerpolicy: "no-referrer"});
      body.append(frame);
      api(`/dashboard/mail/api/message/${mail.id}/html/`).then((data) => {
        frame.srcdoc = data.html.replace("<head>", '<head><base target="_blank">');
        frame.addEventListener("load", () => { frame.style.height = `${Math.min(4000, frame.contentDocument?.documentElement.scrollHeight || 600) + 8}px`; }, {once: true});
      }).catch(() => { body.innerHTML = paragraphs(mail.text); });
      if (mail.fields.length) body.prepend(h("p", {class: "mr-hint", html: `${icon("info")}<span>Each person saw their own details where this shows a field in brackets.</span>`}));
    } else body.innerHTML = paragraphs(mail.text);
    const files = mail.files.length ? h("ul", {class: "mr-files"}, ...mail.files.map((f) => h("li", {}, h("a", {href: f.url, html: `${icon("paperclip")}<span>${esc(f.name)}</span>${f.size ? `<small>${size(f.size)}</small>` : ""}`})))) : "";
    const thread = mail.thread.length ? h("section", {class: "mr-thread"}, h("h3", {text: "Also in this conversation"}),
      ...mail.thread.map((item) => h("details", {}, h("summary", {html: `<strong>${item.mine ? "You" : esc(item.who)}</strong><small>${esc(when(item.created))}</small>`}), h("div", {class: "mr-letter", html: paragraphs(item.text)})))) : "";
    reader.replaceChildren(back, head, actions, mail.delivery ? deliveryPanel(mail) : "", body, files, thread);
    reader.focus({preventScroll: true});
    reader.scrollTop = 0;
    if (mail.delivery?.waiting) watchDeliveries(mail);
  }

  // Delivery: what happened to each email, with a retry for the ones that failed.
  function deliveryPanel(mail) {
    const d = mail.delivery;
    const panel = h("section", {class: "mr-delivery", "aria-label": "Delivery"});
    const parts = [d.sent && `${d.sent} sent`, d.waiting && `${d.waiting} waiting`, d.failed && `${d.failed} failed`, d.skipped && `${d.skipped} skipped`].filter(Boolean);
    const progress = d.total ? Math.round(((d.total - d.waiting) / d.total) * 100) : 100;
    panel.append(h("div", {class: "mr-delivery-head"},
      h("div", {html: `<strong>${mail.folder === "scheduled" ? "Scheduled" : d.waiting ? "Sending" : d.failed ? "Some emails failed" : "Sent"}</strong><span>${esc(plural(d.total, mail.individual ? "individual email" : "email"))} · ${esc(parts.join(" · ") || "nothing yet")}</span>`}),
      d.retryable ? h("button", {type: "button", class: "button small", html: `${icon("repeat-2")}<span>Retry ${d.retryable} failed</span>`, onclick: () => retry(mail)}) : ""));
    if (d.waiting && mail.folder !== "scheduled") panel.append(h("progress", {max: 100, value: progress, "aria-label": "Sending progress"}));
    const table = h("details", {class: "mr-delivery-list"}, h("summary", {text: "Show each address"}),
      h("table", {}, h("thead", {}, h("tr", {}, h("th", {text: "Recipient"}), h("th", {text: "Outcome"}))),
        h("tbody", {}, ...d.rows.map((row) => h("tr", {}, h("td", {html: `${esc(row.name || row.email)}${row.name ? `<small>${esc(row.email)}</small>` : ""}`}),
          h("td", {html: `<span class="tag ${{sent: "good", delivered: "good", failed: "bad", bounced: "bad", skipped: "warn"}[row.status] || "info"}">${esc(row.label)}</span>${row.reason ? `<small>${esc(row.reason)}</small>` : ""}`}))))));
    if (d.total > d.rows.length) table.append(h("p", {class: "mr-hint", text: `Showing the first ${d.rows.length} of ${d.total}.`}));
    panel.append(table);
    return panel;
  }

  let watching = null;
  function watchDeliveries(mail) {
    clearTimeout(watching);
    watching = setTimeout(async () => {
      if (S.open?.id !== mail.id) return;
      try {
        const report = await api(`/dashboard/mail/api/message/${mail.id}/deliveries/`);
        if (S.open?.id !== mail.id) return;
        mail.delivery = report;
        mail.folder = report.folder;
        const old = reader.querySelector(".mr-delivery");
        old?.replaceWith(deliveryPanel(mail));
        if (report.waiting) watchDeliveries(mail);
        else { refreshFolders(); loadList({quiet: true}); }
      } catch { watchDeliveries(mail); }
    }, 2500);
  }

  async function act(mail, action, target = "") {
    try {
      const result = await api(`/dashboard/mail/api/message/${mail.id}/act/`, {body: {action, target}});
      if (["archive", "trash", "restore", "move"].includes(action)) {
        const before = mail.folder;
        toast(result.done, {action: action !== "restore" ? {label: "Undo", run: async () => {
          await api(`/dashboard/mail/api/message/${mail.id}/act/`, {body: {action: before === "archive" || before === "trash" ? before : "restore"}}).catch(() => {});
          loadList({quiet: true}); refreshFolders();
        }} : undefined});
        S.item = null;
        remember();
        root.classList.remove("is-reading");
        showNothing();
      } else {
        toast(result.done);
        mail.flagged = result.flagged;
        mail.unread = result.unread;
        renderMessage(mail);
      }
      loadList({quiet: true});
      refreshFolders();
    } catch (error) { toast(error.message, {tone: "bad"}); }
  }

  async function retry(mail) {
    try {
      const result = await api(`/dashboard/mail/api/message/${mail.id}/retry/`, {body: {}});
      toast(result.done);
      openMessage(mail.id, {push: false});
      refreshFolders();
    } catch (error) { toast(error.message, {tone: "bad"}); }
  }

  async function cancelSchedule(mail) {
    if (!(await confirm("It goes back to your drafts and nothing is sent. You can change it and send it again.", {title: "Stop this scheduled message?", ok: "Stop and edit"}))) return;
    try {
      const result = await api(`/dashboard/mail/api/message/${mail.id}/cancel/`, {body: {}});
      toast(result.done);
      refreshFolders();
      loadList({quiet: true});
      DN.composer.openDraft(mail.id);
    } catch (error) { toast(error.message, {tone: "bad"}); }
  }

  // Keeping up to date: counts every half minute and whenever the window comes back into view.
  async function refreshFolders() {
    try {
      const data = await api("/dashboard/mail/api/poll/");
      S.folders = data.folders;
      renderFolders();
      if (data.newest > S.newest && S.newest) {
        const fresh = data.newest;
        S.newest = fresh;
        if (S.folder === "inbox") loadList({quiet: true});
        toast("New mail arrived.", {tone: "good", action: S.folder !== "inbox" ? {label: "Open Inbox", run: () => openFolder("inbox")} : undefined});
      } else if (!S.newest) S.newest = data.newest;
    } catch { /* The next check tries again. */ }
  }
  DN.refreshFolders = refreshFolders;
  setInterval(() => { if (!document.hidden) refreshFolders(); }, 30000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshFolders(); });

  root.addEventListener("click", (event) => {
    const button = event.target.closest("[data-action]");
    if (!button) return;
    const action = button.dataset.action;
    if (action === "refresh") { refreshFolders(); loadList(); }
    if (action === "compose") DN.composer.start();
    if (action === "templates") DN.templates.manage();
    if (action === "toggle-folders") {
      const closed = root.classList.toggle(innerWidth < 1000 ? "is-menu" : "is-folders-closed");
      button.setAttribute("aria-expanded", String(innerWidth < 1000 ? closed : !closed));
      if (innerWidth >= 1000) localStorage.setItem("dn-mail-folders", root.classList.contains("is-folders-closed") ? "closed" : "open");
    }
  });
  if (localStorage.getItem("dn-mail-folders") === "closed") root.classList.add("is-folders-closed");

  // Shortcuts that never get in the way of typing.
  document.addEventListener("keydown", (event) => {
    if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return;
    const typing = event.target.closest("input,textarea,select,[contenteditable],dialog");
    if (typing) return;
    if (event.key === "c") { event.preventDefault(); DN.composer.start(); }
    if (event.key === "/") { event.preventDefault(); search.q.focus(); }
  });

  function route() {
    const p = new URLSearchParams(location.search);
    S.folder = p.get("folder") || "inbox";
    S.q = p.get("q") || "";
    S.page = Number(p.get("page") || 1);
    search.q.value = S.q;
    renderFolders();
    loadList();
    const item = p.get("item");
    const compose = p.get("compose");
    if (p.get("draft")) DN.composer.openDraft(Number(p.get("draft")), {push: false});
    else if (compose && ["reply", "replyall", "forward"].includes(compose) && item) DN.composer.reply(Number(item), compose, {push: false});
    else if (compose === "new" || compose === "edit" && !item) DN.composer.start({to: p.get("to") || "", push: false});
    else if (compose === "edit" && item) DN.composer.openDraft(Number(item), {push: false});
    else if (item) openMessage(Number(item), {push: false});
    else { S.item = null; showNothing(); root.classList.remove("is-reading"); }
  }
  window.addEventListener("popstate", () => { if (DN.composer?.open && !new URLSearchParams(location.search).get("draft") && !new URLSearchParams(location.search).get("compose")) DN.composer.minimise(); route(); });
  DN.route = route;
  document.addEventListener("DOMContentLoaded", () => { route(); refreshFolders(); });
})();
