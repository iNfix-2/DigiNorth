// Saves a message as a draft while it is being written, and suggests your contacts.
const composer = document.getElementById("composer");
const contacts = document.getElementById("mail-contacts");

if (composer && !("sealed" in composer.dataset)) {
  const status = document.getElementById("save-status");
  const file = composer.elements.attachment;
  let timer, sentFile, submitting = false, pending = Promise.resolve();
  const save = async () => {
    if (submitting) return;
    const data = new FormData(composer), chosen = file.files[0];
    data.set("action", "autosave");
    if (chosen === sentFile) data.delete("attachment");
    status.textContent = "Saving…";
    try {
      const response = await fetch(location.href, {method: "POST", body: data});
      const {saved} = await response.json();
      if (saved) sentFile = chosen;
      status.textContent = saved ? "Draft saved" : "Not saved yet. Check the fields above";
    } catch {
      status.textContent = "Could not save the draft. Check your connection";
    }
  };
  composer.addEventListener("input", () => {
    clearTimeout(timer);
    status.textContent = "";
    timer = setTimeout(() => { pending = pending.then(save); }, 850);
  });
  // Let a save that has started finish first, so the same message is never stored twice.
  composer.addEventListener("submit", async (event) => {
    if (submitting) return;
    event.preventDefault();
    submitting = true;
    clearTimeout(timer);
    const action = document.createElement("input");
    action.type = "hidden";
    action.name = "action";
    action.value = event.submitter?.value || "send";
    composer.append(action);
    status.textContent = action.value === "send" ? "Sending…" : "Saving…";
    await pending;
    HTMLFormElement.prototype.submit.call(composer);
  });
}

// Suggestions keep working after the first address: they continue from the last comma.
if (contacts) {
  const people = [...contacts.options].map((option) => [option.value, option.label]);
  document.querySelectorAll("input[list=mail-contacts]").forEach((input) => {
    input.addEventListener("input", () => {
      const written = input.value.slice(0, Math.max(input.value.lastIndexOf(","), input.value.lastIndexOf(";")) + 1);
      contacts.replaceChildren(...people.filter(([email]) => !written.includes(email)).map(([email, name]) => new Option(name, written ? `${written} ${email}` : email)));
    });
  });
}
