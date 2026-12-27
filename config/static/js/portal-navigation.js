// Directional navigation for remotes; native controls keep their editing keys.
document.addEventListener("keydown", (event) => {
  const directions = {ArrowRight: [1, 0], ArrowLeft: [-1, 0], ArrowDown: [0, 1], ArrowUp: [0, -1]};
  const direction = directions[event.key];
  if (!direction || event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  const active = document.activeElement;
  if (active.matches("textarea, select, input:not([type=checkbox]), [contenteditable=true]")) return;
  const scope = active.closest("dialog[open]") || document;
  const controls = [...scope.querySelectorAll("a[href],button,input,select,textarea,summary")].filter(
    (el) => !el.disabled && el.getClientRects().length && !el.classList.contains("skip")
  );
  if (!controls.includes(active)) {
    if (controls.length) { event.preventDefault(); controls[0].focus(); }
    return;
  }
  const origin = active.getBoundingClientRect();
  let best = null, score = Infinity;
  for (const el of controls) {
    const rect = el.getBoundingClientRect();
    const dx = rect.left + rect.width / 2 - origin.left - origin.width / 2;
    const dy = rect.top + rect.height / 2 - origin.top - origin.height / 2;
    const forward = dx * direction[0] + dy * direction[1];
    const across = Math.abs(dx * direction[1] - dy * direction[0]);
    if (forward <= 1 || across > forward * 2) continue;
    const distance = forward + across * 3;
    if (distance < score) { best = el; score = distance; }
  }
  if (best) { event.preventDefault(); best.focus(); }
});

const institutionDialog = document.getElementById("institution-dialog");
if (institutionDialog && typeof institutionDialog.showModal === "function") {
  const input = document.getElementById("id_institution");
  const picker = document.createElement("select");
  picker.id = input.id;
  picker.name = input.name;
  picker.required = input.required;
  picker.add(new Option("Select an institution", ""));
  for (const option of input.list.options) picker.add(new Option(option.value));
  function selectName(name) {
    let option = [...picker.options].find(item => item.value.toLowerCase() === name.toLowerCase());
    if (!option) {
      option = new Option(name, name);
      picker.add(option);
    }
    picker.value = option.value;
  }
  selectName(input.value);
  input.replaceWith(picker);
  const add = document.createElement("button");
  add.type = "button";
  add.className = "institution-add";
  add.textContent = "My institution isn't listed";
  add.setAttribute("aria-haspopup", "dialog");
  picker.after(add);
  const custom = institutionDialog.querySelector("input");
  add.addEventListener("click", () => {
    custom.value = "";
    custom.setCustomValidity("");
    institutionDialog.showModal();
  });
  institutionDialog.querySelector("[data-dismiss]").onclick = () => institutionDialog.close();
  custom.oninput = () => custom.setCustomValidity("");
  institutionDialog.querySelector("form").onsubmit = event => {
    event.preventDefault();
    const name = custom.value.trim().replace(/\s+/g, " ");
    if (!name) {
      custom.setCustomValidity("Enter the name of your institution.");
      custom.reportValidity();
      return;
    }
    selectName(name);
    institutionDialog.close();
    picker.focus();
  };
}

for (const other of document.querySelectorAll('.fields input[name$="_other"]')) {
  const controls = [...other.form.elements].filter(el => el.name === other.name.slice(0, -6));
  const update = () => {
    const selected = controls.some(el => el.value === "__write_in__" && (el.type !== "checkbox" || el.checked));
    other.closest(".field").hidden = !selected;
    other.required = selected;
    other.disabled = !selected;
  };
  controls.forEach(el => el.addEventListener("change", update));
  update();
}
