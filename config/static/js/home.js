// Home (switch for_you_today). On a phone, everything after the next step folds under "More on DigiNorth", one tap
// away; without this script nothing is hidden. And when someone taps a link, which Home block it was in is sent, only
// the block's name, never what is in it, so we can see which blocks help.
(function () {
  "use strict";
  const grid = document.querySelector("[data-home-fold]");
  if (!grid) return;
  const toggle = grid.querySelector("[data-more-toggle]");
  const phone = window.matchMedia("(max-width: 640px)");
  const fold = () => {
    grid.classList.toggle("fold-ready", phone.matches);
    if (toggle) toggle.hidden = !phone.matches;
  };
  fold();
  phone.addEventListener?.("change", fold);
  toggle?.addEventListener("click", () => {
    const open = grid.classList.toggle("is-open");
    toggle.setAttribute("aria-expanded", String(open));
  });
  const config = document.getElementById("guide-config");
  const field = document.querySelector("input[name=csrfmiddlewaretoken]");
  const csrf = (config && JSON.parse(config.textContent).csrf) || (field ? field.value : "");
  const send = (block) => {
    const body = new FormData();
    body.append("block", block);
    body.append("csrfmiddlewaretoken", csrf);
    if (navigator.sendBeacon) navigator.sendBeacon(grid.dataset.tap, body);
    else fetch(grid.dataset.tap, { method: "POST", credentials: "same-origin", keepalive: true, body }).catch(() => {});
  };
  document.addEventListener("click", (event) => {
    const link = event.target.closest("a[href], button[type=submit]");
    const block = link && link.closest("[data-block]");
    if (block && grid.dataset.tap) send(block.dataset.block);
  }, { capture: true });
})();
