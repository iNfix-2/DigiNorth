# DigiNorth motion system

Motion is progressive enhancement: all page content is present and readable before JavaScript runs. The small local implementation lives in `static/css/motion.css` and `static/js/motion.js`; no animation library or remote animation CDN is used.

## Tokens

Use the `--motion-duration-*`, `--motion-ease-*`, `--motion-distance-*`, and `--motion-stagger` tokens in `motion.css`. The standard timing hierarchy is 160ms (microinteraction), 280ms (base), 480ms (component), and 720ms (editorial reveal).

## Reusable hooks

`data-reveal="fade-up|fade-left|fade-right|scale|clip"` prepares an element only after JavaScript has loaded and reveals it once in view. Put grouped items in `data-stagger` and give each direct item `data-stagger-item`. `data-parallax="hero"` opts a hero image into the small, desktop-only scroll transform. `data-counter` preserves a metric’s source value and animates only its visual numeric presentation once.

The script also safely decorates existing public sections, grids, cards, hero content, metrics, and photographs. This keeps CMS templates concise while applying one consistent system. The dashboard is explicitly excluded from reveals, counters, parallax, and public scroll controls.

## Accessibility and performance

For `prefers-reduced-motion`, content is immediately visible, scroll-linked behaviour, counters, progress, image movement, and public scroll controls are disabled, and native non-smooth scrolling is restored. Data Saver also disables hero parallax. Reveals use a single `IntersectionObserver` and unobserve after completion. Scroll updates use one passive listener batched with `requestAnimationFrame`; only transforms and opacity are animated.

## Adding a new motion section

```html
<section data-motion-section>
  <p data-reveal="fade-up">Ecosystem</p>
  <div data-stagger>
    <article data-reveal="fade-up" data-stagger-item>…</article>
  </div>
</section>
```

Do not hide content in template CSS, use arbitrary timing values, add a second scroll listener, or apply parallax to a large mobile image. Use semantic HTML and ensure a card only lifts if it is interactive.
