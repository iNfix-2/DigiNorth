// Keeps the list or activity up to date while the page is open, unless someone is using that part of the page.
const results = document.querySelector("[data-live-results]");
const note = document.querySelector("[data-live-status]");
let busy = false;
const inUse = () => document.hidden || results.contains(document.activeElement);
async function refresh() {
  if (busy || inUse()) return;
  busy = true;
  try {
    const response = await fetch(location.href, {cache: "no-store"});
    if (!response.ok || response.redirected) throw new Error("The update did not arrive.");
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    const fresh = page.querySelector("[data-live-results]");
    if (!fresh) throw new Error("The update did not arrive.");
    if (inUse()) return;
    results.replaceChildren(...fresh.childNodes);
    note.textContent = `Updated at ${new Date().toLocaleTimeString([], {hour: "numeric", minute: "2-digit"})}`;
  } catch {
    note.textContent = "Could not update. Trying again soon";
  } finally {
    busy = false;
  }
}
if (results && note) {
  setInterval(refresh, 15000);
  document.addEventListener("visibilitychange", refresh);
}
