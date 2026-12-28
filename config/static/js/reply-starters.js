// Reply starters (switch reply_starters): tapping a start puts its words in the reply box for the member to finish.
// Their own words are never replaced: the box changes only when it is empty or still holds just another start.
// Posting a start alone is refused here and by the server. Loaded once per reply box, so it binds each button once.
(function () {
  "use strict";
  document.querySelectorAll("[data-reply-fill]").forEach((tap) => {
    if (tap.dataset.bound) return;
    tap.dataset.bound = "1";
    const box = document.getElementById(tap.dataset.replyFill);
    if (!box) return;
    const row = tap.closest("[data-reply-starters]");
    const bare = new Set(Array.from(row.querySelectorAll("[data-reply-fill]")).map((one) => one.dataset.text.trim()));
    tap.addEventListener("click", () => {
      const now = box.value.trim();
      if (!now || bare.has(now)) box.value = tap.dataset.text;
      box.focus();
      box.setSelectionRange(box.value.length, box.value.length);
    });
    const form = box.form;
    if (form && !form.dataset.startersChecked) {
      form.dataset.startersChecked = "1";
      form.addEventListener("submit", (event) => {
        if (bare.has(box.value.trim())) {
          event.preventDefault();
          box.setCustomValidity("Finish the sentence in your own words, then post it.");
          box.reportValidity();
          box.addEventListener("input", () => box.setCustomValidity(""), { once: true });
        }
      });
    }
  });
})();
