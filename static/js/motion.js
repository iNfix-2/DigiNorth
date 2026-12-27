(() => {
  'use strict';
  const root = document.documentElement;
  const reducedQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
  const saveData = navigator.connection && navigator.connection.saveData;
  let reduced = reducedQuery.matches;
  const isDashboard = document.querySelector('.dashboard-shell');

  const setReducedState = () => {
    reduced = reducedQuery.matches;
    root.toggleAttribute('data-reduced-motion', reduced);
    if (reduced) document.querySelectorAll('[data-reveal]').forEach((item) => item.classList.add('is-revealed'));
  };
  setReducedState();
  reducedQuery.addEventListener?.('change', setReducedState);

  const prepareReveals = () => {
    if (reduced || isDashboard || !('IntersectionObserver' in window)) return;
    const targets = [...document.querySelectorAll('[data-reveal]')];
    if (!targets.length) return;
    root.classList.add('motion-ready');
    targets.forEach((target) => {
      const group = target.closest('[data-stagger]');
      if (group) target.style.setProperty('--motion-index', [...group.querySelectorAll('[data-stagger-item]')].indexOf(target));
    });
    const observer = new IntersectionObserver((entries) => entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      entry.target.classList.add('is-revealed');
      observer.unobserve(entry.target);
    }), { rootMargin: '0px 0px -8%', threshold: .08 });
    targets.forEach((target) => observer.observe(target));
  };

  const decorateContent = () => {
    if (isDashboard) return;
    document.querySelectorAll('.page-hero > .shell, .hero-inner, .section-head, .vision-quote, .section > .shell > .lede').forEach((item) => {
      if (!item.dataset.reveal) item.dataset.reveal = 'fade-up';
    });
    document.querySelectorAll('.grid, .leadership-grid, .metric-strip').forEach((group) => {
      if (!group.dataset.stagger) group.dataset.stagger = '';
      [...group.children].forEach((item) => { if (!item.dataset.reveal) { item.dataset.reveal = 'fade-up'; item.dataset.staggerItem = ''; } });
    });
    document.querySelectorAll('.hero--photo').forEach((hero) => { hero.dataset.parallax = 'hero'; });
  };

  const initScrollUI = () => {
    if (isDashboard || reduced) return;
    const progress = document.querySelector('[data-scroll-progress] .scroll-progress__bar');
    const top = document.querySelector('[data-scroll-top]');
    const header = document.querySelector('[data-header]');
    let previous = window.scrollY;
    let queued = false;
    const update = () => {
      queued = false;
      const y = window.scrollY;
      const max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
      if (progress) progress.style.transform = `scaleX(${Math.min(1, y / max)})`;
      if (top) top.classList.toggle('is-visible', y > 800);
      if (header) {
        header.classList.toggle('is-scrolled', y > 32);
        const menuOpen = header.classList.contains('menu-open');
        header.classList.toggle('is-hidden', y > 180 && y > previous && !menuOpen && !header.matches(':focus-within'));
      }
      document.querySelectorAll('[data-parallax="hero"]').forEach((hero) => {
        const bounds = hero.getBoundingClientRect();
        if (bounds.bottom > 0 && bounds.top < window.innerHeight && !saveData) hero.style.setProperty('--parallax-y', `${Math.max(-12, Math.min(12, -bounds.top * .035))}px`);
      });
      previous = y;
    };
    window.addEventListener('scroll', () => { if (!queued) { queued = true; requestAnimationFrame(update); } }, { passive: true });
    window.addEventListener('resize', update, { passive: true });
    top?.addEventListener('click', () => window.scrollTo({ top: 0, behavior: 'smooth' }));
    update();
  };

  const initImages = () => document.querySelectorAll('img').forEach((image) => {
    const mark = () => { image.classList.add('image-loaded'); image.closest('.hero--photo')?.classList.add('is-image-ready'); };
    image.classList.add('image-loading');
    if (image.complete) mark(); else image.addEventListener('load', mark, { once: true });
  });

  const initCounters = () => {
    if (reduced || isDashboard || !('IntersectionObserver' in window)) return;
    const counters = [...document.querySelectorAll('[data-counter]')];
    const observer = new IntersectionObserver((entries) => entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      const element = entry.target; const original = element.dataset.counter || element.textContent.trim();
      const match = original.match(/^(.*?)(\d[\d,]*)(.*)$/);
      if (!match) return;
      const target = Number(match[2].replace(/,/g, '')); const start = performance.now();
      const tick = (now) => { const value = Math.round(target * Math.min(1, (now - start) / 680)); element.textContent = `${match[1]}${value.toLocaleString()}${match[3]}`; if (value < target) requestAnimationFrame(tick); };
      requestAnimationFrame(tick); observer.unobserve(element);
    }), { threshold: .5 });
    counters.forEach((counter) => observer.observe(counter));
  };

  decorateContent();
  document.querySelectorAll('.metric strong').forEach((metric) => { metric.dataset.counter = metric.textContent.trim(); metric.setAttribute('aria-label', metric.textContent.trim()); });
  prepareReveals(); initScrollUI(); initImages(); initCounters();
})();
