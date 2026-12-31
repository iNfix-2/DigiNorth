// First win (switch first_win): the one-sentence first step on Home. Tapping an area shows the sentence starts for it;
// tapping a start puts its words in the box for the member to finish. Their own words are never replaced: the box
// changes only when it is empty or still holds just another start. Saving with only a start is refused by the server.
(function () {
  "use strict";
  document.querySelectorAll("form[data-first-light]").forEach((form) => {
    const box = form.querySelector("[data-starter-box]") || form.querySelector("textarea[name=who]");
    if (!box) return;
    const taps = Array.from(form.querySelectorAll("[data-fill]"));
    // A sentence start alone can't be saved; a whole example (switch first_pick) can, because picking it is their answer.
    const bare = new Set(taps.filter((tap) => !("example" in tap.dataset)).map((tap) => tap.dataset.text.trim()));
    const ours = new Set(taps.map((tap) => tap.dataset.text.trim()));
    const examples = taps.filter((tap) => "example" in tap.dataset);
    const mark = () => examples.forEach((tap) => tap.setAttribute("aria-pressed", String(tap.dataset.text.trim() === box.value.trim())));
    taps.forEach((tap) => tap.addEventListener("click", () => {
      const now = box.value.trim();
      if (!now || ours.has(now)) box.value = tap.dataset.text;
      mark();
      box.focus();
      box.setSelectionRange(box.value.length, box.value.length);
    }));
    box.addEventListener("input", mark);
    form.querySelectorAll("fieldset.m-chips input[type=radio]").forEach((radio) => radio.addEventListener("change", () => {
      const rows = Array.from(form.querySelectorAll('[data-starters="who"]'));
      const own = rows.some((row) => row.dataset.area === radio.value);
      const groups = Array.from(form.querySelectorAll("[data-examples]"));
      groups.forEach((group) => { group.hidden = group.dataset.area !== radio.value; });
      // With examples for this area, its sentence starts would say the same thing again: the examples stand in for them.
      const picked = groups.some((group) => group.dataset.area === radio.value);
      rows.forEach((row) => { row.hidden = picked || (own ? row.dataset.area !== radio.value : Boolean(row.dataset.area)); });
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
