// First win (switch first_win): the one-sentence first step on Home. Tapping an area shows the sentence starts for it;
// tapping a start puts its words in the box for the member to finish. Their own words are never replaced: the box
// changes only when it is empty or still holds just another start. Saving with only a start is refused by the server.
(function () {
  "use strict";
  document.querySelectorAll("form[data-first-light]").forEach((form) => {
    const box = form.querySelector("[data-starter-box]") || form.querySelector("textarea[name=who]");
    if (!box) return;
    const taps = Array.from(form.querySelectorAll("[data-fill]"));
    const bare = new Set(taps.map((tap) => tap.dataset.text.trim()));
    taps.forEach((tap) => tap.addEventListener("click", () => {
      const now = box.value.trim();
      if (!now || bare.has(now)) box.value = tap.dataset.text;
      box.focus();
      box.setSelectionRange(box.value.length, box.value.length);
    }));
    form.querySelectorAll("fieldset.m-chips input[type=radio]").forEach((radio) => radio.addEventListener("change", () => {
      const rows = Array.from(form.querySelectorAll('[data-starters="who"]'));
      const own = rows.some((row) => row.dataset.area === radio.value);
      rows.forEach((row) => { row.hidden = own ? row.dataset.area !== radio.value : Boolean(row.dataset.area); });
    }));
    // A weak connection: the words stay in this tab, so a failed save never loses them.
    const key = "first-step:" + (form.dataset.firstLight || "who");
    try { if (!box.value && sessionStorage.getItem(key)) box.value = sessionStorage.getItem(key); } catch (error) { /* ignore */ }
    box.addEventListener("input", () => { try { sessionStorage.setItem(key, box.value); } catch (error) { /* ignore */ } });
    form.addEventListener("submit", (event) => {
      if (bare.has(box.value.trim())) {
        event.preventDefault();
        box.setCustomValidity("Finish the sentence in your own words, then save it.");
        box.reportValidity();
        box.addEventListener("input", () => box.setCustomValidity(""), { once: true });
      }
    });
  });
  // Saved: the copy kept for a failed save isn't needed any more.
  if (!document.querySelector("form[data-first-light]")) {
    try { Object.keys(sessionStorage).filter((name) => name.startsWith("first-step:")).forEach((name) => sessionStorage.removeItem(name)); } catch (error) { /* ignore */ }
  }
})();
