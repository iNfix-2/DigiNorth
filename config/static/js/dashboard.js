// Menus, the drawer and small conveniences for the workspace. Everything still works without scripts.
const menu = document.getElementById("mobile-menu");
document.querySelectorAll("[data-open-menu]").forEach((button) => {
  button.addEventListener("click", () => menu.showModal());
});
menu?.addEventListener("click", (event) => {
  if (event.target === menu) menu.close();
});
window.matchMedia("(min-width: 60.01rem)").addEventListener("change", (event) => {
  if (event.matches && menu.open) menu.close();
});

// Only one drop-down stays open, and Escape or a click elsewhere closes it.
document.addEventListener("click", (event) => {
  document.querySelectorAll(".disclosure[open]").forEach((item) => {
    if (!item.contains(event.target)) item.open = false;
  });
});
document.addEventListener("keydown", (event) => {
  const open = event.key === "Escape" && event.target.closest?.(".disclosure[open]");
  if (open) {
    open.open = false;
    open.querySelector("summary").focus();
  }
});

// A menu near the right edge opens towards the left, so all of it stays on screen.
document.querySelectorAll(".actions .disclosure").forEach((item) => {
  const panel = item.querySelector(".dropdown");
  item.addEventListener("toggle", () => {
    panel.classList.remove("is-flipped");
    if (item.open) panel.classList.toggle("is-flipped", panel.getBoundingClientRect().right > document.documentElement.clientWidth);
  });
});

// Ask before anything that is sent or cannot be undone.
document.addEventListener("submit", (event) => {
  const question = event.target.dataset.confirm;
  if (question && !window.confirm(question)) event.preventDefault();
});

document.getElementById("period")?.addEventListener("change", (event) => event.target.form.requestSubmit());

// On a narrow screen the tab for the current page starts in view.
document.querySelectorAll(".tabs [aria-current]").forEach((tab) => {
  const strip = tab.parentElement;
  strip.scrollLeft = tab.offsetLeft - (strip.clientWidth - tab.clientWidth) / 2;
});

// Long lists of people: type to narrow them down, or tick everyone at once.
function addButton(parent, text, action) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "button quiet small";
  button.textContent = text;
  button.addEventListener("click", action);
  parent.append(button);
  return button;
}
document.querySelectorAll("fieldset.choices").forEach((group) => {
  const boxes = [...group.querySelectorAll("input[type=checkbox]")];
  if (boxes.length < 9) return;
  group.classList.add("is-long");
  const tools = document.createElement("div");
  tools.className = "choice-tools";
  const filter = document.createElement("input");
  filter.type = "search";
  filter.placeholder = "Find a name";
  filter.setAttribute("aria-label", "Find a name in this list");
  const row = (box) => box.closest("div");
  filter.addEventListener("input", () => {
    const words = filter.value.trim().toLowerCase();
    boxes.forEach((box) => { row(box).hidden = !row(box).textContent.toLowerCase().includes(words); });
  });
  filter.addEventListener("keydown", (event) => { if (event.key === "Enter") event.preventDefault(); });
  tools.append(filter);
  addButton(tools, "Select all shown", () => {
    const shown = boxes.filter((box) => !row(box).hidden);
    const all = shown.every((box) => box.checked);
    shown.forEach((box) => { box.checked = !all; });
  });
  group.querySelector("legend").after(tools);
});
document.querySelectorAll("[data-marks]").forEach((list) => {
  const bar = document.createElement("div");
  bar.className = "mark";
  addButton(bar, "Mark everyone present", () => {
    list.querySelectorAll("input[value=yes]").forEach((input) => { input.checked = true; });
  });
  list.before(bar);
});
