/* Browser alerts while DigiNorth is open in a tab.

   Every minute or two the page asks what is new for the signed-in person: unread notices (replies, tasks, meetings,
   announcements, challenges) and posts by other members. When the tab is in the background and the person has allowed it,
   each new thing becomes a browser alert that opens the right page. The tab title and the bell show how many are unread.
   Nothing is asked of the browser until the person chooses "Turn on alerts". */
(() => {
  "use strict";
  const me = document.currentScript;
  if (!me || !window.fetch) return;
  const URLS = {alerts: me.dataset.alerts, worker: me.dataset.worker, icon: me.dataset.icon};
  const STORE = "dn-alerts", LATER = "dn-alerts-later";
  const VISIBLE_EVERY = 120000, HIDDEN_EVERY = 60000, STOP_AFTER = 8 * 3600000;
  const started = Date.now();
  const baseTitle = document.title.replace(/^\(\d+\+?\)\s*/, "");
  const supported = "Notification" in window;
  let worker = null, timer = null;

  const read = (key) => { try { return JSON.parse(localStorage.getItem(key) || "null"); } catch (error) { return null; } };
  const write = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch (error) { /* private mode */ } };

  async function registerWorker() {
    if (!("serviceWorker" in navigator) || !URLS.worker) return null;
    try {
      worker = await navigator.serviceWorker.register(URLS.worker);
      navigator.serviceWorker.addEventListener("message", (event) => {
        const go = event.data && event.data.diginorthGo;
        if (go && new URL(go, location.href).origin === location.origin) location.href = go;
      });
    } catch (error) { worker = null; }
    return worker;
  }

  function show(item) {
    if (!supported || Notification.permission !== "granted") return;
    const options = {body: item.body || "", tag: `diginorth-${item.id}`, icon: URLS.icon, badge: URLS.icon, data: {url: item.link}};
    if (worker && worker.showNotification) { worker.showNotification(item.title, options).catch(() => {}); return; }
    try {
      const alert = new Notification(item.title, options);
      alert.onclick = () => { window.focus(); if (item.link) location.href = item.link; alert.close(); };
    } catch (error) { /* Some phones only show alerts through the background script. */ }
  }

  function count(unread) {
    document.title = unread ? `(${unread >= 8 ? "8+" : unread}) ${baseTitle}` : baseTitle;
    const bell = document.querySelector(".notifications > summary");
    if (!bell) return;
    let dot = bell.querySelector(".count-dot");
    if (unread && !dot) { dot = document.createElement("span"); dot.className = "count-dot"; dot.setAttribute("aria-hidden", "true"); bell.append(dot); }
    if (dot) { if (unread) dot.textContent = String(unread); else dot.remove(); }
    bell.setAttribute("aria-label", unread ? `Notifications, ${unread} unread` : "Notifications");
  }

  async function check() {
    if (Date.now() - started > STOP_AFTER) return;
    const seen = read(STORE);
    try {
      const query = seen ? `?n=${seen.n}&p=${seen.p}` : "";
      const response = await fetch(URLS.alerts + query, {credentials: "same-origin", headers: {"Accept": "application/json"}});
      if (response.status === 403 || response.redirected) return;  // Signed out: stop asking.
      if (response.ok) {
        const data = await response.json();
        if (seen && document.hidden) data.items.forEach(show);  // The first answer only sets the starting point.
        const latest = read(STORE);
        write(STORE, {n: Math.max(data.n, latest ? latest.n : 0), p: Math.max(data.p, latest ? latest.p : 0)});
        count(data.unread);
      }
    } catch (error) { /* Offline for a moment: try again next time. */ }
    schedule();
  }
  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(check, document.hidden ? HIDDEN_EVERY : VISIBLE_EVERY);
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) check(); else schedule(); });

  /* Turning alerts on: a button in the bell menu, and once a week at most a small note at the bottom of the page. */
  async function turnOn() {
    if (!supported) return;
    const answer = await Notification.requestPermission();
    document.querySelectorAll("[data-alerts-on]").forEach((button) => { button.hidden = answer !== "default"; });
    document.querySelector(".alerts-ask")?.remove();
    if (answer === "granted") {
      await registerWorker();
      show({id: "welcome", title: "DigiNorth alerts are on", body: "We'll tell you here when someone replies or something new happens.", link: location.pathname});
    }
  }
  function ask() {
    if (!supported || Notification.permission !== "default") return;
    const later = read(LATER);
    if (later && Date.now() - later < 7 * 86400000) return;
    if (document.querySelector("dialog[open], .welcome, .tour, .help-panel:not([hidden])")) { setTimeout(ask, 30000); return; }
    const box = document.createElement("div");
    box.className = "alerts-ask";
    box.setAttribute("role", "region");
    box.setAttribute("aria-label", "Browser alerts");
    box.innerHTML = '<p><strong>Want a heads-up?</strong> Get a browser alert when someone replies to you or something new happens on DigiNorth.</p>' +
      '<div><button type="button" class="button small" data-yes>Turn on alerts</button><button type="button" class="text-button" data-no>Not now</button></div>';
    box.querySelector("[data-yes]").addEventListener("click", turnOn);
    box.querySelector("[data-no]").addEventListener("click", () => { write(LATER, Date.now()); box.remove(); });
    document.body.append(box);
  }

  document.querySelectorAll("[data-alerts-on]").forEach((button) => {
    button.hidden = !supported || Notification.permission !== "default";
    button.addEventListener("click", turnOn);
  });
  if (supported && Notification.permission === "granted") registerWorker();
  setTimeout(check, 4000);
  setTimeout(ask, 20000);
})();
