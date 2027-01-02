// Invite a coursemate (switch invite_mate): share the member's own words through the phone's share sheet, or WhatsApp
// on a computer, or copy them. Nothing is sent for them.
(function () {
  "use strict";
  const box = document.querySelector("[data-invite-text]");
  const share = document.querySelector("[data-invite-share]");
  const copy = document.querySelector("[data-invite-copy]");
  if (!box || !share || share.dataset.bound) return;
  share.dataset.bound = "1";
  const update = () => { share.href = "https://wa.me/?text=" + encodeURIComponent(box.value); };
  box.addEventListener("input", update);
  share.addEventListener("click", (event) => {
    if (!navigator.share) return;          // the WhatsApp link opens instead
    event.preventDefault();
    navigator.share({ text: box.value }).catch(() => {});
  });
  copy?.addEventListener("click", () => {
    const label = copy.innerHTML;
    const done = () => { copy.textContent = "Copied"; setTimeout(() => { copy.innerHTML = label; }, 2000); };
    if (navigator.clipboard) navigator.clipboard.writeText(box.value).then(done).catch(() => { box.select(); });
    else { box.select(); document.execCommand?.("copy"); done(); }
  });
})();
