# DigiNorth Digital Core — Site-wide page system

This phase extends the approved DigiNorth-blue Digital Core language from the homepage into the complete public website and staff workspace.

## Visual principles

- Use the DigiNorth logo blue (`#003C78`) as the primary brand colour.
- Pair it with electric blue signals, deep navy environments, white typography, restrained glass surfaces, and technical grid detail.
- Use depth and 3D movement to explain systems—not merely as decoration.
- Keep real people, approved photography, CMS data, and useful text central to the experience.
- Never show invented metrics, participants, outcomes, partners, dates, venues, rewards, or project progress.
- Preserve readable fallbacks, keyboard access, reduced-motion behaviour, data-saving behaviour, and responsive layouts.

## Reusable interior-page architecture

Most public pages now use:

1. A dark blue system hero.
2. A lightweight CSS 3D visual from `templates/partials/system_visual.html`.
3. A four-part information band.
4. Page-specific modules, pathways, catalogues, activity streams, forms, or control panels.
5. A clear continuation or participation call to action.

The site-wide implementation is supported by:

- `static/css/system-pages.css`
- `static/js/system-pages.js`
- `templates/partials/system_visual.html`

## Public pages covered

- Ecosystem
- Community
- Academy
- BuildLab
- Projects and project detail
- Inside DigiNorth and progress submission
- Events, event detail, registration, and confirmation
- Stories and story detail
- Gallery
- About
- Leadership
- Join DigiNorth
- Typed enquiries
- Privacy
- 400, 403, 404, 429, and 500 error experiences

## Staff workspace covered

- Staff sign-in
- Ecosystem Command overview
- Events
- Projects
- Progress review
- Stories
- Leadership
- Gallery
- Applications, enquiries, and registrations

Dashboard extensions are styled by `static/css/dashboard-modules.css` and retain the existing permission-controlled Django workflows.

## Review requirements

Before production deployment:

- Review public and dashboard pages at desktop, tablet, and mobile widths.
- Test with JavaScript disabled.
- Test reduced-motion mode.
- Confirm forms, errors, permission boundaries, publication states, and destructive confirmations.
- Confirm all images have approval and useful alternative text.
- Run the automated JavaScript, Django, migration, and test-suite checks.
