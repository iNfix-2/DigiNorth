# DigiNorth Member Hub — Locked Design Reference

**Branch:** `feature/member-hub`  
**Status:** Design foundation locked before implementation  
**Version:** V1.0  
**Date:** 27 August 2026

This folder is the source of truth for the DigiNorth Member Hub implementation.

## What the Member Hub is

The DigiNorth Member Hub is the private digital workspace for accepted DigiNorth community members. It is not the staff/admin Command Centre, a school portal, a physical-location hub, or a generic social network.

Members use the Hub to:

- connect with other members;
- share work and useful updates;
- discover people, projects, spaces, events and opportunities;
- participate in Community, Academy and BuildLab programmes;
- build and document projects;
- maintain a visible DigiNorth profile and contribution history.

## Locked product decisions

- Login identity: verified **email + password**.
- Public identity: **display name + `@username`**.
- Internal identity: hidden UUID.
- No matric/member number is exposed to users.
- Accepted membership remains valid if an activation link expires; members can request a fresh activation link.
- One **Daily Clock In** action only.
- **No Clock Out.**
- Clock In records one authoritative server-side timestamp per member/day.
- No QR, GPS or physical-building verification in the current Hub concept.
- Live Django data is the source of truth. Never fabricate metrics, members, activity, project progress or achievements to make a screen look populated.
- Projects are first-class structured objects, not image posts with captions.
- The Home experience is about member work/community activity, not KPI analytics.

## Locked visual direction

**Concept:** Structured Energy.

Target feeling: **technology workspace + creative community + digital institution**.

The balance is approximately:

- 70% disciplined/calm;
- 20% energetic/interactive;
- 10% expressive/signature.

### Core visual system

- Ink: `#0B1220`
- DigiNorth Blue: `#2563EB`
- Canvas: `#F5F7FA`
- Surface: `#FFFFFF`
- Primary text: `#111827`
- Secondary text: `#697386`
- Hairline: `#E4E8EF`
- Signal Lime: `#C6F43D` — rare current/live/active signal only
- Primary UI/headings: **Manrope**
- Technical/system labels: **IBM Plex Mono**, used sparingly
- Icon family: **Lucide**
- Density: medium and task-dependent
- Corners: restrained, roughly 7–14px
- Shadows: almost none on ordinary content; reserve for overlays
- Motion: state-driven, typically 100–250ms

### Recognisable DigiNorth motifs

- `DN //` technical labels and metadata
- editorial headlines
- thin horizontal rules
- index numbers such as `01`, `02`, `03`
- deep-ink navigation against a warm-light workspace
- Signal Lime only for meaningful current/active moments
- real member/project/event work as imagery
- contextual right rail on screens where it is useful
- different visual grammar for different content types

## Anti-AI-slop guardrails

Do not add UI simply to make a page look fuller.

Avoid:

- cards around every section;
- fake KPI rows and fake charts;
- glassmorphism as the default language;
- purple/blue AI gradients or gradient-text headings;
- neon/glowing borders;
- excessive blur, parallax or mouse-follow effects;
- `rounded-3xl` everywhere;
- stock photography inside authenticated member modules;
- emoji as product icons;
- decorative hero illustrations added only to fill empty space;
- heavy entrance animation on every element;
- turning the Hub into Telegram, Discord, LinkedIn, Facebook or an admin analytics clone.

Use hierarchy, typography, spacing, rules, open sections, compact rows, lists and purposeful cards before adding another container.

## VibePrompt reference

Reference library: https://vibeprompts.dev/hero/

VibePrompt is used for **structural/product-design inspiration only**, especially editorial hero hierarchy and interaction patterns. Do not copy a VibePrompt section literally or treat it as DigiNorth's visual identity.

## Home implementation anchor

Home is the first implementation screen and the master visual screen for the Member Hub.

It must establish:

1. dark DigiNorth navigation rail;
2. light active workspace;
3. restrained contextual right rail;
4. `DN // MEMBER HUB` signal header;
5. editorial member greeting and the line **“What are you moving forward today?”**;
6. `Share something` and `Continue current work` actions;
7. one-time Daily Clock In state;
8. current work / next event / active space summary;
9. feed tabs: For You / Following / Projects / Official;
10. different feed treatments for member update, question, project update, milestone and official announcement;
11. right rail focused on Current Work, Up Next, one relevant Opportunity and People to Know — not generic “who is online” presence;
12. global search and `+ Create` utility.

### Clock In treatment

Before:

`TODAY // Not checked in // [ Clock In ]`

After:

`TODAY // CHECKED IN // 08:14 // Thursday, 27 August`

After completion the Clock In treatment should visually collapse and not dominate the page. Today's focus may be added/updated, but there is no Clock Out and no duration timer.

## Responsive anchor

- Desktop: full sidebar + workspace + contextual right rail.
- Tablet: compact icon rail; right-rail information moves into contextual panels/drawers.
- Mobile: purpose-built bottom navigation — Home / Community / + / Messages / Me.
- Do not simply stack the desktop layout vertically on mobile.

## Implementation discipline

Before changing a locked decision in this folder, confirm that the change solves a genuine product/usability issue. Do not silently replace the design system during implementation.

The first implementation target on this branch is **Member Hub Home — desktop first, then mobile recomposition**.
