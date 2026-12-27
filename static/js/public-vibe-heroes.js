(() => {
  'use strict';

  const consoleEl = document.querySelector('[data-buildlab-console]');
  if (!consoleEl) return;

  const tabs = [...consoleEl.querySelectorAll('[data-buildlab-tab]')];
  const panels = [...consoleEl.querySelectorAll('[data-buildlab-panel]')];

  const activate = (tab, moveFocus = false) => {
    const key = tab.dataset.buildlabTab;
    tabs.forEach((item) => {
      const active = item === tab;
      item.setAttribute('aria-selected', String(active));
      item.tabIndex = active ? 0 : -1;
    });
    panels.forEach((panel) => {
      const active = panel.dataset.buildlabPanel === key;
      panel.hidden = !active;
      panel.classList.toggle('is-active', active);
    });
    if (moveFocus) tab.focus();
  };

  tabs.forEach((tab, index) => {
    tab.addEventListener('click', () => activate(tab));
    tab.addEventListener('keydown', (event) => {
      let nextIndex = null;
      if (event.key === 'ArrowRight') nextIndex = (index + 1) % tabs.length;
      if (event.key === 'ArrowLeft') nextIndex = (index - 1 + tabs.length) % tabs.length;
      if (event.key === 'Home') nextIndex = 0;
      if (event.key === 'End') nextIndex = tabs.length - 1;
      if (nextIndex === null) return;
      event.preventDefault();
      activate(tabs[nextIndex], true);
    });
  });
})();
