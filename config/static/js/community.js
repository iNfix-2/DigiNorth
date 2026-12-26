/* The community pages: shrink a picture before it is sent, let text boxes grow, Ctrl+Enter to post, and no double posts. */
(() => {
  "use strict";
  const LIMIT = 900 * 1024;      // The server takes about 1 MB in all, so a picture must stay under this.
  const SIDE = 1600;              // The longest side the server keeps.

  const grow = (box) => {
    box.style.height = "auto";
    box.style.height = Math.min(box.scrollHeight + 2, 420) + "px";
  };
  document.querySelectorAll("textarea[data-grow]").forEach((box) => {
    box.addEventListener("input", () => grow(box));
    box.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && box.value.trim()) {
        event.preventDefault();
        box.form?.requestSubmit();
      }
    });
  });

  const loadImage = (file) => new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const image = new Image();
    image.onload = () => { URL.revokeObjectURL(url); resolve(image); };
    image.onerror = () => { URL.revokeObjectURL(url); reject(new Error("unreadable")); };
    image.src = url;
  });

  const shrink = async (file) => {
    const image = await loadImage(file);
    const scale = Math.min(1, SIDE / Math.max(image.naturalWidth, image.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
    const pen = canvas.getContext("2d");
    pen.fillStyle = "#fff";
    pen.fillRect(0, 0, canvas.width, canvas.height);
    pen.drawImage(image, 0, 0, canvas.width, canvas.height);
    for (const quality of [0.85, 0.75, 0.62, 0.5]) {
      const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", quality));
      if (blob && blob.size <= LIMIT) return new File([blob], "picture.jpg", { type: "image/jpeg" });
    }
    return null;
  };

  document.querySelectorAll("input[type=file][data-shrink]").forEach((input) => {
    const button = input.closest("label");
    const label = button?.querySelector("[data-picked-label]");
    const original = label?.textContent || "";
    input.addEventListener("change", async () => {
      const file = input.files?.[0];
      if (!file) { if (label) label.textContent = original; button?.classList.remove("is-picked"); return; }
      if (label) label.textContent = "Getting it ready…";
      let ready = null;
      try {
        ready = file.size <= LIMIT && file.type === "image/jpeg" ? file : await shrink(file);
      } catch (error) {
        ready = null;
      }
      if (!ready) {
        input.value = "";
        if (label) label.textContent = original;
        button?.classList.remove("is-picked");
        window.alert("That picture couldn't be used. Choose a JPEG, PNG or WebP photo.");
        return;
      }
      if (ready !== file && window.DataTransfer) {
        const box = new DataTransfer();
        box.items.add(ready);
        input.files = box.files;
      }
      if (label) label.textContent = "Picture added";
      button?.classList.add("is-picked");
    });
  });

  document.querySelectorAll("form[data-composer]").forEach((form) => {
    const text = form.querySelector("textarea");
    if (!text) return;
    // Folded, the box shows a short hint that fits one line; open, the full one.
    const full = text.placeholder;
    const narrow = matchMedia("(max-width: 40rem)");
    const open = () => { form.classList.add("is-open"); text.placeholder = full; };
    if (narrow.matches && !text.value.trim()) text.placeholder = "What are you working on?";
    form.classList.add("can-fold");
    if (text.value.trim()) open();
    text.addEventListener("focus", open);
    text.addEventListener("input", open);
    form.addEventListener("change", open);
  });

  // Easy start: a starter tap fills in a sentence to finish, unless the member has already written their own words.
  document.querySelectorAll("form[data-composer]").forEach((form) => {
    const text = form.querySelector("textarea[name=body]");
    const kind = form.querySelector("select[name=kind]");
    const mark = form.querySelector("[data-starter-input]");
    const buttons = Array.from(form.querySelectorAll("[data-starter]"));
    if (!text || !buttons.length) return;
    let last = text.value;
    buttons.forEach((button) => button.addEventListener("click", () => {
      const mine = text.value.trim() && text.value !== last;
      if (!mine) { text.value = button.dataset.text; last = text.value; }
      if (kind && button.dataset.kind) kind.value = button.dataset.kind;
      if (mark) mark.value = button.dataset.starter;
      buttons.forEach((other) => { other.classList.toggle("on", other === button); other.setAttribute("aria-pressed", other === button ? "true" : "false"); });
      form.classList.add("is-open");
      text.focus();
      text.setSelectionRange(text.value.length, text.value.length);
    }));
  });

  document.querySelectorAll("form[data-composer], form.reply-form").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (form.classList.contains("is-sending")) { event.preventDefault(); return; }
      form.classList.add("is-sending");
      form.querySelectorAll("button[type=submit]").forEach((button) => { button.setAttribute("aria-disabled", "true"); });
    });
  });

  // Opening the page at #reply-N-text puts the cursor in that reply box.
  const focusReply = () => {
    const target = location.hash && document.getElementById(location.hash.slice(1));
    if (target && target.tagName === "TEXTAREA") target.focus({ preventScroll: false });
  };
  document.querySelectorAll("a.post-reply-link").forEach((link) => link.addEventListener("click", () => setTimeout(focusReply, 0)));
  focusReply();
})();
