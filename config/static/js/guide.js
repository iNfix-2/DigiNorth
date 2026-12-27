// Guidance on every dashboard page: help panel, Ctrl+K box, ⓘ terms, the welcome tour, page tours and saved form drafts.
(() => {
  const source = document.getElementById("guide-config");
  if (!source) return;
  const C = JSON.parse(source.textContent);
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (value === null || value === undefined || value === false) continue;
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = value;
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value === true ? "" : value);
    }
    for (const child of children.flat()) if (child !== null && child !== undefined && child !== false) node.append(child);
    return node;
  }
  function icon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "icon");
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", `${C.sprite}#${name}`);
    svg.append(use);
    return svg;
  }
  async function api(url, body) {
    const options = body === undefined ? {credentials: "same-origin"} :
      {method: "POST", credentials: "same-origin", keepalive: true, headers: {"Content-Type": "application/json", "X-CSRFToken": C.csrf}, body: JSON.stringify(body)};
    const response = await fetch(url, options);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "Something went wrong. Please try again.");
    return data;
  }
  function note(kind, extra = {}) {
    api(C.urls.event, {kind, page: C.page, ...extra}).catch(() => {});
  }
  // Paragraphs and "- " bullets from plain text, never as HTML.
  function prose(text) {
    const box = el("div", {class: "help-prose"});
    let list = null;
    for (const line of text.split("\n")) {
      if (line.trim().startsWith("- ")) {
        if (!list) box.append(list = el("ul"));
        list.append(el("li", {text: line.trim().slice(2)}));
      } else if (line.trim()) {
        list = null;
        box.append(el("p", {text: line.trim()}));
      }
    }
    return box;
  }
  // Keep Tab inside an open dialog.
  function trap(box, event) {
    if (event.key !== "Tab") return;
    const stops = $$("a[href],button:not([disabled]),input:not([type=hidden]),textarea,select,[tabindex='0']", box).filter((n) => n.offsetParent !== null);
    if (!stops.length) return;
    const first = stops[0], last = stops[stops.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  }

  /* ⓘ terms: tap or click to read, Esc or a click elsewhere to close */
  function closeTerms(except) {
    $$(".term-tip[aria-expanded=true]").forEach((tip) => {
      if (tip === except) return;
      tip.setAttribute("aria-expanded", "false");
      tip.nextElementSibling.hidden = true;
    });
  }
  document.addEventListener("click", (event) => {
    const tip = event.target.closest(".term-tip");
    if (!tip) { if (!event.target.closest(".term-text")) closeTerms(); return; }
    event.preventDefault();
    event.stopPropagation();
    const open = tip.getAttribute("aria-expanded") !== "true";
    closeTerms(tip);
    tip.setAttribute("aria-expanded", String(open));
    const text = tip.nextElementSibling;
    text.hidden = !open;
    if (open) {
      const r = tip.getBoundingClientRect(), width = text.offsetWidth, height = text.offsetHeight;
      const left = Math.max(8, Math.min(r.left - 8, document.documentElement.clientWidth - width - 8));
      const top = r.bottom + height + 8 > innerHeight ? r.top - height - 6 : r.bottom + 6;
      Object.assign(text.style, {left: `${left}px`, top: `${top}px`});
      note("term", {detail: tip.closest(".term").firstChild.textContent.trim()});
    }
  });
  addEventListener("scroll", () => closeTerms(), {passive: true, capture: true});

  /* About this page: a popup. It opens by itself when someone arrives on a page, once per visit, until they choose
     "Don't show again". The small "About this page" button opens it whenever they want it. */
  const pageGuide = $("dialog[data-page-guide]");
  const guideSeen = () => { try { return sessionStorage.getItem(`dn-guide:${C.page}`) === "1"; } catch (error) { return false; } };
  const guideMark = () => { try { sessionStorage.setItem(`dn-guide:${C.page}`, "1"); } catch (error) { /* private mode */ } };
  function openPageGuide(auto = false) {
    if (!pageGuide || pageGuide.open || document.querySelector(".welcome,.tour")) return;
    const help = $("#help-panel");
    if (help && !help.hidden) return;
    pageGuide.showModal();
    $(".page-guide-foot [data-page-guide-close]", pageGuide)?.focus({preventScroll: true});
    note(auto ? "guide_auto" : "guide_open");
    if (auto) pageGuide.dataset.opened = "auto";
  }
  if (pageGuide) {
    pageGuide.addEventListener("close", () => {
      guideMark();
      // Release 1 (guide_once): the automatic pop-up shows once per page, ever. "fold" with detail "once" keeps it
      // apart from a person choosing "Don't show again".
      if (C.guide_once && pageGuide.dataset.opened === "auto" && pageGuide.hasAttribute("data-auto")) {
        note("fold", {detail: "once"});
        pageGuide.removeAttribute("data-auto");
      }
      delete pageGuide.dataset.opened;
    });
    pageGuide.addEventListener("click", (event) => {
      if (event.target === pageGuide) return pageGuide.close();  // A click on the dimmed page around it.
      if (event.target.closest("[data-page-guide-never]")) {
        note("fold");
        pageGuide.removeAttribute("data-auto");
        const never = $("[data-page-guide-never]", pageGuide);
        if (never) never.hidden = true;
        return pageGuide.close();
      }
      if (event.target.closest("[data-page-guide-close]")) pageGuide.close();
    });
    $$("[data-page-guide-open]").forEach((button) => button.addEventListener("click", () => openPageGuide()));
  }

  /* Getting started */
  const list = $("[data-checklist]");
  if (list) {
    $("[data-checklist-toggle]", list).addEventListener("click", (event) => {
      const hidden = list.classList.toggle("is-hidden");
      event.currentTarget.setAttribute("aria-expanded", String(!hidden));
      note(hidden ? "checklist_hide" : "checklist_show");
    });
    const all = $("[data-checklist-all]", list);
    if (all) all.addEventListener("click", () => all.setAttribute("aria-expanded", String(list.classList.toggle("show-all"))));
    list.addEventListener("click", (event) => {
      const link = event.target.closest("[data-checklist-item]");
      if (link) note("checklist_go", {detail: link.dataset.checklistItem});
    });
  }

  /* Help and guidance panel */
  const panel = $("#help-panel");
  const body = panel && $("[data-help-body]", panel);
  const ask = panel && $("#help-q", panel);
  let opener = null, loaded = null, searching = 0;

  function section(title, ...children) {
    return el("section", {class: "help-section"}, el("h3", {text: title}), ...children);
  }
  function articleList(articles, openFirst = false) {
    return el("div", {class: "help-articles"}, articles.map((article, index) => {
      const box = el("details", {class: "help-article", open: openFirst && index === 0},
        el("summary", {}, el("span", {text: article.title}), icon("chevron-down")),
        prose(article.body),
        article.link ? el("a", {class: "button quiet small", href: article.link.url}, article.link.label, icon("arrow-right")) : null,
        article.video ? el("a", {class: "help-video", href: article.video, target: "_blank", rel: "noopener"}, icon("video"), "Watch the video") : null);
      box.addEventListener("toggle", () => { if (box.open) note("help_article", {detail: article.title}); });
      return box;
    }));
  }
  function reportForm(focus = false) {
    const text = el("textarea", {id: "help-report", rows: "4", maxlength: "4000", required: true, placeholder: "What were you trying to do, and what happened?"});
    const status = el("p", {class: "help-status", role: "status"});
    const button = el("button", {class: "button small", type: "submit"}, icon("send"), "Send report");
    const form = el("form", {class: "help-report", onsubmit: async (event) => {
      event.preventDefault();
      button.disabled = true;
      status.textContent = "Sending…";
      try {
        const data = await api(C.urls.report, {message: text.value, page: C.page, url: location.pathname + location.search});
        status.textContent = data.message;
        text.value = "";
      } catch (error) { status.textContent = error.message; }
      button.disabled = false;
    }}, el("label", {for: "help-report", text: "Tell us what went wrong"}), text,
      el("p", {class: "help-hint", text: "We add the page you are on, so you do not need to."}), button, status);
    if (focus) setTimeout(() => text.focus(), 50);
    return form;
  }
  function render(data, {report = false} = {}) {
    body.replaceChildren();
    if (data.page) {
      const page = data.page;
      body.append(section("About this page",
        el("p", {class: "help-lead", text: page.purpose}),
        page.can_do.length ? el("ul", {class: "help-can"}, page.can_do.map((line) => el("li", {text: line}))) : null,
        el("div", {class: "actions"},
          page.next ? el("a", {class: "button small", href: page.next.url}, page.next.label, icon("arrow-right")) : null,
          data.tour ? el("button", {class: "button quiet small", type: "button", onclick: () => { closeHelp(); startTour(C.tour, C.page); }}, icon("compass"), "Tour this page") : null)));
    }
    body.append(section("Getting started",
      el("p", {}, data.checklist.done >= data.checklist.total ? "You have done every getting-started step." : `You have done ${data.checklist.done} of ${data.checklist.total} getting-started steps.`),
      el("div", {class: "actions"},
        el("a", {class: "button quiet small", href: data.checklist.url}, icon("list-todo"), "Open my list"),
        el("button", {class: "button quiet small", type: "button", onclick: () => { closeHelp(); runWelcomeTour(); }}, icon("compass"), "Take the tour"))));
    if (data.articles.length) body.append(section("Questions people ask", articleList(data.articles)));
    if (data.videos.length) body.append(section("Video tutorials", el("ul", {class: "help-links"}, data.videos.map((video) =>
      el("li", {}, el("a", {href: video.video, target: "_blank", rel: "noopener"}, icon("video"), video.title))))));
    body.append(section("Report a problem", reportForm(report)));
    body.append(section("Contact support", el("p", {}, "Email ", el("a", {href: `mailto:${data.support}`, text: data.support}), ". We reply on working days.")));
    if (C.urls.manage) body.append(el("p", {class: "help-manage"}, el("a", {href: C.urls.manage}, icon("settings"), "Edit the help content")));
    if (report) $("#help-report", body)?.closest("section").scrollIntoView({block: "start"});
  }
  async function openHelp(trigger, {report = false} = {}) {
    if (!panel) return;
    opener = trigger || document.activeElement;
    panel.hidden = false;
    document.body.classList.add("has-help");
    $$("[data-guide-help]").forEach((n) => n.setAttribute("aria-expanded", "true"));
    note("help_open");
    if (!report) ask.focus();
    try {
      loaded = loaded || await api(`${C.urls.help}?${new URLSearchParams({page: C.page})}`);
      if (!ask.value.trim()) render(loaded, {report});
    } catch (error) { body.replaceChildren(el("p", {class: "help-status", text: error.message})); }
  }
  function closeHelp() {
    if (!panel || panel.hidden) return;
    panel.hidden = true;
    document.body.classList.remove("has-help");
    $$("[data-guide-help]").forEach((n) => n.setAttribute("aria-expanded", "false"));
    opener?.focus?.();
  }
  if (panel) {
    $("[data-guide-close]", panel).addEventListener("click", closeHelp);
    panel.addEventListener("keydown", (event) => { if (event.key === "Escape") { event.stopPropagation(); closeHelp(); } });
    let timer;
    ask.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(async () => {
        const q = ask.value.trim();
        if (!q) { if (loaded) render(loaded); return; }
        const mine = ++searching;
        try {
          const data = await api(`${C.urls.help}?${new URLSearchParams({page: C.page, q})}`);
          if (mine !== searching) return;
          body.replaceChildren(data.results.length
            ? section(`Answers for “${q}”`, articleList(data.results, true))
            : section("No answer yet", el("p", {}, "Try other words, or ", el("a", {href: `${C.urls.search}?${new URLSearchParams({q})}`, text: "search the workspace"}), " for records with these words."),
                reportForm()));
        } catch (error) { body.replaceChildren(el("p", {class: "help-status", text: error.message})); }
      }, 300);
    });
    $("[data-help-search]", panel).addEventListener("submit", (event) => event.preventDefault());
  }

  /* Ctrl+K: go to a page, start something or ask a question */
  const palette = $("#palette");
  const input = palette && $("#palette-q", palette);
  const listbox = palette && $("#palette-list", palette);
  let options = [], active = 0, paletteOpener = null, asked = 0;
  const STOP = new Set("a an and are can do does for from get how i in is it me my of on or the to what where which who why with you your".split(" "));
  const tokens = (text) => text.toLowerCase().match(/[a-z0-9]+/g)?.filter((w) => !STOP.has(w) && w.length > 1).map((w) => w.replace(/s$/, "")) || [];

  function score(action, wanted) {
    if (!wanted.length) return 1;
    const title = tokens(action.title), words = tokens(`${action.words} ${action.title}`);
    let total = 0;
    for (const want of wanted) {
      if (title.some((w) => w.startsWith(want))) total += 3;
      else if (words.some((w) => w.startsWith(want) || want.startsWith(w) && w.length > 3)) total += 1;
    }
    return total;
  }
  function choose(option) {
    if (!option) return;
    closePalette(false);
    note("palette_go", {detail: option.title});
    if (option.action) return act(option.action);
    if (option.article) return openHelp(null).then(() => { ask.value = option.article; ask.dispatchEvent(new Event("input")); });
    location.href = option.url;
  }
  function draw() {
    listbox.replaceChildren(...options.map((option, index) => el("li", {
      id: `palette-${index}`, role: "option", class: option.group ? "palette-option has-group" : "palette-option", "aria-selected": String(index === active),
      "data-group": option.group || null, onmousedown: (event) => { event.preventDefault(); choose(option); }, onmousemove: () => { if (active !== index) { active = index; mark(); } },
    }, icon(option.icon || "arrow-right"), el("span", {text: option.title}), el("small", {text: option.kind}))));
    if (!options.length) listbox.append(el("li", {class: "palette-empty", text: "Nothing matches. Try other words."}));
    mark();
  }
  function mark() {
    $$(".palette-option", listbox).forEach((n, i) => n.setAttribute("aria-selected", String(i === active)));
    input.setAttribute("aria-activedescendant", options.length ? `palette-${active}` : "");
    $(`#palette-${active}`, listbox)?.scrollIntoView({block: "nearest"});
  }
  function grouped(rows) {
    let last = "";
    return rows.map((row) => { const group = row.kind === "Answer" || row.kind === "Help" ? "Help" : row.kind === "Action" ? "Start something" : "Go to"; const out = {...row, group: group !== last ? group : ""}; last = group; return out; });
  }
  async function filter() {
    const q = input.value.trim();
    const wanted = tokens(q);
    const order = wanted.length ? ["Action", "Answer", "Page", "Help"] : ["Page", "Action", "Answer", "Help"];
    const ranked = C.actions.map((a) => ({...a, score: score(a, wanted)})).filter((a) => a.score > 0)
      .sort((a, b) => b.score - a.score || order.indexOf(a.kind) - order.indexOf(b.kind));
    const rows = wanted.length ? ranked.slice(0, 7) : ranked.filter((a) => a.kind === "Page").concat(ranked.filter((a) => a.kind !== "Page")).slice(0, 12);
    options = wanted.length ? rows : grouped(rows);
    if (q) options.push({title: `Search records for “${q}”`, url: `${C.urls.search}?${new URLSearchParams({q})}`, icon: "search", kind: "Search", group: "Search"});
    active = 0;
    draw();
    if (wanted.length < 2) return;
    const mine = ++asked;
    await new Promise((done) => setTimeout(done, 350));  // Ask once the person pauses, not on every key.
    if (mine !== asked) return;
    try {
      const data = await api(`${C.urls.help}?${new URLSearchParams({page: C.page, q, log: "0"})}`);
      if (mine !== asked || !data.results.length) return;
      const answers = data.results.slice(0, 3).map((a, i) => ({title: a.title, article: a.title, icon: "circle-help", kind: "Answer", group: i === 0 ? "Answers" : ""}));
      const search = options.pop();
      options = [...options, ...answers, search];
      draw();
    } catch (error) { /* The pages and actions still work without answers. */ }
  }
  function openPalette(trigger) {
    if (!palette || !palette.hidden) return;
    closeHelp();
    paletteOpener = trigger || document.activeElement;
    palette.hidden = false;
    document.body.classList.add("has-palette");
    input.value = "";
    filter();
    input.focus();
    note("palette_open");
  }
  function closePalette(restore = true) {
    if (!palette || palette.hidden) return;
    palette.hidden = true;
    document.body.classList.remove("has-palette");
    if (restore) paletteOpener?.focus?.();
  }
  if (palette) {
    input.addEventListener("input", filter);
    input.addEventListener("keydown", (event) => {
      if (event.key === "ArrowDown") { event.preventDefault(); active = Math.min(active + 1, options.length - 1); mark(); }
      else if (event.key === "ArrowUp") { event.preventDefault(); active = Math.max(active - 1, 0); mark(); }
      else if (event.key === "Enter") { event.preventDefault(); choose(options[active]); }
      else if (event.key === "Escape") { event.preventDefault(); closePalette(); }
    });
    palette.addEventListener("keydown", (event) => trap($(".palette-box", palette), event));
    palette.addEventListener("mousedown", (event) => { if (event.target === palette) closePalette(); });
  }
  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === "k") {
      event.preventDefault();
      if (palette?.hidden) openPalette(); else closePalette();
    } else if (event.key === "Escape") { closeTerms(); }
  });

  /* Anything marked data-guide-help, data-guide-palette, data-guide-tour or data-guide-action */
  function act(action, trigger) {
    if (action === "help") return openHelp(trigger);
    if (action === "report") return openHelp(trigger, {report: true});
    if (action === "palette") return openPalette(trigger);
    if (action === "tour") return runWelcomeTour();
  }
  document.addEventListener("click", (event) => {
    const trigger = event.target.closest("[data-guide-help],[data-guide-palette],[data-guide-tour],[data-guide-action]");
    if (!trigger) return;
    event.preventDefault();
    trigger.closest("details.disclosure")?.removeAttribute("open");
    if (trigger.matches("[data-guide-help]")) return panel && !panel.hidden ? closeHelp() : openHelp(trigger);
    if (trigger.matches("[data-guide-palette]")) return openPalette(trigger);
    if (trigger.matches("[data-guide-tour]")) return startTour(C.tour, C.page);
    act(trigger.dataset.guideAction, trigger);
  });

  /* Tours: a dimmed page with a window onto one part of it, and a note beside it */
  let tour = null;
  function visible(selector) {
    if (!selector) return null;
    try {
      return $$(selector).find((n) => { const r = n.getBoundingClientRect(); return n.offsetParent !== null && r.width > 0 && r.height > 0; }) || null;
    } catch (error) { return null; }
  }
  function place() {
    if (!tour) return;
    const {target, spot, card} = tour;
    const wide = innerWidth > 640;
    if (target) {
      const r = target.getBoundingClientRect(), pad = 6;
      Object.assign(spot.style, {display: "block", top: `${r.top - pad}px`, left: `${r.left - pad}px`, width: `${r.width + 2 * pad}px`, height: `${r.height + 2 * pad}px`});
      tour.root.classList.remove("is-centred");
      if (!wide) {
        card.removeAttribute("style");
        tour.root.classList.toggle("is-high", r.top + r.height / 2 > innerHeight / 2);  // Keep the card off what it points at.
        return;
      }
      const box = card.getBoundingClientRect();
      let top = r.bottom + 14;
      if (top + box.height > innerHeight - 12) top = Math.max(12, r.top - box.height - 14);
      let left = r.left + r.width / 2 - box.width / 2;
      const roomRight = r.right + box.width + 24 < innerWidth;
      if (roomRight && (r.height > innerHeight / 3 || r.right < innerWidth * 0.3)) {
        left = r.right + 18;
        top = Math.max(12, Math.min(r.top + r.height / 2 - box.height / 2, innerHeight - box.height - 12));
      }
      left = Math.max(12, Math.min(left, innerWidth - box.width - 12));
      Object.assign(card.style, {top: `${top}px`, left: `${left}px`});
    } else {
      spot.style.display = "none";
      tour.root.classList.add("is-centred");
      tour.root.classList.remove("is-high");
      card.removeAttribute("style");
    }
  }
  function show(index) {
    const steps = tour.steps;
    tour.index = index;
    const step = steps[index];
    tour.target = visible(step.target);
    if (tour.target) tour.target.scrollIntoView({block: "center", inline: "nearest", behavior: calm ? "auto" : "smooth"});
    const last = index === steps.length - 1;
    tour.card.replaceChildren(
      el("p", {class: "tour-count", text: `${index + 1} of ${steps.length}`}),
      el("h2", {id: "tour-title", text: step.title}),
      el("p", {class: "tour-text", text: step.text}),
      el("div", {class: "tour-buttons"},
        el("button", {class: "text-button", type: "button", onclick: () => endTour(false), text: "Skip tour"}),
        el("span", {class: "tour-move"},
          index ? el("button", {class: "button quiet small", type: "button", onclick: () => show(index - 1)}, icon("arrow-left"), "Previous") : null,
          el("button", {class: "button small", type: "button", "data-tour-next": true, onclick: () => last ? endTour(true) : show(index + 1)}, last ? "Finish" : "Next", last ? icon("check") : icon("arrow-right")))));
    note("tour_step", {detail: tour.key, step: index});
    place();
    setTimeout(place, calm ? 0 : 350);
    $("[data-tour-next]", tour.card).focus({preventScroll: true});
  }
  function startTour(steps, key) {
    if (!steps || !steps.length || tour) return;
    closeHelp();
    closePalette(false);
    const spot = el("div", {class: "tour-spot"});
    const card = el("div", {class: "tour-card", role: "dialog", "aria-modal": "true", "aria-labelledby": "tour-title"});
    const root = el("div", {class: "tour"}, el("div", {class: "tour-catch"}), spot, card);
    document.body.append(root);
    tour = {steps, key, root, spot, card, index: 0, target: null, opener: document.activeElement};
    tour.keys = (event) => {
      if (event.key === "Escape") { event.preventDefault(); endTour(false); }
      else if (event.key === "ArrowRight" && tour.index < steps.length - 1) show(tour.index + 1);
      else if (event.key === "ArrowLeft" && tour.index > 0) show(tour.index - 1);
      else trap(card, event);
    };
    tour.move = () => requestAnimationFrame(place);
    document.addEventListener("keydown", tour.keys);
    addEventListener("resize", tour.move);
    addEventListener("scroll", tour.move, true);
    note("tour_start", {detail: key});
    show(0);
  }
  function endTour(finished) {
    if (!tour) return;
    note(finished ? "tour_finish" : "tour_skip", {detail: tour.key, step: tour.index});
    document.removeEventListener("keydown", tour.keys);
    removeEventListener("resize", tour.move);
    removeEventListener("scroll", tour.move, true);
    tour.root.remove();
    const opener = tour.opener;
    tour = null;
    opener?.focus?.({preventScroll: true});
    if (finished && tourKeyIsWelcome && C.page === "home") {
      const done = $("[data-checklist] [data-checklist-item=tour]");
      done?.closest("li")?.classList.add("is-done");
    }
  }
  let tourKeyIsWelcome = false;
  function runWelcomeTour() {
    if (C.page !== "home" || !C.welcome_tour.length) { location.href = `${C.urls.home}?tour=1`; return; }
    tourKeyIsWelcome = true;
    startTour(C.welcome_tour, "welcome");
  }

  /* The first visit: a short welcome, then the tour if they want it */
  function welcome() {
    const back = el("div", {class: "welcome"});
    const later = el("button", {class: "button quiet", type: "button", text: "Explore on my own"});
    const go = el("button", {class: "button next", type: "button"}, "Take a quick tour", icon("arrow-right"));
    const box = el("div", {class: "welcome-card", role: "dialog", "aria-modal": "true", "aria-labelledby": "welcome-title", "aria-describedby": "welcome-text"},
      el("span", {class: "welcome-mark"}, icon("north")),
      el("h2", {id: "welcome-title", text: C.welcome.title}),
      el("p", {id: "welcome-text", text: C.welcome.text}),
      el("div", {class: "welcome-buttons"}, go, later),
      el("p", {class: "welcome-hint", text: "You can take the tour any time from Help and guidance."}));
    back.append(box);
    document.body.append(back);
    const close = (kind) => {
      note(kind);
      back.remove();
      document.removeEventListener("keydown", keys);
      if (kind === "welcome_tour") runWelcomeTour();
    };
    const keys = (event) => { if (event.key === "Escape") close("welcome_later"); else trap(box, event); };
    go.addEventListener("click", () => close("welcome_tour"));
    later.addEventListener("click", () => close("welcome_later"));
    document.addEventListener("keydown", keys);
    go.focus();
  }
  if (C.welcome) setTimeout(welcome, 400);
  else if (C.page === "home" && new URLSearchParams(location.search).get("tour") === "1") {
    history.replaceState(null, "", location.pathname);
    setTimeout(runWelcomeTour, 300);
  }
  else if (pageGuide && pageGuide.hasAttribute("data-auto") && !guideSeen()) setTimeout(() => openPageGuide(true), 700);

  /* Forms marked data-steps: one part at a time, kept with the account so they can be finished later */
  $$("form[data-steps]").forEach((form) => {
    const parts = $$("[data-step]", form);
    if (parts.length < 2) return;
    const key = form.dataset.draft || "";
    const progress = el("ol", {class: "stepper", "aria-label": "Steps"});
    const back = el("button", {class: "button quiet", type: "button"}, icon("arrow-left"), "Back");
    const next = el("button", {class: "button", type: "button"}, "Next", icon("arrow-right"));
    const saved = el("span", {class: "stepper-saved", role: "status"});
    const submit = $$("button[type=submit],button:not([type])", form).filter((b) => !b.closest("[data-step]"));
    const nav = el("div", {class: "stepper-nav"}, back, next, saved);
    let index = 0;
    parts[0].before(progress);
    parts[parts.length - 1].after(nav);
    const fields = () => $$("input:not([type=hidden]):not([type=file]):not([type=password]),textarea,select", form).filter((f) => f.name && f.name !== "csrfmiddlewaretoken");
    function go(to, focus = true, save = true) {
      index = Math.max(0, Math.min(to, parts.length - 1));
      parts.forEach((part, i) => { part.hidden = i !== index; });
      progress.replaceChildren(...parts.map((part, i) => el("li", {class: i < index ? "is-done" : i === index ? "is-current" : "", "aria-current": i === index ? "step" : null},
        el("button", {type: "button", disabled: i > index, onclick: () => go(i)}, el("b", {text: String(i + 1)}), el("span", {text: part.dataset.step})))));
      const summary = $("[data-step-summary]", parts[index]);
      if (summary) summarise(summary);
      back.hidden = index === 0;
      next.hidden = index === parts.length - 1;
      submit.forEach((button) => { button.hidden = index !== parts.length - 1; });
      if (focus) $("input:not([type=hidden]),textarea,select", parts[index])?.focus();
      if (save) store();
    }
    function summarise(box) {
      /* The last step repeats what was chosen, so people can check it before they send or save. */
      const rows = [];
      parts.slice(0, index).forEach((part) => $$(".field", part).forEach((field) => {
        const choice = $("label.choice", field);
        const caption = choice ? $("span", choice) : $(":scope>label, :scope>legend", field);
        const label = caption ? [...caption.childNodes].filter((n) => n.nodeType === 3 || !n.classList?.contains("optional")).map((n) => n.textContent).join("").trim() : "";
        let value = "";
        if (choice) value = $("input", choice).checked ? "Yes" : "No";
        else $$("input:not([type=hidden]),select,textarea", field).forEach((c) => {
          const add = (text) => { if (text) value += (value ? ", " : "") + text; };
          if (c.type === "checkbox" || c.type === "radio") { if (c.checked) add(c.closest("label")?.textContent.trim() || "Yes"); }
          else if (c.tagName === "SELECT") [...c.selectedOptions].filter((o) => o.value).forEach((o) => add(o.textContent.trim()));
          else if (c.type === "file") [...c.files].forEach((f) => add(f.name));
          else add(c.value.trim());
        });
        if (label && (value || $("[required]", field))) rows.push([label, value]);
      }));
      box.replaceChildren(rows.length ? el("dl", {class: "step-summary"}, rows.flatMap(([k, v]) => [el("dt", {text: k}),
        el("dd", {class: v ? null : "is-empty", text: v ? (v.length > 240 ? `${v.slice(0, 240)}…` : v) : "Not filled in yet"})])) : el("p", {text: "Nothing chosen yet."}));
    }
    next.addEventListener("click", () => {
      const bad = $$("input,textarea,select", parts[index]).find((f) => !f.checkValidity());
      if (bad) { bad.reportValidity(); return; }
      go(index + 1);
    });
    back.addEventListener("click", () => go(index - 1));
    let timer;
    function store() {
      if (!key) return;
      clearTimeout(timer);
      timer = setTimeout(() => {
        const values = {};
        fields().forEach((f) => { if ((f.type === "checkbox" || f.type === "radio") ? f.checked : f.value) values[f.name + (f.type === "radio" ? `=${f.value}` : "")] = f.type === "checkbox" || f.type === "radio" ? "on" : f.value; });
        api(C.urls.draft, {key, values, step: index}).then(() => { saved.textContent = "Saved. You can finish this later."; }).catch(() => {});
      }, 800);
    }
    let touched = false;
    form.addEventListener("input", () => { touched = true; store(); });
    form.addEventListener("submit", (event) => {
      // Forget the draft only once the form really goes: a "Send now?" question answered No keeps it.
      setTimeout(() => { if (key && !event.defaultPrevented) { clearTimeout(timer); api(C.urls.draft, {key, values: {}}).catch(() => {}); } }, 0);
    });
    const firstError = parts.findIndex((part) => $(".errorlist", part));
    go(Math.max(firstError, 0), false, false);  // Show the steps straight away; a saved draft is filled in when it arrives.
    if (firstError >= 0 || !key) return;
    api(`${C.urls.draft}?${new URLSearchParams({key})}`).then(({draft}) => {
      if (!draft || touched) return;
      fields().forEach((f) => {
        const name = f.name + (f.type === "radio" ? `=${f.value}` : "");
        if (!(name in draft.values)) return;
        if (f.type === "checkbox" || f.type === "radio") f.checked = true; else f.value = draft.values[name];
      });
      go(draft.step || 0, false, false);
      saved.textContent = "Your earlier answers are back.";
    }).catch(() => {});
  });
})();
