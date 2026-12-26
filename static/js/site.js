(() => {
  'use strict';
  const toggle = document.querySelector('[data-menu-toggle]');
  const menu = document.querySelector('[data-menu]');
  const header = document.querySelector('[data-header]');
  const label = toggle?.querySelector('[data-menu-label]');

  if (toggle && menu) {
    const close = ({ restoreFocus = false } = {}) => {
      menu.classList.remove('is-open');
      header?.classList.remove('menu-open');
      document.body.classList.remove('menu-is-open');
      document.body.style.overflow = '';
      toggle.setAttribute('aria-expanded', 'false');
      if (label) label.textContent = 'Menu';
      if (restoreFocus) toggle.focus();
    };

    const open = () => {
      menu.classList.add('is-open');
      header?.classList.add('menu-open');
      document.body.classList.add('menu-is-open');
      document.body.style.overflow = 'hidden';
      toggle.setAttribute('aria-expanded', 'true');
      if (label) label.textContent = 'Close';
      menu.querySelector('a')?.focus();
    };

    toggle.addEventListener('click', () => menu.classList.contains('is-open') ? close() : open());
    menu.addEventListener('click', (event) => { if (event.target.closest('a')) close(); });
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && menu.classList.contains('is-open')) close({ restoreFocus: true });
    });
    document.addEventListener('click', (event) => {
      if (menu.classList.contains('is-open') && !menu.contains(event.target) && !toggle.contains(event.target)) close();
    });
    window.addEventListener('resize', () => { if (window.innerWidth > 1050) close(); }, { passive: true });
  }

  // Global Header Scroll & Scroll-To-Top handling
  const scrollTopBtn = document.querySelector('[data-scroll-top]');
  const handleScroll = () => {
    const scrollY = window.scrollY;
    if (header) {
      header.classList.toggle('is-scrolled', scrollY > 20);
    }
    if (scrollTopBtn) {
      scrollTopBtn.classList.toggle('is-visible', scrollY > 400);
    }
  };

  window.addEventListener('scroll', handleScroll, { passive: true });
  scrollTopBtn?.addEventListener('click', () => {
    window.scrollTo({ top: 0, behavior: 'smooth' });
  });

  handleScroll();

  document.querySelectorAll('.field').forEach((field) => {
    const control = field.querySelector('input, select, textarea');
    if (!control?.id) return;
    const descriptions = [];
    if (document.getElementById(`${control.id}_help`)) descriptions.push(`${control.id}_help`);
    if (document.getElementById(`${control.id}_errors`)) descriptions.push(`${control.id}_errors`);
    if (descriptions.length) control.setAttribute('aria-describedby', descriptions.join(' '));
    if (field.classList.contains('field--error')) control.setAttribute('aria-invalid', 'true');
  });
})();
