// Acceptance DN-02 / DN-03: measured inside headless Chrome after a page has loaded. Writes one JSON line into the page,
// which --dump-dom prints. Reads the layout only.
window.addEventListener("load", () => setTimeout(() => {
  const view = document.documentElement.clientWidth;
  const page = document.documentElement.scrollWidth;
  const scrolls = el => {
    for (let p = el.parentElement; p; p = p.parentElement) {
      const s = getComputedStyle(p);
      if (["auto", "scroll", "hidden", "clip"].includes(s.overflowX)) return true;
    }
    return false;
  };
  const name = el => el.tagName.toLowerCase() + (typeof el.className === "string" && el.className.trim() ? "." + el.className.trim().split(/\s+/).join(".") : "");
  const outside = [];
  document.querySelectorAll("body *").forEach(el => {
    const r = el.getBoundingClientRect();
    if (el.closest(".skip-link, .visually-hidden, [hidden]")) return;  // off screen on purpose until focused
    if (r.width > 0 && (r.right > view + 1 || r.left < -1) && !scrolls(el) && getComputedStyle(el).position !== "fixed") outside.push(`${name(el)} ${Math.round(r.left)}..${Math.round(r.right)}`);
  });
  const shown = selector => { const e = document.querySelector(selector); return !!e && getComputedStyle(e).display !== "none" && e.getBoundingClientRect().width > 0; };
  const hero = document.querySelector(".m-hero .m-btn");
  const bar = document.querySelector(".m-bottom");
  const result = {
    view, page, sideways: page > view + 1, outside: outside.slice(0, 5),
    sidebar: shown(".m-sidebar"), bottomBar: shown(".m-bottom"),
    heroBottom: hero ? Math.round(hero.getBoundingClientRect().bottom) : null,
    barTop: bar && shown(".m-bottom") ? Math.round(bar.getBoundingClientRect().top) : null,
  };
  const out = document.createElement("pre");
  out.id = "viewport-result";
  out.textContent = JSON.stringify(result);
  document.body.appendChild(out);
}, 400));
