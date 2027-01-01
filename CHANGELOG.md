# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.7.1] - 2027-01-01

### Fixed
- After a restart or update, chimes were missing from the dashboard for up to five minutes, and so were battery level and WiFi signal. Ring Off now remembers them. A device that has not been reported for a week is dropped.
- The firmware status of chimes was always in English ("Up to Date"). It now follows the chosen language.

## [1.7.0] - 2027-01-01

### Upgrading

- **Run `git pull` before `docker compose pull`.** The compose file moves go2rtc to 1.11.0.
- **Reload open Ring Off tabs afterwards**, so the browser loads the new player.

### Added
- **Hide cameras that are not from Ring** — a switch under Settings → Cameras, for a go2rtc that also serves other brands. It is on by default, so nothing changes until you switch it off ([#29](https://github.com/m4rcelnoel/ring-off/issues/29)).

### Changed
- go2rtc 1.11.0 (was 1.9.15), with a rewritten browser player and several fixes for Safari ([#28](https://github.com/m4rcelnoel/ring-off/issues/28)).
- Updated FastAPI, Starlette and the UI components.
- The Ring Indoor Cam (2nd Gen) is listed as working.

### Fixed
- A camera of another brand whose stream address ends in `_live` was listed as a Ring camera in the settings, and saving the list added a dead stream for it to go2rtc.

## [1.6.0] - 2026-12-29

### Upgrading

- **Run `git pull` before `docker compose pull`.** The compose file moves Mosquitto to 2.1.4 and changes its health check.
- **The web UI may switch language.** It now follows your browser, so a German browser shows Ring Off in German. Choose English at the top of the settings to go back.
- **Push notifications stay in English** until you pick another language under Settings → Notification Language. If an automation reacts to their wording, keep them in English.

### Added
- **Ring Off speaks your language** — the web UI, server messages and push notifications are available in English and German. The UI follows the browser; change it on the login page, in the setup wizard or in the settings. Push notifications stay in English until you choose another language under Settings → Notification Language.
- **Add a language with one file** — copy `webapp/locales/en.json`, translate it and open a pull request. See [Translating Ring Off](docs/translating.md). Missing texts are shown in English, and every pull request is checked for mistakes that would break the app.
- API errors carry `code` and `params` next to the English `detail`.
- **MQTT message for every finished clip** — the recorder publishes to `ring-off/<device_id>/recording` with the file path, event type and size, so Home Assistant can analyse a clip or attach it to a notification ([#22](https://github.com/m4rcelnoel/ring-off/issues/22)). The Home Assistant guide has a ready-made automation.
- **Record Sound switch** — under Settings → Video Recording and in the setup wizard. Switched off, new clips are saved without an audio track. It is on by default, as before; check your local laws on audio recording.
- **`MQTT_USER` and `MQTT_PASSWORD`** — the webapp and the recorder can now log in to a broker that requires it. Set both in `.env`.

### Changed
- Mosquitto 2.1.4 (was 2.1.2).
- Cameras that were never named are called the same on the dashboard as in the settings, for example "Camera DEF456".
- The event feed writes times as "5 min. ago" instead of "5m ago", and dates and numbers follow the chosen language.
- The setup wizard says that your clips stay on your server. It used to claim that nothing leaves your network, but Ring cameras always connect through the Ring cloud.
- The web UI is built with Node 26, and the GitHub Actions are updated.

### Fixed
- The setup wizard no longer runs off the side of phone screens.
- Push notifications through ntfy failed when the title contained characters such as umlauts.
- **Securing Mosquitto as documented broke the stack.** The webapp and recorder could not log in, the broker's health check failed so they never started, and the password file was lost when the container was recreated. The health check no longer needs a login, and the guide is rewritten.
- A broker that refused the login was reported as connected. The logs and the setup wizard now say what is wrong.

## [1.5.0] - 2026-12-26

### Upgrading

- **Run `git pull` before `docker compose pull`.** The compose file now pins mosquitto, ring-mqtt and go2rtc to tested versions instead of following their `latest`.
- **The webapp, the recorder and go2rtc no longer run as root.** They run as UID/GID 1000. On first start the webapp and recorder hand their existing files in `data/` and `config/go2rtc.yaml` over to that user, so nothing needs to be done by hand. A large recordings folder can make this first start take a little longer.
- **Behind a reverse proxy** that rewrites the `Host` header without setting `X-Forwarded-Host`, set `ALLOWED_ORIGINS` to the address you open Ring Off with. Otherwise live video, events and saving settings are refused. Set `FORWARDED_ALLOW_IPS` to the proxy's IP so failed logins are counted per visitor.
- **After changing the Home Assistant URL**, enter the access token again. The saved token is no longer sent to a different URL.
- **A camera switched off under Settings → Cameras is now off everywhere.** Before, it was only hidden from the dashboard; its events were still logged, pushed and recorded. Switch it back on if you relied on that.
- **Recorded clips now contain sound.** They were silent before. Check whether you may record audio where your cameras are; there is no switch for it yet.

### Security
- Camera IDs are validated. A crafted ID could write an `exec:` source into `go2rtc.yaml` and run commands in the go2rtc container.
- The Home Assistant token is dropped when the URL changes without a new token.
- WebSockets and state-changing requests from other websites are refused (cross-site WebSocket hijacking, CSRF).
- Notification and Home Assistant URLs can no longer point at the stack's own services, localhost or link-local addresses, and their error responses are no longer echoed.
- A browser that has logged in before keeps a device cookie and cannot be locked out by someone else's failed logins.
- Security headers: Content-Security-Policy, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`.
- Python dependencies are installed from hashed lock files, base images and GitHub Actions are pinned, and Dependabot proposes updates.
- MQTT messages with a malformed device ID are ignored, and the recorder no longer creates folders from them.
- Error responses no longer contain internal details (Ring sign-in, go2rtc proxy).
- At most `MAX_MJPEG_STREAMS` (default 4) MJPEG fallback streams run at once.
- An unfinished Ring two-step sign-in no longer keeps the Ring password in memory past its 5-minute limit.

### Fixed
- Passwords longer than 72 bytes returned HTTP 500. They now get a clear error message.
- Changing the password logged out the browser that changed it and left the dashboard empty. It now stays logged in, other browsers are logged out, and their open live connections are closed.
- **Log out** button in the settings.
- An event could be lost when a browser connected or disconnected while it was being sent.
- Saving cameras, loading the camera list and signing in to Ring no longer block the whole app while go2rtc or Docker is slow to answer.
- When go2rtc cannot be reached, the dashboard says so instead of "No cameras found — is ring-mqtt running?". Failed clip deletions show an error instead of being ignored.
- Push notifications and device alerts name the camera instead of showing its ID.
- The recorder and the webapp now pick the same RTSP credentials when ring-mqtt's config has only a user or only a password.
- Recorded clips had no sound. ffmpeg copied ring-mqtt's audio track into the file but wrote none of its packets. The recorder now encodes the audio and still copies the video.
- CI runs ruff.

## [1.4.2] - 2026-11-16

### Upgrading

Nothing to do: no configuration, ports or data change. If a camera regularly needs more than a minute to wake up, raise the new `STREAM_WAKE_TIMEOUT` (seconds, default 60) for the webapp and the recorder in `docker-compose.override.yml`.

This release fixes the known issue from 1.4.0 and 1.4.1, battery cameras that wake slowly and never streamed.

### Fixed
- **Slow-waking battery cameras never streamed** — go2rtc waits a fixed 5 seconds for ring-mqtt to answer an RTSP request, and its `#timeout=` option does not change that, but ring-mqtt answers only once the camera sends video: over 20 seconds for a battery doorbell that has to wake up. go2rtc gave up, ring-mqtt stopped the half-started stream, and every retry started over. The webapp now wakes the camera itself first, holding an RTSP session on ring-mqtt for up to `STREAM_WAKE_TIMEOUT` (60 s), and only then connects the player to go2rtc. The session lasts as long as someone watches and closes with the viewer — or with the webapp, so a crash cannot leave a camera streaming. If the viewer leaves while the camera wakes, waking is cancelled.
- **Recordings and the MJPEG fallback failed for the same cameras** — ffmpeg's socket timeout (15 s for the recorder, 30 s for MJPEG) also limited the wait for the stream to start. Both now use `STREAM_WAKE_TIMEOUT`.
- **The player stayed black while a camera woke up** — with no feedback for up to half a minute, a waking battery doorbell looked broken. The player now shows a spinner, then *Waking up the camera…* after 3 seconds, and after 75 seconds without a picture *The camera did not respond* with a **Try again** button. This works for WebRTC, MSE and the MJPEG fallback.
- **Webapp log messages appeared late or not at all** — Python buffered `print()` output in the container. The image now sets `PYTHONUNBUFFERED=1`.

## [1.4.1] - 2026-11-15

### Upgrading

**Reload the dashboard once after updating.** Earlier versions served `index.html` without cache headers, so a browser may still show the 1.4.0 interface until it is reloaded. From this version on, updates show up without that step.

Nothing else changes: no configuration, ports or data are affected.

### Fixed
- **Events, recordings and the HA panel were unreachable on phones** — the sidebar is hidden below 1024 px and nothing replaced it. Phones and narrow windows now get a bottom navigation bar that opens each panel full-screen. The layout also uses the dynamic viewport height, so mobile browser toolbars no longer cut off the bottom of the page, and toasts sit above the navigation bar.
- **Recordings could be deleted unseen on touch screens** — the play and delete buttons only appeared on hover, but stayed tappable while invisible. They are now always shown on touch devices and narrow screens, tapping a recording plays it, and deleting asks for confirmation.
- **Browsers kept showing the old UI after an update** — `index.html` was served without `Cache-Control`, so browsers cached it heuristically and loaded the previous bundle (or a blank page once it was gone). It is now revalidated on every load; hashed assets are cached permanently. After updating to this version, reload the page once.
- **Camera tiles became small in 1.4.0** — the grid switched to fixed three and four columns by window width, ignoring the sidebar, so two cameras showed as 256 px tiles next to empty space. Columns now follow the available space and the number of cameras: two cameras share the row (about 530 px each at 1440 px, 770 px at 1920 px), four still fit side by side on a wide screen, and each camera keeps its own aspect ratio.

### Changed
- **Documentation brought up to date with 1.4** — the architecture diagram now shows the real data flows (WebRTC media straight from the browser to go2rtc on 8555, the MJPEG fallback pulling RTSP from ring-mqtt, only 8080 and 8555 published). Removed steps that no longer work: opening go2rtc on `:1984`, `curl` in the webapp image, a `ring_token` field in `config.json`, and a broker patch that could empty `config.json`. Local changes, optional services and the ring-mqtt fallback UI are documented via `docker-compose.override.yml`, and the image tags are current.
- **Ring Video Doorbell (2nd Gen)** added to the compatible hardware list, reported working by a user.

### Known issues
- **Slow-waking battery cameras may not stream** — unchanged from 1.4.0; see the troubleshooting section of the README.

## [1.4.0] - 2026-11-15

### Upgrading

**Ports 1883, 1984, 8554 and 55123 are no longer published.** Only 8080 and 8555 are. If you point Home Assistant at the bundled broker, or open the go2rtc UI directly, re-add the mapping you need in `docker-compose.override.yml` (see the example file) — and set a Mosquitto password before exposing 1883.

**The Docker socket is no longer mounted.** Nothing needs it: after a Ring sign-in, `config/ring-mqtt-init.sh` restarts ring-mqtt inside its own container once the token appears. Uncomment the mount to get the old behaviour back.

For development against a host-run backend, `docker-compose.dev.yml` republishes the internal ports on `127.0.0.1`:

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d
```

**Logged-in browsers are signed out once** — sessions are held in memory, so the update ends them. Sign in again with the same password.

**Anything that used ports 1883 or 8554 directly loses access** — Home Assistant pointed at the bundled broker, or Frigate/another NVR pulling `rtsp://<host>:8554/…`. Re-publish the port in `docker-compose.override.yml` (see the example file).

**Edited `docker-compose.yml`? Move your changes to `docker-compose.override.yml`** before `git pull`, or the pull stops with a merge error. See *Updating* in the README.

### Security

- **Internal ports are closed** — Mosquitto accepts anonymous connections and ring-mqtt's token UI has no authentication, so publishing them exposed every Ring topic and the RTSP streams to anyone on the network. Both, plus go2rtc's API, are now reachable only over the Docker network.
- **The Docker socket mount is gone** — it granted root-equivalent host access to the container that parses browser input. Its two uses are obsolete: go2rtc is updated over its REST API, and ring-mqtt is restarted from inside its own container when the wizard writes a token.
- **Login throttling** — ten failed attempts per five minutes locks a client out with a 429. Previously the bcrypt hash could be guessed at unlimited speed.
- **Sessions expire** — tokens now carry a 30-day expiry matching the cookie and are pruned as they lapse, instead of living in a set until the process restarted.
- **Changing the password requires the current one**, and doing so invalidates every existing session. A session alone used to be enough, so a borrowed browser could lock the owner out.
- **WebSockets now require a session** — Starlette's `BaseHTTPMiddleware` never sees WebSocket handshakes, so with a password set `/ws/events` (event history, device states) and `/ws/video` (live video) were still open to anyone. Both endpoints now check the session themselves and close with 1008 otherwise.
- **The go2rtc proxy is locked down** — `/proxy/go2rtc/` was outside the protected prefixes and forwarded any GET/POST to go2rtc, exposing its REST API (`/api/config` with the RTSP credentials, `POST /api/streams` to register arbitrary sources) without login. It now requires a session, only serves go2rtc's player scripts (`*.js`) via GET, and no longer forwards the session cookie upstream.
- **The video WebSocket encodes its `src` parameter** before building the upstream go2rtc URL, so `&`/`#` can no longer inject extra parameters.
- **Abandoned 2FA sessions are dropped after five minutes** — they hold the Ring email and password in plaintext in memory, and were previously kept until the process exited.

### Fixed
- **Cards without a cached snapshot logged a 404** — the card requested `/api/snapshot/<id>` for every camera although `/api/cameras` already reports `has_snapshot`; battery cameras in ring-mqtt's `Auto` mode, for example, have none until their first event. It now checks first, like the camera editor. Contributed by raidel-a in #1.
- **Camera tiles forced every feed into 16:9** — square "head-to-toe" doorbells were cropped. Tiles, the expanded view and the recording player now take each camera's real shape from its snapshot and live video (16:9 until known), and the grid shows up to four cameras per row on wide screens. Based on an idea and the grid change by wvbigdave in #3.
- **The NAS instructions only moved the recorder's folder**, so clips were saved to the NAS but the Recordings panel stayed empty. Both services must mount it; `docker-compose.override.yml.example` shows how.
- **Recordings stalled after the first frame in the browser** — clips were muxed with the MP4 index (`moov`) at the end of the file, behind all the media data. The recorder now writes them with `-movflags +faststart` (lossless). Clips recorded before this update keep the old layout. Contributed by wvbigdave in #2.
- **WebRTC never connected in the Docker setup** — go2rtc sits on a bridge network and only advertised its container IP and its STUN-discovered public IP with random ports, neither reachable from a browser on the LAN. The player fell back to MSE, which macOS hardware decoding rejects for Ring's H.264 after about a second: the stream "played briefly, then errored". The video proxy now adds ICE candidates for the published port 8555 on the host the browser used to open Ring Off (resolved server-side, `X-Forwarded-Host` respected). `WEBRTC_CANDIDATE_HOST` overrides it, e.g. behind a reverse proxy on another machine.
- **Closing a stream left the Ring livestream running** — the video proxy waited for both directions to finish, but once WebRTC is up go2rtc sends nothing more over the signaling socket, so the upstream session never closed. Either side ending now ends both.
- **The MJPEG fallback also kept it running** — the player rendered the MJPEG `<img>` while `video-rtc.js` was still loading, and Chrome keeps such a stream downloading after the image leaves the page, so its backend ffmpeg held the doorbell's livestream open after **Stop**. The player now waits for the script, and an MJPEG image aborts its request when removed. The livestream now ends about eight seconds after Stop.
- **Fresh installs hung on "Waiting for the first device…" forever** — ring-mqtt started without a token never re-reads its state file (its 60-second retry only covers a token that existed and failed), and since the Docker socket is gone nothing restarted it after the wizard saved the token. `config/ring-mqtt-init.sh` now watches for the token and restarts ring-mqtt via s6 within about three seconds.
- **The setup wizard's first step could never pass on a fresh install** — the ring-mqtt check probed the RTSP port, which ring-mqtt only opens after authenticating with Ring, so Continue stayed disabled ahead of the very sign-in step that would open it. The check now also accepts ring-mqtt's web UI port (55123).
- **Two recordings of the same camera at once** — a doorbell press publishes motion and ding together, and the duplicate check only saw a running ffmpeg, not one being started or waiting between retries. A camera is now marked busy for the whole recording job.
- **A non-UTF-8 MQTT payload crashed the recorder** — the exception escaped `loop_forever()`. Payloads are decoded leniently and a failure to start a recording is logged instead.
- **Range requests past the end of a clip returned 500** — they now return `416 Range Not Satisfiable`.
- **Deleting recordings accepted any file** in a camera folder (and the recordings root via `.`). Only `.mp4` clips inside a camera folder can be served or deleted.
- **`settings.json` and `events.json` are written atomically** — the recorder reads settings from another container on every event, and a read during a plain write fell back to defaults. A corrupt `settings.json` also no longer stops the webapp from starting.
- **Failed recordings were reported as saved** — the recorder never checked ffmpeg's exit code, so a refused RTSP connection or a stream that dropped instantly still logged `saved <clip>.mp4`, sometimes leaving a zero-byte file behind. Exit codes and the resulting file size are now both checked, the last line of ffmpeg's stderr is reported, and empty files are removed.
- **A failed recording was never retried** — Ring's livestream usually is not up the moment an event fires, so the one attempt could miss the event entirely. Three attempts are made, four seconds apart. A hung ffmpeg is also killed now: `-t` does not help when the input never opens.
- **Clip filenames used the container clock** — that is UTC unless told otherwise, so names disagreed with the timestamps shown in the UI. `TZ` is passed to the webapp and recorder (`TZ=Europe/Berlin docker compose up -d`, or set it in the compose file).
- **The event feed and camera thumbnails were wiped by every restart** — both lived only in memory, so updating the containers emptied the sidebar and left `/api/snapshot/<id>` returning 404 until ring-mqtt happened to republish. Events are stored in `data/webapp/events.json` and the latest JPEG per camera under `data/webapp/snapshots/`, and both are restored on start. Switching a camera off now also clears its stored state.
- **The Ring API was told the wrong version** — the User-Agent was the literal `ring-off/1.1` and had not moved since. It, the dashboard footer and the image now all come from one place: the frontend's `package.json`, copied into the backend image at build time and read from the checkout otherwise. Bumping a release means editing one number.
- **Home Assistant entities were filtered by a hardcoded German word** — the match list was `ring`, `doorbell` and `haustür`, the last taken from the author's own setup, where it matched nothing for anyone else and could not be changed. The terms are now a comma-separated setting (**Settings → Home Assistant → Entity Filter**), defaulting to `ring, doorbell`, matched against both entity ids and friendly names.
- **Ring sign-in no longer depends on a private attribute** — the refresh token was read from `auth._token`, an internal of python-ring-doorbell, while the constructor's token-updater callback was passed a no-op lambda. A routine dependency bump could have broken login silently. The callback now captures the token, with the old path kept as a fallback for older releases.

### Changed
- **Settings are cached** until `settings.json` changes on disk. The auth middleware read and parsed it on every single HTTP request — including every MJPEG frame — and the MQTT handler did the same per message. Hand-editing the file still works, via an mtime check.

### Known issues
- **Slow-waking battery cameras may not stream** — some battery doorbells take 20 seconds or more to deliver the first frame after a livestream is requested, while go2rtc gives up on the RTSP connection after a few seconds, so the player stays black. Cameras that wake faster are unaffected. This also affected 1.3.0.

## [1.3.0] - 2026-08-05

### Upgrading

**Update `docker-compose.yml` — new images alone are not enough.** Three changes live there, and skipping them leaves live video broken:

- go2rtc now mounts the `config` **directory** (`./config:/config:ro`) instead of the single `go2rtc.yaml` file, so a missing file no longer makes Docker create a directory in its place
- port 8555 is published as **both TCP and UDP** for WebRTC; only TCP was mapped before
- `RTSP_USER` / `RTSP_PASS` are gone from the service environments

```bash
git pull && docker compose up -d
```

**Delete `rtsp: listen: ':8555'` from `config/go2rtc.yaml` if it is there.** That line came from the old example, collides with go2rtc's WebRTC port and stops the WebRTC TCP listener from binding. Existing files are not rewritten automatically. Confirm with `docker compose logs go2rtc`, which should show both a `[webrtc] listen tcp` and a `[webrtc] listen udp` line.

`.env` is no longer read and can be deleted. Stream URLs holding `${RTSP_USER}` placeholders are repaired on start, and installs that already work skip the new setup wizard.

### Added
- **Guided setup wizard** — first run is now a walkthrough at `:8080` instead of a README checklist across two ports. It checks the services it depends on (naming the fix for each failure, and treating go2rtc and the recordings folder as optional), takes the Ring sign-in including 2FA, shows devices arriving over MQTT live, and lets each camera be named and switched on or off. Installs that were already working are adopted on startup so upgrading users are not sent back through onboarding; "Run setup again" in Settings replaces the old "Re-authenticate with Ring" button, which was wired to a flag nothing read and did nothing when clicked.
- **Camera names** — cameras can be given a real name instead of the generated `Camera 169F41`, both during setup and afterwards from **Settings → Cameras**, so changing a name never means re-running the wizard. The name is stored separately from the go2rtc stream id, so non-ASCII names survive: "Haustür" displays as written while the stream is `haustur`. Renaming re-registers the stream through go2rtc's API without a restart and the dashboard updates immediately; a camera switched off stays off rather than being re-added by auto-discovery on the next MQTT message.
- **Test notifications** — a "Send a test notification" button in the wizard and a shared delivery helper that returns the real HTTP status. A wrong ntfy or Gotify URL now says so on screen instead of failing into a log line nobody reads, which previously meant discovering it only when a real event was missed.
- **Test suite and CI gate** — 114 tests covering MQTT topic handling, go2rtc config generation and repair, RTSP URL construction, Ring token storage, settings validation, recordings path traversal and the auth middleware. They need no Docker, broker or Ring account. The build workflow now runs them, plus a frontend typecheck, before any image is published.

### Fixed
- **"Notify on connection lost" never fired** — the MQTT handler matched a six-segment topic ending in `availability`, but ring-mqtt publishes device availability to `${deviceTopic}/status`, which has five segments and ends in `status` (`devices/base-ring-device.js`). The branch was unreachable, so a device going offline produced no alert and `_device_availability` stayed empty. Found by the new test suite on its first run.
- **ring-mqtt crash-looped on every fresh deployment** — ring-mqtt 5.9.3 refuses to start when `/data/config.json` is absent ("No configuration file found… shutting down container"), and nothing in the project ever created it. The container therefore restarted forever, and the token setup UI on `:55123` — the very thing the README sends you to in order to produce that file — never came up. `config/ring-mqtt-init.sh` now writes a complete default config when none exists, using ring-mqtt's own schema.
- **The in-app Ring login never actually authenticated ring-mqtt** — `save_ring_token()` wrote the refresh token to `config.json`, but ring-mqtt reads it from `ring-state.json` (`lib/state.js` → `lib/ring.js`); `config.json` has no `ring_token` field at all. Signing in through the web UI appeared to succeed and flipped `ring_configured` to true, so the dashboard loaded — while ring-mqtt kept reporting "No refresh token was found" and no cameras ever appeared. The token is now written to the state file in ring-mqtt's schema, and `/api/status` reports on that file.
- **A failed 2FA code discarded the login session** — `/api/auth/ring/verify` popped the pending session before using it, so a mistyped verification code (or any error while saving the token) forced the user back to re-entering their email and password. The session is now kept until verification actually succeeds.
- **The `<video-rtc>` element was never registered** — `useVideoRtc` injected go2rtc's `video-rtc.js` as a script tag and then polled `customElements.get('video-rtc')` forever. That file only *exports* the `VideoRTC` class; the `customElements.define()` call lives in go2rtc's separate `video-stream.js`. The element therefore never registered, `rtcReady` never became true, and every camera silently rendered the MJPEG fallback instead — WebRTC never ran at all. The module is now imported and the element registered explicitly.
- **The stream URL was set as an attribute the player ignores** — `VideoRTC` starts its connection from a `set src()` property accessor and defines no `attributeChangedCallback`, but React 18 writes unknown custom-element props as attributes. The setter never ran, `wsURL` stayed undefined, and `onconnect()` returned early on every attempt. `src` is now assigned as a property via a ref.
- **Live video was always a black screen** — the `/ws/video` proxy forwarded the browser→go2rtc direction with `websocket.iter_bytes()`, but go2rtc's signaling protocol is JSON *text* frames. Starlette raises on a text message there, the bare `except` swallowed it, and the browser's WebRTC offer never reached go2rtc, so no stream was ever negotiated. The proxy now forwards whichever frame type actually arrives; verified by driving it with a real signaling exchange and receiving fMP4 media back.
- **go2rtc had no WebRTC TCP listener** — `config/go2rtc.yaml.example` set `rtsp: listen: ':8555'`, which collides with go2rtc's default WebRTC port. The TCP listener therefore failed to bind, leaving only a UDP candidate advertising the container's internal Docker IP, which no browser can reach. go2rtc's RTSP server now stays on its default port (unpublished — nothing needs it) and `:8555` is declared for WebRTC. `docker-compose.yml` publishes it as both TCP and UDP; previously only TCP was mapped, so even a working WebRTC setup could not use UDP.
- **The events WebSocket leaked a connection on every unmount** — the cleanup in `useEvents` cleared the reconnect timer before calling `ws.close()`, but `onclose` runs afterwards and scheduled a fresh 3-second reconnect that nothing cancelled. Each unmount left an orphaned socket reconnecting forever, two per React StrictMode double-mount in development.
- **Live events never reached the browser** — `broadcast()` performed an augmented assignment (`ws_clients -= dead`) on a module-level name, which made `ws_clients` a function local and raised `UnboundLocalError` on the loop above it, on every single call. Because the coroutine was only ever scheduled via `asyncio.run_coroutine_threadsafe()` and the resulting future was never awaited, the exception was swallowed silently. Motion/doorbell toasts and live battery/WiFi updates therefore never arrived — the dashboard only ever showed the snapshot of state sent when the WebSocket connected, so a page reload made it look like it worked. Background coroutines scheduled from the MQTT thread now log their failures instead of discarding them.
- **RTSP credentials came from the wrong place, in a form that could not work** — the webapp and recorder read `livestream_user`/`livestream_pass` from ring-mqtt's `config.json`, but go2rtc received `${RTSP_USER}`/`${RTSP_PASS}` from `.env`, and auto-discovery wrote those placeholders into `go2rtc.yaml`. The documented values (Ring account email and password) were never the credentials ring-mqtt's RTSP server expects — and an email address in the userinfo puts a second `@` in the URL, making it unparseable for both ffmpeg and go2rtc. All stream URLs are now built from ring-mqtt's own credentials with percent-encoding, omitting authentication entirely when ring-mqtt has none configured. Existing `go2rtc.yaml` entries, including ones still holding `${RTSP_USER}` placeholders, are repaired automatically on start and whenever the dashboard loads.
- **MJPEG fallback returned 404 whenever it was actually needed** — `/stream/{name}` resolved the device id only from go2rtc's `producers` list, which is empty unless the stream is already being viewed (go2rtc opens RTSP connections lazily). This is the same root cause fixed for `/api/cameras` in 1.2.2, which was never applied here. Both paths now share one `go2rtc.yaml` lookup, with producers kept as a fallback.
- **The backend could not start outside Docker** — `main.py` mounted `static/` unconditionally, a directory that only exists in the built image. Running `uvicorn main:app --reload` for backend development (as documented in the README) crashed on import, and because the reloader keeps the port bound, the vite dev proxy reported `ECONNREFUSED` rather than anything pointing at the real cause. The mount is now skipped when the directory is absent, and its location is overridable via `STATIC_DIR`.
- **A missing `config/go2rtc.yaml` broke go2rtc confusingly** — the file was bind-mounted individually, so if it had not been copied from the `.example` first, Docker silently created a *directory* in its place. go2rtc now mounts the `config` directory, and the webapp creates `go2rtc.yaml` on first start if it is absent.

### Added
- **`GO2RTC_RTSP_HOST`** — how go2rtc reaches ring-mqtt's RTSP server, separate from `RTSP_HOST`, which is how the webapp reaches it for its own MJPEG transcoding. They are identical in Docker (`ring-mqtt`) and differ only when the backend runs on the host for development, where writing `localhost` into `go2rtc.yaml` would point go2rtc at itself and produce a black screen. Existing entries naming either host are corrected automatically.
- **`webapp/dev.sh`** — runs the backend against the repository's own `config/` and `data/` directories instead of the container paths compiled into `main.py`, so the documented hot-reload workflow works without hand-exporting six environment variables.

### Changed
- **New cameras no longer restart go2rtc** — auto-discovery registers the stream through go2rtc's REST API, so adding a camera no longer drops everyone currently watching one. A container restart remains as a fallback if the API call fails.
- **`.env` is gone** — it only ever held `RTSP_USER`/`RTSP_PASS`, which are now sourced from ring-mqtt. `.env.example` has been removed and the Quick Start is two steps shorter: there are no config files to copy before the first `docker compose up`. Both variables are still honoured as an explicit fallback for hand-configured RTSP authentication.
- `config/go2rtc.yaml.example` ships with an empty `streams:` map — the previous placeholder entry produced a permanently broken camera card on every fresh install.

## [1.2.5] - 2026-04-03

### Fixed
- **go2rtc health check failing** — the health check used `wget`, which is not available in the `alexxit/go2rtc` image. Replaced with `nc -z 127.0.0.1 1984` (netcat TCP check) which works in the Alpine-based image.

### Documentation
- **Initial Ring authentication documented** — Quick Start now has an explicit step 4 to authenticate ring-mqtt via its web UI at `:55123` before opening the Ring Off dashboard at `:8080`. Added a dedicated troubleshooting entry for the "no refresh token" case with the correct port.
- **RTSP credentials must be set before starting** — Quick Start step 2 now explicitly instructs users to fill in `RTSP_USER` / `RTSP_PASS` in `.env` with their Ring account email and password. Previously the step said "you can leave it empty for now", which caused streams to fail silently. The `.env.example` comment has been corrected to match.

## [1.2.4] - 2026-04-03

### Fixed
- **Auto-discovery never ran on startup** — camera discovery was only triggered inside the `motion`/`ding` MQTT event handler, meaning cameras were never added to `go2rtc.yaml` until a motion or doorbell event fired. ring-mqtt publishes `info/state` for every camera immediately when it connects to the broker; auto-discovery now also runs there (cameras only, not chimes), so streams are configured as soon as ring-mqtt starts.

## [1.2.3] - 2026-04-03

### Added
- **Docker Compose profiles** — `go2rtc` and `recorder` are now optional. Use `--profile streaming` for live video, `--profile recording` for clip saving, or `--profile full` for everything. A plain `docker compose up` starts only the core stack (mosquitto, ring-mqtt, webapp).
- **Health checks** — mosquitto now has a proper health check (`mosquitto_sub` on `$SYS/#`); go2rtc checks its REST API endpoint. `ring-mqtt` and downstream services wait for `service_healthy` before starting, eliminating the startup race condition where ring-mqtt tried to connect before mosquitto was ready.

### Fixed
- **"Using an Existing MQTT Broker" documentation was incorrect** — the section told users to set `MQTTHOST`/`MQTTPORT` environment variables on ring-mqtt, but ring-mqtt's Docker mode ignores these variables entirely. Corrected to show how to set `mqtt_url` directly in `data/ring-mqtt/config.json`, including examples for authenticated and TLS brokers.

## [1.2.2] - 2026-04-03

### Fixed
- **Battery and WiFi info never showing on camera cards** — `/api/cameras` was extracting `device_id` from go2rtc's active `producers` list, which is only populated while a stream is actively being viewed (go2rtc uses lazy RTSP connections). On a freshly loaded dashboard with no active stream, `producers` was always empty, `device_id` was `null` for every camera, and `cameraDeviceState()` returned `undefined` — so battery level, WiFi signal, and signal strength were never rendered. Fixed by parsing `go2rtc.yaml` directly to extract device IDs, with active producers kept as a fallback.

## [1.2.1] - 2026-04-03

### Fixed
- **ring-mqtt MQTT broker connection failure on fresh deployments** — ring-mqtt's first-run token setup (port 55123) writes a minimal `config.json` containing only `ring_token`, omitting `mqtt_url` and other required fields. This caused an `Invalid URL` error in ring-mqtt's `Config.init` and prevented it from ever connecting to the Mosquitto broker. A startup wrapper script (`config/ring-mqtt-init.sh`) now patches `config.json` with the correct defaults before ring-mqtt starts, without affecting any existing values.
- **Mosquitto log file error on startup** — removed `log_dest file` directive from `mosquitto.conf`; Docker captures stdout already, so the log volume mount is no longer needed.

## [1.2.0] - 2026-03-18

### Added
- **Low battery notifications** — push alert when a device battery drops below a configurable threshold (default 20%); alert resets automatically once the battery recovers
- **Connection lost notifications** — push alert when a device goes offline (via ring-mqtt availability topic); re-fires only after the device reconnects and drops again
- Both alerts use the existing ntfy.sh / Gotify notification URL and are individually toggleable in Settings

## [1.1.0] - 2026-03-16

### Added
- **Snapshot preview** — MJPEG placeholder thumbnail shown on camera card before stream starts (sourced from ring-mqtt MQTT binary JPEG topic `ring/.../snapshot/image`)
- **Person detection** — motion events with a detected person show a distinct "person" badge and icon in the event feed and toast notifications (from `motion/attributes` MQTT topic)
- **Clip retention policy** — configurable auto-delete of old recordings (default 30 days); hourly background cleanup in the recorder container; set to 0 to keep indefinitely
- **Recordings browser** — new "Recordings" tab in sidebar; lists all clips with camera name, timestamp, and size; click to play inline; delete clips directly from the UI
- **Auto-discovery of cameras** — webapp watches for new device IDs in MQTT topics; automatically appends them to `config/go2rtc.yaml` and restarts go2rtc (no manual config required for new cameras)
- **Push notifications** — send motion/ding alerts via ntfy.sh or Gotify; configure URL and per-event-type toggles in Settings
- **App-level password protection** — optional bcrypt password stored in settings; session cookie auth; login screen shown before Ring credentials; manage via Settings panel
- **WebRTC streaming** — camera streams now use go2rtc's `video-rtc.js` WebRTC custom element for low-latency playback; MJPEG fallback button retained for compatibility
- **Range request support** — recording playback supports HTTP Range headers for video scrubbing
- **`/api/snapshot/{device_id}`** — serve latest JPEG snapshot from MQTT memory
- **`/api/recordings`** — list all recorded clips
- **`GET /recordings/files/{device_id}/{filename}`** — serve video files with Range support
- **`DELETE /api/recordings/{device_id}/{filename}`** — delete individual clips
- **`/api/app/status`**, **`/api/app/login`**, **`/api/app/logout`**, **`/api/app/set-password`** — app auth endpoints
- `pyyaml` and `bcrypt` added to webapp dependencies

### Changed
- `docker-compose.yml`: webapp now mounts `./config` (writable, for auto-discovery) and `./data/videos` (recordings browser); added `GO2RTC_CONFIG`, `GO2RTC_CONTAINER`, `VIDEO_PATH` env vars
- Settings panel expanded with retention, notifications, and app password sections
- Sidebar replaced single Events panel with a tabbed Events / Recordings / HA layout
- Event objects now include `person_detected: bool`
- `/api/cameras` response includes `has_snapshot` field
- Version bumped to 1.1.0

## [1.0.0] - 2026-03-16

### Added
- **Live camera streaming** via MJPEG over ffmpeg — works with a plain `<img>` tag, no plugin required
- **Motion & ding event detection** via MQTT subscription to ring-mqtt topics
- **Local video recording** on motion/ding events using ffmpeg (configurable duration, per-event-type toggle)
- **Device status panel** — battery level and WiFi signal strength for cameras; WiFi signal for chimes
- **Chime device listing** — all Ring Chime devices shown with firmware and network info
- **Real-time WebSocket feed** — events and device state pushed to all connected browsers instantly
- **Ring OAuth login** built into the web UI with 2FA support — no config file editing required
- **Settings panel** — toggle motion/ding recording, set clip duration, configure Home Assistant
- **Home Assistant integration** — browse and display Ring-related HA entities from the web UI
- **go2rtc proxy** — HTTP and WebSocket proxy endpoints for the go2rtc RTSP relay
- **Multi-service Docker Compose stack**: mosquitto, ring-mqtt, go2rtc, webapp, recorder
- **Multi-stage Docker build** — Node 20 builds React frontend, Python 3.11 serves it
- **Multi-platform Docker images** (linux/amd64, linux/arm64) via GitHub Actions
