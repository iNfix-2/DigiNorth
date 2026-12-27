// DigiNorth Mail: the document-style editor inside Compose.
// The message is a contenteditable area. Everything it writes is ordinary email HTML with styles on each element,
// and the server cleans it again before storing or sending. Undo keeps its own history, so layout changes undo too.
(() => {
  "use strict";
  const {h, esc, icon, menu, popover, closeMenus, ask, dialog, toast, fields, config, debounce} = DN;
  const ZW = "\u200B";
  const FONTS = config.fonts;
  const SIZES = [8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 32, 36];
  const STYLES = [["p", "Normal text"], ["h1", "Heading 1"], ["h2", "Heading 2"], ["h3", "Heading 3"], ["blockquote", "Quote"], ["pre", "Preformatted"]];
  const SWATCHES = ["#000000", "#434343", "#666666", "#999999", "#cccccc", "#ffffff", "#0b1e3c", "#475873",
    "#0059dd", "#006efa", "#0b6e45", "#16a34a", "#ff7b30", "#c2410c", "#b3261e", "#7c3aed", "#db2777", "#ca8a04",
    "#e9f2ff", "#e0f4ea", "#fff1e8", "#fdebe9", "#fff2d1", "#f3e8ff", "#fce7f3", "#f3f6fb"];
  const BLOCK_TAGS = "P,H1,H2,H3,H4,LI,BLOCKQUOTE,PRE,DIV,TD,TH";
  const RECORD = new Set(["task", "cohort", "project", "meeting", "announcement"]);
  const mac = /Mac|iPhone|iPad/.test(navigator.platform);
  const key = (combo) => combo.replace("Mod", mac ? "⌘" : "Ctrl");

  function chip(name) {
    const field = fields[name];
    if (!field) return "";
    return `<span class="dn-field${RECORD.has(field.category) ? " is-record" : ""}" data-field="${name}" contenteditable="false">${esc(field.label)}</span>`;
  }
  DN.chip = chip;

  // Chips get their colour and become one piece again whenever HTML comes in.
  function dress(root) {
    root.querySelectorAll("span.dn-field[data-field]").forEach((node) => {
      const field = fields[node.dataset.field];
      node.setAttribute("contenteditable", "false");
      node.classList.toggle("is-record", !!field && RECORD.has(field.category));
      if (field) node.textContent = field.label;
    });
    root.querySelectorAll("span.dn-note").forEach((node) => { node.setAttribute("contenteditable", "false"); node.title = node.dataset.note || "Internal note"; });
    root.querySelectorAll("a.dn-button").forEach((node) => node.setAttribute("draggable", "false"));
  }
  DN.dress = dress;

  class Editor {
    constructor(root, {onChange, hooks = {}} = {}) {
      this.root = root;
      this.paper = root.closest(".mr-paper");
      this.onChange = onChange || (() => {});
      this.hooks = hooks;
      this.stack = [];
      this.index = -1;
      this.range = null;
      this.cleanPaste = true;
      this.painter = null;
      this.typing = debounce(() => this.snapshot(), 450);
      root.setAttribute("spellcheck", "true");
      root.setAttribute("lang", "en");
      document.addEventListener("selectionchange", () => {
        const selection = getSelection();
        if (selection.rangeCount && root.contains(selection.anchorNode)) {
          this.range = selection.getRangeAt(0).cloneRange();
          this.hooks.selection?.();
        }
      });
      root.addEventListener("input", (event) => this.input(event));
      root.addEventListener("beforeinput", (event) => {
        if (event.inputType === "historyUndo") { event.preventDefault(); this.undo(); }
        if (event.inputType === "historyRedo") { event.preventDefault(); this.redo(); }
      });
      root.addEventListener("keydown", (event) => this.keydown(event));
      root.addEventListener("paste", (event) => this.paste(event));
      root.addEventListener("drop", (event) => this.drop(event));
      root.addEventListener("click", (event) => this.click(event));
      root.addEventListener("dblclick", (event) => {
        const button = event.target.closest("a.dn-button");
        if (button) { event.preventDefault(); this.editButton(button); }
      });
      root.addEventListener("mouseup", () => { if (this.painter) setTimeout(() => this.applyPaint(), 0); });
      this.sections = new Sections(this);
      this.images = new ImageTools(this);
      this.suggest = new Suggest(this);
    }

    // Content
    html() {
      const copy = this.root.cloneNode(true);
      copy.querySelectorAll("[contenteditable]").forEach((n) => n.removeAttribute("contenteditable"));
      copy.querySelectorAll(".is-selected,.is-record").forEach((n) => n.classList.remove("is-selected", "is-record"));
      copy.querySelectorAll("[draggable]").forEach((n) => n.removeAttribute("draggable"));
      return copy.innerHTML.replaceAll(ZW, "").replace(/ class=""/g, "");
    }

    text() { return this.root.innerText.replaceAll(ZW, ""); }

    isEmpty() { return !this.text().trim() && !this.root.querySelector("img,table,hr,.dn-field,a.dn-button"); }

    setHtml(html, {record = true} = {}) {
      this.root.innerHTML = html && html.trim() ? html : "<p><br></p>";
      dress(this.root);
      if (record) this.snapshot(true);
      this.changed(false);
    }

    changed(snap = true) {
      if (snap) this.snapshot();
      this.onChange();
    }

    input(event) {
      if (event.inputType?.startsWith("insert") || event.inputType?.startsWith("delete")) this.typing();
      if (!this.root.firstElementChild) this.root.innerHTML = "<p><br></p>";
      this.suggest.input(event);
      this.onChange();
    }

    // Selection
    focus() {
      this.root.focus({preventScroll: true});
      const selection = getSelection();
      if (this.range && this.root.contains(this.range.startContainer)) {
        selection.removeAllRanges();
        selection.addRange(this.range);
      } else if (!selection.rangeCount || !this.root.contains(selection.anchorNode)) {
        const range = document.createRange();
        range.selectNodeContents(this.root.lastElementChild || this.root);
        range.collapse(false);
        selection.removeAllRanges();
        selection.addRange(range);
        this.range = range.cloneRange();
      }
    }

    selectedText() { return this.range && this.root.contains(this.range.startContainer) ? this.range.toString() : ""; }

    currentBlock() {
      let node = this.range?.startContainer;
      if (!node || !this.root.contains(node)) return null;
      if (node.nodeType === 3) node = node.parentElement;
      return node.closest(BLOCK_TAGS) && this.root.contains(node.closest(BLOCK_TAGS)) ? node.closest(BLOCK_TAGS) : null;
    }

    blocks() {
      const range = this.range;
      if (!range || !this.root.contains(range.commonAncestorContainer)) return [];
      const found = [...this.root.querySelectorAll("p,h1,h2,h3,h4,li,blockquote,pre")].filter((node) => range.intersectsNode(node) && !node.querySelector("p,h1,h2,h3,h4,li"));
      const own = this.currentBlock();
      if (!found.length && own) found.push(own);
      return found;
    }

    // Undo and redo keep whole snapshots, so moving a section or applying a layout undoes cleanly.
    caret() {
      const range = this.range;
      if (!range || !this.root.contains(range.startContainer)) return null;
      const path = (node) => { const steps = []; while (node && node !== this.root) { steps.unshift([...node.parentNode.childNodes].indexOf(node)); node = node.parentNode; } return steps; };
      return {start: path(range.startContainer), startOffset: range.startOffset, end: path(range.endContainer), endOffset: range.endOffset};
    }

    placeCaret(caret) {
      if (!caret) return;
      const find = (steps) => steps.reduce((node, index) => node?.childNodes[index], this.root);
      const start = find(caret.start), end = find(caret.end);
      if (!start || !end) return;
      try {
        const range = document.createRange();
        range.setStart(start, Math.min(caret.startOffset, start.nodeType === 3 ? start.length : start.childNodes.length));
        range.setEnd(end, Math.min(caret.endOffset, end.nodeType === 3 ? end.length : end.childNodes.length));
        const selection = getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        this.range = range.cloneRange();
      } catch { /* The document changed shape; the caret simply stays where it is. */ }
    }

    snapshot(force = false) {
      this.typing.cancel();
      const html = this.root.innerHTML;
      if (!force && this.stack[this.index]?.html === html) return;
      this.stack = this.stack.slice(0, this.index + 1);
      this.stack.push({html, caret: this.caret()});
      if (this.stack.length > 300) this.stack.shift();
      this.index = this.stack.length - 1;
      this.hooks.history?.();
    }

    undo() {
      if (this.stack[this.index]?.html !== this.root.innerHTML) this.snapshot();
      if (this.index <= 0) return;
      this.index--;
      this.restoreSnapshot();
    }

    redo() {
      if (this.index >= this.stack.length - 1) return;
      this.index++;
      this.restoreSnapshot();
    }

    restoreSnapshot() {
      const state = this.stack[this.index];
      this.root.innerHTML = state.html;
      dress(this.root);
      this.root.focus({preventScroll: true});
      this.placeCaret(state.caret);
      this.onChange();
      this.hooks.history?.();
    }

    // Commands
    exec(command, value = null, {css = true} = {}) {
      this.snapshot();
      this.focus();
      document.execCommand("styleWithCSS", false, css);
      document.execCommand(command, false, value);
      this.cleanup();
      this.changed();
    }

    cleanup() {
      this.root.querySelectorAll("font[size]").forEach((font) => {
        const span = document.createElement("span");
        span.style.fontSize = font.dataset.pt ? `${font.dataset.pt}pt` : "";
        span.append(...font.childNodes);
        font.replaceWith(span);
      });
      this.root.querySelectorAll("span:not([class]):not([style])").forEach((span) => { if (!span.attributes.length) span.replaceWith(...span.childNodes); });
      if (!this.root.firstElementChild) this.root.innerHTML = "<p><br></p>";
    }

    fontSize(points) {
      const pt = Math.max(6, Math.min(96, Number(points) || 11));
      this.snapshot();
      this.focus();
      if (this.range?.collapsed) {
        const span = document.createElement("span");
        span.style.fontSize = `${pt}pt`;
        span.textContent = ZW;
        this.range.insertNode(span);
        const range = document.createRange();
        range.setStart(span.firstChild, 1);
        range.collapse(true);
        getSelection().removeAllRanges();
        getSelection().addRange(range);
        this.range = range;
      } else {
        document.execCommand("styleWithCSS", false, false);
        document.execCommand("fontSize", false, "7");
        this.root.querySelectorAll('font[size="7"]').forEach((font) => { font.dataset.pt = pt; });
        this.cleanup();
      }
      this.changed();
    }

    formatBlock(tag) {
      if (tag === "pre" || tag === "blockquote" || /^h\d$|^p$/.test(tag)) this.exec("formatBlock", `<${tag}>`);
    }

    setBlockStyle(property, value) {
      this.snapshot();
      const blocks = this.blocks();
      blocks.forEach((block) => { block.style[property] = value; });
      if (blocks.length) this.changed();
    }

    list(kind) {
      const block = this.currentBlock();
      const current = block?.closest("ul,ol");
      if (kind === "check") {
        if (current?.dataset.type === "checklist") { this.exec("insertUnorderedList"); return; }
        if (!current || current.tagName !== "UL") this.exec("insertUnorderedList");
        const list = this.currentBlock()?.closest("ul");
        if (list) { list.dataset.type = "checklist"; this.changed(); }
        return;
      }
      if (current?.dataset.type === "checklist" && kind === "ul") { delete current.dataset.type; this.changed(); return; }
      this.exec(kind === "ol" ? "insertOrderedList" : "insertUnorderedList");
    }

    insertHtml(html, {block = false} = {}) {
      this.snapshot();
      this.focus();
      if (block) {
        // Blocks go after the paragraph the cursor is in, never inside it.
        const top = this.topLevel(this.range?.startContainer);
        const holder = document.createElement("div");
        holder.innerHTML = html;
        const nodes = [...holder.childNodes];
        if (top) {
          const empty = top.tagName === "P" && !top.textContent.replaceAll(ZW, "").trim() && !top.querySelector("img,.dn-field");
          top.after(...nodes);
          if (empty) top.remove();
        } else this.root.append(...nodes);
        let last = nodes[nodes.length - 1];
        if (!last?.nextElementSibling) { const p = document.createElement("p"); p.innerHTML = "<br>"; this.root.append(p); last = p; }
        dress(this.root);
        const range = document.createRange();
        range.selectNodeContents(last.nextElementSibling || last);
        range.collapse(true);
        getSelection().removeAllRanges();
        getSelection().addRange(range);
        this.range = range;
      } else {
        document.execCommand("insertHTML", false, html);
        dress(this.root);
      }
      this.changed();
    }

    insertField(name) {
      if (!fields[name]) return;
      this.insertHtml(chip(name) + ZW);
    }

    topLevel(node) {
      while (node && node.parentNode !== this.root) node = node.parentNode;
      return node && node.nodeType === 1 ? node : node?.parentElement === this.root ? node : null;
    }

    clearFormatting() {
      this.snapshot();
      this.focus();
      document.execCommand("removeFormat");
      document.execCommand("unlink");
      this.blocks().forEach((block) => { block.removeAttribute("style"); });
      this.changed();
    }

    state(command) {
      try { return document.queryCommandState(command); } catch { return false; }
    }

    // Keyboard
    keydown(event) {
      if (this.suggest.keydown(event)) return;
      const mod = mac ? event.metaKey : event.ctrlKey;
      const k = event.key.toLowerCase();
      if (mod && !event.altKey) {
        const shortcuts = {
          b: () => this.exec("bold"), i: () => this.exec("italic"), u: () => this.exec("underline"), k: () => this.hooks.link?.(),
          z: () => (event.shiftKey ? this.redo() : this.undo()), y: () => this.redo(), "\\": () => this.clearFormatting(),
          "]": () => this.exec("indent"), "[": () => this.exec("outdent"), f: () => this.hooks.find?.(false), h: () => this.hooks.find?.(true),
          "/": () => this.hooks.shortcuts?.(),
        };
        const shifted = {7: () => this.list("ol"), "&": () => this.list("ol"), 8: () => this.list("ul"), "*": () => this.list("ul"), 9: () => this.list("check"), "(": () => this.list("check"),
          x: () => this.exec("strikeThrough"), l: () => this.exec("justifyLeft"), e: () => this.exec("justifyCenter"), r: () => this.exec("justifyRight"), j: () => this.exec("justifyFull")};
        const run = event.shiftKey ? (shifted[k] || (k === "z" ? shortcuts.z : null)) : shortcuts[k];
        if (run) { event.preventDefault(); run(); return; }
      }
      if (mod && event.altKey && ["0", "1", "2", "3"].includes(event.key)) {
        event.preventDefault();
        this.formatBlock(event.key === "0" ? "p" : `h${event.key}`);
        return;
      }
      if (event.key === "Tab" && this.currentBlock()?.closest("li")) {
        event.preventDefault();
        this.exec(event.shiftKey ? "outdent" : "indent");
      } else if (event.key === "Tab" && this.currentBlock()?.closest("td,th")) {
        event.preventDefault();
        const cells = [...this.currentBlock().closest("table").querySelectorAll("td,th")];
        const next = cells[cells.indexOf(this.currentBlock().closest("td,th")) + (event.shiftKey ? -1 : 1)];
        if (next) { const range = document.createRange(); range.selectNodeContents(next); range.collapse(false); getSelection().removeAllRanges(); getSelection().addRange(range); }
        else if (!event.shiftKey) DN.tables.addRow(this, "below");
      } else if (event.key === "Enter" || event.key === " " || event.key === "Backspace" || event.key === "Delete") {
        this.snapshot();
      }
    }

    // A tick in a checklist turns on and off with a click.
    click(event) {
      const item = event.target.closest('ul[data-type="checklist"] > li');
      if (item && event.target === item && event.offsetX < parseFloat(getComputedStyle(item).paddingLeft)) {
        this.snapshot();
        item.dataset.checked = item.dataset.checked === "true" ? "false" : "true";
        this.changed();
      }
      const note = event.target.closest("span.dn-note");
      if (note) this.editNote(note);
      const field = event.target.closest("span.dn-field");
      if (field) {
        const range = document.createRange();
        range.setStartAfter(field);
        range.collapse(true);
        getSelection().removeAllRanges();
        getSelection().addRange(range);
      }
    }

    // Pasting: tidy HTML from other programs, keep pictures, and never let scripts or odd styles in.
    paste(event) {
      const data = event.clipboardData;
      if (!data) return;
      const files = [...data.files].filter((file) => file.type.startsWith("image/"));
      if (files.length) {
        event.preventDefault();
        files.forEach((file) => this.hooks.image?.(file));
        return;
      }
      const html = data.getData("text/html");
      event.preventDefault();
      this.snapshot();
      if (html && this.cleanPaste !== "plain") {
        document.execCommand("insertHTML", false, tidy(html, this.cleanPaste === false));
      } else {
        const text = data.getData("text/plain");
        document.execCommand("insertHTML", false, esc(text).replace(/\r?\n\r?\n/g, "</p><p>").replace(/\r?\n/g, "<br>"));
      }
      dress(this.root);
      this.changed();
    }

    drop(event) {
      const files = [...(event.dataTransfer?.files || [])];
      if (!files.length) return;
      event.preventDefault();
      event.stopPropagation();
      const position = document.caretRangeFromPoint?.(event.clientX, event.clientY);
      if (position) { getSelection().removeAllRanges(); getSelection().addRange(position); this.range = position; }
      files.forEach((file) => (file.type.startsWith("image/") ? this.hooks.image?.(file) : this.hooks.attach?.(file)));
    }

    // Copy formatting: take the look of the selected words, then paint it onto the next selection.
    startPaint() {
      const node = this.range?.startContainer?.nodeType === 3 ? this.range.startContainer.parentElement : this.range?.startContainer;
      if (!node || !this.root.contains(node)) return;
      const style = getComputedStyle(node);
      this.painter = {bold: this.state("bold"), italic: this.state("italic"), underline: this.state("underline"), strike: this.state("strikeThrough"),
        color: style.color, font: style.fontFamily.split(",")[0].replace(/["']/g, ""), size: Math.round(parseFloat(style.fontSize) * 0.75)};
      const highlight = node.closest("[style*=background]");
      this.painter.background = highlight ? highlight.style.backgroundColor : "";
      this.root.classList.add("is-painting");
      toast("Now select the words to give this look.", {timeout: 4000});
    }

    applyPaint() {
      const paint = this.painter;
      if (!paint || !this.range || this.range.collapsed) return;
      this.painter = null;
      this.root.classList.remove("is-painting");
      this.snapshot();
      this.focus();
      document.execCommand("removeFormat");
      document.execCommand("styleWithCSS", false, true);
      if (paint.bold) document.execCommand("bold");
      if (paint.italic) document.execCommand("italic");
      if (paint.underline) document.execCommand("underline");
      if (paint.strike) document.execCommand("strikeThrough");
      document.execCommand("foreColor", false, paint.color);
      if (paint.background) document.execCommand("hiliteColor", false, paint.background);
      if (FONTS.includes(paint.font)) document.execCommand("fontName", false, paint.font);
      this.fontSize(paint.size);
      this.changed();
    }

    editButton(button) {
      DN.inserts.button(this, button);
    }

    async editNote(note) {
      const values = await ask({title: "Internal note", intro: "Notes stay inside DigiNorth. They are removed from every email that goes out.",
        fields: [{name: "note", label: "Note", type: "textarea", value: note.dataset.note || ""}], submit: "Save note"});
      if (!values) return;
      this.snapshot();
      if (values.note) { note.dataset.note = values.note; note.title = values.note; } else note.remove();
      this.changed();
    }

    wordCount() {
      const text = this.text();
      const words = (text.match(/[\p{L}\p{N}'’-]+/gu) || []).length;
      return {words, characters: text.replace(/\s/g, "").length, paragraphs: this.root.querySelectorAll("p,h1,h2,h3,li,blockquote").length};
    }
  }

  // Pasted HTML: keep structure and simple emphasis, drop everything else.
  function tidy(html, keepStyle) {
    const doc = new DOMParser().parseFromString(html, "text/html");
    doc.querySelectorAll("script,style,meta,link,title,xml,iframe,object,embed,form,input,button,select,textarea,svg,canvas,video,audio,o\\:p").forEach((n) => n.remove());
    const allowed = new Set(["P", "BR", "B", "STRONG", "I", "EM", "U", "S", "A", "UL", "OL", "LI", "H1", "H2", "H3", "H4", "BLOCKQUOTE", "TABLE", "THEAD", "TBODY", "TR", "TD", "TH", "IMG", "SPAN", "SUB", "SUP", "HR", "PRE", "CODE"]);
    const walk = (node) => {
      for (const child of [...node.children]) {
        walk(child);
        if (!allowed.has(child.tagName)) {
          if (child.tagName === "DIV") { const p = doc.createElement("p"); p.append(...child.childNodes); child.replaceWith(p); }
          else child.replaceWith(...child.childNodes);
          continue;
        }
        const keep = {A: ["href"], IMG: ["src", "alt", "width"], TD: ["colspan", "rowspan"], TH: ["colspan", "rowspan"]}[child.tagName] || [];
        const bold = /font-weight:\s*(bold|[6-9]00)/.test(child.getAttribute("style") || "");
        const italic = /font-style:\s*italic/.test(child.getAttribute("style") || "");
        const style = child.getAttribute("style") || "";
        for (const attribute of [...child.attributes]) if (!keep.includes(attribute.name) && !(keepStyle && attribute.name === "style")) child.removeAttribute(attribute.name);
        if (keepStyle && style) child.setAttribute("style", style.split(";").filter((rule) => /^\s*(color|background-color|font-weight|font-style|text-decoration|text-align)\s*:/.test(rule) && !/mso-|url\(/i.test(rule)).join(";"));
        if (child.tagName === "A" && !/^(https?:|mailto:|tel:)/i.test(child.getAttribute("href") || "")) child.removeAttribute("href");
        if (child.tagName === "IMG" && !/^https?:/i.test(child.getAttribute("src") || "")) child.remove();
        if (child.tagName === "TD" || child.tagName === "TH") child.setAttribute("style", "border:1px solid #d8e1ed;padding:8px");
        if (child.tagName === "SPAN" && !keepStyle) {
          if (bold || italic) { const b = doc.createElement(bold ? "strong" : "em"); b.append(...child.childNodes); child.replaceWith(b); }
          else child.replaceWith(...child.childNodes);
        }
      }
    };
    walk(doc.body);
    doc.querySelectorAll("table").forEach((table) => table.setAttribute("style", "width:100%;border-collapse:collapse;margin:8px 0 14px"));
    return doc.body.innerHTML.replace(/<!--[\s\S]*?-->/g, "");
  }

  // Sections: the top-level blocks of a layout. Move, copy, remove or drag them, and drop new blocks between them.
  class Sections {
    constructor(editor) {
      this.editor = editor;
      this.bar = h("div", {class: "mr-section-bar", role: "toolbar", "aria-label": "Section", hidden: true});
      const button = (name, label, run) => {
        const b = h("button", {type: "button", class: "mr-icon-button", "aria-label": label, title: label, html: icon(name)});
        b.addEventListener("mousedown", (event) => event.preventDefault());
        b.addEventListener("click", run);
        this.bar.append(b);
        return b;
      };
      this.grip = button("grip", "Drag to move this section", () => {});
      this.grip.draggable = true;
      button("arrow-up", "Move section up", () => this.move(-1));
      button("arrow-down", "Move section down", () => this.move(1));
      button("copy", "Duplicate section", () => this.duplicate());
      button("trash-2", "Remove section", () => this.remove());
      this.line = h("div", {class: "mr-drop-line", hidden: true});
      editor.paper.append(this.bar, this.line);
      this.current = null;
      editor.root.addEventListener("mouseover", (event) => this.hover(event.target));
      editor.root.addEventListener("focusin", () => this.hover(editor.range?.startContainer));
      editor.paper.addEventListener("mouseleave", () => { if (!this.dragging) this.hide(); });
      this.grip.addEventListener("dragstart", (event) => {
        if (!this.current) return;
        this.dragging = this.current;
        event.dataTransfer.setData("text/dn-section", "1");
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setDragImage(this.current, 20, 20);
      });
      this.grip.addEventListener("dragend", () => { this.dragging = null; this.line.hidden = true; });
      editor.root.addEventListener("dragover", (event) => this.dragover(event));
      editor.root.addEventListener("dragleave", () => { this.line.hidden = true; });
      editor.root.addEventListener("drop", (event) => this.dropped(event), true);
    }

    hover(node) {
      if (this.dragging) return;
      const top = this.editor.topLevel(node?.nodeType === 3 ? node.parentNode : node);
      if (!top || top === this.editor.root) return;
      this.current = top;
      const paper = this.editor.paper.getBoundingClientRect(), rect = top.getBoundingClientRect();
      this.bar.hidden = false;
      this.bar.style.top = `${rect.top - paper.top + this.editor.paper.scrollTop}px`;
    }

    hide() { this.bar.hidden = true; }

    move(step) {
      const node = this.current;
      if (!node) return;
      const target = step < 0 ? node.previousElementSibling : node.nextElementSibling;
      if (!target) return;
      this.editor.snapshot();
      step < 0 ? target.before(node) : target.after(node);
      this.editor.changed();
      this.hover(node);
      node.scrollIntoView({block: "nearest"});
    }

    duplicate() {
      const node = this.current;
      if (!node) return;
      this.editor.snapshot();
      const copy = node.cloneNode(true);
      node.after(copy);
      dress(this.editor.root);
      this.editor.changed();
      this.hover(copy);
    }

    remove() {
      const node = this.current;
      if (!node) return;
      this.editor.snapshot();
      node.remove();
      if (!this.editor.root.firstElementChild) this.editor.root.innerHTML = "<p><br></p>";
      this.hide();
      this.editor.changed();
      toast("Section removed.", {action: {label: "Undo", run: () => this.editor.undo()}});
    }

    gap(event) {
      const children = [...this.editor.root.children];
      let before = null;
      for (const child of children) {
        const rect = child.getBoundingClientRect();
        if (event.clientY < rect.top + rect.height / 2) { before = child; break; }
      }
      return before;
    }

    dragover(event) {
      const types = event.dataTransfer?.types || [];
      if (!types.includes("text/dn-section") && !types.includes("text/dn-block")) return;
      event.preventDefault();
      const before = this.gap(event);
      const paper = this.editor.paper.getBoundingClientRect();
      const rect = before ? before.getBoundingClientRect() : this.editor.root.lastElementChild?.getBoundingClientRect();
      if (!rect) return;
      this.line.hidden = false;
      this.line.style.top = `${(before ? rect.top - 4 : rect.bottom + 4) - paper.top + this.editor.paper.scrollTop}px`;
    }

    dropped(event) {
      const types = event.dataTransfer?.types || [];
      if (!types.includes("text/dn-section") && !types.includes("text/dn-block")) return;
      event.preventDefault();
      event.stopPropagation();
      this.line.hidden = true;
      const before = this.gap(event);
      this.editor.snapshot();
      if (types.includes("text/dn-section") && this.dragging) {
        if (before !== this.dragging) before ? before.before(this.dragging) : this.editor.root.append(this.dragging);
      } else {
        const holder = document.createElement("div");
        holder.innerHTML = event.dataTransfer.getData("text/dn-block");
        const nodes = [...holder.childNodes];
        before ? before.before(...nodes) : this.editor.root.append(...nodes);
        dress(this.editor.root);
      }
      this.dragging = null;
      this.editor.changed();
    }
  }

  // Pictures: click one to size, align, describe or remove it. Drag the corner to resize.
  class ImageTools {
    constructor(editor) {
      this.editor = editor;
      this.image = null;
      this.bar = h("div", {class: "mr-image-bar", role: "toolbar", "aria-label": "Picture", hidden: true});
      const add = (label, run, iconName) => {
        const b = h("button", {type: "button", class: iconName ? "mr-icon-button" : "mr-chip-button", title: label, "aria-label": label, html: iconName ? icon(iconName) : esc(label)});
        b.addEventListener("mousedown", (event) => event.preventDefault());
        b.addEventListener("click", run);
        this.bar.append(b);
      };
      for (const percent of [25, 50, 75, 100]) add(`${percent}%`, () => this.width(`${percent}%`));
      add("Align left", () => this.align("left"), "align-left");
      add("Centre", () => this.align("center"), "align-center");
      add("Align right", () => this.align("right"), "align-right");
      add("Describe the picture", () => this.describe(), "pencil");
      add("Link the picture", () => editor.hooks.link?.(this.image), "link");
      add("Remove picture", () => this.remove(), "trash-2");
      this.handle = h("span", {class: "mr-image-handle", hidden: true, "aria-hidden": "true"});
      editor.paper.append(this.bar, this.handle);
      editor.root.addEventListener("click", (event) => {
        const image = event.target.closest("img");
        if (image) { this.select(image); } else this.deselect();
      });
      editor.root.addEventListener("keydown", () => this.deselect());
      this.handle.addEventListener("pointerdown", (event) => this.resize(event));
    }

    select(image) {
      this.deselect();
      this.image = image;
      image.classList.add("is-selected");
      this.place();
      const range = document.createRange();
      range.selectNode(image);
      getSelection().removeAllRanges();
      getSelection().addRange(range);
      this.editor.range = range;
    }

    place() {
      if (!this.image) return;
      const paper = this.editor.paper.getBoundingClientRect(), rect = this.image.getBoundingClientRect();
      this.bar.hidden = this.handle.hidden = false;
      this.bar.style.top = `${rect.top - paper.top + this.editor.paper.scrollTop - 44}px`;
      this.bar.style.left = `${Math.max(4, rect.left - paper.left)}px`;
      this.handle.style.top = `${rect.bottom - paper.top + this.editor.paper.scrollTop - 7}px`;
      this.handle.style.left = `${rect.right - paper.left - 7}px`;
    }

    deselect() {
      this.image?.classList.remove("is-selected");
      this.image = null;
      this.bar.hidden = this.handle.hidden = true;
    }

    width(value) {
      this.editor.snapshot();
      this.image.style.width = value;
      this.image.style.maxWidth = "100%";
      this.image.style.height = "auto";
      this.image.removeAttribute("width");
      this.image.removeAttribute("height");
      this.editor.changed();
      this.place();
    }

    align(side) {
      this.editor.snapshot();
      const holder = this.image.closest("p,div,td") || this.image.parentElement;
      if (holder && holder !== this.editor.root && holder.querySelectorAll("img").length === 1 && !holder.textContent.trim()) holder.style.textAlign = side;
      else {
        const p = document.createElement("p");
        p.style.textAlign = side;
        this.image.before(p);
        p.append(this.image);
      }
      this.editor.changed();
      this.place();
    }

    async describe() {
      const image = this.image;
      const values = await ask({title: "Describe the picture", intro: "People who cannot see pictures hear or read this instead. Mail apps also show it when pictures are blocked.",
        fields: [{name: "alt", label: "Description", value: image.alt, placeholder: "For example: Cohort A members at demo day"}], submit: "Save"});
      if (!values) return;
      this.editor.snapshot();
      image.alt = values.alt;
      this.editor.changed();
    }

    remove() {
      this.editor.snapshot();
      this.image.remove();
      this.deselect();
      this.editor.changed();
    }

    resize(event) {
      const image = this.image;
      if (!image) return;
      event.preventDefault();
      const startX = event.clientX, startWidth = image.getBoundingClientRect().width;
      const most = this.editor.root.getBoundingClientRect().width;
      this.editor.snapshot();
      const moveTo = (move) => {
        image.style.width = `${Math.round(Math.max(40, Math.min(most, startWidth + move.clientX - startX)))}px`;
        image.style.height = "auto";
        this.place();
      };
      const stop = () => { removeEventListener("pointermove", moveTo); removeEventListener("pointerup", stop); this.editor.changed(); };
      addEventListener("pointermove", moveTo);
      addEventListener("pointerup", stop);
    }
  }

  // Suggestions while typing: @ for DigiNorth details, / for blocks. Focus stays in the message throughout.
  class Suggest {
    constructor(editor) {
      this.editor = editor;
      this.box = h("div", {class: "mr-suggest", role: "listbox", id: `mr-suggest-${Math.random().toString(36).slice(2)}`, hidden: true});
      document.body.append(this.box);
      this.active = 0;
      this.items = [];
      this.trigger = null;
      this.search = debounce((q) => this.findRecords(q), 220);
      this.seq = 0;
      editor.root.addEventListener("blur", () => setTimeout(() => { if (!this.box.contains(document.activeElement)) this.close(); }, 150));
    }

    input(event) {
      if (event.inputType === "insertText" && (event.data === "@" || event.data === "/")) {
        const range = getSelection().getRangeAt(0);
        const node = range.startContainer;
        const before = node.nodeType === 3 ? node.data.slice(0, range.startOffset - 1) : "";
        if (event.data === "/" && /\S$/.test(before)) return;
        if (event.data === "@" && /[\w.]$/.test(before)) return;
        this.open(event.data, node, range.startOffset - 1);
        return;
      }
      if (this.trigger) this.update();
    }

    open(kind, node, offset) {
      this.trigger = {kind, node, offset};
      this.mode = kind === "@" ? "fields" : "blocks";
      this.record = null;
      this.update();
    }

    query() {
      const t = this.trigger;
      const range = getSelection().rangeCount ? getSelection().getRangeAt(0) : null;
      if (!t || !range || range.startContainer !== t.node || range.startOffset <= t.offset || t.node.data?.[t.offset] !== t.kind) return null;
      return t.node.data.slice(t.offset + 1, range.startOffset);
    }

    update() {
      const q = this.query();
      if (q === null || q.length > 40 || /\s\s/.test(q)) { this.close(); return; }
      const words = q.toLowerCase().trim();
      if (this.trigger.kind === "/") {
        const commands = DN.slashCommands(this.editor).filter((c) => !words || c.label.toLowerCase().includes(words) || (c.keywords || "").includes(words));
        this.show(commands.map((c) => ({label: c.label, detail: c.detail, icon: c.icon, run: () => this.runBlock(c.run)})), "Insert a block");
        return;
      }
      if (this.record) {
        const group = DN.config.fields.find((g) => g.category === this.record.category);
        const items = group.fields.filter((f) => !words || f.label.toLowerCase().includes(words)).map((f) => ({label: f.label, detail: `${group.label} · ${this.record.label}`, icon: "braces", run: () => this.pick(f.name)}));
        this.show(items, `${group.label}: ${this.record.label}`);
        return;
      }
      const items = [];
      for (const group of DN.config.fields) {
        for (const field of group.fields) {
          if (!words || field.label.toLowerCase().includes(words) || group.label.toLowerCase().includes(words)) {
            items.push({label: field.label, detail: group.personal && !group.pickable ? "Each person’s own" : group.label, icon: "braces", run: () => this.pick(field.name), group: group.label});
          }
        }
      }
      this.fieldItems = items.slice(0, words ? 12 : 9);
      this.recordItems = this.recordItems && this.lastWords === words ? this.recordItems : [];
      this.lastWords = words;
      this.show([...this.fieldItems, ...this.recordItems], "Insert a field or choose a record");
      if (words.length >= 2) this.search(words);
    }

    async findRecords(q) {
      const seq = ++this.seq;
      try {
        const data = await DN.api(`/dashboard/mail/api/records/?category=any&q=${encodeURIComponent(q)}`);
        if (seq !== this.seq || !this.trigger || this.record) return;
        const names = {task: "Task", cohort: "Cohort", project: "Project", meeting: "Meeting", announcement: "Announcement"};
        this.recordItems = data.rows.map((row) => ({label: row.label, detail: `${names[row.category]} · ${row.detail}`, icon: "chevron-right", run: () => {
          DN.composer?.chooseRecord(row.category, row);
          this.record = {...row, category: row.category};
          this.trigger.node.data = this.trigger.node.data.slice(0, this.trigger.offset + 1) + this.trigger.node.data.slice(this.trigger.offset + 1 + (this.query()?.length || 0));
          const range = document.createRange();
          range.setStart(this.trigger.node, this.trigger.offset + 1);
          range.collapse(true);
          getSelection().removeAllRanges();
          getSelection().addRange(range);
          this.update();
        }}));
        this.show([...(this.fieldItems || []), ...this.recordItems], "Insert a field or choose a record");
      } catch { /* Suggestions are optional; typing goes on. */ }
    }

    show(items, title) {
      this.items = items;
      this.active = Math.min(this.active, Math.max(0, items.length - 1));
      this.box.replaceChildren(h("div", {class: "mr-suggest-title", text: title}),
        ...(items.length ? items.map((item, index) => {
          const option = h("div", {class: "mr-suggest-item", role: "option", id: `${this.box.id}-${index}`, "aria-selected": String(index === this.active),
            html: `${icon(item.icon || "braces")}<span><strong>${esc(item.label)}</strong>${item.detail ? `<small>${esc(item.detail)}</small>` : ""}</span>`});
          option.addEventListener("mousedown", (event) => { event.preventDefault(); this.choose(index); });
          return option;
        }) : [h("div", {class: "mr-suggest-empty", text: this.trigger?.kind === "@" ? "No field or record matches. Keep typing, or press Escape." : "No block matches."})]));
      const range = getSelection().getRangeAt(0).cloneRange();
      const rect = range.getClientRects()[0] || this.editor.root.getBoundingClientRect();
      this.box.hidden = false;
      DN.place(this.box, {left: rect.left, right: rect.right, top: rect.top, bottom: rect.bottom});
      this.editor.root.setAttribute("aria-activedescendant", `${this.box.id}-${this.active}`);
      this.editor.root.setAttribute("aria-controls", this.box.id);
    }

    keydown(event) {
      if (!this.trigger || this.box.hidden) return false;
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        this.active = (this.active + (event.key === "ArrowDown" ? 1 : -1) + this.items.length) % Math.max(1, this.items.length);
        this.box.querySelectorAll(".mr-suggest-item").forEach((n, i) => n.setAttribute("aria-selected", String(i === this.active)));
        this.box.querySelector('[aria-selected="true"]')?.scrollIntoView({block: "nearest"});
        this.editor.root.setAttribute("aria-activedescendant", `${this.box.id}-${this.active}`);
        return true;
      }
      if ((event.key === "Enter" || event.key === "Tab") && this.items.length) { event.preventDefault(); this.choose(this.active); return true; }
      if (event.key === "Escape") { event.preventDefault(); this.close(); return true; }
      if (event.key === "Backspace" && this.record && this.query() === "") { event.preventDefault(); this.record = null; this.update(); return true; }
      return false;
    }

    removeTrigger() {
      const t = this.trigger;
      const q = this.query() ?? "";
      const range = document.createRange();
      range.setStart(t.node, t.offset);
      range.setEnd(t.node, Math.min(t.node.length, t.offset + 1 + q.length));
      getSelection().removeAllRanges();
      getSelection().addRange(range);
      document.execCommand("delete");
      this.editor.range = getSelection().getRangeAt(0).cloneRange();
    }

    choose(index) {
      const item = this.items[index];
      if (item) item.run();
    }

    pick(name) {
      this.removeTrigger();
      this.close();
      this.editor.insertField(name);
    }

    runBlock(run) {
      this.removeTrigger();
      this.close();
      run();
    }

    close() {
      this.trigger = null;
      this.record = null;
      this.recordItems = [];
      this.box.hidden = true;
      this.editor.root.removeAttribute("aria-activedescendant");
    }
  }

  // Tables
  DN.tables = {
    cell(editor) { return editor.currentBlock()?.closest("td,th"); },
    html(rows, cols) {
      const cell = '<td style="border:1px solid #d8e1ed;padding:8px;vertical-align:top"><br></td>';
      return `<table style="width:100%;border-collapse:collapse;margin:8px 0 14px" cellpadding="0" cellspacing="0"><tbody>${`<tr>${cell.repeat(cols)}</tr>`.repeat(rows)}</tbody></table><p><br></p>`;
    },
    addRow(editor, where) {
      const cell = this.cell(editor);
      if (!cell) return;
      editor.snapshot();
      const row = cell.closest("tr"), copy = row.cloneNode(true);
      copy.querySelectorAll("td,th").forEach((c) => { c.innerHTML = "<br>"; });
      where === "above" ? row.before(copy) : row.after(copy);
      editor.changed();
    },
    addColumn(editor, where) {
      const cell = this.cell(editor);
      if (!cell) return;
      editor.snapshot();
      const index = [...cell.parentNode.children].indexOf(cell);
      cell.closest("table").querySelectorAll("tr").forEach((row) => {
        const next = row.children[index].cloneNode(false);
        next.innerHTML = "<br>";
        where === "left" ? row.children[index].before(next) : row.children[index].after(next);
      });
      editor.changed();
    },
    removeRow(editor) {
      const cell = this.cell(editor);
      if (!cell) return;
      editor.snapshot();
      const table = cell.closest("table");
      cell.closest("tr").remove();
      if (!table.querySelector("tr")) table.remove();
      editor.changed();
    },
    removeColumn(editor) {
      const cell = this.cell(editor);
      if (!cell) return;
      editor.snapshot();
      const index = [...cell.parentNode.children].indexOf(cell);
      const table = cell.closest("table");
      table.querySelectorAll("tr").forEach((row) => row.children[index]?.remove());
      if (!table.querySelector("td,th")) table.remove();
      editor.changed();
    },
    removeTable(editor) {
      const cell = this.cell(editor);
      if (!cell) return;
      editor.snapshot();
      cell.closest("table").remove();
      editor.changed();
    },
    shade(editor, colour) {
      const cell = this.cell(editor);
      if (!cell) return;
      editor.snapshot();
      cell.style.backgroundColor = colour || "";
      editor.changed();
    },
    borders(editor, on) {
      const cell = this.cell(editor);
      if (!cell) return;
      editor.snapshot();
      cell.closest("table").querySelectorAll("td,th").forEach((c) => { c.style.border = on ? "1px solid #d8e1ed" : "0"; });
      editor.changed();
    },
    picker(editor, anchor) {
      const grid = h("div", {class: "mr-grid-picker"});
      const label = h("p", {class: "mr-grid-label", text: "Choose a size"});
      for (let r = 1; r <= 8; r++) for (let c = 1; c <= 8; c++) {
        const cell = h("button", {type: "button", "aria-label": `${r} by ${c} table`, dataset: {r, c}});
        cell.addEventListener("mouseenter", () => {
          grid.querySelectorAll("button").forEach((b) => b.classList.toggle("is-on", b.dataset.r <= r && b.dataset.c <= c));
          label.textContent = `${r} rows × ${c} columns`;
        });
        cell.addEventListener("focus", () => cell.dispatchEvent(new Event("mouseenter")));
        cell.addEventListener("click", () => { closeMenus(0); editor.insertHtml(this.html(r, c), {block: true}); });
        grid.append(cell);
      }
      popover(anchor, h("div", {}, grid, label));
    },
  };

  // Colour picker for text and highlight.
  function colours(anchor, {title, onPick, none = "Default"}) {
    const box = h("div", {class: "mr-colours"}, h("p", {class: "mr-menu-heading", text: title}));
    const grid = h("div", {class: "mr-swatches"});
    for (const colour of SWATCHES) {
      const swatch = h("button", {type: "button", class: "mr-swatch", style: `background:${colour}`, "aria-label": colour, title: colour});
      swatch.addEventListener("mousedown", (event) => event.preventDefault());
      swatch.addEventListener("click", () => { closeMenus(0); onPick(colour); });
      grid.append(swatch);
    }
    const custom = h("input", {type: "color", "aria-label": "Choose any colour", value: "#0059dd"});
    custom.addEventListener("change", () => { closeMenus(0); onPick(custom.value); });
    box.append(grid, h("div", {class: "mr-colour-row"},
      h("button", {type: "button", class: "button quiet small", text: none, onclick: () => { closeMenus(0); onPick(""); }}),
      h("label", {class: "mr-custom-colour"}, custom, h("span", {text: "Custom"}))));
    popover(anchor, box, {focus: false});
  }
  DN.colours = colours;

  DN.Editor = Editor;
  DN.editorConstants = {FONTS, SIZES, STYLES, key, mac, ZW};
})();
