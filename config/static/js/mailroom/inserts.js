// DigiNorth Mail: things to insert into a message. Links, pictures, buttons, symbols, signatures, blocks,
// and pictures made in the page: charts, drawings and equations. Every picture made here gets a description
// that mail apps read aloud or show when pictures are off.
(() => {
  "use strict";
  const {h, esc, icon, ask, dialog, popover, closeMenus, toast, api, config, fields} = DN;
  const URL_FIELDS = Object.values(fields).filter((f) => f.kind === "url");
  const COLOURS = {Blue: "#0059dd", Green: "#0b6e45", Navy: "#081a38", Orange: "#c2410c"};
  const origin = config.origin || location.origin;

  function buttonHtml(label, href, colour = "#0059dd", align = "left") {
    return `<p style="margin:22px 0;text-align:${align}"><a class="dn-button" href="${esc(href)}" style="display:inline-block;padding:12px 24px;border-radius:8px;background:${colour};color:#ffffff;font-weight:700;text-decoration:none">${esc(label)}</a></p>`;
  }

  function linkTarget(value) {
    const text = value.trim();
    if (/^\{\{[a-z_]+\}\}$/.test(text)) return text;
    if (/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(text)) return `mailto:${text}`;
    if (/^(https?:|mailto:|tel:)/i.test(text)) return text;
    if (/^[\w.-]+\.[a-z]{2,}(\/|$)/i.test(text)) return `https://${text}`;
    return "";
  }

  // A record picker inside a dialog: tasks, meetings, projects, cohorts and announcements.
  function recordSearch(onPick) {
    const box = h("div", {class: "mr-record-search"});
    const input = h("input", {type: "search", placeholder: "Search tasks, meetings, projects…", "aria-label": "Search DigiNorth records", autocomplete: "off"});
    const results = h("ul", {class: "mr-mini-list", role: "listbox"});
    let seq = 0;
    const run = DN.debounce(async () => {
      const mine = ++seq;
      results.replaceChildren(h("li", {class: "mr-hint", text: "Searching…"}));
      try {
        const data = await api(`/dashboard/mail/api/records/?category=any&q=${encodeURIComponent(input.value)}`);
        if (mine !== seq) return;
        const kinds = {task: "task", meeting: "meeting", project: "project", cohort: "cohort", announcement: "publication"};
        results.replaceChildren(...(data.rows.length ? data.rows.map((row) => h("li", {}, h("button", {type: "button", class: "mr-mini-item",
          html: `<strong>${esc(row.label)}</strong><small>${esc(row.category)} · ${esc(row.detail)}</small>`,
          onclick: () => onPick(row, `${origin}/record/${kinds[row.category]}/${row.id}/`)}))) : [h("li", {class: "mr-hint", text: "Nothing matches."})]));
      } catch (error) {
        if (mine === seq) results.replaceChildren(h("li", {class: "mr-hint"}, error.message, " ", h("button", {type: "button", class: "mr-link", text: "Try again", onclick: run})));
      }
    }, 250);
    input.addEventListener("input", run);
    box.append(input, results);
    run();
    return box;
  }

  async function link(editor, image = null) {
    editor.focus();
    const range = editor.range;
    const existing = image?.closest("a") || (range && (range.startContainer.nodeType === 3 ? range.startContainer.parentElement : range.startContainer)?.closest?.("a"));
    const current = existing && editor.root.contains(existing) ? existing : null;
    const address = h("input", {type: "text", name: "href", value: current?.getAttribute("href") || "", placeholder: "https://… or an email address", autocomplete: "off"});
    const text = h("input", {type: "text", name: "text", value: current ? current.textContent : editor.selectedText(), placeholder: "What people click"});
    const tabs = h("div", {class: "mr-field-links"}, h("span", {text: "Or link to: "}),
      ...URL_FIELDS.map((f) => h("button", {type: "button", class: "mr-chip-button", text: f.label, onclick: () => { address.value = `{{${f.name}}}`; if (!text.value) text.value = f.label; }})));
    const records = recordSearch((row, url) => { address.value = url; if (!text.value) text.value = row.label; address.focus(); });
    const body = h("div", {class: "mr-form"},
      image ? "" : h("div", {class: "mr-field"}, h("label", {text: "Text to show"}), text),
      h("div", {class: "mr-field"}, h("label", {text: "Link to"}), address, h("small", {class: "hint", text: "A field such as Task link opens each person’s own record."})),
      tabs, h("details", {class: "mr-details"}, h("summary", {text: "Link to a DigiNorth record"}), records),
      h("p", {class: "mr-form-error", role: "alert", hidden: true}));
    const actions = [{label: "Cancel", value: null}];
    if (current) actions.push({label: "Remove link", danger: true, value: "remove"});
    actions.push({label: current ? "Update link" : "Insert link", primary: true, submit: true, run: () => {
      const target = linkTarget(address.value);
      if (!target) { body.querySelector(".mr-form-error").hidden = false; body.querySelector(".mr-form-error").textContent = "Enter a web address that starts with https://, an email address, or choose a field."; return false; }
      return {href: target, text: text.value.trim()};
    }});
    const result = await dialog({title: current ? "Edit link" : "Insert link", body, actions, wide: true});
    if (!result) return;
    editor.snapshot();
    if (result === "remove") {
      current.replaceWith(...current.childNodes);
      editor.changed();
      return;
    }
    if (current) {
      current.setAttribute("href", result.href);
      if (!image && result.text) current.textContent = result.text;
      current.setAttribute("target", "_blank");
      editor.changed();
    } else if (image) {
      const a = document.createElement("a");
      a.href = result.href;
      a.target = "_blank";
      image.before(a);
      a.append(image);
      editor.changed();
    } else {
      editor.insertHtml(`<a href="${esc(result.href)}" target="_blank">${esc(result.text || result.href)}</a>`);
    }
  }

  async function button(editor, existing = null) {
    const colourOf = (value) => Object.entries(COLOURS).find(([, v]) => existing?.style.background?.includes?.(v) || value === v)?.[0] || "Blue";
    const values = await ask({title: existing ? "Edit button" : "Insert a button", wide: true, fields: [
      {name: "label", label: "Button text", value: existing?.textContent || "Open task", required: true},
      {name: "href", label: "Link", value: existing?.getAttribute("href") || "", placeholder: "https://… or a field below", required: true,
        hint: `Fields you can use: ${URL_FIELDS.map((f) => `{{${f.name}}}`).join(", ")}`},
      {name: "colour", label: "Colour", type: "select", options: Object.keys(COLOURS).map((c) => [c, c]), value: existing ? colourOf() : "Blue"},
      {name: "align", label: "Position", type: "select", options: [["left", "Left"], ["center", "Centre"], ["right", "Right"]], value: existing?.parentElement?.style.textAlign || "left"},
    ], submit: existing ? "Update button" : "Insert button", check: (v) => (linkTarget(v.href) ? "" : "Enter a web address that starts with https://, or a field such as {{task_link}}.")});
    if (!values) return;
    const html = buttonHtml(values.label, linkTarget(values.href), COLOURS[values.colour], values.align);
    if (existing) {
      editor.snapshot();
      const holder = existing.closest("p") || existing;
      holder.insertAdjacentHTML("afterend", html);
      holder.remove();
      editor.changed();
    } else editor.insertHtml(html, {block: true});
  }

  // Pictures: shrink large photos in the browser before sending, ask for a description, then upload.
  async function shrink(file, most = 1600) {
    if (!/^image\/(png|jpeg|webp)$/.test(file.type) || file.size < 400 * 1024) return file;
    const bitmap = await createImageBitmap(file).catch(() => null);
    if (!bitmap || bitmap.width <= most) return file;
    const canvas = h("canvas", {width: most, height: Math.round(bitmap.height * most / bitmap.width)});
    canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, file.type === "image/png" ? "image/png" : "image/jpeg", 0.86));
    return blob ? new File([blob], file.name.replace(/\.\w+$/, file.type === "image/png" ? ".png" : ".jpg"), {type: blob.type}) : file;
  }

  async function picture(editor, file = null, {alt = "", width = ""} = {}) {
    if (!file) {
      const choice = await new Promise((resolve) => {
        const input = h("input", {type: "file", accept: "image/png,image/jpeg,image/gif,image/webp", hidden: true});
        input.addEventListener("change", () => resolve(input.files[0] || null));
        input.addEventListener("cancel", () => resolve(null));
        document.body.append(input);
        input.click();
        setTimeout(() => input.remove(), 60000);
      });
      if (!choice) return;
      file = choice;
    }
    if (!file.type.startsWith("image/")) { toast("Choose a PNG, JPEG, GIF or WebP picture.", {tone: "bad"}); return; }
    if (!alt) {
      const values = await ask({title: "Describe the picture", intro: "People who cannot see pictures hear or read this instead.",
        fields: [{name: "alt", label: "Description", placeholder: "For example: Members presenting at demo day", required: true}], submit: "Insert picture"});
      if (!values) return;
      alt = values.alt;
    }
    editor.focus();
    const marker = `mr-uploading-${Date.now()}`;
    // The zero-width space gives the cursor somewhere to stay after the placeholder.
    editor.insertHtml(`<span class="mr-uploading" id="${marker}" contenteditable="false">Uploading picture…</span>\u200b`);
    try {
      const item = await DN.uploader.send(await shrink(file), {inline: true});
      const node = editor.root.querySelector(`#${marker}`);
      const html = `<img src="${esc(item.url)}" alt="${esc(alt)}" style="max-width:100%;height:auto;${width ? `width:${width};` : ""}">`;
      if (node) {
        const follow = caretAfter(editor, node);
        node.insertAdjacentHTML("afterend", html);
        const img = node.nextElementSibling;
        node.remove();
        // Keep writing after the picture, as if it had been there from the start.
        if (follow && img) {
          const range = document.createRange();
          range.setStartAfter(img);
          range.collapse(true);
          editor.range = range;
          const selection = getSelection();
          if (selection.rangeCount && editor.root.contains(selection.anchorNode)) { selection.removeAllRanges(); selection.addRange(range.cloneRange()); }
        }
      } else editor.insertHtml(html);
      editor.changed();
    } catch (error) {
      editor.root.querySelector(`#${marker}`)?.remove();
      toast(error.message, {tone: "bad"});
    }
  }

  // Whether the remembered cursor is right after this node, with nothing typed in between.
  function caretAfter(editor, node) {
    const range = editor.range;
    if (!range || !range.collapsed || !editor.root.contains(range.startContainer)) return false;
    const after = document.createRange();
    after.setStartAfter(node);
    const gap = after.cloneRange();
    try { gap.setEnd(range.startContainer, range.startOffset); } catch { return false; }
    return gap.compareBoundaryPoints(Range.START_TO_START, after) === 0 && !gap.toString().replace(/\u200b/g, "");
  }

  async function canvasPicture(editor, canvas, alt, name, width = "100%") {
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
    if (!blob) return;
    await picture(editor, new File([blob], name, {type: "image/png"}), {alt, width});
  }

  async function webPicture(editor) {
    const values = await ask({title: "Picture from the web", fields: [
      {name: "src", label: "Picture address", placeholder: "https://…", required: true},
      {name: "alt", label: "Description", required: true, placeholder: "What the picture shows"}],
    submit: "Insert picture", check: (v) => (/^https:\/\//i.test(v.src) ? "" : "Use an address that starts with https://")});
    if (values) editor.insertHtml(`<img src="${esc(values.src)}" alt="${esc(values.alt)}" style="max-width:100%;height:auto">`);
  }

  function symbols(editor, anchor) {
    const sets = [["Hausa", "ɓ Ɓ ɗ Ɗ ƙ Ƙ ƴ Ƴ ʼ"], ["Money", "₦ $ € £ ¥ ¢"], ["Marks", "© ® ™ § ¶ † • … – — « » ‘ ’ “ ”"],
      ["Maths", "± × ÷ ≈ ≠ ≤ ≥ ∞ √ π Σ Ω µ ° ½ ¼ ¾ ¹ ² ³"], ["Arrows and ticks", "← → ↑ ↓ ↔ ⇒ ✓ ✔ ✗ ★ ☆ ☐ ☑"]];
    const box = h("div", {class: "mr-symbols"});
    for (const [title, chars] of sets) {
      box.append(h("p", {class: "mr-menu-heading", text: title}));
      const row = h("div", {class: "mr-symbol-row"});
      for (const char of chars.split(" ")) {
        const b = h("button", {type: "button", class: "mr-symbol", text: char, "aria-label": `Insert ${char}`});
        b.addEventListener("mousedown", (event) => event.preventDefault());
        b.addEventListener("click", () => { closeMenus(0); editor.focus(); editor.snapshot(); document.execCommand("insertText", false, char); editor.changed(); });
        row.append(b);
      }
      box.append(row);
    }
    popover(anchor, box, {focus: true});
  }

  // Equations: a small notation turned into a picture. ^ and _ raise and lower, \frac{a}{b} makes a fraction, \sqrt{x} a root.
  const GREEK = {alpha: "α", beta: "β", gamma: "γ", delta: "δ", Delta: "Δ", epsilon: "ε", theta: "θ", lambda: "λ", mu: "μ", pi: "π", sigma: "σ", Sigma: "Σ",
    phi: "φ", omega: "ω", Omega: "Ω", times: "×", div: "÷", pm: "±", le: "≤", ge: "≥", ne: "≠", approx: "≈", infty: "∞", cdot: "·", sum: "Σ", int: "∫", to: "→"};
  function parseMath(text) {
    let i = 0;
    const group = () => {
      if (text[i] === "{") { i++; const items = seq("}"); i++; return items; }
      if (text[i] === "\\") return [command()];
      return [{t: text[i++] || ""}];
    };
    const command = () => {
      i++;
      const name = (text.slice(i).match(/^[a-zA-Z]+/) || [""])[0];
      i += name.length;
      if (name === "frac") return {frac: [group(), group()]};
      if (name === "sqrt") return {sqrt: group()};
      return {t: GREEK[name] ?? name};
    };
    const seq = (end) => {
      const items = [];
      while (i < text.length && text[i] !== end) {
        const c = text[i];
        if (c === "^" || c === "_") { i++; const g = group(); items.push({[c === "^" ? "sup" : "sub"]: g}); }
        else if (c === "\\") items.push(command());
        else if (c === "{") items.push({g: group()});
        else { items.push({t: c}); i++; }
      }
      return items;
    };
    return seq(null);
  }
  function drawMath(ctx, items, x, y, size, draw = true) {
    let width = 0;
    let up = size * 0.8, down = size * 0.25;
    for (const item of items) {
      if (item.t !== undefined) {
        ctx.font = `${/[a-zA-Z]/.test(item.t) ? "italic " : ""}${size}px Georgia, 'Times New Roman', serif`;
        if (draw) ctx.fillText(item.t, x + width, y);
        width += ctx.measureText(item.t).width + (/[=+\-×÷±≤≥≠≈→]/.test(item.t) ? size * 0.3 : 0);
        if (/[=+\-×÷±≤≥≠≈→]/.test(item.t) && draw) { ctx.clearRect(0, 0, 0, 0); }
      } else if (item.g) {
        const m = drawMath(ctx, item.g, x + width, y, size, draw);
        width += m.width; up = Math.max(up, m.up); down = Math.max(down, m.down);
      } else if (item.sup || item.sub) {
        const small = size * 0.62, shift = item.sup ? -size * 0.42 : size * 0.22;
        const m = drawMath(ctx, item.sup || item.sub, x + width, y + shift, small, draw);
        width += m.width; up = Math.max(up, -shift + m.up); down = Math.max(down, shift + m.down);
      } else if (item.frac) {
        const small = size * 0.85;
        const top = drawMath(ctx, item.frac[0], 0, 0, small, false), bottom = drawMath(ctx, item.frac[1], 0, 0, small, false);
        const w = Math.max(top.width, bottom.width) + size * 0.3;
        if (draw) {
          drawMath(ctx, item.frac[0], x + width + (w - top.width) / 2, y - size * 0.35 - top.down - 2, small);
          drawMath(ctx, item.frac[1], x + width + (w - bottom.width) / 2, y - size * 0.35 + bottom.up + 4, small);
          ctx.fillRect(x + width, y - size * 0.35, w, Math.max(1, size / 18));
        }
        width += w + size * 0.15; up = Math.max(up, size * 0.35 + top.down + top.up + 2); down = Math.max(down, bottom.up + bottom.down - size * 0.35 + 4);
      } else if (item.sqrt) {
        const inner = drawMath(ctx, item.sqrt, 0, 0, size, false);
        const lead = size * 0.6;
        if (draw) {
          ctx.lineWidth = Math.max(1, size / 18);
          ctx.beginPath();
          ctx.moveTo(x + width, y - size * 0.3);
          ctx.lineTo(x + width + lead * 0.3, y + down * 0.6);
          ctx.lineTo(x + width + lead * 0.75, y - inner.up - 3);
          ctx.lineTo(x + width + lead + inner.width + 2, y - inner.up - 3);
          ctx.stroke();
          drawMath(ctx, item.sqrt, x + width + lead, y, size);
        }
        width += lead + inner.width + size * 0.2; up = Math.max(up, inner.up + 5); down = Math.max(down, inner.down);
      }
    }
    return {width, up, down};
  }
  function spokenMath(text) {
    return text.replace(/\\frac\{([^{}]*)\}\{([^{}]*)\}/g, "($1) over ($2)").replace(/\\sqrt\{([^{}]*)\}/g, "square root of ($1)")
      .replace(/\^\{([^{}]*)\}|\^(\w)/g, (m, a, b) => ` to the power of ${a || b}`).replace(/_\{([^{}]*)\}|_(\w)/g, (m, a, b) => ` sub ${a || b}`)
      .replace(/\\([a-zA-Z]+)/g, (m, name) => GREEK[name] || name).replace(/[{}]/g, "").replace(/\s+/g, " ").trim();
  }
  function renderEquation(text, scale = 2) {
    const size = 30 * scale;
    const canvas = h("canvas", {width: 10, height: 10});
    const ctx = canvas.getContext("2d");
    const items = parseMath(text);
    const m = drawMath(ctx, items, 0, 0, size, false);
    canvas.width = Math.ceil(m.width + size * 0.6);
    canvas.height = Math.ceil(m.up + m.down + size * 0.5);
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = ctx.strokeStyle = "#0b1e3c";
    drawMath(ctx, items, size * 0.3, m.up + size * 0.25, size);
    return canvas;
  }

  async function equation(editor) {
    const input = h("input", {type: "text", value: "E = mc^2", "aria-label": "Equation", autocomplete: "off", spellcheck: "false"});
    const preview = h("div", {class: "mr-equation-preview"});
    const spoken = h("p", {class: "mr-hint"});
    const draw = () => {
      const canvas = renderEquation(input.value || " ", 1);
      preview.replaceChildren(canvas);
      spoken.textContent = `Read aloud as: ${spokenMath(input.value) || "nothing yet"}`;
    };
    input.addEventListener("input", draw);
    draw();
    const body = h("div", {class: "mr-form"}, h("div", {class: "mr-field"}, h("label", {text: "Equation"}), input,
      h("small", {class: "hint", text: "Use ^ to raise and _ to lower, \\frac{a}{b} for a fraction, \\sqrt{x} for a root, and \\pi, \\alpha, \\times or \\le for symbols."})),
      preview, spoken);
    const ok = await dialog({title: "Insert an equation", body, wide: true, actions: [{label: "Cancel", value: false}, {label: "Insert equation", primary: true, value: true}]});
    if (!ok || !input.value.trim()) return;
    const canvas = renderEquation(input.value, 2);
    await canvasPicture(editor, canvas, `Equation: ${spokenMath(input.value)}`, "equation.png", `${Math.round(canvas.width / 2)}px`);
  }

  // Charts: type the numbers, see the chart, insert it as a picture described in words.
  const PALETTE = ["#0059dd", "#0b6e45", "#ff7b30", "#7c3aed", "#db2777", "#0891b2", "#ca8a04", "#475873"];
  function drawChart(canvas, {type, title, rows}) {
    const ctx = canvas.getContext("2d");
    const W = canvas.width, H = canvas.height, pad = 70;
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = "#0b1e3c";
    ctx.font = "bold 30px Arial, sans-serif";
    ctx.fillText(title || "", pad, 50);
    if (!rows.length) return;
    const max = Math.max(...rows.map((r) => r.value), 1);
    if (type === "pie") {
      const total = rows.reduce((s, r) => s + Math.max(0, r.value), 0) || 1;
      let angle = -Math.PI / 2;
      const cx = W * 0.36, cy = H * 0.56, radius = Math.min(W, H) * 0.32;
      rows.forEach((row, i) => {
        const slice = (Math.max(0, row.value) / total) * Math.PI * 2;
        ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, radius, angle, angle + slice); ctx.closePath();
        ctx.fillStyle = PALETTE[i % PALETTE.length]; ctx.fill();
        ctx.strokeStyle = "#ffffff"; ctx.lineWidth = 3; ctx.stroke();
        angle += slice;
        ctx.fillRect(W * 0.66, 110 + i * 44, 24, 24);
        ctx.fillStyle = "#0b1e3c"; ctx.font = "24px Arial, sans-serif";
        ctx.fillText(`${row.label} (${Math.round((row.value / total) * 100)}%)`, W * 0.66 + 36, 130 + i * 44);
      });
      return;
    }
    const left = pad + 20, bottom = H - 80, top = 90, width = W - left - pad;
    ctx.strokeStyle = "#d8e1ed"; ctx.lineWidth = 2;
    ctx.font = "20px Arial, sans-serif"; ctx.fillStyle = "#475873";
    for (let i = 0; i <= 4; i++) {
      const y = bottom - ((bottom - top) * i) / 4;
      ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(left + width, y); ctx.stroke();
      ctx.fillText(String(Math.round((max * i) / 4)), 12, y + 7);
    }
    const step = width / rows.length;
    ctx.font = "22px Arial, sans-serif";
    if (type === "line") {
      ctx.strokeStyle = PALETTE[0]; ctx.lineWidth = 5; ctx.beginPath();
      rows.forEach((row, i) => { const x = left + step * (i + 0.5), y = bottom - ((bottom - top) * row.value) / max; i ? ctx.lineTo(x, y) : ctx.moveTo(x, y); });
      ctx.stroke();
      rows.forEach((row, i) => { const x = left + step * (i + 0.5), y = bottom - ((bottom - top) * row.value) / max; ctx.fillStyle = PALETTE[0]; ctx.beginPath(); ctx.arc(x, y, 8, 0, Math.PI * 2); ctx.fill(); });
    } else {
      rows.forEach((row, i) => {
        const barHeight = ((bottom - top) * Math.max(0, row.value)) / max;
        ctx.fillStyle = PALETTE[i % PALETTE.length];
        ctx.fillRect(left + step * i + step * 0.18, bottom - barHeight, step * 0.64, barHeight);
        ctx.fillStyle = "#0b1e3c";
        ctx.fillText(String(row.value), left + step * i + step * 0.5 - ctx.measureText(String(row.value)).width / 2, bottom - barHeight - 10);
      });
    }
    ctx.fillStyle = "#0b1e3c";
    rows.forEach((row, i) => { const label = row.label.length > 14 ? row.label.slice(0, 13) + "…" : row.label; ctx.fillText(label, left + step * (i + 0.5) - ctx.measureText(label).width / 2, bottom + 34); });
  }

  async function chart(editor) {
    const type = h("select", {"aria-label": "Chart type"}, h("option", {value: "bar", text: "Bar chart"}), h("option", {value: "line", text: "Line chart"}), h("option", {value: "pie", text: "Pie chart"}));
    const title = h("input", {type: "text", value: "Submissions by week", "aria-label": "Chart title"});
    const data = h("textarea", {rows: 6, "aria-label": "Labels and numbers"});
    data.value = "Week 1, 4\nWeek 2, 9\nWeek 3, 14\nWeek 4, 16";
    const canvas = h("canvas", {width: 960, height: 540, class: "mr-chart-preview"});
    const read = () => data.value.split("\n").map((line) => { const [label, value] = line.split(/,(?=[^,]*$)/); return {label: (label || "").trim(), value: Number(String(value || "").replace(/[^\d.-]/g, ""))}; })
      .filter((row) => row.label && Number.isFinite(row.value)).slice(0, 12);
    const draw = () => drawChart(canvas, {type: type.value, title: title.value, rows: read()});
    [type, title, data].forEach((n) => n.addEventListener("input", draw));
    draw();
    const body = h("div", {class: "mr-chart-maker"},
      h("div", {class: "mr-form"}, h("div", {class: "mr-field"}, h("label", {text: "Type"}), type), h("div", {class: "mr-field"}, h("label", {text: "Title"}), title),
        h("div", {class: "mr-field"}, h("label", {text: "One label and number per line"}), data, h("small", {class: "hint", text: "For example: Cohort A, 24"}))), canvas);
    const ok = await dialog({title: "Insert a chart", body, size: "large", actions: [{label: "Cancel", value: false}, {label: "Insert chart", primary: true, value: true}]});
    if (!ok) return;
    const rows = read();
    if (!rows.length) { toast("Add at least one label and number.", {tone: "bad"}); return; }
    const words = `${{bar: "Bar chart", line: "Line chart", pie: "Pie chart"}[type.value]}${title.value ? `: ${title.value}` : ""}. ${rows.map((r) => `${r.label}: ${r.value}`).join(", ")}.`;
    await canvasPicture(editor, canvas, words, "chart.png");
  }

  async function drawing(editor) {
    const canvas = h("canvas", {width: 1000, height: 560, class: "mr-draw-canvas", "aria-label": "Drawing area"});
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#ffffff"; ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.lineCap = ctx.lineJoin = "round";
    let colour = "#0b1e3c", width = 5, erasing = false, strokes = [ctx.getImageData(0, 0, canvas.width, canvas.height)];
    const tools = h("div", {class: "mr-draw-tools"});
    for (const c of ["#0b1e3c", "#0059dd", "#0b6e45", "#ff7b30", "#b3261e", "#7c3aed"]) {
      tools.append(h("button", {type: "button", class: "mr-swatch", style: `background:${c}`, "aria-label": `Pen colour ${c}`, onclick: () => { colour = c; erasing = false; }}));
    }
    for (const [label, size] of [["Thin", 3], ["Medium", 6], ["Thick", 12]]) tools.append(h("button", {type: "button", class: "mr-chip-button", text: label, onclick: () => { width = size; }}));
    tools.append(h("button", {type: "button", class: "mr-chip-button", text: "Eraser", onclick: () => { erasing = true; }}),
      h("button", {type: "button", class: "mr-chip-button", text: "Undo", onclick: () => { if (strokes.length > 1) { strokes.pop(); ctx.putImageData(strokes[strokes.length - 1], 0, 0); } }}),
      h("button", {type: "button", class: "mr-chip-button", text: "Clear", onclick: () => { ctx.fillStyle = "#ffffff"; ctx.fillRect(0, 0, canvas.width, canvas.height); strokes.push(ctx.getImageData(0, 0, canvas.width, canvas.height)); }}));
    const point = (event) => { const r = canvas.getBoundingClientRect(); return [(event.clientX - r.left) * canvas.width / r.width, (event.clientY - r.top) * canvas.height / r.height]; };
    let drawingNow = false;
    canvas.addEventListener("pointerdown", (event) => { drawingNow = true; canvas.setPointerCapture(event.pointerId); ctx.beginPath(); ctx.moveTo(...point(event)); });
    canvas.addEventListener("pointermove", (event) => { if (!drawingNow) return; ctx.strokeStyle = erasing ? "#ffffff" : colour; ctx.lineWidth = erasing ? width * 4 : width; ctx.lineTo(...point(event)); ctx.stroke(); });
    canvas.addEventListener("pointerup", () => { drawingNow = false; strokes.push(ctx.getImageData(0, 0, canvas.width, canvas.height)); if (strokes.length > 30) strokes.splice(1, 1); });
    const alt = h("input", {type: "text", placeholder: "For example: A map from the gate to Training Room 2", "aria-label": "Describe the drawing"});
    const body = h("div", {}, tools, canvas, h("div", {class: "mr-field"}, h("label", {text: "Describe the drawing"}), alt));
    const ok = await dialog({title: "Draw a picture", body, size: "large", actions: [{label: "Cancel", value: false}, {label: "Insert drawing", primary: true, run: () => {
      if (!alt.value.trim()) { alt.focus(); toast("Describe the drawing first, for people who cannot see it.", {tone: "bad"}); return false; }
      return true;
    }}]});
    if (ok) await canvasPicture(editor, canvas, alt.value.trim(), "drawing.png");
  }

  async function esign(editor) {
    const values = await ask({title: "Request a signature", wide: true, intro: "This adds a signing link from your eSignature service. It is separate from your email signature.", fields: [
      {name: "url", label: "Signing link", placeholder: "https://…", required: true},
      {name: "label", label: "Button text", value: "Review and sign"},
      {name: "note", label: "What they are signing", value: "Please review and sign the participation agreement."}],
    submit: "Insert signing link", check: (v) => (/^https:\/\//i.test(v.url) ? "" : "Use a signing link that starts with https://")});
    if (!values) return;
    editor.insertHtml(`<table role="presentation" class="dn-callout dn-esign" width="100%" cellpadding="0" cellspacing="0" style="margin:18px 0;border:1px solid #d8e1ed;border-radius:8px;background:#f3f6fb"><tr><td style="padding:16px 18px">` +
      `<p style="margin:0 0 6px;font-weight:700">Signature requested</p><p style="margin:0 0 12px">${esc(values.note)}</p>` +
      `<a class="dn-button" href="${esc(values.url)}" style="display:inline-block;padding:12px 24px;border-radius:8px;background:#081a38;color:#ffffff;font-weight:700;text-decoration:none">${esc(values.label || "Review and sign")}</a></td></tr></table>`, {block: true});
  }

  async function note(editor) {
    const values = await ask({title: "Add an internal note", intro: "Only people using this mailbox see notes. They are removed from every email that goes out.",
      fields: [{name: "note", label: "Note", type: "textarea", required: true, placeholder: "For example: Check the venue with Grace before sending"}], submit: "Add note"});
    if (values) editor.insertHtml(`<span class="dn-note" data-note="${esc(values.note)}" contenteditable="false" title="${esc(values.note)}">Note</span>&#8203;`);
  }

  // Signatures and saved blocks
  let saved = null;
  async function snippets(force = false) {
    if (!saved || force) saved = await api("/dashboard/mail/api/snippets/");
    return saved;
  }
  DN.snippets = snippets;

  async function newSignature(editor) {
    const values = await ask({title: "Create a signature", fields: [
      {name: "name", label: "Name of this signature", value: "DigiNorth Management", required: true},
      {name: "text", label: "Signature", type: "textarea", rows: 4, value: `Best regards,\n${config.name}\nDigiNorth Ecosystem`, required: true},
      {name: "default", label: "Start every new message with this signature", type: "checkbox", value: true},
      {name: "shared", label: "Share with the mail team", type: "checkbox", value: false}], submit: "Save signature"});
    if (!values) return;
    const html = `<p>${values.text.split("\n").map((line, i) => (i === 1 ? `<strong>${esc(line)}</strong>` : esc(line))).join("<br>")}</p>`;
    try {
      const result = await api("/dashboard/mail/api/snippets/", {body: {kind: "signature", name: values.name, html, default: values.default, shared: values.shared}});
      toast(result.done);
      await snippets(true);
      if (editor) editor.insertHtml(`<div class="dn-signature">${result.row.html}</div>`, {block: true});
    } catch (error) { toast(error.message, {tone: "bad"}); }
  }

  async function signature(editor, anchor) {
    let data;
    try { data = await snippets(); } catch (error) { toast(error.message, {tone: "bad"}); return; }
    const signatures = data.rows.filter((r) => r.kind === "signature");
    DN.menu(anchor, [
      ...signatures.map((s) => ({label: s.name, detail: s.default ? "Default" : "", icon: "signature", run: () => editor.insertHtml(`<div class="dn-signature">${s.html}</div>`, {block: true})})),
      ...(signatures.length ? [{separator: true}] : []),
      {label: "Create a signature…", icon: "plus", run: () => newSignature(editor)},
      ...(signatures.some((s) => s.mine) ? [{label: "Manage signatures…", icon: "settings", run: () => manageSnippets("signature")}] : []),
    ], {label: "Signatures"});
  }

  async function saveBlock(editor) {
    const range = editor.range;
    if (!range || range.collapsed || !editor.root.contains(range.commonAncestorContainer)) { toast("Select the part of the message to save as a block first.", {tone: "bad"}); return; }
    const holder = document.createElement("div");
    holder.append(range.cloneContents());
    const values = await ask({title: "Save as a reusable block", fields: [{name: "name", label: "Block name", required: true, placeholder: "For example: Demo day details"},
      {name: "shared", label: "Share with the mail team", type: "checkbox", value: false}], submit: "Save block"});
    if (!values) return;
    try {
      const result = await api("/dashboard/mail/api/snippets/", {body: {kind: "block", name: values.name, html: holder.innerHTML, shared: values.shared}});
      toast(result.done);
      await snippets(true);
      DN.composer?.renderSide();
    } catch (error) { toast(error.message, {tone: "bad"}); }
  }

  async function manageSnippets(kind) {
    const data = await snippets(true);
    const rows = data.rows.filter((r) => r.kind === kind && r.mine);
    const list = h("ul", {class: "mr-mini-list"}, ...rows.map((row) => h("li", {class: "mr-manage-row"}, h("span", {html: `<strong>${esc(row.name)}</strong>${row.default ? " <small>Default</small>" : ""}`}),
      kind === "signature" && !row.default ? h("button", {type: "button", class: "button quiet small", text: "Make default", onclick: async () => { const r = await api(`/dashboard/mail/api/snippets/${row.id}/`, {body: {action: "default"}}); toast(r.done); closeAll(); }}) : "",
      h("button", {type: "button", class: "button danger small", text: "Delete", onclick: async () => { await api(`/dashboard/mail/api/snippets/${row.id}/`, {body: {action: "delete"}}); toast("Removed."); await snippets(true); closeAll(); DN.composer?.renderSide(); }}))));
    let closeAll = () => {};
    await dialog({title: kind === "signature" ? "Your signatures" : "Your saved blocks", body: rows.length ? list : h("p", {text: "Nothing saved yet."}), onOpen: (node, finish) => { closeAll = () => finish(null); }});
  }

  DN.inserts = {link, button, picture, webPicture, symbols, equation, chart, drawing, esign, note, signature, newSignature, saveBlock, manageSnippets, buttonHtml, renderEquation, spokenMath, drawChart};

  // The / menu
  DN.slashCommands = (editor) => [
    {label: "Text", icon: "pilcrow", keywords: "paragraph normal", run: () => editor.formatBlock("p")},
    {label: "Heading 1", icon: "heading", keywords: "title h1", run: () => editor.formatBlock("h1")},
    {label: "Heading 2", icon: "heading", keywords: "subtitle h2", run: () => editor.formatBlock("h2")},
    {label: "Heading 3", icon: "heading", keywords: "h3", run: () => editor.formatBlock("h3")},
    {label: "Bulleted list", icon: "list", keywords: "bullets ul", run: () => editor.list("ul")},
    {label: "Numbered list", icon: "list-ordered", keywords: "numbers ol", run: () => editor.list("ol")},
    {label: "Checklist", icon: "list-checks", keywords: "todo tick", run: () => editor.list("check")},
    {label: "Quote", icon: "quote", run: () => editor.formatBlock("blockquote")},
    {label: "Button", icon: "button", keywords: "call to action link", run: () => button(editor)},
    {label: "Picture", icon: "image", keywords: "image photo", run: () => picture(editor)},
    {label: "Table", icon: "table", keywords: "grid", run: () => editor.insertHtml(DN.tables.html(3, 3), {block: true})},
    {label: "Divider", icon: "divider", keywords: "line rule hr", run: () => editor.insertHtml('<hr style="border:0;border-top:1px solid #d8e1ed;margin:22px 0"><p><br></p>', {block: true})},
    ...config.blocks.filter((b) => !["heading", "text", "button", "divider"].includes(b.id)).map((b) => ({label: b.name, icon: b.icon, keywords: "block layout", run: () => editor.insertHtml(b.html, {block: true})})),
    {label: "Signature", icon: "signature", run: () => signature(editor, editor.root)},
    {label: "Chart", icon: "chart", run: () => chart(editor)},
    {label: "Equation", icon: "sigma", keywords: "maths formula", run: () => equation(editor)},
    {label: "Drawing", icon: "pen-tool", keywords: "sketch", run: () => drawing(editor)},
    {label: "Signature request", icon: "file-signature", keywords: "esign esignature sign", run: () => esign(editor)},
    {label: "Internal note", icon: "sticky-note", keywords: "comment", run: () => note(editor)},
    {label: "Page break", icon: "page-break", keywords: "document pdf", run: () => editor.insertHtml('<div class="dn-pagebreak" data-pagebreak="1"></div><p><br></p>', {block: true})},
    ...((saved?.rows || []).filter((r) => r.kind === "block").map((r) => ({label: r.name, detail: "Saved block", icon: "blocks", run: () => editor.insertHtml(r.html, {block: true})}))),
    {label: "Change layout…", icon: "layout", keywords: "template", run: () => DN.templates.gallery()},
  ];
})();
