# DigiNorth Live

This folder is the deployment unit for a single Linux media host. It runs the upstream LiveKit WebRTC SFU. The Django integration is in config/streaming, the studio and player in config/templates/live and config/static/live. The media host requires no Django database. No Node server or schema migration is needed. Browser media travels directly to LiveKit.

## Start the media service

1. On a public Linux VM with Docker Compose, copy this folder and change into it. Set LIVEKIT_API_KEY and LIVEKIT_API_SECRET in the service environment or in an untracked, permission-restricted .env beside compose.yaml. Generate distinct random values with openssl rand -hex 16 and openssl rand -hex 32 respectively. Keep the same pair in Django's secret store. Use a dedicated key and server per environment.
2. Allow public TCP 443 for your TLS proxy, TCP 7881 for ICE fallback and UDP 7882 for multiplexed media. Block direct public access to TCP 7880. On that machine terminate TLS at a dedicated DNS name with a valid certificate. The included Caddyfile reads LIVEKIT_HOSTNAME from Caddy’s service environment. Use it on the media VM with the real DNS name. An equivalent site block follows. Allow WebSocket upgrades and long-lived requests. Point DNS directly at the host. Media ports need direct reachability. A normal HTTP tunnel alone is insufficient.

        live.example.org {
            reverse_proxy 127.0.0.1:7880
        }

3. Run the following from this folder.

        docker compose config --quiet
        docker compose up -d
        docker compose ps
        docker compose logs --tail 50 media
        curl -f https://live.example.org/

4. Check the upstream release and deployment guidance before exposing to production. Test from a real mobile carrier. For networks blocking direct ICE, provision TURN/TLS before rollout. This single-node recipe does not include TURN, multi-region routing or failover.

[Server release](https://github.com/livekit/livekit/releases/tag/v1.14.1) · [Network ports](https://docs.livekit.io/transport/self-hosting/ports-firewall/)

## Deploy Django from repository root

Use the existing site environment. Build the pinned browser SDK on a Linux build host with npm and sha256sum. The install script checks the browser bundle and copies it and its licence into ignored static build output.

    python -m pip install -r requirements.txt
    sh streaming-engine/install-client.sh
    python manage.py check
    python manage.py collectstatic --noinput

Set LIVEKIT_URL=wss://live.example.org and the same LIVEKIT_API_KEY and LIVEKIT_API_SECRET in the Django process. Optionally set LIVEKIT_API_URL to a private HTTP or HTTPS service address for server RPC calls. Restart Django. Only the public WebSocket URL and short-lived room tickets go to browsers. Serve DigiNorth over HTTPS with camera, microphone and display capture allowed for the origin. The code runner uses an opaque sandbox and blob worker. Configure site CSP accordingly. Do not add a general-purpose code execution service.

Unset LIVEKIT_URL and restart Django to hide the menus and deny new admission. End active rooms first. Stop the separate service with docker compose down. This disconnects all remaining viewers.

## Access and operating limits

- Management opens Live studio at /dashboard/live/studio/. A session is visible to active members in the same selected scope only. Test accounts marked development-only cannot use it. Session names and instructor display names are visible to admitted viewers.
- Members open Live sessions at /dashboard/live/ or More on a phone. Joining does not request camera or microphone access. The list refreshes on demand. The host publishes one 1280×720 canvas up to 24 fps plus microphone audio. Shared screen audio is excluded. Keep the studio foregrounded for consistent capture. There is no guaranteed latency or audience capacity. A single video layer limits adaptation on poor links.
- Admission is checked at ticket issuance. Tickets expire after two minutes for initial connection. Disabling a membership does not evict an already connected participant. Use the LiveKit administrator controls to remove them or end the session. Authenticated Django admission requests share per-workspace budgets across web and native clients. Each 15-minute window allows 180 list requests, 60 joins, 12 starts and 60 ends. Configure proxy-level protection on the public media host as part of deployment.
- Notes are per tab. Recordings are kept in browser memory until saved. Use short lessons and download each recording before recording again or closing the tab. There is no cloud archive. Obtain any needed consent before sharing or recording. Only run trusted short JavaScript snippets, as a browser worker cannot guarantee a memory limit. Use screen share for other languages.
- The native mobile API accepts the existing Bearer token and X-Workspace header on GET /api/mobile/v1/live. It returns sessions with id and title. GET /api/mobile/v1/live?room=ID returns url, room and token. Never log or store the token. A native client must still present its own viewer and connect with a compatible LiveKit SDK.

## Verification

Run python manage.py test config.test_streaming config.test_member_design config.test_dashboard config.mobile.tests on an isolated checkout prepared per docs/local.md. These exercise authorisation, roles, grants and API contracts with mocked media RPCs. Use the following acceptance test before rollout.

1. On staging, sign into a management account and an active member account in separate browsers in the same scope. Confirm the member cannot open the studio and a different scope cannot see the lesson.
2. In desktop Chromium select a title, enable microphone, check camera, return to code and go live. Join from a phone on mobile data. Tap Enable audio if required. Check intelligibility, viewer count and late joining.
3. Run an edited example. Check that only the published code and output are shared. Switch between the board, camera and a shared window. Verify continuous audio and a moving image at the member. Export the board to PNG and download a short recording. Play back with audio.
4. Share a millisecond stopwatch. Film the source and receiving screen together. Sample the difference over at least 30 frames at intervals on Wi-Fi and mobile data. Report median and 95th percentile video delay, time to first frame, freezes and reconnect time separately. Repeat at intended attendance while monitoring server egress and CPU. Do not infer end-to-end latency from ping.
5. End the lesson. Confirm viewers disconnect, the listing disappears and stale join requests fail. Repeat after changing networks and after denying microphone access.
