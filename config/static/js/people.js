// People pages: switch lists without reloading, preview a photo, and show progress while an invitation is sent.
const panel = document.querySelector(".directory-panel");
let current;
panel?.addEventListener("click", async (event) => {
  const tab = event.target.closest("[data-people-tab]");
  if (!tab || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  current?.abort();
  const request = current = new AbortController();
  panel.setAttribute("aria-busy", "true");
  try {
    const response = await fetch(tab.href, {headers: {"X-People-Fragment": "records"}, signal: request.signal});
    if (!response.ok || response.redirected) throw new Error("The list could not be loaded.");
    panel.innerHTML = await response.text();
    window.history.pushState(null, "", tab.href);
    panel.querySelector(".tabs [aria-current]")?.focus();
  } catch (error) {
    if (error.name !== "AbortError") window.location.assign(tab.href);
  } finally {
    if (current === request) panel.removeAttribute("aria-busy");
  }
});
if (panel) window.addEventListener("popstate", () => window.location.reload());

// Show the chosen photo before it is saved. Clearing the choice brings the saved one back.
const photo = document.getElementById("id_photo");
const preview = document.querySelector("[data-photo-preview]");
const saved = preview?.innerHTML;
photo?.addEventListener("change", async () => {
  const chosen = photo.files[0];
  if (!chosen) {
    preview.innerHTML = saved;
    return;
  }
  const picture = new Image(128, 128);
  picture.className = "portrait";
  picture.alt = "The photo you chose";
  picture.src = URL.createObjectURL(chosen);
  preview.replaceChildren(picture);
  const button = photo.form.querySelector("[type=submit]");
  button.disabled = true;
  try {
    await picture.decode();
    const copy = await smaller(picture, chosen.name);
    if (copy && photo.files[0] === chosen) photo.files = copy;
  } catch {
    // The picture could not be read here. The server checks the original and says what is wrong.
  }
  URL.revokeObjectURL(picture.src);
  button.disabled = false;
});

// Photos straight from a phone are far bigger than a portrait needs. A smaller copy uploads quickly and costs less data.
async function smaller(picture, name) {
  const scale = Math.min(1, 1024 / Math.max(picture.naturalWidth, picture.naturalHeight));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(picture.naturalWidth * scale);
  canvas.height = Math.round(picture.naturalHeight * scale);
  const context = canvas.getContext("2d");
  context.fillStyle = "#fff";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(picture, 0, 0, canvas.width, canvas.height);
  const image = await new Promise((done) => canvas.toBlob(done, "image/jpeg", .9));
  if (!image) return null;
  const files = new DataTransfer();
  files.items.add(new File([image], `${name.replace(/\.[^.]+$/, "")}.jpg`, {type: "image/jpeg"}));
  return files.files;
}

const invitation = document.querySelector("[data-invitation-form]");
const role = invitation?.querySelector("select[name=role]");
const roleOnly = invitation?.querySelector("[data-role-only]");
if (role && roleOnly) {
  const show = () => { roleOnly.hidden = role.value === "member"; };
  role.addEventListener("change", show);
  show();
}
invitation?.addEventListener("submit", (event) => {
  const button = event.submitter;
  if (!button || !["send", "draft"].includes(button.value)) return;
  // A disabled button is left out of the submitted form, so its value travels in a hidden field.
  let action = invitation.querySelector("[data-submit-action]");
  if (!action) {
    action = document.createElement("input");
    action.type = "hidden";
    action.name = "submit_action";
    action.dataset.submitAction = "";
    invitation.append(action);
  }
  action.value = button.value;
  const text = button.value === "send" ? "Sending…" : "Saving…";
  button.disabled = true;
  button.dataset.label = button.innerHTML;
  button.textContent = text;
  invitation.querySelector("[data-invitation-status]").textContent = text;
});
// Coming back with the browser's Back button: make the form usable again.
if (invitation) window.addEventListener("pageshow", () => {
  invitation.querySelector("[data-submit-action]")?.remove();
  invitation.querySelectorAll("button[data-label]").forEach((button) => {
    button.disabled = false;
    button.innerHTML = button.dataset.label;
    delete button.dataset.label;
  });
});
