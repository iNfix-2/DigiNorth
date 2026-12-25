(() => {
  const toast = document.querySelector("[data-hub-toast]");

  function showToast(message) {
    if (!toast) return;
    toast.textContent = message;
    toast.hidden = false;
    window.clearTimeout(showToast.timer);
    showToast.timer = window.setTimeout(() => {
      toast.hidden = true;
    }, 3200);
  }

  const searchInput = document.getElementById("hub-search-input");
  document.addEventListener("keydown", (event) => {
    const isShortcut = (event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k";
    if (isShortcut && searchInput) {
      event.preventDefault();
      searchInput.focus();
      searchInput.select();
    }
    if (event.key === "Escape" && document.activeElement === searchInput) {
      searchInput.blur();
    }
  });

  const form = document.querySelector("[data-clock-form]");
  if (!form) return;

  form.addEventListener("submit", async (event) => {
    if (!window.fetch) return;
    event.preventDefault();

    const button = form.querySelector("[data-clock-button]");
    if (button) {
      button.disabled = true;
      button.dataset.originalText = button.textContent;
      button.textContent = "Clocking in...";
    }

    try {
      const response = await fetch(form.action, {
        method: "POST",
        body: new FormData(form),
        credentials: "same-origin",
        headers: {"X-Requested-With": "XMLHttpRequest"},
      });

      if (!response.ok) throw new Error("Clock in failed");
      const data = await response.json();
      if (!data.ok) throw new Error("Clock in failed");

      const panel = document.querySelector("[data-clock-panel]");
      if (panel) {
        panel.innerHTML = "";

        const label = document.createElement("div");
        label.className = "hub-rail-label";
        label.textContent = "TODAY";

        const status = document.createElement("div");
        status.className = "hub-today__status hub-today__status--done";

        const dot = document.createElement("span");
        dot.className = "hub-signal-dot";
        dot.setAttribute("aria-hidden", "true");

        const strong = document.createElement("strong");
        strong.textContent = "CHECKED IN";

        const time = document.createElement("time");
        time.textContent = data.time;

        const date = document.createElement("p");
        date.textContent = data.date;

        const note = document.createElement("small");
        note.textContent = "One check-in is recorded for today. There is no clock out.";

        status.append(dot, strong, time);
        panel.append(label, status, date, note);
      }

      showToast(data.created ? `Checked in at ${data.time}` : `Already checked in at ${data.time}`);
    } catch (error) {
      if (button) {
        button.disabled = false;
        button.textContent = button.dataset.originalText || "Clock In";
      }
      showToast("Clock in could not be recorded. Please try again.");
    }
  });
})();
