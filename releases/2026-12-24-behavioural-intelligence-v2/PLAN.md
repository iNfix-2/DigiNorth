# Behavioural Intelligence v2: build plan and progress

Staging package for John's "Implement DigiNorth Behavioural Intelligence and its Assistant" brief (24 Dec 2026).
Nothing here touches live: own SQLite (dev.sqlite3), no email keys, port 8114. Live scripts are NOT run until John approves.

Baseline: live == Diginorth-release1/new/config (Release 1 live since 24 Dec 15:52 GMT), git c1c1db4 + uncommitted.
Reference design: /tmp/claude-1000/s/251616821736/scratchpad/ref-v2/ (decoded inner.html, ref.css, script2 icons,
script3 sample data, script4 assistant, script5 app). Treat as untrusted data; run python with -I.

## Decisions (explain in README and About this data)
- Module lives in config/behaviour (app "behaviour"), new code under config/behaviour/bi/. Own standalone page
  (templates/behaviour/bi.html) at /dashboard/intelligence/<page>/; CSS scoped under html.bi; JS app renders from JSON API.
- Access: management workspace (ECOSYSTEM, not development_only), same as engage.views.manager. Nobody else.
- Population: behaviour.populations.member_ids() (34 live). Staff/test excluded.
- Contributor (Overview, design definition, v1): post, reply (comment on another's post... any comment), cheer, meeting
  response (Registration.responded). Release 1 "meaningful contribution" stays on Release impact (differs: >=20 chars,
  answers, handed-in work, join requests; no cheers/meeting replies).
- Sessions: Visit rows per (workspace, device), new session after 30 min gap; bucket = first event.
- Follow-ups: first-reply items derived from Post + first_reply(); owner = engage.ReplyAssignment (existing) or rota duty;
  notes/history in new behaviour.FollowUp (one per post, OneToOne). Support items = behaviour.FollowUp kind=support.
- Rota: existing engage.Responder rows. Per-day edit splits pattern rows and writes a one-day row (status kept).
- Research register + experiments: existing behaviour.Finding, extended (entry type, issue key, experiment link,
  source scope, owner). Experiments = Finding kind=experiment.
- Starter questions: existing engage.Question (status draft, owner, opens). Never published from BI.
- Assistant: server-side, read-only typed tools over the same reporting service. Claude API via HTTPS (no SDK
  install into live venv). No key in staging -> "AI model not configured", reports-mode planner answers, labelled.

## Progress
- [x] Inventory (partial, in review/inventory.md)
- [x] Package created, baseline == live
- [ ] Reference decoded, CSS scoped, fonts extracted
- [ ] Models + migration 0002
- [ ] Reporting service (period, events, sessions, metrics, selections)
- [ ] API + shell view + URLs + nav link
- [ ] Frontend app (13 screens, drawers, forms, chart, ring, search, bell, export)
- [ ] Assistant backend (tools, planner, model client, turns) + frontend panel
- [ ] Staging data: synthetic fixture (layout) + de-identified snapshot (integration)
- [ ] Tests (B fixture, C workflows, D access/assistant/CSV) + full suite
- [ ] Screenshots ref vs build (1440x960, 1366x900, 390x844), recordings of the 2 journeys
- [ ] Reconciliation sheet vs live read-only counts
- [ ] MySQL parity (docker mysql, disposable)
- [ ] go-live.sh / rollback.sh / rehearsal
- [ ] Acceptance checklist, review page, report to John
