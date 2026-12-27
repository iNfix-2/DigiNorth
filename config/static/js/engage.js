// Counts how long a signed-in person is really using each dashboard page: the page must be in front of them,
// and they must have moved, typed, scrolled or tapped in the last minute. Nothing else about them is recorded.
(() => {
  const source = document.getElementById("guide-config");
  const script = document.currentScript;
  if (!source || !script) return;
  const C = JSON.parse(source.textContent);
  const start = script.dataset.visit;
  let id = null, seconds = 0, sent = 0, lastInput = Date.now();
  const active = () => document.visibilityState === "visible" && Date.now() - lastInput < 60000;
  ["pointermove", "pointerdown", "keydown", "scroll", "touchstart", "wheel"].forEach((name) =>
    addEventListener(name, () => { lastInput = Date.now(); }, {passive: true, capture: true}));
  fetch(start, {method: "POST", credentials: "same-origin", headers: {"Content-Type": "application/json", "X-CSRFToken": C.csrf},
    body: JSON.stringify({path: location.pathname, page: C.page || "", title: document.title.replace(/ \| DigiNorth$/, "")})})
    .then((response) => (response.ok ? response.json() : null)).then((data) => { if (data && data.id) id = data.id; }).catch(() => {});
  function send(leaving) {
    if (!id || seconds === sent) return;
    sent = seconds;
    const url = `${start}${id}/`;
    const body = new FormData();
    body.append("seconds", String(seconds));
    body.append("csrfmiddlewaretoken", C.csrf);
    if (leaving && navigator.sendBeacon) navigator.sendBeacon(url, body);
    else fetch(url, {method: "POST", credentials: "same-origin", keepalive: true, body}).catch(() => {});
  }
  setInterval(() => { if (active()) seconds += 5; }, 5000);
  setInterval(() => send(false), 60000);
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") send(true); });
  addEventListener("pagehide", () => send(true));
})();
