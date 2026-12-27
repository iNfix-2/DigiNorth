# DigiNorth Member Hub — Home Implementation Brief

**Implementation branch:** `feature/member-hub`  
**Frozen design checkpoint:** `design/member-hub-v1`  
**Reference:** `docs/member-hub/README.md`  
**External structural reference:** https://vibeprompts.dev/hero/

## Goal

Implement the first real Member Hub screen: **Home**. This is the anchor screen that proves the Hub shell and visual language before Community, Projects, Messages and the remaining member surfaces are built.

The result must feel like a DigiNorth digital workspace — not Telegram, Discord, LinkedIn, an admin dashboard or a generic AI-generated SaaS template.

## Existing repository constraints

This is an existing Django project. Preserve the public website and the current staff/admin dashboard.

Do not repurpose or overwrite:

- `templates/pages/*` public website templates;
- `templates/dashboard/*` staff/admin dashboard templates;
- `static/css/dashboard.css` and admin dashboard styling unless a genuinely shared token is intentionally extracted.

The Member Hub should have an isolated template/CSS/JS namespace so its system can evolve safely.

Recommended structure:

```text
hub/
  apps.py
  urls.py
  views.py
  models.py              # only when the Home feature genuinely requires persistence
  migrations/

templates/hub/
  base.html
  home.html
  partials/

static/css/member-hub.css
static/js/member-hub.js
```

If the repository architecture suggests a cleaner equivalent after inspection, preserve modular separation rather than forcing this exact tree.

## Approved Home composition

### 1. Dark navigation rail

Use the official DigiNorth logo/mark already in project assets or the explicitly approved logo asset when added to the repository.

Navigation groups:

```text
01 // HUB
Home
Community
Messages
Projects
Spaces

02 // DISCOVER
Events
Opportunities

03 // PROGRAMMES
Academy
BuildLab

My Activity
Profile
Settings
```

Rules:

- calm dark Ink surface;
- active destination uses DigiNorth Blue, not a large glowing pill;
- Lucide icons only;
- unread numbers may appear as compact counters;
- programme destinations should eventually be conditional on real eligibility/enrolment.

### 2. Top application bar

Central/top utilities:

- `DN // MEMBER HUB` identifier;
- global `Search DigiNorth...` field with future Cmd/Ctrl + K behaviour;
- persistent `+ Create` action;
- notifications;
- member account/avatar control.

`+ Create` will eventually open: Share update, Ask question, Share work, Start project, Add milestone. Do not build fake workflows simply to make the menu appear populated.

### 3. Member Signal Header

The approved returning-member pattern is:

```text
GOOD MORNING, AMINA.

What are you
moving forward today?

Product & Design · Community Season 01

[ Share something ]    Continue FarmLink →
```

The actual greeting/name/profile context must come from the authenticated member when data exists. Never hard-code Amina into production logic.

The header is editorial, not a giant marketing hero. Use strong typography, generous open space and thin structural rules rather than a rounded hero card.

### 4. Daily Clock In

Exactly one daily action.

Before:

```text
TODAY
Not checked in yet.
[ Clock In ]
```

After:

```text
TODAY
● CHECKED IN    08:14
Thursday, 27 August
Today's focus: ...
```

Rules:

- no Clock Out;
- no duration timer;
- no QR;
- no GPS;
- one record per authenticated member/day;
- official timestamp is server-generated;
- repeated refresh/login must not duplicate it;
- use a database uniqueness constraint when the model is introduced;
- after Clock In, the treatment becomes visually compact so attendance never dominates member work.

### 5. Context summary strip

Use an open, editorial strip separated by hairlines rather than three oversized cards.

Candidate columns:

```text
CURRENT WORK
FarmLink / Prototype

NEXT EVENT
Design Circle · Today 14:00

ACTIVE SPACE
Product & Design
```

Only show items backed by real Django data. If a relation does not exist yet, use a meaningful empty state or omit the module. Do not fabricate associations.

### 6. Feed navigation

```text
FOR YOU    FOLLOWING    PROJECTS    OFFICIAL
```

Start simple. The first implementation can use available live project updates/official content and purposeful empty states until community post models exist.

Different content types must have different visual grammar:

- member update: lightweight and almost borderless;
- question: `QUESTION // discipline`, discussion-first;
- project update: structured project/stage treatment and real work media where available;
- milestone: completion/progress treatment;
- official: dark DigiNorth system treatment with clear provenance.

Do not create a stack of identical rounded feed cards.

### 7. Contextual right rail

The right rail answers: **What matters to me right now?**

For Home, prioritise:

1. Up Next — one important event/programme item;
2. Opportunity — one relevant opening if real data exists;
3. People to Know — relevant collaborators/member discovery once member profile data exists.

Do **not** use a generic `Who's Online` module as a major Home feature.

Do not make the right rail a second dashboard full of widgets.

## Visual tokens

Use the locked system:

```text
Ink              #0B1220
DigiNorth Blue   #2563EB
Canvas           #F5F7FA
Surface          #FFFFFF
Primary text     #111827
Secondary        #697386
Hairline         #E4E8EF
Signal Lime      #C6F43D   # rare current/live/active signal only
```

Typography:

- Manrope — primary UI/readable type;
- IBM Plex Mono — sparse technical labels/metadata only.

Radii:

- buttons ~7px;
- inputs/small controls ~8px;
- standard contained panels ~10px;
- feature panels ~12px;
- modal ~14px.

Avoid blanket large radii and excessive shadows.

## VibePrompt usage

Use https://vibeprompts.dev/hero/ as a **pattern reference**, especially its editorial hierarchy, rule-based hero structures and interaction composition.

Do not copy a hero literally. The authenticated Member Signal Header must remain an in-product workspace header, not a marketing landing-page hero.

## Imagery

Use real DigiNorth/member/project/event assets only when they add meaning.

For project updates, prefer actual screenshots/prototypes/evidence already associated with the underlying Django object.

If there is no real image, use a designed typographic placeholder. Do not insert generic stock photography.

## Responsive requirements

### Desktop

Full sidebar + active workspace + useful right rail.

### Tablet

Collapse sidebar to a compact rail. Remove persistent right rail and move contextual content into the main flow/drawer.

### Mobile

Recompose rather than stack desktop.

Bottom navigation:

```text
Home   Community   +   Messages   Me
```

Mobile Home order:

1. greeting / `What are you moving forward today?`;
2. Share action;
3. Today / Clock In;
4. Current Work;
5. feed.

## Interaction and motion

- hover/buttons/menus: 100–150ms;
- drawers/popovers/composer/tabs: 180–220ms;
- larger panel transitions: at most ~250ms;
- use motion for state feedback, not decoration;
- respect `prefers-reduced-motion`.

Examples:

- `Clock In` transforms to `✓ Checked in · HH:MM`;
- follow state changes immediately;
- unread badge updates;
- RSVP state changes;
- no scroll-in animation on every card.

## Data rule

**Live Django data is the source of truth.**

The existing repository already contains useful public/project models such as Event, Programme, Project, Milestone and ProjectUpdate. Reuse those where the member relationship is real and appropriate. Do not duplicate event/project data just for the Hub.

Where a required member relationship/model does not yet exist, design a purposeful empty state and keep the architecture ready for the later member/community model rather than faking a connection.

## Home V1 acceptance criteria

Home V1 is ready for review when:

- the public site and admin dashboard remain unaffected;
- the Member Hub has its own isolated shell/style namespace;
- the official DigiNorth branding is used cleanly;
- the layout matches the approved three-zone desktop direction;
- the Member Signal Header feels editorial and work-focused;
- Clock In is one action only and visually compact after completion;
- the page does not lead with KPI/stat cards;
- cards are used selectively;
- feed/content modules do not all share the same visual container;
- no fake data is introduced;
- empty states are deliberate;
- the screen works at desktop, tablet and mobile breakpoints;
- accessibility focus states and keyboard navigation are visible;
- motion is restrained;
- Django templates/routes/security conventions are preserved.

## Do not proceed to other Hub screens yet

First review Home Desktop and Home Mobile against this document and the frozen `design/member-hub-v1` checkpoint. Only after Home is approved should its component language be propagated to Community, Project Detail, Messages and the rest of the Hub.
