(() => {
  'use strict';

  // Strictly exclude homepage and dashboard
  if (document.body.classList.contains('page-home') || document.body.classList.contains('page-dashboard')) {
    return;
  }

  document.body.classList.add('motion-interior', 'has-system-hero');

  const reducedQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
  const finePointer = window.matchMedia('(pointer: fine)').matches;
  const isDataSaver = Boolean(navigator.connection && navigator.connection.saveData);
  const isReduced = () => reducedQuery.matches || isDataSaver;

  /* ==========================================================================
     1. CRYPTOGRAPHIC TEXT SCRAMBLER ENGINE (Obys / Active Theory style)
     ========================================================================== */
  const GLYPHS = '0123456789ABCDEF!@#$%&*<>_[]{}~+=-/?';

  class TextScrambler {
    constructor(element, options = {}) {
      this.el = element;
      this.originalText = (this.el.dataset.motionText || this.el.textContent || '').trim();
      this.chars = options.chars || GLYPHS;
      this.duration = options.duration || 680;
      this.frame = 0;
      this.queue = [];
      this.isScrambling = false;
      this.rafId = null;

      if (!this.originalText) return;
      this.el.dataset.motionText = this.originalText;
      this.el.setAttribute('aria-label', this.originalText);
    }

    scramble(customDuration) {
      if (this.isScrambling || isReduced() || !this.originalText) return;
      this.isScrambling = true;
      this.el.dataset.scrambling = 'true';
      const dur = customDuration || this.duration;
      const length = this.originalText.length;
      this.queue = [];

      for (let i = 0; i < length; i++) {
        const from = this.el.textContent[i] || '';
        const to = this.originalText[i] || '';
        const start = Math.floor(Math.random() * 12);
        const end = start + Math.floor(Math.random() * 18) + 8;
        this.queue.push({ from, to, start, end, char: '' });
      }

      cancelAnimationFrame(this.rafId);
      this.frame = 0;
      this.tick();
    }

    tick() {
      let output = '';
      let complete = 0;

      for (let i = 0; i < this.queue.length; i++) {
        const item = this.queue[i];
        if (this.frame >= item.end) {
          complete++;
          output += item.to;
        } else if (this.frame >= item.start) {
          if (!item.char || Math.random() < 0.32) {
            item.char = this.chars[Math.floor(Math.random() * this.chars.length)];
          }
          if (/\s/.test(item.to)) {
            output += ' ';
          } else {
            output += `<span class="scramble-char" aria-hidden="true">${item.char}</span>`;
          }
        } else {
          output += item.from || item.to;
        }
      }

      this.el.innerHTML = output;

      if (complete < this.queue.length) {
        this.frame++;
        this.rafId = requestAnimationFrame(() => this.tick());
      } else {
        this.el.textContent = this.originalText;
        this.isScrambling = false;
        this.el.dataset.scrambling = 'false';
      }
    }
  }

  const scramblerInstances = new WeakMap();

  const getScrambler = (el, opts) => {
    if (!scramblerInstances.has(el)) {
      scramblerInstances.set(el, new TextScrambler(el, opts));
    }
    return scramblerInstances.get(el);
  };

  const initTextScramblers = () => {
    const targets = [
      ...document.querySelectorAll(
        '.system-hero__kicker, .system-heading__code, .module-card__code, ' +
        '.pathway-module__code, .telemetry-card__header span, .card-index, ' +
        '.map-storyteller__badge, .privacy-index span, .error-code, [data-scramble]'
      )
    ];

    if (!targets.length) return;

    if ('IntersectionObserver' in window) {
      const observer = new IntersectionObserver((entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          const scrambler = getScrambler(entry.target);
          if (scrambler) {
            window.setTimeout(() => scrambler.scramble(), 120);
          }
          observer.unobserve(entry.target);
        });
      }, { threshold: 0.2 });

      targets.forEach((target) => {
        observer.observe(target);
        target.addEventListener('pointerenter', () => {
          const s = getScrambler(target, { duration: 420 });
          s?.scramble(420);
        }, { passive: true });
      });
    } else {
      targets.forEach((target) => {
        const s = getScrambler(target);
        s?.scramble();
      });
    }
  };

  /* ==========================================================================
     2. AMBIENT CONSTELLATION NODE NETWORK CANVAS (Lusion / Active Theory)
     ========================================================================== */
  const initAmbientConstellation = () => {
    if (isReduced()) return;

    const heroSection = document.querySelector(
      '.system-hero, .hero--map, .hero--community-constellation, ' +
      '.hero--academy-terminal, .hero--buildlab-schematic, .hero--projects-showcase, ' +
      '.hero--events-radar, .hero--stories-journal, .hero--about-timeline, ' +
      '.hero--gateway-console, .form-stage, .success-console'
    );

    if (!heroSection) return;

    const canvas = document.createElement('canvas');
    canvas.className = 'ambient-constellation-canvas';
    canvas.setAttribute('aria-hidden', 'true');
    heroSection.prepend(canvas);

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    let width = 0;
    let height = 0;
    let particles = [];
    let animationFrame = 0;
    let isVisible = true;
    let mouseX = -9999;
    let mouseY = -9999;
    let targetMouseX = -9999;
    let targetMouseY = -9999;

    const resize = () => {
      const rect = heroSection.getBoundingClientRect();
      width = canvas.width = rect.width;
      height = canvas.height = Math.max(380, rect.height);
      createParticles();
    };

    const createParticles = () => {
      particles = [];
      const count = Math.min(65, Math.floor((width * height) / 14000));
      for (let i = 0; i < count; i++) {
        particles.push({
          x: Math.random() * width,
          y: Math.random() * height,
          vx: (Math.random() - 0.5) * 0.38,
          vy: (Math.random() - 0.5) * 0.38,
          radius: Math.random() * 1.8 + 0.8,
          baseAlpha: Math.random() * 0.45 + 0.25,
          alpha: 0.3,
          pulse: Math.random() * Math.PI * 2,
          pulseSpeed: 0.02 + Math.random() * 0.025
        });
      }
    };

    const render = () => {
      if (!isVisible) return;

      ctx.clearRect(0, 0, width, height);

      // Smooth mouse interpolation
      mouseX += (targetMouseX - mouseX) * 0.08;
      mouseY += (targetMouseY - mouseY) * 0.08;

      const maxDist = 135;
      const mouseDist = 160;

      // Draw connecting lines
      for (let i = 0; i < particles.length; i++) {
        const p1 = particles[i];

        // Idle movement
        p1.x += p1.vx;
        p1.y += p1.vy;
        p1.pulse += p1.pulseSpeed;

        if (p1.x < 0) p1.x = width;
        if (p1.x > width) p1.x = 0;
        if (p1.y < 0) p1.y = height;
        if (p1.y > height) p1.y = 0;

        // Proximity to mouse
        const dxMouse = mouseX - p1.x;
        const dyMouse = mouseY - p1.y;
        const distMouse = Math.hypot(dxMouse, dyMouse);
        let mouseInfluence = 0;

        if (distMouse < mouseDist) {
          mouseInfluence = (1 - distMouse / mouseDist);
          p1.x -= (dxMouse / distMouse) * mouseInfluence * 0.6;
          p1.y -= (dyMouse / distMouse) * mouseInfluence * 0.6;
        }

        p1.alpha = p1.baseAlpha + Math.sin(p1.pulse) * 0.15 + mouseInfluence * 0.4;

        // Render point
        ctx.beginPath();
        ctx.arc(p1.x, p1.y, p1.radius + mouseInfluence * 1.2, 0, Math.PI * 2);
        ctx.fillStyle = mouseInfluence > 0.2
          ? `rgba(120, 186, 255, ${Math.min(1, p1.alpha + 0.3)})`
          : `rgba(98, 175, 255, ${p1.alpha})`;
        ctx.shadowColor = '#62afff';
        ctx.shadowBlur = mouseInfluence > 0.3 ? 12 : 4;
        ctx.fill();
        ctx.shadowBlur = 0;

        // Lines to other particles
        for (let j = i + 1; j < particles.length; j++) {
          const p2 = particles[j];
          const dx = p1.x - p2.x;
          const dy = p1.y - p2.y;
          const dist = Math.hypot(dx, dy);

          if (dist < maxDist) {
            const lineAlpha = (1 - dist / maxDist) * 0.22 * ((p1.alpha + p2.alpha) / 2);
            ctx.beginPath();
            ctx.moveTo(p1.x, p1.y);
            ctx.lineTo(p2.x, p2.y);
            ctx.strokeStyle = `rgba(98, 175, 255, ${lineAlpha})`;
            ctx.lineWidth = 0.85;
            ctx.stroke();
          }
        }
      }

      animationFrame = requestAnimationFrame(render);
    };

    window.addEventListener('resize', resize, { passive: true });
    heroSection.addEventListener('pointermove', (e) => {
      const rect = canvas.getBoundingClientRect();
      targetMouseX = e.clientX - rect.left;
      targetMouseY = e.clientY - rect.top;
    }, { passive: true });

    heroSection.addEventListener('pointerleave', () => {
      targetMouseX = -9999;
      targetMouseY = -9999;
    }, { passive: true });

    if ('IntersectionObserver' in window) {
      const observer = new IntersectionObserver((entries) => {
        entries.forEach((entry) => {
          isVisible = entry.isIntersecting;
          if (isVisible) {
            cancelAnimationFrame(animationFrame);
            animationFrame = requestAnimationFrame(render);
          } else {
            cancelAnimationFrame(animationFrame);
          }
        });
      }, { threshold: 0.05 });
      observer.observe(heroSection);
    }

    resize();
    render();
  };

  /* ==========================================================================
     3. KINETIC TYPOGRAPHY SPLIT-TEXT & UNMASKING (Obys Agency style)
     ========================================================================== */
  const initKineticTypography = () => {
    if (isReduced()) return;

    const headings = [
      ...document.querySelectorAll(
        '.system-hero h1, .hero--map h1, .hero--community-constellation h1, ' +
        '.hero--academy-terminal h1, .hero--buildlab-schematic h1, ' +
        '.hero--projects-showcase h1, .hero--events-radar h1, .hero--stories-journal h1, ' +
        '.hero--about-timeline h1, .hero--gateway-console h1'
      )
    ];

    headings.forEach((heading) => {
      if (heading.dataset.kineticReady === 'true') return;
      heading.dataset.kineticReady = 'true';

      const originalHTML = heading.innerHTML;
      const rawText = heading.textContent.trim().replace(/\s+/g, ' ');
      heading.setAttribute('aria-label', rawText);

      let wordCounter = 0;
      const wrapTextNode = (node) => {
        if (node.nodeType === Node.TEXT_NODE) {
          const text = node.textContent;
          if (!text.trim()) return document.createTextNode(text);

          const fragment = document.createDocumentFragment();
          const words = text.split(/(\s+)/);

          words.forEach((part) => {
            if (/^\s+$/.test(part)) {
              fragment.appendChild(document.createTextNode(part));
            } else if (part.length > 0) {
              const mask = document.createElement('span');
              mask.className = 'kinetic-word-mask';
              mask.setAttribute('aria-hidden', 'true');

              const word = document.createElement('span');
              word.className = 'kinetic-word';
              word.style.setProperty('--kinetic-index', wordCounter++);
              word.textContent = part;

              mask.appendChild(word);
              fragment.appendChild(mask);
            }
          });
          return fragment;
        } else if (node.nodeType === Node.ELEMENT_NODE) {
          const clone = node.cloneNode(false);
          node.childNodes.forEach((child) => {
            clone.appendChild(wrapTextNode(child));
          });
          return clone;
        }
        return node.cloneNode(true);
      };

      const fragment = document.createDocumentFragment();
      heading.childNodes.forEach((child) => {
        fragment.appendChild(wrapTextNode(child));
      });

      heading.innerHTML = '';
      heading.appendChild(fragment);

      requestAnimationFrame(() => {
        heading.classList.add('kinetic-ready');
      });
    });
  };

  /* ==========================================================================
     4. 3D PERSPECTIVE CARD TILT & SPECULAR BORDER GLOW (Cuberto / Modern Web)
     ========================================================================== */
  const init3DCardTilt = () => {
    if (isReduced() || !finePointer) return;

    const cards = [
      ...document.querySelectorAll(
        '.module-card, .pathway-module, .project-card, .event-card, ' +
        '.story-card, .leadership-card, .telemetry-card, .control-card, ' +
        '.terminal-box, .map-zoom-card, .gallery-item, .system-panel'
      )
    ];

    cards.forEach((card) => {
      let rafId = 0;

      const handleMove = (e) => {
        const rect = card.getBoundingClientRect();
        const mouseX = e.clientX - rect.left;
        const mouseY = e.clientY - rect.top;

        const xRatio = (mouseX / rect.width) - 0.5;
        const yRatio = (mouseY / rect.height) - 0.5;

        // Set CSS custom properties for specular gradient
        card.style.setProperty('--mouse-x', `${mouseX.toFixed(1)}px`);
        card.style.setProperty('--mouse-y', `${mouseY.toFixed(1)}px`);

        cancelAnimationFrame(rafId);
        rafId = requestAnimationFrame(() => {
          const rotX = (-yRatio * 10).toFixed(2);
          const rotY = (xRatio * 12).toFixed(2);
          card.style.transform = `perspective(1000px) rotateX(${rotX}deg) rotateY(${rotY}deg) translateY(-4px)`;
        });
      };

      const handleLeave = () => {
        cancelAnimationFrame(rafId);
        card.style.transform = '';
      };

      card.addEventListener('pointermove', handleMove, { passive: true });
      card.addEventListener('pointerleave', handleLeave, { passive: true });
    });
  };

  /* ==========================================================================
     5. MAGNETIC BUTTONS & INTERACTIVE NODES (Cuberto Physics)
     ========================================================================== */
  const initMagneticNodes = () => {
    if (isReduced() || !finePointer) return;

    const magneticElements = [
      ...document.querySelectorAll(
        '.button, .city-node-chip, .map-step-btn, .track-btn, ' +
        '.map-journey-controls button, .menu-toggle'
      )
    ];

    magneticElements.forEach((el) => {
      let rafId = 0;

      el.addEventListener('pointermove', (e) => {
        const rect = el.getBoundingClientRect();
        const x = e.clientX - (rect.left + rect.width / 2);
        const y = e.clientY - (rect.top + rect.height / 2);

        cancelAnimationFrame(rafId);
        rafId = requestAnimationFrame(() => {
          el.style.transform = `translate3d(${(x * 0.18).toFixed(1)}px, ${(y * 0.18).toFixed(1)}px, 0)`;
        });
      }, { passive: true });

      el.addEventListener('pointerleave', () => {
        cancelAnimationFrame(rafId);
        el.style.transform = '';
      }, { passive: true });
    });
  };

  /* ==========================================================================
     6. VELOCITY-AWARE CONTEXTUAL MAGNETIC CURSOR (Cuberto / Immersive Garden)
     ========================================================================== */
  const initContextCursor = () => {
    if (isReduced() || !finePointer) return;

    const cursor = document.createElement('div');
    cursor.className = 'motion-cursor';
    cursor.setAttribute('aria-hidden', 'true');
    cursor.innerHTML = '<span class="motion-cursor__label"></span>';
    document.body.appendChild(cursor);

    const label = cursor.querySelector('.motion-cursor__label');

    let mouseX = window.innerWidth / 2;
    let mouseY = window.innerHeight / 2;
    let currentX = mouseX;
    let currentY = mouseY;
    let lastX = mouseX;
    let lastY = mouseY;
    let isHovering = false;
    let contextText = '';
    let rafId = 0;

    const updateCursor = () => {
      // Lerp interpolation (spring-damper physics)
      currentX += (mouseX - currentX) * 0.28;
      currentY += (mouseY - currentY) * 0.28;

      const deltaX = mouseX - lastX;
      const deltaY = mouseY - lastY;
      const velocity = Math.min(30, Math.hypot(deltaX, deltaY));
      const angle = Math.atan2(deltaY, deltaX);

      cursor.style.setProperty('--cursor-x', `${currentX.toFixed(1)}px`);
      cursor.style.setProperty('--cursor-y', `${currentY.toFixed(1)}px`);
      cursor.style.setProperty('--cursor-stretch', `${(1 + velocity * 0.022).toFixed(3)}`);
      cursor.style.setProperty('--cursor-angle', `${angle.toFixed(3)}rad`);

      lastX += (mouseX - lastX) * 0.35;
      lastY += (mouseY - lastY) * 0.35;

      rafId = requestAnimationFrame(updateCursor);
    };

    window.addEventListener('pointermove', (e) => {
      mouseX = e.clientX;
      mouseY = e.clientY;
      cursor.classList.add('is-visible');
    }, { passive: true });

    document.addEventListener('pointerover', (e) => {
      const target = e.target;
      const interactive = target.closest('a, button, input, select, textarea, [data-tilt-card], .map-zoom-card, .terminal-box');

      if (interactive) {
        cursor.classList.add('is-interactive');
        if (interactive.closest('.project-card') || interactive.matches('[href*="projects"]')) {
          contextText = 'VIEW';
        } else if (interactive.closest('.event-card') || interactive.matches('[href*="event"]')) {
          contextText = 'REGISTER';
        } else if (interactive.closest('.story-card') || interactive.matches('[href*="stories"]')) {
          contextText = 'READ';
        } else if (interactive.matches('[type="submit"]') || interactive.matches('.button')) {
          contextText = 'ACT';
        } else if (interactive.matches('input, select, textarea')) {
          contextText = '';
        } else {
          contextText = 'OPEN';
        }
        label.textContent = contextText;
      } else {
        cursor.classList.remove('is-interactive');
        label.textContent = '';
      }
    }, { passive: true });

    document.addEventListener('mouseleave', () => {
      cursor.classList.remove('is-visible');
    });

    rafId = requestAnimationFrame(updateCursor);
  };

  /* ==========================================================================
     7. ECOSYSTEM MAP STORYTELLER CONTROLLER
     ========================================================================== */
  const initMapStoryteller = () => {
    const container = document.querySelector('[data-map-storyteller]');
    if (!container) return;

    const buttons = [...container.querySelectorAll('[data-step]')];
    const mapCard = container.querySelector('[data-map-card]');
    const radarTarget = container.querySelector('[data-radar-target]');
    const narrativeBox = container.querySelector('[data-narrative-box]');
    const nTitle = container.querySelector('[data-narrative-title]');
    const nText = container.querySelector('[data-narrative-text]');
    const nFocus = container.querySelector('[data-narrative-focus]');
    const nCapacity = container.querySelector('[data-narrative-capacity]');

    const locElem = container.querySelector('[data-telemetry-loc]');
    const coordsElem = container.querySelector('[data-telemetry-coords]');
    const regionElem = container.querySelector('[data-telemetry-region]');
    const statusElem = container.querySelector('[data-telemetry-status]');
    const previousButton = container.querySelector('[data-map-previous]');
    const nextButton = container.querySelector('[data-map-next]');
    const playButton = container.querySelector('[data-map-play]');
    const playLabel = container.querySelector('[data-map-play-label]');
    const progress = container.querySelector('[data-map-progress]');
    const progressLabel = container.querySelector('[data-map-progress-label]');

    const stepsData = [
      {
        title: 'Global Technology Context',
        text: 'Connecting builders in Northern Nigeria directly to global open-source ecosystems, remote employment, and international technology partners in Silicon Valley, London, Tallinn, and Tokyo.',
        focus: 'Worldwide Networks',
        capacity: 'Unlimited Scale',
        loc: 'Global Hubs',
        coords: '0.00° N, 0.00° E',
        region: 'Worldwide Networks',
        status: 'Connected',
        isZoomed: false,
        targetPos: { left: '52%', top: '48%' }
      },
      {
        title: 'African Innovation Concentration',
        text: 'West Africa stands as one of the fastest-growing software development frontiers. DigiNorth establishes high-capability pipelines for youth across the region.',
        focus: 'West Africa Ecosystem',
        capacity: '500M+ Population Zone',
        loc: 'Africa Focus',
        coords: '9.08° N, 8.67° E',
        region: 'African Continent',
        status: 'Expanding',
        isZoomed: false,
        targetPos: { left: '50%', top: '56%' }
      },
      {
        title: 'Northern Nigeria Region',
        text: 'A concentrated effort spanning 19 states in Northern Nigeria to nurture technology talent, establish digital literacy, and create sustainable regional industries.',
        focus: '19 Regional States',
        capacity: '100M+ Young Population',
        loc: 'Nigeria Boundary',
        coords: '9.08° N, 7.39° E',
        region: 'Northern Nigeria',
        status: 'Priority Zone',
        isZoomed: true,
        targetPos: { left: '48%', top: '42%' }
      },
      {
        title: 'Kaduna Metropolitan Hub',
        text: 'The central industrial, educational, and technological axis of Northern Nigeria. Host to research institutions, engineering talent, and digital incubation.',
        focus: 'Kaduna Tech Metropolis',
        capacity: 'Core Regional Hub',
        loc: 'Kaduna Metropolitan',
        coords: '10.52° N, 7.44° E',
        region: 'Kaduna State',
        status: 'Active Hub',
        isZoomed: true,
        targetPos: { left: '48%', top: '42%' }
      },
      {
        title: 'Mando Innovation Corridor',
        text: 'The physical epicenter of DigiNorth BuildLab and Academy labs—where multidisciplinary teams gather every week to design, build, and test software.',
        focus: 'Mando District',
        capacity: 'Hardware & Build Labs',
        loc: 'Mando Tech Corridor',
        coords: '10.58° N, 7.41° E',
        region: 'Mando District',
        status: 'Ecosystem Base',
        isZoomed: true,
        targetPos: { left: '44%', top: '44%' }
      },
      {
        title: 'DigiNorth BuildLab HQ (The Hub)',
        text: 'The 24/7 operating core powering DigiNorth BuildLab, Academy cohorts, satellite connectivity, server hardware, and live mentor sessions.',
        focus: 'DigiNorth HQ & Labs',
        capacity: '24/7 Operating Core',
        loc: 'The Hub (BuildLab)',
        coords: '10.582° N, 7.412° E',
        region: 'DigiNorth HQ',
        status: 'Live & Operating',
        isZoomed: true,
        targetPos: { left: '44%', top: '44%' }
      }
    ];

    let currentIndex = 0;
    let journeyTimer = 0;

    const stopJourney = () => {
      window.clearInterval(journeyTimer);
      journeyTimer = 0;
      playButton?.setAttribute('aria-pressed', 'false');
      if (playLabel) playLabel.textContent = 'Play spatial journey';
    };

    const setStep = (index) => {
      currentIndex = index;
      buttons.forEach((btn, i) => btn.classList.toggle('is-active', i === index));
      const data = stepsData[index] || stepsData[0];
      if (progress) progress.value = index + 1;
      if (progressLabel) progressLabel.textContent = `${String(index + 1).padStart(2, '0')} / ${String(stepsData.length).padStart(2, '0')}`;
      container.dataset.journeyStep = String(index + 1);

      if (narrativeBox) {
        narrativeBox.classList.add('is-updating');
        setTimeout(() => {
          if (nTitle) nTitle.textContent = data.title;
          if (nText) nText.textContent = data.text;
          if (nFocus) nFocus.textContent = data.focus;
          if (nCapacity) nCapacity.textContent = data.capacity;
          narrativeBox.classList.remove('is-updating');
        }, 150);
      }

      if (mapCard) {
        mapCard.classList.toggle('is-zoomed', Boolean(data.isZoomed));
      }

      if (radarTarget && data.targetPos) {
        radarTarget.style.left = data.targetPos.left;
        radarTarget.style.top = data.targetPos.top;
      }

      if (locElem) locElem.textContent = data.loc;
      if (coordsElem) coordsElem.textContent = data.coords;
      if (regionElem) regionElem.textContent = data.region;
      if (statusElem) statusElem.textContent = data.status;
    };

    buttons.forEach((btn, index) => {
      btn.addEventListener('click', () => { stopJourney(); setStep(index); });
    });

    const startJourney = () => {
      if (isReduced()) return;
      playButton?.setAttribute('aria-pressed', 'true');
      if (playLabel) playLabel.textContent = 'Pause spatial journey';
      journeyTimer = window.setInterval(() => setStep((currentIndex + 1) % stepsData.length), 4200);
    };

    previousButton?.addEventListener('click', () => { stopJourney(); setStep((currentIndex - 1 + stepsData.length) % stepsData.length); });
    nextButton?.addEventListener('click', () => { stopJourney(); setStep((currentIndex + 1) % stepsData.length); });
    playButton?.addEventListener('click', () => journeyTimer ? stopJourney() : startJourney());

    container.addEventListener('keydown', (event) => {
      if (event.key === 'ArrowRight') { event.preventDefault(); stopJourney(); setStep((currentIndex + 1) % stepsData.length); }
      if (event.key === 'ArrowLeft') { event.preventDefault(); stopJourney(); setStep((currentIndex - 1 + stepsData.length) % stepsData.length); }
    });

    document.addEventListener('visibilitychange', () => { if (document.hidden) stopJourney(); });
    reducedQuery.addEventListener?.('change', () => { if (isReduced()) stopJourney(); });

    setStep(0);
  };

  /* ==========================================================================
     8. COMMUNITY CITY NODE CONTROLLER
     ========================================================================== */
  const initCommunityHubs = () => {
    const chips = [...document.querySelectorAll('[data-city]')];
    const hubCity = document.querySelector('[data-hub-city]');
    const hubDesc = document.querySelector('[data-hub-desc]');
    const hubTime = document.querySelector('[data-hub-time]');
    const hubCount = document.querySelector('[data-hub-count]');

    if (!chips.length) return;

    const cityData = {
      kaduna: {
        city: 'Kaduna Ecosystem Hub',
        desc: 'Headquarters of DigiNorth BuildLab & weekly Friday community sessions. Active working groups in Web Architecture, Systems, and Product Design.',
        time: 'Friday 4:00 PM · Mando HQ',
        count: '450+ Builders'
      },
      kano: {
        city: 'Kano Tech & Commerce Hub',
        desc: 'Focused on fintech, e-commerce infrastructure, and distributed software systems. Monthly hackathons and builder circles.',
        time: 'Saturday 2:00 PM · Kano Innovation Zone',
        count: '380+ Builders'
      },
      zaria: {
        city: 'Zaria Research & Academic Axis',
        desc: 'University research connection hub uniting student developers, algorithm research, and AI model training.',
        time: 'Saturday 10:00 AM · Samaru Campus',
        count: '290+ Builders'
      },
      jos: {
        city: 'Jos Plateau Developer Circle',
        desc: 'High-altitude tech community building creative media, game engines, and embedded IoT systems.',
        time: 'Saturday 3:00 PM · Jos Hub',
        count: '210+ Builders'
      },
      sokoto: {
        city: 'Sokoto Frontier Builders',
        desc: 'Digital literacy, agriculture tech solutions, and renewable energy monitoring systems.',
        time: 'Friday 3:30 PM · Sokoto Center',
        count: '180+ Builders'
      },
      maiduguri: {
        city: 'Maiduguri Resilience Hub',
        desc: 'Civic tech, disaster recovery software, and humanitarian data analysis projects.',
        time: 'Saturday 1:00 PM · Maiduguri Lab',
        count: '160+ Builders'
      },
      abuja: {
        city: 'Abuja Capital Network',
        desc: 'Policy, investor engagement, and enterprise partnership bridge connecting Northern builders with national scale.',
        time: 'Thursday 5:00 PM · Central District',
        count: '320+ Builders'
      }
    };

    chips.forEach((chip) => {
      chip.addEventListener('click', () => {
        chips.forEach((c) => c.classList.remove('is-active'));
        chip.classList.add('is-active');
        const key = chip.dataset.city;
        const data = cityData[key] || cityData.kaduna;

        if (hubCity) hubCity.textContent = data.city;
        if (hubDesc) hubDesc.textContent = data.desc;
        if (hubTime) hubTime.textContent = data.time;
        if (hubCount) hubCount.textContent = data.count;
      });
    });
  };

  /* ==========================================================================
     9. ACADEMY TERMINAL CONSOLE CONTROLLER
     ========================================================================== */
  const initTerminalConsole = () => {
    const trackBtns = [...document.querySelectorAll('[data-track]')];
    const tTitle = document.querySelector('[data-track-title]');
    const tDesc = document.querySelector('[data-track-desc]');
    const tOutcome = document.querySelector('[data-track-outcome]');
    if (!trackBtns.length) return;

    const trackData = {
      fullstack: {
        title: '> TRACK 01: Full-Stack Web & API Architecture',
        desc: 'Python/Django, React/TypeScript, PostgreSQL, REST/GraphQL APIs, Docker, and CI/CD pipelines.',
        outcome: 'Outcome: Production-ready web applications & verified API services.'
      },
      ai: {
        title: '> TRACK 02: Applied AI & Data Engineering',
        desc: 'Data extraction, pandas/polars ETL, PyTorch/scikit-learn models, LLM integration, and vector search systems.',
        outcome: 'Outcome: Practical AI tools & data pipelines operating on real datasets.'
      },
      cyber: {
        title: '> TRACK 03: Cybersecurity & Systems Resilience',
        desc: 'Network monitoring, vulnerability scanning, secure authentication, cryptographic key management, and incident triage.',
        outcome: 'Outcome: Hardened infrastructure & security audit compliance.'
      },
      design: {
        title: '> TRACK 04: Product Design & Technical Systems',
        desc: 'Figma design systems, accessibility testing (WCAG), micro-animations, user testing, and frontend engineering.',
        outcome: 'Outcome: Accessible, scalable UI/UX design systems.'
      }
    };

    trackBtns.forEach((btn) => {
      btn.addEventListener('click', () => {
        trackBtns.forEach((b) => b.classList.remove('is-active'));
        btn.classList.add('is-active');
        const key = btn.dataset.track;
        const data = trackData[key] || trackData.fullstack;

        if (tTitle) tTitle.textContent = data.title;
        if (tDesc) tDesc.textContent = data.desc;
        if (tOutcome) tOutcome.textContent = data.outcome;
      });
    });
  };

  /* ==========================================================================
     10. BUILDLAB PIPELINE INSPECTOR CONTROLLER
     ========================================================================== */
  const initBuildLabPipeline = () => {
    const stageBtns = [...document.querySelectorAll('[data-stage]')];
    const sTitle = document.querySelector('[data-stage-title]');
    const sDesc = document.querySelector('[data-stage-desc]');
    const sGate = document.querySelector('[data-stage-gate]');
    if (!stageBtns.length) return;

    const stageData = {
      discovery: {
        title: '> STAGE 1: Problem Discovery',
        desc: 'Conduct user interviews with at least 15 target users in Northern Nigeria to validate problem severity.',
        gate: 'Required Gate: Verified interview transcript & problem hypothesis document.'
      },
      research: {
        title: '> STAGE 2: User Research & System Design',
        desc: 'Map user workflows, technical architecture schema, API contracts, and interface wireframes.',
        gate: 'Required Gate: System architecture blueprint & clickable low-fi prototype.'
      },
      prototype: {
        title: '> STAGE 3: Working Prototype Delivery',
        desc: 'Implement core user loop with working code, real database schemas, and end-to-end integration.',
        gate: 'Required Gate: Deployed staging URL & live user testing video.'
      },
      deploy: {
        title: '> STAGE 4: Pilot Deployment & Demo',
        desc: 'Launch product to initial user cohort, collect telemetry analytics, and present live demo.',
        gate: 'Required Gate: Active pilot users & weekly progress evidence log.'
      }
    };

    stageBtns.forEach((btn) => {
      btn.addEventListener('click', () => {
        stageBtns.forEach((b) => b.classList.remove('is-active'));
        btn.classList.add('is-active');
        const key = btn.dataset.stage;
        const data = stageData[key] || stageData.discovery;

        if (sTitle) sTitle.textContent = data.title;
        if (sDesc) sDesc.textContent = data.desc;
        if (sGate) sGate.textContent = data.gate;
      });
    });
  };

  /* ==========================================================================
     11. INTERIOR STORYLINE PROGRESSION RAIL
     ========================================================================== */
  const initInteriorStoryline = () => {
    const main = document.querySelector('#main-content');
    if (!main) return;

    const hero = main.querySelector(':scope > .system-hero, :scope > [class^="hero--"], :scope > article > .system-hero');
    const sections = [...main.querySelectorAll(':scope > section, :scope > article > section')]
      .filter((section) => section !== hero && !section.classList.contains('success-console'))
      .slice(0, 6);

    if (hero) {
      hero.classList.add('interior-hero');
      requestAnimationFrame(() => hero.classList.add('is-ready'));
    }

    if (!hero || sections.length < 2) return;

    const rail = document.createElement('nav');
    rail.className = 'storyline-rail';
    rail.setAttribute('aria-label', 'On this page');
    const inner = document.createElement('div');
    inner.className = 'shell storyline-rail__inner';
    const label = document.createElement('span');
    label.className = 'storyline-rail__label';
    label.textContent = 'On this page';
    inner.append(label);

    const links = sections.map((section, index) => {
      if (!section.id) section.id = `story-section-${index + 1}`;
      const heading = section.querySelector('h2, h1, .eyebrow, [aria-label]');
      const raw = heading?.textContent?.trim() || section.getAttribute('aria-label') || `Section ${index + 1}`;
      const text = raw.replace(/\s+/g, ' ').split(/[.!?]/)[0].slice(0, 32);
      const link = document.createElement('a');
      link.href = `#${section.id}`;
      link.innerHTML = `<span>${String(index + 1).padStart(2, '0')}</span>${text}`;
      if (index === 0) link.classList.add('is-active');
      inner.append(link);
      section.classList.add('story-reveal');
      return link;
    });

    rail.append(inner);
    hero.insertAdjacentElement('afterend', rail);

    if ('IntersectionObserver' in window) {
      const revealObserver = new IntersectionObserver((entries) => {
        entries.forEach((entry) => entry.target.classList.toggle('is-visible', entry.isIntersecting));
      }, { threshold: 0.08, rootMargin: '0px 0px -12% 0px' });
      sections.forEach((section) => revealObserver.observe(section));

      const storyObserver = new IntersectionObserver((entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          const index = sections.indexOf(entry.target);
          links.forEach((link, linkIndex) => link.classList.toggle('is-active', linkIndex === index));
        });
      }, { threshold: 0.18, rootMargin: '-18% 0px -55% 0px' });
      sections.forEach((section) => storyObserver.observe(section));
    } else {
      sections.forEach((section) => section.classList.add('is-visible'));
    }

    if (isReduced()) sections.forEach((section) => section.classList.add('is-visible'));
  };

  /* ==========================================================================
     12. SEAMLESS CINEMATIC PAGE TRANSITION CURTAIN
     ========================================================================== */
  const initPageCurtain = () => {
    if (isReduced()) return;

    const curtain = document.createElement('div');
    curtain.className = 'motion-page-curtain';
    curtain.setAttribute('aria-hidden', 'true');
    curtain.innerHTML = '<span>DIGINORTH // TRANSMITTING</span>';
    document.body.appendChild(curtain);

    document.addEventListener('click', (event) => {
      const link = event.target.closest('a[href]');
      if (!link || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const url = new URL(link.href, location.href);
      if (url.origin !== location.origin || link.target || link.hasAttribute('download') || (url.hash && url.pathname === location.pathname)) return;
      event.preventDefault();
      curtain.classList.add('is-transitioning');
      window.setTimeout(() => { location.href = url.href; }, 420);
    });
  };

  /* ==========================================================================
     13. INTERACTIVE 3D HOLOGRAPHIC VISUAL CONTROLLER
     ========================================================================== */
  const initSystemVisuals = () => {
    const visuals = [...document.querySelectorAll('[data-system-visual]')];
    if (!visuals.length || isReduced()) return;

    visuals.forEach((visual) => {
      const hero = visual.closest('section') || visual.parentElement;
      const core = visual.querySelector('[data-system-core]');
      const nodes = [...visual.querySelectorAll('.system-visual__node')];
      if (!hero || !core) return;

      const codeEl = core.querySelector('span');
      const titleEl = core.querySelector('strong');
      const stateEl = core.querySelector('small');

      const defaultCode = core.dataset.defaultCode || codeEl?.textContent || 'DN // SYSTEM';
      const defaultTitle = core.dataset.defaultTitle || titleEl?.textContent || 'DigiNorth';
      const defaultState = core.dataset.defaultState || stateEl?.textContent || 'CONNECTED';

      let rafId = 0;
      let targetRx = -6;
      let targetRy = 8;
      let currentRx = targetRx;
      let currentRy = targetRy;
      let targetShiftX = 0;
      let targetShiftY = 0;
      let currentShiftX = 0;
      let currentShiftY = 0;
      let isDragging = false;
      let startPointerX = 0;
      let startPointerY = 0;
      let baseRx = targetRx;
      let baseRy = targetRy;

      const update = () => {
        currentRx += (targetRx - currentRx) * 0.08;
        currentRy += (targetRy - currentRy) * 0.08;
        currentShiftX += (targetShiftX - currentShiftX) * 0.08;
        currentShiftY += (targetShiftY - currentShiftY) * 0.08;

        visual.style.setProperty('--visual-rx', `${currentRx.toFixed(2)}deg`);
        visual.style.setProperty('--visual-ry', `${currentRy.toFixed(2)}deg`);
        visual.style.setProperty('--visual-shift-x', `${currentShiftX.toFixed(1)}px`);
        visual.style.setProperty('--visual-shift-y', `${currentShiftY.toFixed(1)}px`);

        rafId = requestAnimationFrame(update);
      };

      // Node definitions for dynamic interactive inspection
      const nodeMeta = {
        '1': { code: 'DN // NODE 01', state: 'EXPLORATION ACTIVE' },
        '2': { code: 'DN // NODE 02', state: 'BUILDING ACTIVE' },
        '3': { code: 'DN // NODE 03', state: 'LAUNCH ACTIVE' }
      };

      const activateNode = (node) => {
        nodes.forEach((n) => n.classList.remove('is-active'));
        node.classList.add('is-active');
        visual.classList.add('is-accelerating');

        const idx = node.dataset.nodeIndex || '1';
        const nodeTitle = node.textContent.trim();
        const meta = nodeMeta[idx] || { code: `DN // NODE 0${idx}`, state: 'ACTIVE NODE' };

        if (codeEl) {
          codeEl.textContent = meta.code;
          new TextScrambler(codeEl, { duration: 320 }).scramble();
        }
        if (titleEl) {
          titleEl.textContent = `${nodeTitle}`;
          new TextScrambler(titleEl, { duration: 420 }).scramble();
        }
        if (stateEl) {
          stateEl.textContent = meta.state;
          stateEl.style.color = '#6ffbbe';
        }

        window.clearTimeout(visual._accelTimer);
        visual._accelTimer = window.setTimeout(() => {
          visual.classList.remove('is-accelerating');
        }, 1200);
      };

      const resetCore = () => {
        nodes.forEach((n) => n.classList.remove('is-active'));
        if (codeEl) codeEl.textContent = defaultCode;
        if (titleEl) titleEl.textContent = defaultTitle;
        if (stateEl) {
          stateEl.textContent = defaultState;
          stateEl.style.color = '';
        }
      };

      nodes.forEach((node) => {
        node.addEventListener('mouseenter', () => activateNode(node));
        node.addEventListener('click', (e) => {
          e.stopPropagation();
          activateNode(node);
        });
        node.addEventListener('focus', () => activateNode(node));
      });

      visual.addEventListener('mouseleave', () => {
        resetCore();
      });

      // Core Interactive State Cycling on Click
      const coreStates = ['CONNECTED', 'TELEMETRY SYNCED', 'NODES ONLINE', 'SIGNAL HIGH'];
      let coreStateIdx = 0;
      core.addEventListener('click', (e) => {
        e.stopPropagation();
        coreStateIdx = (coreStateIdx + 1) % coreStates.length;
        if (stateEl) {
          stateEl.textContent = coreStates[coreStateIdx];
          new TextScrambler(stateEl, { duration: 380 }).scramble();
        }
        visual.classList.add('is-accelerating');
        window.clearTimeout(visual._coreTimer);
        visual._coreTimer = window.setTimeout(() => {
          visual.classList.remove('is-accelerating');
        }, 1400);
      });

      // 3D Pointer & Drag Inertia
      visual.addEventListener('pointerdown', (e) => {
        if (e.target.closest('button')) return;
        isDragging = true;
        startPointerX = e.clientX;
        startPointerY = e.clientY;
        baseRx = targetRx;
        baseRy = targetRy;
        visual.setPointerCapture(e.pointerId);
      });

      visual.addEventListener('pointermove', (e) => {
        if (isDragging) {
          const deltaX = e.clientX - startPointerX;
          const deltaY = e.clientY - startPointerY;
          targetRy = baseRy + (deltaX * 0.45);
          targetRx = Math.max(-45, Math.min(45, baseRx - (deltaY * 0.45)));
        }
      });

      const endDrag = (e) => {
        if (isDragging) {
          isDragging = false;
          try { visual.releasePointerCapture(e.pointerId); } catch (_) {}
        }
      };

      visual.addEventListener('pointerup', endDrag);
      visual.addEventListener('pointercancel', endDrag);

      hero.addEventListener('pointermove', (e) => {
        if (isDragging) return;
        const rect = hero.getBoundingClientRect();
        const x = (e.clientX - rect.left) / rect.width - 0.5;
        const y = (e.clientY - rect.top) / rect.height - 0.5;

        targetRx = -6 + (-y * 22);
        targetRy = 8 + (x * 28);
        targetShiftX = x * 16;
        targetShiftY = y * 12;
      }, { passive: true });

      hero.addEventListener('pointerleave', () => {
        if (isDragging) return;
        targetRx = -6;
        targetRy = 8;
        targetShiftX = 0;
        targetShiftY = 0;
      }, { passive: true });

      rafId = requestAnimationFrame(update);
    });
  };

  /* ==========================================================================
     INITIALIZATION LIFECYCLE
     ========================================================================== */
  initTextScramblers();
  initAmbientConstellation();
  initKineticTypography();
  init3DCardTilt();
  initMagneticNodes();
  initContextCursor();
  initMapStoryteller();
  initCommunityHubs();
  initTerminalConsole();
  initBuildLabPipeline();
  initInteriorStoryline();
  initPageCurtain();
  initSystemVisuals();

})();
