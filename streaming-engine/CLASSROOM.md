# DigiNorth Live Studio · Classroom rollout

This branch extends the existing instructor and member pages. The board, examples, lesson pages, presenter notes, camera overlay and local recording run in the instructor browser. The classroom and slide controls are opt-in. Keep live classes on the existing version until staging checks are complete.

## Start in staging

Use an isolated test database, test accounts and a non-delivering email and push setup. No LiveKit keys are needed for automated tests. Use an active supported Node release for the browser assets and the same Python environment as Django.

```sh
python -m pip install -r requirements.txt -r config/mobile/requirements-push.txt
sh streaming-engine/install-client.sh
sh streaming-engine/install-slides.sh
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --plan
python manage.py migrate --noinput
python manage.py test config.test_streaming config.test_live_classroom config.test_quickfixes
python manage.py test config
python manage.py collectstatic --noinput
```

Install the PDF assets before enabling slides. Verify the web server serves both collected modules with JavaScript MIME types. The installed files live under the ignored vendor directory and are intentionally absent from Git. Verify the LiveKit JS source map is installed too.

Configure the normal server-side LiveKit settings in a private test environment for cross-device rehearsal. Keep the existing room service and browser transport. The host publishes one 1280 × 720 video track and an instructor audio track. Check remaining LiveKit quota before a live test.

| Environment variable | Default | What to test |
| --- | --- | --- |
| DIGINORTH_LIVE_CLASSROOM | Off | Set to 1 after migrating. Check the Class panel on the studio and Take part on the web player |
| DIGINORTH_LIVE_SLIDES | Off | Set to 1 after installing PDF.js. Import a PDF and a basic PPTX and confirm the first slide before showing it |
| DIGINORTH_LIVE_STUDENT_AUDIO | Off | Set to 1 only with classroom enabled. Test microphone-only permission grant, self-mute and instructor revoke with real devices |

Schedule `python manage.py reconcile_live` under the Django service account with its environment. A non-overlapping systemd timer every 15 seconds is a useful starting point. Monitor nonzero exits and retry media failures. The running instructor also checks for stale speakers. The independent job is needed if the instructor disconnects. It closes abandoned classroom records and revokes guest audio. It does not delete an active LiveKit room. The host should explicitly end a live class.

The optional `--purge-after-days N` removes completed lessons older than N days, including associated answers and classroom links. Leave it off until a retention period has been approved. Operations tasks remain. Use synthetic student work for tests.

## Rehearsal checklist

1. As management, open `/dashboard/live/studio/`. Move the diamond in the If / else template, label a connector and annotate a slide. Check undo, zoom, page switching, private notes, the timer and export. Disable the overlay for screenshots that should exclude the presenter.
2. Start a lesson and join from two separate active members at `/dashboard/live/`. Check that a different scope and a different manager cannot use the classroom actions. Confirm mobile playback still works through the existing bearer endpoint.
3. Raise a hand and invite one student to draw. Confirm they have to accept. Check touch drawing, undo, Finish drawing, Keep ink and Discard. Switch to a different page or revoke access and reject late strokes from the old turn.
4. Invite a student to speak. Test refusal, acceptance, device denial, self-mute, teacher mute, timeout, a lost connection and reconnect. Listen on a third device. Verify students cannot share camera or screen. The host's local recording includes instructor audio and the visual lesson. Other speakers are not mixed into that recording.
5. Run a timed poll, quiz and coding challenge. Confirm correct answers stay private until explicitly shared. Code submissions are inert text reviewed by the instructor. Try a late answer and a repeated answer on another device.
6. End the class. Confirm the draft uses the title, questions and response counts, excludes personal answers, and does not issue notifications. Save the draft. Verify only a manager with Work permission can explicitly assign work to eligible participants. Repeating an assignment should not issue another task.
7. Exercise role revocation, the scheduled cleanup task, disabled features, failure to reach LiveKit and the rollback process. Check the dashboard, community pages, mobile access and notifications for regressions.

## Boundaries and release work

- The studio uses one local tab draft. Export the editable board before closing it. Lecture notes, code edits and local recordings have separate lifecycles. A board export omits private notes.
- Invitations expire after 60 seconds. At most one student draws and one speaks at once. Guest speech is limited to three minutes plus reconciliation delay. Ink is sent after each stroke, via authenticated Django requests. On high-latency links allow time for the next host refresh.
- Browser PPTX support is a preview for basic text, shapes and embedded pictures. Use a PDF for complex slides, chart-heavy layouts and custom themes. Import up to 39 slides within the 40-page lesson budget. Prefer short decks.
- The recap is activity-based. No recording is sent to a transcription service. Assignments go through Operations and invoke its existing notification workflow upon explicit confirmation.
- Student controls are in the web player. A native app still needs equivalent participation screens and authenticated write endpoints. Do not give bearer clients a CSRF exemption on the browser route.
- Measure classroom polling and host payload size under concurrent use before broad rollout. Check stream and microphone behaviour against a real test project. Keep guest audio off if server-side revocation cannot be confirmed.

## Rollback

Drain rooms and revoke outstanding audio grants first. Disable guest audio, classroom or slides separately and restart the staging service using its normal release process. For a complete rollback restore the earlier code with matching static assets. Preserve additive classroom tables and assigned tasks for review. Do not run a destructive reverse migration or purge as a release shortcut.
