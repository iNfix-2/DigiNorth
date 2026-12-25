// DigiNorth Mail: what every part of the workspace shares. Requests, icons, dialogs, menus and messages.
(() => {
  "use strict";
  const config = JSON.parse(document.getElementById("mail-config").textContent);
  const sprites = document.getElementById("mail-sprites").dataset;
  const MAIL_ICONS = new Set(("bold italic underline strikethrough baseline highlighter align-left align-center align-right align-justify list list-ordered " +
    "list-checks indent outdent image table columns link unlink undo redo maximize minimize minus expand panel-left panel-right type heading pilcrow " +
    "quote divider button banner header footer callout notice tag signature spacer text omega sigma chart pen-tool file-signature save printer replace " +
    "paintbrush remove-formatting at-sign braces layout blocks palette grip copy arrow-up arrow-down smartphone monitor zoom-in spell-check keyboard " +
    "sticky-note file-down file-text rotate-ccw refresh superscript subscript line-height square-dashed page-break calendar-clock users sparkles").split(" "));

  const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const icon = (name, label = "") => `<svg class="icon" ${label ? `role="img" aria-label="${esc(label)}"` : 'aria-hidden="true"'}><use href="${MAIL_ICONS.has(name) ? sprites.mail : sprites.site}#${name}"></use></svg>`;

  function h(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs || {})) {
      if (value === false || value === null || value === undefined) continue;
      if (key === "html") node.innerHTML = value;
      else if (key === "text") node.textContent = value;
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else if (key === "dataset") Object.assign(node.dataset, value);
      else node.setAttribute(key, value === true ? "" : value);
    }
    for (const child of children.flat()) if (child !== null && child !== undefined && child !== false) node.append(child);
    return node;
  }

  class Problem extends Error {
    constructor(message, status = 0, data = {}) {
      super(message);
      this.status = status;
      this.data = data;
    }
  }

  async function api(url, {body, form, signal, method} = {}) {
    const headers = {"X-CSRFToken": config.csrf, "X-Requested-With": "fetch"};
    let payload;
    if (form) payload = form;
    else if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      payload = JSON.stringify(body);
    }
    let response;
    try {
      response = await fetch(url, {method: method || (payload ? "POST" : "GET"), headers, body: payload, signal, credentials: "same-origin"});
    } catch (error) {
      if (error.name === "AbortError") throw error;
      throw new Problem("We could not reach DigiNorth. Check your connection and try again.");
    }
    if (response.redirected && /\/login\//.test(response.url)) throw new Problem("You were signed out. Sign in again in another tab, then try again. Your draft is kept here.", 401);
    const type = response.headers.get("content-type") || "";
    if (type.includes("application/json")) {
      const data = await response.json();
      if (!response.ok) throw new Problem(data.error || "Something went wrong. Try again.", response.status, data);
      return data;
    }
    if (!response.ok) {
      const words = {403: "You do not have access to do that.", 413: "That is too large to send in one go.", 429: "Too many requests. Wait a moment and try again."};
      throw new Problem(words[response.status] || "Something went wrong on our side. Try again in a moment.", response.status);
    }
    return response;
  }

  // Messages that come and go at the foot of the screen, with an Undo where one makes sense.
  function toast(text, {tone = "good", action, timeout = 6000} = {}) {
    const box = document.getElementById("mr-toasts");
    const item = h("div", {class: `mr-toast is-${tone}`, role: tone === "bad" ? "alert" : "status"},
      h("span", {html: icon(tone === "bad" ? "circle-alert" : "circle-check")}), h("span", {class: "mr-toast-text", text}));
    if (action) item.append(h("button", {type: "button", class: "mr-toast-action", text: action.label, onclick: () => { action.run(); item.remove(); }}));
    item.append(h("button", {type: "button", class: "mr-toast-close", "aria-label": "Close", html: icon("x"), onclick: () => item.remove()}));
    box.append(item);
    while (box.children.length > 3) box.firstElementChild.remove();
    if (timeout) setTimeout(() => item.remove(), timeout);
    return item;
  }

  // Dialogs: one function for every pop-up, so they all close with Escape and give focus back.
  function dialog({title, body, wide = false, size = "", actions = [{label: "Close", value: null}], onOpen, className = "", dismiss = true}) {
    return new Promise((resolve) => {
      const returnTo = document.activeElement;
      const node = h("dialog", {class: `mr-dialog ${wide ? "is-wide" : ""} ${size ? "is-" + size : ""} ${className}`, "aria-labelledby": "mr-dialog-title"});
      const form = h("form", {method: "dialog", class: "mr-dialog-form"});
      const head = h("header", {class: "mr-dialog-head"}, h("h2", {id: "mr-dialog-title", text: title}),
        h("button", {type: "button", class: "mr-icon-button", "aria-label": "Close", html: icon("x"), onclick: () => finish(null)}));
      const content = h("div", {class: "mr-dialog-body"});
      if (typeof body === "string") content.innerHTML = body;
      else if (body) content.append(body);
      const foot = h("footer", {class: "mr-dialog-foot"});
      let done = false;
      const finish = (value) => {
        if (done) return;
        done = true;
        node.close();
        node.remove();
        if (returnTo && document.contains(returnTo)) returnTo.focus({preventScroll: true});
        resolve(value);
      };
      actions.forEach((action) => {
        const button = h("button", {type: action.submit ? "submit" : "button", class: `button ${action.primary ? "" : action.danger ? "danger" : "quiet"} ${action.small ? "small" : ""}`,
          html: (action.icon ? icon(action.icon) : "") + `<span>${esc(action.label)}</span>`});
        if (action.id) button.id = action.id;
        if (!action.submit) button.addEventListener("click", async () => {
          if (action.run) {
            const result = await action.run(node, button);
            if (result === false) return;
            finish(result === undefined ? action.value : result);
          } else finish(action.value);
        });
        if (action.left) button.classList.add("is-left");
        foot.append(button);
      });
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const submitter = actions.find((a) => a.submit);
        if (!submitter) return;
        const result = submitter.run ? await submitter.run(node) : submitter.value;
        if (result !== false) finish(result === undefined ? submitter.value : result);
      });
      form.append(head, content);
      if (actions.length) form.append(foot);
      node.append(form);
      node.addEventListener("cancel", (event) => { event.preventDefault(); if (dismiss) finish(null); });
      node.addEventListener("click", (event) => { if (event.target === node && dismiss) finish(null); });
      document.body.append(node);
      node.showModal();
      node.finish = finish;
      if (onOpen) onOpen(node, finish);
      const first = node.querySelector("[autofocus]") || content.querySelector("input:not([type=hidden]):not([disabled]),select,textarea,button") || foot.querySelector("button");
      first?.focus();
    });
  }

  function confirm(text, {title = "Are you sure?", ok = "Continue", danger = false} = {}) {
    return dialog({title, body: h("p", {text}), actions: [{label: "Cancel", value: false}, {label: ok, value: true, primary: !danger, danger}]});
  }

  // A small form in a dialog. Resolves with the values, or null when closed.
  function ask({title, fields, submit = "Done", intro = "", wide = false, check}) {
    const body = h("div", {class: "mr-form"});
    if (intro) body.append(h("p", {class: "mr-form-intro", text: intro}));
    const error = h("p", {class: "mr-form-error", role: "alert", hidden: true});
    fields.forEach((field, index) => {
      const id = `mr-ask-${index}`;
      let input;
      if (field.type === "select") {
        input = h("select", {id, name: field.name}, ...(field.options || []).map(([value, label]) => h("option", {value, text: label, selected: String(value) === String(field.value ?? "")})));
      } else if (field.type === "textarea") {
        input = h("textarea", {id, name: field.name, rows: field.rows || 3, placeholder: field.placeholder || ""});
        input.value = field.value ?? "";
      } else if (field.type === "checkbox") {
        input = h("input", {id, name: field.name, type: "checkbox", checked: !!field.value});
      } else if (field.type === "custom") {
        input = field.node;
      } else {
        input = h("input", {id, name: field.name, type: field.type || "text", placeholder: field.placeholder || "", autocomplete: "off",
          min: field.min, max: field.max, step: field.step, maxlength: field.maxlength});
        input.value = field.value ?? "";
      }
      if (field.required) input.required = true;
      if (field.autofocus || index === 0) input.setAttribute("autofocus", "");
      const row = field.type === "checkbox"
        ? h("label", {class: "mr-check", for: id}, input, h("span", {text: field.label}))
        : h("div", {class: "mr-field"}, h("label", {for: id, text: field.label}), input);
      if (field.hint) row.append(h("small", {class: "hint", text: field.hint}));
      body.append(row);
    });
    body.append(error);
    return dialog({title, body, wide, actions: [{label: "Cancel", value: null}, {label: submit, primary: true, submit: true, run: (node) => {
      const values = {};
      for (const field of fields) {
        if (field.type === "custom") { values[field.name] = field.read ? field.read() : null; continue; }
        const input = node.querySelector(`[name="${field.name}"]`);
        values[field.name] = field.type === "checkbox" ? input.checked : input.value.trim();
        if (field.required && !values[field.name]) {
          error.hidden = false;
          error.textContent = `Fill in “${field.label}”.`;
          input.focus();
          return false;
        }
      }
      const problem = check && check(values);
      if (problem) {
        error.hidden = false;
        error.textContent = problem;
        return false;
      }
      return values;
    }}]});
  }

  // Menus: arrow keys, Home and End move; Enter or Space chooses; Escape closes; Right opens a submenu, Left closes it.
  let openMenus = [];
  function closeMenus(from = 0) {
    openMenus.splice(from).forEach((menu) => { menu.node.remove(); menu.anchor?.setAttribute("aria-expanded", "false"); menu.onClose?.(); });
  }

  function place(node, anchor, {side = "below", align = "start"} = {}) {
    const rect = anchor.getBoundingClientRect ? anchor.getBoundingClientRect() : anchor;
    node.style.position = "fixed";
    node.style.visibility = "hidden";
    document.body.append(node);
    const width = node.offsetWidth, height = node.offsetHeight;
    let left = side === "right" ? rect.right - 2 : align === "end" ? rect.right - width : rect.left;
    let top = side === "right" ? rect.top - 6 : rect.bottom + 4;
    if (left + width > innerWidth - 8) left = side === "right" ? rect.left - width + 2 : innerWidth - width - 8;
    if (top + height > innerHeight - 8) top = Math.max(8, (side === "right" ? innerHeight : rect.top) - height - 4);
    node.style.left = `${Math.max(8, left)}px`;
    node.style.top = `${Math.max(8, top)}px`;
    node.style.visibility = "";
  }

  function menu(anchor, items, {level = 0, side = "below", align = "start", onClose, label = ""} = {}) {
    closeMenus(level);
    const node = h("div", {class: "mr-menu", role: "menu", "aria-label": label || anchor.textContent?.trim() || "Menu"});
    const buttons = [];
    for (const item of items) {
      if (!item) continue;
      if (item.separator) { node.append(h("div", {class: "mr-menu-sep", role: "separator"})); continue; }
      if (item.heading) { node.append(h("div", {class: "mr-menu-heading", text: item.heading})); continue; }
      if (item.node) { node.append(item.node); continue; }
      const button = h("button", {type: "button", class: "mr-menu-item", role: item.checked !== undefined ? "menuitemcheckbox" : "menuitem",
        "aria-checked": item.checked !== undefined ? String(!!item.checked) : null, disabled: item.disabled, tabindex: "-1",
        html: `<span class="mr-menu-icon">${item.icon ? icon(item.icon) : item.checked ? icon("check") : ""}</span><span class="mr-menu-label">${esc(item.label)}${item.detail ? `<small>${esc(item.detail)}</small>` : ""}</span>` +
          (item.shortcut ? `<kbd>${esc(item.shortcut)}</kbd>` : "") + (item.children ? icon("chevron-right") : "")});
      if (item.style) button.querySelector(".mr-menu-label").style.cssText = item.style;
      if (item.children) {
        button.setAttribute("aria-haspopup", "menu");
        const open = () => menu(button, typeof item.children === "function" ? item.children() : item.children, {level: level + 1, side: "right"});
        button.addEventListener("click", open);
        button.addEventListener("keydown", (event) => { if (event.key === "ArrowRight") { event.preventDefault(); open(); } });
        button.addEventListener("mouseenter", () => { if (openMenus.length > level + 1 && openMenus[level + 1].anchor === button) return; setTimeout(() => { if (button.matches(":hover")) open(); }, 140); });
      } else {
        button.addEventListener("click", () => { closeMenus(0); item.run?.(); });
        button.addEventListener("mouseenter", () => closeMenus(level + 1));
      }
      button.addEventListener("mousedown", (event) => event.preventDefault());
      buttons.push(button);
      node.append(button);
    }
    node.addEventListener("keydown", (event) => {
      const enabled = buttons.filter((b) => !b.disabled);
      const index = enabled.indexOf(document.activeElement);
      const go = (i) => enabled[(i + enabled.length) % enabled.length]?.focus();
      if (event.key === "ArrowDown") { event.preventDefault(); go(index + 1); }
      else if (event.key === "ArrowUp") { event.preventDefault(); go(index - 1); }
      else if (event.key === "Home") { event.preventDefault(); go(0); }
      else if (event.key === "End") { event.preventDefault(); go(enabled.length - 1); }
      else if (event.key === "Escape" || (event.key === "ArrowLeft" && level > 0)) {
        event.preventDefault();
        event.stopPropagation();
        closeMenus(level);
        anchor.focus?.();
      } else if (event.key === "Tab") closeMenus(0);
      else if (event.key.length === 1 && /\S/.test(event.key)) {
        const next = enabled.slice(index + 1).concat(enabled.slice(0, index + 1)).find((b) => b.textContent.trim().toLowerCase().startsWith(event.key.toLowerCase()));
        next?.focus();
      }
    });
    place(node, anchor, {side, align});
    anchor.setAttribute?.("aria-expanded", "true");
    openMenus.push({node, anchor, onClose});
    requestAnimationFrame(() => (buttons.find((b) => !b.disabled))?.focus({preventScroll: true}));
    return node;
  }

  // A panel that opens beside a button, such as a colour picker. Closes on Escape or a click elsewhere.
  function popover(anchor, content, {align = "start", onClose, focus = true} = {}) {
    closeMenus(0);
    const node = h("div", {class: "mr-menu mr-popover", role: "dialog"});
    node.append(content);
    place(node, anchor, {align});
    anchor.setAttribute?.("aria-expanded", "true");
    openMenus.push({node, anchor, onClose});
    node.addEventListener("keydown", (event) => { if (event.key === "Escape") { event.stopPropagation(); closeMenus(0); anchor.focus?.(); } });
    if (focus) requestAnimationFrame(() => node.querySelector("input,button,select")?.focus({preventScroll: true}));
    return node;
  }

  document.addEventListener("mousedown", (event) => {
    if (openMenus.length && !openMenus.some((m) => m.node.contains(event.target) || m.anchor?.contains?.(event.target))) closeMenus(0);
  }, true);
  window.addEventListener("resize", () => closeMenus(0));
  document.addEventListener("scroll", (event) => { if (openMenus.length && !openMenus.some((m) => m.node.contains(event.target))) closeMenus(0); }, true);

  // Dates people read at a glance, the way the rest of DigiNorth writes them.
  const clock = (d) => `${d.getHours() % 12 || 12}${d.getMinutes() ? ":" + String(d.getMinutes()).padStart(2, "0") : ""} ${d.getHours() < 12 ? "am" : "pm"}`;
  function when(iso, {short = false} = {}) {
    if (!iso) return "";
    const d = new Date(iso), now = new Date();
    const day = Math.round((new Date(d.getFullYear(), d.getMonth(), d.getDate()) - new Date(now.getFullYear(), now.getMonth(), now.getDate())) / 864e5);
    if (short) {
      if (day === 0) return clock(d);
      if (day === -1) return "Yesterday";
      return d.toLocaleDateString("en-GB", {day: "numeric", month: "short", ...(d.getFullYear() !== now.getFullYear() ? {year: "numeric"} : {})});
    }
    const name = {0: "Today", 1: "Tomorrow", [-1]: "Yesterday"}[day] ||
      d.toLocaleDateString("en-GB", {weekday: "short", day: "numeric", month: "short", ...(d.getFullYear() !== now.getFullYear() ? {year: "numeric"} : {})});
    return `${name}, ${clock(d)}`;
  }
  const size = (bytes) => bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
  const debounce = (fn, wait) => { let t; const run = (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), wait); }; run.cancel = () => clearTimeout(t); run.now = (...args) => { clearTimeout(t); return fn(...args); }; return run; };
  const plural = (n, word, many = word + "s") => `${n} ${n === 1 ? word : many}`;

  // Words with web addresses made clickable, safely: the text is escaped first.
  function linkify(text) {
    return esc(text).replace(/\bhttps?:\/\/[^\s<>"']+[^\s<>"'.,;:!?)\]]/g, (url) => `<a href="${url}" target="_blank" rel="noopener noreferrer">${url.length > 70 ? url.slice(0, 67) + "…" : url}</a>`);
  }
  function paragraphs(text) {
    return String(text || "").split(/\n{2,}/).map((part) => `<p>${linkify(part).replace(/\n/g, "<br>")}</p>`).join("");
  }

  const fields = {};
  for (const group of config.fields) for (const field of group.fields) fields[field.name] = {...field, category: group.category, group: group.label, personal: group.personal};

  Object.assign(window.DN = window.DN || {}, {config, esc, icon, h, api, Problem, toast, dialog, confirm, ask, menu, popover, closeMenus, place, when, size, debounce, plural, linkify, paragraphs, fields, state: {}});
})();
