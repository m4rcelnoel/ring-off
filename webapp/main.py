"""
Ring Off — Web App Backend
FastAPI server providing:
- Ring OAuth authentication (with 2FA)
- Real-time event WebSocket
- go2rtc HTTP + WebSocket proxy (camera streams)
- Home Assistant REST API proxy
- Settings persistence
- Snapshot preview (MQTT binary JPEG)
- Person detection (motion/attributes)
- Recordings browser API
- Auto-discovery of Ring cameras → go2rtc config
- Push notifications (ntfy.sh / Gotify / Pushover)
- App-level authentication (password + session cookie)
"""

import asyncio
import base64
import hashlib
import ipaddress
import json
import os
import socket
import time
import unicodedata
import re
import secrets
import threading
import uuid
import weakref
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import bcrypt
import yaml
import docker
import httpx
import websockets as ws_lib
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import paho.mqtt.client as mqtt
from ring_doorbell import Auth, AuthenticationError, Requires2FAError
from starlette.middleware.base import BaseHTTPMiddleware

from i18n import FALLBACK, LANGUAGES, ApiError, Message, payload, translate

# ── Config ────────────────────────────────────────────────────────────────────

RING_MQTT_CONFIG  = Path(os.getenv("RING_MQTT_CONFIG",  "/ring-mqtt-data/config.json"))
# ring-mqtt keeps the Ring refresh token in its state file, not in config.json.
RING_MQTT_STATE   = Path(os.getenv("RING_MQTT_STATE",
                                   str(RING_MQTT_CONFIG.parent / "ring-state.json")))
SETTINGS_FILE     = Path(os.getenv("SETTINGS_FILE",     "/app/data/settings.json"))
GO2RTC_URL        = os.getenv("GO2RTC_URL",             "http://go2rtc:1984")
GO2RTC_WS         = os.getenv("GO2RTC_WS_URL",          "ws://go2rtc:1984")
GO2RTC_CONFIG     = Path(os.getenv("GO2RTC_CONFIG",     "/config/go2rtc.yaml"))
GO2RTC_CONTAINER  = os.getenv("GO2RTC_CONTAINER",       "ring-go2rtc")
MQTT_HOST         = os.getenv("MQTT_HOST",              "mosquitto")
MQTT_PORT         = int(os.getenv("MQTT_PORT",          "1883"))
MQTT_USER         = os.getenv("MQTT_USER",              "")
MQTT_PASSWORD     = os.getenv("MQTT_PASSWORD",          "")
RING_CONTAINER    = os.getenv("RING_CONTAINER",         "ring-mqtt")
RTSP_HOST         = os.getenv("RTSP_HOST",              "ring-mqtt")
RTSP_PORT         = os.getenv("RTSP_PORT",              "8554")
# ring-mqtt's own web UI. Unlike RTSP it is up before a Ring token exists, which
# is exactly the state the setup wizard runs in.
RING_MQTT_UI_PORT = os.getenv("RING_MQTT_UI_PORT",      "55123")
# How go2rtc reaches ring-mqtt's RTSP server. go2rtc always runs in Docker, so
# this stays a service name even when the backend itself runs on the host for
# development and needs RTSP_HOST=localhost for its own ffmpeg pulls.
GO2RTC_RTSP_HOST  = os.getenv("GO2RTC_RTSP_HOST",       "ring-mqtt")
# ring-mqtt's internal RTSP server runs without authentication unless
# livestream_user/livestream_pass are set in its own config.json. These env vars
# are only a fallback for hand-configured setups — see _rtsp_credentials().
RTSP_USER         = os.getenv("RTSP_USER",              "")
RTSP_PASS         = os.getenv("RTSP_PASS",              "")
VIDEO_PATH        = Path(os.getenv("VIDEO_PATH",        "/videos"))
# go2rtc's WebRTC media port as published on the Docker host (docker-compose.yml).
WEBRTC_PORT       = int(os.getenv("WEBRTC_PORT",        "8555"))
# Address browsers use to reach that port. Blank = the host the browser used to
# reach this app, which is the same machine in the standard compose setup. Set
# it when the app sits behind a reverse proxy on another host.
WEBRTC_CANDIDATE_HOST = os.getenv("WEBRTC_CANDIDATE_HOST", "").strip()
# Extra browser origins allowed to open the WebSockets, comma-separated (e.g.
# "https://ring.example.com"). Only needed behind a reverse proxy that rewrites
# the Host header without setting X-Forwarded-Host.
ALLOWED_ORIGINS = {o.strip().rstrip("/").lower()
                   for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()}

# ring-mqtt device ids are short alphanumeric strings. Anything else is refused
# before it reaches go2rtc.yaml or a file path: a newline in an id would inject
# an extra (exec:) stream into go2rtc's config, a "../" would escape a directory.
DEVICE_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
DEVICE_ID_RE      = re.compile(DEVICE_ID_PATTERN)


# What a Ring camera's id looks like (its MAC address). Much stricter than the
# check above: it tells Ring streams from others in a shared go2rtc, where a
# Tapo stream may just as well end in "/garden_live".
RING_CAMERA_ID_RE = re.compile(r"[0-9a-f]{12}", re.IGNORECASE)


def valid_device_id(device_id: str) -> bool:
    return bool(DEVICE_ID_RE.fullmatch(device_id or ""))
def _app_version() -> str:
    """One version for the UI, the image and the Ring User-Agent.

    Written into the image from the frontend's package.json at build time; the
    env var is an escape hatch and "dev" covers running straight from a checkout.
    """
    if env := os.getenv("APP_VERSION"):
        return env.strip()
    here = Path(__file__).parent
    try:                                    # written into the image at build time
        return (here / "version.txt").read_text().strip() or "dev"
    except OSError:
        pass
    try:                                    # running from a checkout
        return json.loads((here / "frontend" / "package.json").read_text())["version"]
    except Exception:
        return "dev"


APP_VERSION       = _app_version()
USER_AGENT        = f"ring-off/{APP_VERSION}"

# ── In-memory state ───────────────────────────────────────────────────────────

events: list[dict]         = []
pending_auth: dict         = {}   # session_id → {auth, email, password}
ws_clients: set[WebSocket] = set()
device_states: dict        = {}   # device_id → device info
_device_seen: dict[str, float] = {}  # device_id → last report (unix seconds)
snapshots: dict[str, bytes]= {}   # device_id → latest JPEG bytes
motion_attrs: dict         = {}   # device_id → latest motion/attributes payload
app_sessions: dict[str, float] = {}  # session token → expiry (unix seconds)
_login_attempts: dict[str, list[float]] = {}  # "ip:…"/"device:…" → recent failure times
_ws_sessions: dict[WebSocket, str] = {}  # open WebSocket → session token it opened with
_loop: asyncio.AbstractEventLoop | None = None
_low_battery_notified: set[str] = set()  # device_ids already alerted for low battery
_device_availability: dict[str, str] = {}  # device_id → "online"/"offline"
_mqtt_connected: bool = False
_mqtt_refused: str = ""        # why the broker rejected us, "" if it did not

# ── Persistence helpers ───────────────────────────────────────────────────────

SETTINGS_DEFAULTS: dict = {
    "ha_url":                    "",
    "ha_token":                  "",
    "record_motion":             True,
    "record_ding":               True,
    "record_audio":              True,
    "record_duration":           60,
    "retention_days":            30,
    "notify_url":                "",
    "notify_language":           "",   # blank = never chosen, sent in English
    "notify_on_motion":          True,
    "notify_on_ding":            True,
    "notify_on_low_battery":     True,
    "low_battery_threshold":     20,
    "notify_on_connection_lost": True,
    "app_password_hash":         "",
    "setup_complete":            False,
    "ha_entity_filter":          "",   # comma-separated match terms, blank = ring,doorbell
    "camera_names":              {},   # device_id → friendly name
    "disabled_cameras":          [],   # device_ids the user switched off
    "show_other_cameras":        True, # go2rtc streams that are not from Ring
}


def camera_disabled(device_id: str, settings: dict | None = None) -> bool:
    """A camera switched off in setup or settings is off everywhere: no stream,
    no events, no push, no recording (the recorder checks the same list)."""
    settings = settings if settings is not None else load_settings()
    return device_id in set(settings.get("disabled_cameras") or [])


def device_label(device_id: str, settings: dict | None = None, kind: str = "camera") -> str:
    """The name the user gave a device, for messages people read."""
    settings = settings if settings is not None else load_settings()
    name = (settings.get("camera_names") or {}).get(device_id)
    unnamed = "push.unnamed_chime" if kind == "chime" else "push.unnamed_camera"
    return name or translate(notify_language(settings), unnamed, id=device_id)


def notify_language(settings: dict) -> str:
    """Language of push messages. The server sends them, and it cannot know what
    the recipient's phone speaks, so this is a setting of its own."""
    language = settings.get("notify_language") or FALLBACK
    return language if language in LANGUAGES else FALLBACK


_settings_cache: dict | None = None
_settings_mtime: float | None = None
_settings_lock = threading.Lock()


def load_settings() -> dict:
    """Settings, cached until the file changes on disk.

    This is read on every HTTP request by the auth middleware and on every MQTT
    message, so the naive re-read was a synchronous file read and JSON parse per
    MJPEG frame request. The mtime check keeps an external edit of settings.json
    working.
    """
    global _settings_cache, _settings_mtime
    try:
        mtime = SETTINGS_FILE.stat().st_mtime
    except OSError:
        return dict(SETTINGS_DEFAULTS)

    with _settings_lock:
        if _settings_cache is None or mtime != _settings_mtime:
            try:
                stored = json.loads(SETTINGS_FILE.read_text())
            except Exception:
                return dict(SETTINGS_DEFAULTS)
            _settings_cache = {**SETTINGS_DEFAULTS, **stored}
            _settings_mtime = mtime
        # Copy: callers mutate what they get back before saving it again.
        return dict(_settings_cache)


def _atomic_write(path: Path, text: str) -> None:
    """Write via a temp file and rename, so readers never see a partial file.

    The recorder reads settings.json from another container on every event; a
    plain write_text() truncates first, and a read in that window silently fell
    back to defaults (recording re-enabled, retention reset).
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def save_settings(data: dict) -> None:
    global _settings_cache, _settings_mtime
    _atomic_write(SETTINGS_FILE, json.dumps(data, indent=2))
    with _settings_lock:
        _settings_cache = dict(data)
        try:
            _settings_mtime = SETTINGS_FILE.stat().st_mtime
        except OSError:
            _settings_mtime = None


EVENTS_FILE    = Path(os.getenv("EVENTS_FILE", str(SETTINGS_FILE.parent / "events.json")))
SNAPSHOT_DIR   = Path(os.getenv("SNAPSHOT_DIR", str(SETTINGS_FILE.parent / "snapshots")))
DEVICES_FILE   = Path(os.getenv("DEVICES_FILE", str(SETTINGS_FILE.parent / "devices.json")))
MAX_EVENTS     = 200
# A device not reported for this long is not restored: it was probably removed
# from the Ring account. If it still exists, its next report brings it back.
DEVICE_MAX_AGE = 7 * 24 * 3600
# Unchanged reports arrive every few minutes; no need to write each one to disk.
DEVICE_SAVE_INTERVAL = 3600
_snapshot_lock = threading.Lock()
_devices_lock  = threading.Lock()


def load_events() -> None:
    """Restore the event feed from disk.

    Events lived only in memory, so every container update emptied the feed and
    made it look like nothing had ever happened.
    """
    try:
        stored = json.loads(EVENTS_FILE.read_text())
    except Exception:
        return
    if isinstance(stored, list):
        events.clear()
        events.extend(stored[:MAX_EVENTS])
        print(f"Restored {len(events)} events")


def save_events() -> None:
    try:
        _atomic_write(EVENTS_FILE, json.dumps(events[:MAX_EVENTS]))
    except Exception as e:
        print(f"Could not persist events: {e}")


def load_snapshots() -> None:
    """Restore the last JPEG per camera, so thumbnails survive a restart."""
    try:
        for image in SNAPSHOT_DIR.glob("*.jpg"):
            snapshots[image.stem] = image.read_bytes()
    except Exception:
        pass
    if snapshots:
        print(f"Restored {len(snapshots)} snapshots")


def save_snapshot(device_id: str, payload: bytes) -> None:
    with _snapshot_lock:
        try:
            SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
            (SNAPSHOT_DIR / f"{device_id}.jpg").write_bytes(payload)
        except Exception as e:
            print(f"Could not persist snapshot for {device_id}: {e}")


def load_devices() -> None:
    """Restore battery, WiFi and chimes from before the restart.

    ring-mqtt repeats them only every five minutes and the broker does not
    retain them, so until then the dashboard had no chimes at all.
    """
    try:
        stored = json.loads(DEVICES_FILE.read_text())
        entries = [(device_id, entry["state"], float(entry["seen"]))
                   for device_id, entry in stored.items()]
    except Exception:
        return
    settings = load_settings()
    now = time.time()
    for device_id, state, seen in entries:
        if (now - seen > DEVICE_MAX_AGE or not isinstance(state, dict)
                or state.get("type") not in ("camera", "chime")
                or camera_disabled(device_id, settings)):
            continue
        device_states[device_id] = state
        _device_seen[device_id] = seen
    if device_states:
        print(f"Restored {len(device_states)} devices")


def save_devices() -> None:
    with _devices_lock:
        try:
            _atomic_write(DEVICES_FILE, json.dumps({
                device_id: {"seen": _device_seen.get(device_id, 0), "state": state}
                for device_id, state in list(device_states.items())
            }))
        except Exception as e:
            print(f"Could not persist devices: {e}")


def forget_device(device_id: str) -> None:
    """Drop every trace of a device the user has switched off."""
    _device_seen.pop(device_id, None)
    if device_states.pop(device_id, None) is not None:
        save_devices()
    motion_attrs.pop(device_id, None)
    snapshots.pop(device_id, None)
    _device_availability.pop(device_id, None)
    _low_battery_notified.discard(device_id)
    if not valid_device_id(device_id):
        return
    with _snapshot_lock:
        (SNAPSHOT_DIR / f"{device_id}.jpg").unlink(missing_ok=True)


def load_ring_config() -> dict:
    if RING_MQTT_CONFIG.exists():
        return json.loads(RING_MQTT_CONFIG.read_text())
    return {}


def load_ring_state() -> dict:
    if RING_MQTT_STATE.exists():
        try:
            return json.loads(RING_MQTT_STATE.read_text())
        except Exception:
            pass
    return {}


def ring_token_present() -> bool:
    """True once ring-mqtt has a refresh token it will actually use."""
    return bool(load_ring_state().get("ring_token")
                # Fallback for older ring-mqtt versions that read config.json.
                or load_ring_config().get("ring_token"))


def save_ring_token(refresh_token: str) -> None:
    """Persist the Ring refresh token where ring-mqtt actually reads it.

    ring-mqtt loads the token from ring-state.json (lib/state.js → lib/ring.js),
    not from config.json. Writing it to config.json leaves ring-mqtt
    unauthenticated while the dashboard believes setup succeeded — the login
    appears to work and no cameras ever appear.
    """
    state = load_ring_state()
    state["ring_token"] = refresh_token
    # ring-mqtt regenerates these if absent, but writing a complete file keeps
    # its own schema intact.
    state.setdefault("systemId", hashlib.sha256(secrets.token_bytes(32)).hexdigest())
    state.setdefault("devices", {})
    # In Docker this is a bind mount and always exists; outside it may not.
    # Atomic: ring-mqtt (root) may have created the file, and the webapp runs
    # unprivileged; replacing it only needs write access to the directory.
    _atomic_write(RING_MQTT_STATE, json.dumps(state))
    # It may be a different account. ring-mqtt reports what belongs to this one
    # as soon as it restarts with the token.
    device_states.clear()
    _device_seen.clear()
    save_devices()


def restart_ring_mqtt() -> None:
    """Nudge ring-mqtt to pick up a freshly written token.

    Optional: without the Docker socket this fails harmlessly, and
    config/ring-mqtt-init.sh restarts it from inside its container once the token
    appears, so this only makes that a few seconds faster.
    """
    try:
        client = docker.from_env()
        container = client.containers.get(RING_CONTAINER)
        container.restart()
        print("ring-mqtt restarted")
    except Exception as e:
        print(f"Could not restart ring-mqtt ({e}) — it will retry with the new "
              f"token within a few seconds (ring-mqtt-init.sh).")


def restart_go2rtc() -> None:
    try:
        client = docker.from_env()
        container = client.containers.get(GO2RTC_CONTAINER)
        container.restart()
        print("go2rtc restarted")
    except Exception as e:
        print(f"Could not restart go2rtc: {e}")

# ── Background task scheduling ────────────────────────────────────────────────

def _log_task_error(future) -> None:
    try:
        future.result()
    except Exception as e:
        print(f"Background task failed: {e!r}")


def schedule(coro) -> None:
    """Run a coroutine on the main event loop from the MQTT thread.

    Failures are logged instead of vanishing into an unawaited future — an
    exception in here used to silently disable live event delivery entirely.
    """
    if _loop is None:
        coro.close()
        return
    asyncio.run_coroutine_threadsafe(coro, _loop).add_done_callback(_log_task_error)

# ── WebSocket broadcast ───────────────────────────────────────────────────────

async def broadcast(message: dict) -> None:
    await close_revoked_websockets()
    dead: set[WebSocket] = set()
    # Iterate a copy: a client connecting or leaving while send_json awaits
    # would otherwise raise "Set changed size during iteration".
    for ws in list(ws_clients):
        try:
            await ws.send_json(message)
        except Exception:
            dead.add(ws)
    # difference_update, not `-=`: an augmented assignment would rebind
    # ws_clients as a function local and raise UnboundLocalError on the loop above.
    ws_clients.difference_update(dead)

# ── Push notifications ────────────────────────────────────────────────────────

# ── Outbound URL guard (SSRF) ─────────────────────────────────────────────────
#
# notify_url and ha_url are fetched by this backend, which sits inside the
# Docker network. LAN addresses are legitimate (self-hosted ntfy, Gotify, Home
# Assistant), but the stack's own services, loopback and link-local (cloud
# metadata) are not.

_INTERNAL_SERVICE_NAMES = {
    "mosquitto", "ring-mosquitto", "ring-mqtt", "go2rtc", "ring-go2rtc",
    "webapp", "ring-webapp", "recorder", "ring-recorder", "localhost",
}


def _internal_hostnames() -> set[str]:
    names = set(_INTERNAL_SERVICE_NAMES)
    names.update(h for h in (
        MQTT_HOST, RTSP_HOST, GO2RTC_RTSP_HOST, GO2RTC_CONTAINER, RING_CONTAINER,
        urlsplit(GO2RTC_URL).hostname, urlsplit(GO2RTC_WS).hostname,
    ) if h)
    return {n.lower() for n in names}


async def _resolve(host: str) -> set[str]:
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, None)
    except (OSError, UnicodeError):
        return set()
    return {info[4][0] for info in infos}


async def _internal_addresses() -> set[str]:
    """IPs of this container and of the services next to it."""
    hosts = _internal_hostnames() | {socket.gethostname()}
    results = await asyncio.gather(*(_resolve(h) for h in hosts))
    return set().union(*results)


async def outbound_url_error(url: str) -> Message | None:
    """Why the backend must not fetch `url`, or None if it may."""
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return Message("errors.url_scheme")
    host = parts.hostname.lower().rstrip(".")
    if host in _internal_hostnames():
        return Message("errors.url_internal")
    addresses = await _resolve(host)
    internal = await _internal_addresses()
    for addr in addresses:
        ip = ipaddress.ip_address(addr.split("%")[0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if (ip.is_loopback or ip.is_link_local or ip.is_multicast
                or ip.is_unspecified or ip.is_reserved or addr in internal):
            return Message("errors.url_internal")
    return None


def _header_text(text: str) -> str:
    """HTTP headers are ASCII. ntfy decodes RFC 2047, so "Tür" and "Дверь" get
    through; unencoded, httpx refused to send the request at all."""
    if text.isascii():
        return text
    return f"=?UTF-8?B?{base64.b64encode(text.encode()).decode()}?="


async def post_notification(url: str, title: str, body: str) -> tuple[bool, str]:
    """Deliver one notification, reporting what actually happened.

    Gotify is detected by its /message path; anything else is treated as ntfy.
    Returns (ok, detail) so callers can surface a real HTTP status instead of
    failing silently into the log.
    """
    if error := await outbound_url_error(url):
        return False, error
    host = urlsplit(url).hostname or url
    try:
        async with httpx.AsyncClient(timeout=8, follow_redirects=False) as client:
            if "/message" in url:
                resp = await client.post(
                    url, json={"title": title, "message": body, "priority": 5})
            else:
                resp = await client.post(
                    url, headers={"Title": _header_text(title)}, content=body.encode())
    except Exception as e:
        # The exception text would tell a caller whether a port is open.
        print(f"Notification to {host} failed: {e}")
        return False, Message("errors.host_unreachable", host=host)

    if resp.status_code < 300:
        return True, f"HTTP {resp.status_code}"
    # Status only: the response body of an arbitrary server is not ours to echo.
    return False, f"HTTP {resp.status_code}"


async def send_notification(event: dict) -> None:
    """Send push notification for motion/ding events via ntfy.sh / Gotify."""
    settings = load_settings()
    notify_url = settings.get("notify_url", "").strip()
    if not notify_url:
        return
    kind = event.get("kind", "")
    if kind == "motion" and not settings.get("notify_on_motion", True):
        return
    if kind == "ding" and not settings.get("notify_on_ding", True):
        return

    device_id = event.get("device_id", "unknown")
    if camera_disabled(device_id, settings):
        return
    person = event.get("person_detected", False)
    where = device_label(device_id, settings)

    language = notify_language(settings)

    if kind == "motion" and person:
        title = translate(language, "push.person_title")
        body = translate(language, "push.person_body", camera=where)
    elif kind == "motion":
        title = translate(language, "push.motion_title")
        body = translate(language, "push.motion_body", camera=where)
    else:
        title = translate(language, "push.ding_title")
        body = translate(language, "push.ding_body", camera=where)

    ok, detail = await post_notification(notify_url, title, body)
    if not ok:
        print(f"Notification failed: {detail}")


async def send_device_alert(title: str, body: str) -> None:
    """Send a push notification for device-health events (low battery, connection lost)."""
    notify_url = load_settings().get("notify_url", "").strip()
    if not notify_url:
        return
    ok, detail = await post_notification(notify_url, title, body)
    if not ok:
        print(f"Device alert failed: {detail}")

# ── RTSP credentials / URLs ───────────────────────────────────────────────────

def _rtsp_credentials() -> tuple[str, str]:
    """Credentials for ring-mqtt's internal RTSP server.

    ring-mqtt owns these: it stores them as livestream_user/livestream_pass in
    its own config.json, and runs the RTSP server without authentication when
    they are unset. RTSP_USER/RTSP_PASS remain only as a fallback for setups
    that configure ring-mqtt by hand. They are NOT the Ring account login.
    """
    cfg = load_ring_config()
    user   = cfg.get("livestream_user") or RTSP_USER
    passwd = cfg.get("livestream_pass") or RTSP_PASS
    return user, passwd


def rtsp_url(device_id: str, host: str | None = None) -> str:
    """Build the RTSP URL for a device, percent-encoding the credentials.

    `host` defaults to RTSP_HOST (how this process reaches ring-mqtt). Pass
    GO2RTC_RTSP_HOST for URLs written into go2rtc.yaml, which are resolved
    inside the go2rtc container rather than here.

    Encoding matters: an unescaped '@' (as in an email address) or ':' in the
    userinfo produces a URL that ffmpeg and go2rtc cannot parse at all.
    """
    if not valid_device_id(device_id):
        raise ValueError(f"invalid device id: {device_id!r}")
    user, passwd = _rtsp_credentials()
    userinfo = f"{quote(user, safe='')}:{quote(passwd, safe='')}@" if user or passwd else ""
    return f"rtsp://{userinfo}{host or RTSP_HOST}:{RTSP_PORT}/{device_id}_live"

# ── go2rtc config ─────────────────────────────────────────────────────────────

# No `rtsp:` override here on purpose. Setting it to :8555 (as earlier versions
# did) collides with go2rtc's default WebRTC port, so the WebRTC TCP listener
# never binds and browsers are left with only an unreachable container-IP UDP
# candidate — a permanently black player. go2rtc's own defaults are correct.
GO2RTC_DEFAULT_CONFIG = """api:
  listen: ':1984'

webrtc:
  listen: ':8555'

# Cameras are added here automatically as they are discovered via MQTT.
streams:
"""

# Matches a stream entry so the source URL can be rewritten in place, keeping
# the rest of the file (comments, formatting) untouched. Scoped to the hosts we
# generate ourselves, so hand-added streams pointing elsewhere are left alone —
# and so an entry written with the wrong one of the two gets corrected.
def _stream_line_pattern() -> re.Pattern:
    """Built on demand so it always reflects the current host settings."""
    hosts = "|".join(re.escape(h) for h in sorted({GO2RTC_RTSP_HOST, RTSP_HOST}))
    return re.compile(
        r"^(\s+[^\s#:]+:\s*)"                                # 1: "  name: "
        r"(rtsp://(?:[^/@\s]*@)?(?:" + hosts + r")"
        + re.escape(f":{RTSP_PORT}") + r"/"
        r"([^/\s]+)_live)\s*$"                               # 2: url, 3: device_id
    )


def ensure_go2rtc_config() -> None:
    """Create go2rtc.yaml if it is missing so go2rtc has something to read."""
    try:
        # Empty counts as missing: the container entrypoint pre-creates the
        # file so the unprivileged app user may write it.
        if not GO2RTC_CONFIG.exists() or GO2RTC_CONFIG.stat().st_size == 0:
            GO2RTC_CONFIG.parent.mkdir(parents=True, exist_ok=True)
            GO2RTC_CONFIG.write_text(GO2RTC_DEFAULT_CONFIG)
            print(f"Created {GO2RTC_CONFIG}")
    except Exception as e:
        print(f"Could not create {GO2RTC_CONFIG}: {e}")


def go2rtc_streams() -> dict[str, str]:
    """stream name → device_id, parsed from go2rtc.yaml."""
    found: dict[str, str] = {}
    try:
        cfg = yaml.safe_load(GO2RTC_CONFIG.read_text()) or {}
        for name, url in (cfg.get("streams") or {}).items():
            if isinstance(url, str):
                m = re.search(r"/([^/]+)_live", url)
                if m:
                    found[name] = m.group(1)
    except Exception:
        pass
    return found


def _stream_slug(name: str, device_id: str, taken: set[str]) -> str:
    """A go2rtc stream name derived from a friendly name.

    Only ASCII letters, digits and underscores survive, so 'Vordertür' becomes
    'vordertur'. The friendly name itself is kept separately in settings, which
    is what the dashboard displays.
    """
    ascii_name = (unicodedata.normalize("NFKD", name)
                  .encode("ascii", "ignore").decode())
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_name.lower()).strip("_")
    if not slug:
        slug = f"camera_{device_id[-6:]}"
    base, suffix = slug, 2
    while slug in taken:
        slug = f"{base}_{suffix}"
        suffix += 1
    taken.add(slug)
    return slug


def _go2rtc_delete_stream(name: str) -> bool:
    try:
        with httpx.Client(timeout=5) as client:
            resp = client.delete(f"{GO2RTC_URL}/api/streams", params={"src": name})
            return resp.status_code < 300
    except Exception as e:
        print(f"go2rtc API unreachable while removing '{name}': {e}")
    return False


def _go2rtc_put_stream(name: str, src: str) -> bool:
    """Register or update a stream in the running go2rtc via its REST API.

    Avoids a container restart, which would drop every active viewer.
    """
    try:
        with httpx.Client(timeout=5) as client:
            for method in ("PUT", "POST"):
                resp = client.request(
                    method, f"{GO2RTC_URL}/api/streams",
                    params={"name": name, "src": src},
                )
                if resp.status_code < 300:
                    return True
    except Exception as e:
        print(f"go2rtc API unreachable for stream '{name}': {e}")
    return False


_credential_sync_stamp: tuple | None = None


def _credential_inputs_stamp() -> tuple:
    def mtime(path: Path) -> int | None:
        try:
            return path.stat().st_mtime_ns
        except OSError:
            return None
    return (str(RING_MQTT_CONFIG), mtime(RING_MQTT_CONFIG),
            str(GO2RTC_CONFIG), mtime(GO2RTC_CONFIG), RTSP_USER, RTSP_PASS)


def sync_go2rtc_credentials_if_changed() -> None:
    """sync_go2rtc_credentials(), but only when one of its inputs changed.

    /api/cameras used to run the full sync, file reads and possibly go2rtc API
    calls included, on every dashboard load.
    """
    global _credential_sync_stamp
    if _credential_inputs_stamp() == _credential_sync_stamp:
        return
    sync_go2rtc_credentials()
    _credential_sync_stamp = _credential_inputs_stamp()


def sync_go2rtc_credentials() -> None:
    """Rewrite stream URLs in go2rtc.yaml that are out of date.

    ring-mqtt only writes its livestream credentials once it has connected;
    older configs contain ${RTSP_USER}/${RTSP_PASS} placeholders that go2rtc no
    longer receives; and an entry may name the wrong host if it was written by a
    backend running outside Docker. All three are repaired here.
    """
    if not GO2RTC_CONFIG.exists():
        return
    try:
        lines = GO2RTC_CONFIG.read_text().splitlines(keepends=True)
        changed: dict[str, str] = {}
        pattern = _stream_line_pattern()
        for i, line in enumerate(lines):
            m = pattern.match(line.rstrip("\n"))
            if not m:
                continue
            prefix, current, device_id = m.groups()
            if not valid_device_id(device_id):
                continue
            wanted = rtsp_url(device_id, GO2RTC_RTSP_HOST)
            if current != wanted:
                lines[i] = f"{prefix}{wanted}\n"
                changed[prefix.strip().rstrip(":")] = wanted
        if not changed:
            return
        GO2RTC_CONFIG.write_text("".join(lines))
        print(f"Updated RTSP credentials for {len(changed)} stream(s)")
        for name, url in changed.items():
            _go2rtc_put_stream(name, url)
    except Exception as e:
        print(f"Credential sync error: {e}")

def apply_camera_selection(selections: list, show_other_cameras: bool | None = None) -> dict:
    """Write the user's camera choices to go2rtc.yaml and the running go2rtc.

    Only entries for the given devices are touched — comments and hand-written
    streams pointing at other hardware are preserved. Blocking (file I/O and
    go2rtc API calls): call it from a worker thread in async code. The lock
    keeps it from interleaving with auto-discovery on the MQTT thread, which
    edits the same file.
    """
    with _discovery_lock:
        return _apply_camera_selection(selections, show_other_cameras)


def _apply_camera_selection(selections: list, show_other_cameras: bool | None) -> dict:
    ensure_go2rtc_config()
    settings = load_settings()
    names: dict[str, str] = dict(settings.get("camera_names") or {})
    disabled: set[str] = set(settings.get("disabled_cameras") or [])

    lines = GO2RTC_CONFIG.read_text().splitlines(keepends=True)
    pattern = _stream_line_pattern()
    existing: dict[str, int] = {}
    for i, line in enumerate(lines):
        m = pattern.match(line.rstrip("\n"))
        if m:
            existing[m.group(3)] = i

    chosen_ids = {s.device_id for s in selections}
    taken = {n for n, d in go2rtc_streams().items() if d not in chosen_ids}

    drop: set[int] = set()
    appended: list[str] = []
    registered: list[tuple[str, str]] = []
    removed: list[str] = []

    for sel in selections:
        index = existing.get(sel.device_id)

        if not sel.enabled:
            disabled.add(sel.device_id)
            names.pop(sel.device_id, None)
            forget_device(sel.device_id)
            if index is not None:
                drop.add(index)
                match = pattern.match(lines[index].rstrip("\n"))
                if match:
                    removed.append(match.group(1).strip().rstrip(":"))
            continue

        disabled.discard(sel.device_id)
        friendly = sel.name.strip() or f"Camera {sel.device_id[-6:].upper()}"
        names[sel.device_id] = friendly

        slug = _stream_slug(friendly, sel.device_id, taken)
        src = rtsp_url(sel.device_id, GO2RTC_RTSP_HOST)
        entry = f"  {slug}: {src}\n"
        registered.append((slug, src))

        if index is not None:
            previous = pattern.match(lines[index].rstrip("\n"))
            if previous:
                old_name = previous.group(1).strip().rstrip(":")
                if old_name != slug:
                    removed.append(old_name)
            lines[index] = entry
        else:
            appended.append(entry)

    # Rebuild in one pass so removals cannot shift the indices of replacements.
    out = [line for i, line in enumerate(lines) if i not in drop]
    if appended:
        anchor = next((i for i, line in enumerate(out) if line.strip() == "streams:"), None)
        if anchor is None:
            out.append("streams:\n")
            anchor = len(out) - 1
        out[anchor + 1:anchor + 1] = appended

    GO2RTC_CONFIG.write_text("".join(out))

    settings["camera_names"] = names
    settings["disabled_cameras"] = sorted(disabled)
    if show_other_cameras is not None:
        settings["show_other_cameras"] = show_other_cameras
    save_settings(settings)

    _discovered_devices.update(s.device_id for s in selections if s.enabled)
    for name in removed:
        _go2rtc_delete_stream(name)
    for slug, src in registered:
        _go2rtc_put_stream(slug, src)

    return {"enabled": len(registered), "disabled": len(disabled)}

# ── Auto-discovery ────────────────────────────────────────────────────────────

_discovered_devices: set[str] = set()
_discovery_lock = threading.Lock()


def _check_auto_discovery(device_id: str) -> None:
    """Add a stream entry for device_id to go2rtc.yaml if it has none yet."""
    if device_id in _discovered_devices:
        return
    # The id comes from an MQTT topic; never let it shape go2rtc.yaml.
    if not valid_device_id(device_id):
        print(f"Ignoring device with invalid id {device_id!r}")
        return
    # A camera the user switched off must not reappear on the next MQTT message.
    if camera_disabled(device_id):
        return

    with _discovery_lock:
        if device_id in _discovered_devices:
            return

        ensure_go2rtc_config()
        try:
            content = GO2RTC_CONFIG.read_text()

            # Already configured?
            if device_id in content:
                _discovered_devices.add(device_id)
                return

            # Build a safe stream name from last 6 chars of device_id
            stream_name = f"camera_{device_id[-6:]}"
            src = rtsp_url(device_id, GO2RTC_RTSP_HOST)

            # Insert after the 'streams:' key
            lines = content.splitlines(keepends=True)
            idx = next((i for i, line in enumerate(lines) if line.strip() == "streams:"), None)
            if idx is None:
                return
            lines.insert(idx + 1, f"  {stream_name}: {src}\n")
            GO2RTC_CONFIG.write_text("".join(lines))
            _discovered_devices.add(device_id)
            print(f"Auto-discovered device {device_id} → stream '{stream_name}'")

            # Register live so the new camera is streamable immediately. Only
            # fall back to a restart (which interrupts active viewers) if the
            # API call fails.
            if not _go2rtc_put_stream(stream_name, src):
                threading.Thread(target=restart_go2rtc, daemon=True).start()

        except Exception as e:
            print(f"Auto-discovery error for {device_id}: {e}")

# ── MQTT ──────────────────────────────────────────────────────────────────────

def setup_mqtt() -> mqtt.Client:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    if MQTT_USER:
        client.username_pw_set(MQTT_USER, MQTT_PASSWORD or None)

    def on_connect(client, userdata, flags, reason_code, properties):
        global _mqtt_connected, _mqtt_refused
        # Also called when the broker answers but turns us away.
        if reason_code.is_failure:
            _mqtt_connected = False
            _mqtt_refused = str(reason_code)
            print(f"MQTT broker refused the connection ({reason_code}) — "
                  "check MQTT_USER and MQTT_PASSWORD")
            return
        _mqtt_connected = True
        _mqtt_refused = ""
        print(f"MQTT connected (rc={reason_code})")
        client.subscribe("ring/#")

    def on_disconnect(client, userdata, flags, reason_code, properties):
        global _mqtt_connected
        _mqtt_connected = False

    def on_message(client, userdata, msg):
        global _loop
        topic  = msg.topic
        parts  = topic.split("/")

        # ring/<loc>/<type>/<device_id>/…: the id ends up in events, push
        # messages, file names and go2rtc.yaml, so only well-formed ids count.
        if len(parts) >= 4 and not valid_device_id(parts[3]):
            print(f"Ignoring MQTT topic with invalid device id: {topic!r}")
            return

        # ── Snapshot: binary JPEG (do NOT decode to string) ───────────────────
        # ring/<loc>/camera/<device_id>/snapshot/image
        if (len(parts) == 6 and parts[2] == "camera"
                and parts[4] == "snapshot" and parts[5] == "image"):
            device_id = parts[3]
            if camera_disabled(device_id):
                return
            snapshots[device_id] = msg.payload
            save_snapshot(device_id, msg.payload)
            return

        # ── Text-based topics ─────────────────────────────────────────────────
        try:
            payload = msg.payload.decode("utf-8", errors="replace")

            # motion/attributes: {"personDetected": true/false, ...}
            # ring/<loc>/camera/<device_id>/motion/attributes
            if (len(parts) == 6 and parts[2] == "camera"
                    and parts[4] == "motion" and parts[5] == "attributes"):
                try:
                    motion_attrs[parts[3]] = json.loads(payload)
                except Exception:
                    pass
                return

            # motion / ding events  (ring/<loc>/camera/<id>/motion|ding/state ON)
            if (len(parts) == 6 and parts[2] == "camera"
                    and parts[5] == "state" and payload == "ON"):
                kind = parts[4]
                if kind in ("motion", "ding"):
                    device_id = parts[3]
                    if camera_disabled(device_id):
                        return
                    person = (
                        motion_attrs.get(device_id, {}).get("personDetected", False)
                        if kind == "motion" else False
                    )
                    event: dict = {
                        "id":             str(uuid.uuid4()),
                        "device_id":      device_id,
                        "location_id":    parts[1],
                        "kind":           kind,
                        "timestamp":      datetime.now(timezone.utc).isoformat(),
                        "person_detected": person,
                    }
                    events.insert(0, event)
                    del events[MAX_EVENTS:]
                    save_events()
                    schedule(broadcast({"type": "event", "data": event}))
                    schedule(send_notification(event))

                    # Auto-discover new cameras
                    _check_auto_discovery(device_id)

            # Cameras publish info/state on every ring-mqtt startup — use any
            # info topic for auto-discovery, so cameras appear without waiting
            # for a motion event. (This used to run twice for info/state.)
            if (len(parts) == 6 and parts[4] == "info" and parts[2] == "camera"):
                _check_auto_discovery(parts[3])

            # info/state: battery, WiFi, firmware
            # ring/<loc>/<camera|chime>/<device_id>/info/state
            if (len(parts) == 6 and parts[4] == "info" and parts[5] == "state"):
                device_type = parts[2]
                device_id   = parts[3]
                location_id = parts[1]
                if device_type == "camera" and camera_disabled(device_id):
                    return

                try:
                    data = json.loads(payload)
                    before = dict(device_states.get(device_id, {}))
                    state = device_states.setdefault(device_id, {
                        "id": device_id, "type": device_type, "location_id": location_id,
                    })
                    state.update({
                        "battery_level": data.get("batteryLevel"),
                        "firmware":      data.get("firmwareStatus"),
                        "last_update":   data.get("lastUpdate"),
                        "wifi_network":  data.get("wirelessNetwork"),
                        "wifi_signal":   data.get("wirelessSignal"),
                    })
                    now = time.time()
                    if (state != before
                            or now - _device_seen.get(device_id, 0) > DEVICE_SAVE_INTERVAL):
                        _device_seen[device_id] = now
                        save_devices()
                    schedule(broadcast({"type": "device_state",
                                        "device_id": device_id, "data": state}))

                    # Low battery alert
                    battery = data.get("batteryLevel")
                    if battery is not None:
                        cfg = load_settings()
                        threshold = cfg.get("low_battery_threshold", 20)
                        if cfg.get("notify_on_low_battery", True) and battery <= threshold:
                            if device_id not in _low_battery_notified:
                                _low_battery_notified.add(device_id)
                                schedule(send_device_alert(
                                    translate(notify_language(cfg), "push.battery_title"),
                                    translate(notify_language(cfg), "push.battery_body",
                                              level=battery,
                                              device=device_label(device_id, cfg, device_type)),
                                ))
                        elif battery > threshold:
                            _low_battery_notified.discard(device_id)
                except Exception:
                    pass

            # availability: connection lost/restored
            # ring/<loc>/<camera|chime>/<device_id>/status  — five segments, and
            # the segment is "status". ring-mqtt builds it as
            # `${deviceTopic}/status` (devices/base-ring-device.js); matching
            # "availability" over six segments never fired at all.
            if (len(parts) == 5 and parts[4] == "status"):
                device_id   = parts[3]
                cfg         = load_settings()
                if parts[2] == "camera" and camera_disabled(device_id, cfg):
                    return
                status      = payload.strip().lower()
                prev        = _device_availability.get(device_id)
                _device_availability[device_id] = status
                if status == "offline" and prev != "offline":
                    if cfg.get("notify_on_connection_lost", True):
                        schedule(send_device_alert(
                            translate(notify_language(cfg), "push.offline_title"),
                            translate(notify_language(cfg), "push.offline_body",
                                      device=device_label(device_id, cfg, parts[2])),
                        ))

        except Exception as e:
            print(f"MQTT message error: {e}")

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    # connect_async + loop_start: the network thread keeps retrying until the
    # broker answers. A blocking connect() that failed once (broker still
    # starting, DNS not ready) skipped loop_start(), so the webapp never
    # received a single MQTT message until it was restarted.
    client.reconnect_delay_set(min_delay=1, max_delay=30)
    try:
        client.connect_async(MQTT_HOST, MQTT_PORT, 60)
    except Exception as e:
        print(f"MQTT connect failed: {e}")
    client.loop_start()
    return client

# ── Auth middleware ───────────────────────────────────────────────────────────

_UNPROTECTED_PATHS = {"/api/app/status", "/api/app/login", "/api/status",
                      "/api/setup/state"}
_PROTECTED_PREFIXES = ("/api/", "/ws/", "/stream/", "/recordings/", "/proxy/")


def request_is_authorized(cookies) -> bool:
    """Shared by the HTTP middleware and the WebSocket endpoints.

    BaseHTTPMiddleware only ever sees `http` scopes — WebSocket handshakes go
    straight past it — so the WebSocket routes have to check for themselves.
    """
    if not load_settings().get("app_password_hash"):
        return True
    return session_is_valid(cookies.get(SESSION_COOKIE, ""))


def origin_allowed(headers) -> bool:
    """Reject cross-site WebSocket handshakes (CSWSH).

    Browsers send no CORS preflight for WebSockets, so without this any page
    the user opens could read /ws/events from a password-less instance. A
    missing Origin means a non-browser client, which a web page cannot fake.
    """
    origin = (headers.get("origin") or "").strip().rstrip("/").lower()
    if not origin:
        return True
    if origin in ALLOWED_ORIGINS:
        return True
    netloc = urlsplit(origin).netloc
    hosts = {headers.get("host", "").strip().lower()}
    hosts.update(h.strip().lower()
                 for h in headers.get("x-forwarded-host", "").split(","))
    hosts.discard("")
    return bool(netloc) and netloc in hosts


_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def cross_site_request(headers) -> bool:
    """True for a state-changing request another site made the browser send.

    JSON endpoints are already safe (FastAPI rejects bodies without a JSON
    content type, which a plain form cannot set), but bodyless POSTs such as
    /api/setup/reset or /api/app/logout were not. Browsers send Origin on every
    cross-site POST; older ones without it still send Sec-Fetch-Site.
    """
    if headers.get("origin"):
        return not origin_allowed(headers)
    return headers.get("sec-fetch-site", "") == "cross-site"


class AuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        # CSRF: before the session check, so login and logout are covered too.
        if request.method not in _SAFE_METHODS and cross_site_request(request.headers):
            return JSONResponse(ApiError(403, "errors.cross_site").body(), status_code=403)
        if path in _UNPROTECTED_PATHS or request_is_authorized(request.cookies):
            return await call_next(request)

        # Block protected API / streaming paths
        if any(path.startswith(p) for p in _PROTECTED_PREFIXES):
            return JSONResponse(ApiError(401, "errors.not_authenticated").body(), status_code=401)

        # Static files pass through (React app renders the login screen)
        return await call_next(request)

# ── App lifespan ──────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    global _loop
    _loop = asyncio.get_running_loop()
    ensure_go2rtc_config()
    sync_go2rtc_credentials()
    adopt_existing_install()
    load_events()
    load_snapshots()
    load_devices()
    app.state.mqtt = setup_mqtt()
    pruner = asyncio.create_task(prune_pending_auth_forever())
    yield
    pruner.cancel()
    pending_auth.clear()
    app.state.mqtt.loop_stop()


app = FastAPI(lifespan=lifespan)
app.add_middleware(AuthMiddleware)


@app.exception_handler(ApiError)
async def api_error(request: Request, error: ApiError) -> JSONResponse:
    return JSONResponse(error.body(), status_code=error.status_code)


# Video arrives over MSE (blob:) or WebRTC, events over a same-origin
# WebSocket; UI libraries inject <style> tags, hence 'unsafe-inline' for styles.
CONTENT_SECURITY_POLICY = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "media-src 'self' blob:",
    "connect-src 'self' ws: wss:",
    "worker-src 'self' blob:",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])
SECURITY_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Frame-Options":         "DENY",
    "X-Content-Type-Options":  "nosniff",
    "Referrer-Policy":         "same-origin",
}


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    return response

# ── Pydantic models ───────────────────────────────────────────────────────────

class RingLoginRequest(BaseModel):
    email: str
    password: str

class RingVerifyRequest(BaseModel):
    session_id: str
    code: str

class SettingsRequest(BaseModel):
    ha_url: str = ""
    ha_token: str | None = None
    record_motion: bool = True
    record_ding: bool = True
    record_audio: bool | None = None   # None: keep the stored choice
    record_duration: int = 60
    retention_days: int = 30
    notify_url: str = ""
    notify_language: str | None = None   # None: keep the stored choice
    notify_on_motion: bool = True
    notify_on_ding: bool = True
    notify_on_low_battery: bool = True
    low_battery_threshold: int = 20
    notify_on_connection_lost: bool = True
    ha_entity_filter: str = ""

class TestNotificationRequest(BaseModel):
    notify_url: str = ""
    notify_language: str | None = None   # None: the stored choice

class CameraSelection(BaseModel):
    device_id: str = Field(pattern=DEVICE_ID_PATTERN)
    name: str = ""
    enabled: bool = True

class CameraSelectionRequest(BaseModel):
    cameras: list[CameraSelection]
    show_other_cameras: bool | None = None   # None: keep the stored choice

# bcrypt only looks at the first 72 bytes, and bcrypt 5 raises ValueError
# beyond that, which surfaced as an HTTP 500.
BCRYPT_MAX_BYTES = 72


def _check_password_length(*passwords: str) -> None:
    if any(len(p.encode()) > BCRYPT_MAX_BYTES for p in passwords):
        raise ApiError(422, "errors.password_too_long", max=BCRYPT_MAX_BYTES)


class AppLoginRequest(BaseModel):
    password: str

class SetPasswordRequest(BaseModel):
    password: str
    current_password: str = ""

# ── Session and login-attempt bookkeeping ─────────────────────────────────────

SESSION_TTL      = 86400 * 30   # matches the cookie lifetime
LOGIN_WINDOW     = 300          # seconds a failed attempt is remembered
LOGIN_MAX_TRIES  = 10           # failures per window before locking out
PENDING_AUTH_TTL = 300          # a 2FA session holds the password in memory
SESSION_COOKIE   = "ring_session"
# A browser that has logged in before keeps a device cookie. Its failed logins
# are counted separately, so strangers guessing from the same IP (everyone, behind
# a reverse proxy) cannot lock the owner out. It is not a login by itself.
DEVICE_COOKIE    = "ring_device"
DEVICE_TTL       = 86400 * 365
MAX_TRUSTED_DEVICES = 50


def _prune_sessions() -> None:
    now = time.time()
    for token, expiry in list(app_sessions.items()):
        if expiry <= now:
            del app_sessions[token]


def session_is_valid(token: str) -> bool:
    if not token:
        return False
    _prune_sessions()
    return token in app_sessions


def _device_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _trusted_device(token: str) -> str | None:
    """The stored hash for a valid device cookie, else None."""
    if not token:
        return None
    digest = _device_hash(token)
    expiry = (load_settings().get("trusted_devices") or {}).get(digest)
    return digest if expiry and expiry > time.time() else None


def _remember_device(response: Response, token: str | None, *, reset: bool = False) -> None:
    """Issue or refresh the device cookie; `reset` forgets every other device."""
    token = token or secrets.token_urlsafe(32)
    settings = load_settings()
    now = time.time()
    devices = {} if reset else {
        h: exp for h, exp in (settings.get("trusted_devices") or {}).items() if exp > now}
    devices[_device_hash(token)] = now + DEVICE_TTL
    # Keep the most recently used ones.
    settings["trusted_devices"] = dict(
        sorted(devices.items(), key=lambda kv: kv[1])[-MAX_TRUSTED_DEVICES:])
    save_settings(settings)
    response.set_cookie(DEVICE_COOKIE, token, httponly=True, samesite="lax",
                        max_age=DEVICE_TTL)


def _new_session(response: Response) -> str:
    token = secrets.token_urlsafe(32)
    app_sessions[token] = time.time() + SESSION_TTL
    _prune_sessions()
    response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax",
                        max_age=SESSION_TTL)
    return token


async def close_revoked_websockets() -> None:
    """Hang up WebSockets whose session was logged out, replaced or expired.

    Sessions are only checked at the handshake, so without this a revoked
    browser kept receiving events and video until it disconnected itself.
    """
    if not load_settings().get("app_password_hash"):
        return
    for ws, token in list(_ws_sessions.items()):
        if session_is_valid(token):
            continue
        _ws_sessions.pop(ws, None)
        ws_clients.discard(ws)
        try:
            await ws.close(code=1008)
        except Exception:
            pass


def _login_blocked(client: str) -> bool:
    """True once a client has burned through its failures for this window."""
    now = time.time()
    recent = [t for t in _login_attempts.get(client, []) if now - t < LOGIN_WINDOW]
    if recent:
        _login_attempts[client] = recent
    else:
        _login_attempts.pop(client, None)
    return len(recent) >= LOGIN_MAX_TRIES


def _record_login_failure(client: str) -> None:
    now = time.time()
    # Forget clients whose failures have all aged out, so the dict stays small.
    for key, times in list(_login_attempts.items()):
        if all(now - t >= LOGIN_WINDOW for t in times):
            del _login_attempts[key]
    _login_attempts.setdefault(client, []).append(now)


PENDING_AUTH_MAX = 5   # concurrent unfinished 2FA sign-ins; the oldest goes first


def prune_pending_auth() -> None:
    """Drop abandoned 2FA sessions — they hold the Ring password in memory."""
    now = time.time()
    for sid, session in list(pending_auth.items()):
        if now - session.get("created", 0) > PENDING_AUTH_TTL:
            _drop_pending_auth(sid)
    oldest_first = sorted(pending_auth, key=lambda s: pending_auth[s].get("created", 0))
    for sid in oldest_first[:max(0, len(pending_auth) - PENDING_AUTH_MAX)]:
        _drop_pending_auth(sid)


def _drop_pending_auth(sid: str) -> None:
    session = pending_auth.pop(sid, None)
    if session is None:
        return
    session["password"] = None
    auth = session.get("auth")
    if auth is not None:
        schedule(_close_quietly(auth))


async def _close_quietly(auth: Auth) -> None:
    try:
        await auth.async_close()
    except Exception as e:
        print(f"Could not close Ring session: {e!r}")


async def prune_pending_auth_forever(interval: float = 30) -> None:
    """Enforce the TTL even when nobody signs in again.

    Pruning used to happen only on the next login or verify call, so a 2FA
    prompt the user walked away from kept the Ring password until a restart.
    """
    while True:
        await asyncio.sleep(interval)
        prune_pending_auth()

# ── App authentication ────────────────────────────────────────────────────────

@app.get("/api/app/status")
async def app_auth_status(request: Request):
    settings = load_settings()
    has_password = bool(settings.get("app_password_hash"))
    if not has_password:
        return {"auth_required": False, "authenticated": True}
    token = request.cookies.get(SESSION_COOKIE, "")
    return {
        "auth_required": True,
        "authenticated": session_is_valid(token),
    }


@app.post("/api/app/login")
async def app_login(req: AppLoginRequest, request: Request, response: Response):
    settings = load_settings()
    password_hash = settings.get("app_password_hash", "")
    if not password_hash:
        return {"success": True}

    # request.client is the proxy's address behind a reverse proxy unless
    # uvicorn trusts it (FORWARDED_ALLOW_IPS); the device cookie covers that case.
    device_token = request.cookies.get(DEVICE_COOKIE, "")
    device = _trusted_device(device_token)
    if device:
        key = f"device:{device}"
    else:
        key = f"ip:{request.client.host if request.client else 'unknown'}"
    if _login_blocked(key):
        raise ApiError(429, "errors.too_many_attempts")

    _check_password_length(req.password)
    if not bcrypt.checkpw(req.password.encode(), password_hash.encode()):
        _record_login_failure(key)
        raise ApiError(401, "errors.wrong_password")

    _login_attempts.pop(key, None)
    _new_session(response)
    _remember_device(response, device_token if device else None)
    return {"success": True}


@app.post("/api/app/logout")
async def app_logout(request: Request, response: Response):
    app_sessions.pop(request.cookies.get(SESSION_COOKIE, ""), None)
    response.delete_cookie(SESSION_COOKIE)
    await close_revoked_websockets()
    return {"success": True}


@app.post("/api/app/set-password")
async def set_password(req: SetPasswordRequest, request: Request = None,
                       response: Response = None):
    settings = load_settings()
    existing = settings.get("app_password_hash", "")
    _check_password_length(req.password, req.current_password)

    # Changing or clearing an existing password requires proving you know it —
    # a session alone is not enough, since a borrowed browser would do.
    if existing and not bcrypt.checkpw(req.current_password.encode(), existing.encode()):
        raise ApiError(403, "errors.wrong_current_password")

    if req.password:
        settings["app_password_hash"] = bcrypt.hashpw(
            req.password.encode(), bcrypt.gensalt()).decode()
    else:
        settings["app_password_hash"] = ""
    save_settings(settings)

    # Any other browser holding a session is now stale, and so is every
    # device cookie. The browser that made the change stays logged in.
    old_token = request.cookies.get(SESSION_COOKIE, "") if request else ""
    app_sessions.clear()
    if req.password and response is not None:
        new_token = _new_session(response)
        _remember_device(response, None, reset=True)
        for ws, token in list(_ws_sessions.items()):
            if old_token and token == old_token:
                _ws_sessions[ws] = new_token
    elif not req.password:
        settings = load_settings()
        settings["trusted_devices"] = {}
        save_settings(settings)
    await close_revoked_websockets()
    return {"success": True}

# ── Status ────────────────────────────────────────────────────────────────────

@app.get("/api/status")
async def get_status():
    cfg = load_settings()
    return {
        "ring_configured": ring_token_present(),
        "ha_configured": bool(cfg.get("ha_url") and cfg.get("ha_token")),
    }

# ── Guided setup ──────────────────────────────────────────────────────────────

def _tcp_open(host: str, port: str | int, timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout):
            return True
    except Exception:
        return False


def _writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".ring-off-write-test"
        probe.write_text("")
        probe.unlink()
        return True
    except Exception:
        return False


def _config_writable() -> bool:
    """Whether cameras can be added to go2rtc.yaml.

    The app rewrites that file in place and the entrypoint hands over only the
    file: config/ belongs to whoever cloned the repo. Probing the folder failed
    on every host where that is not UID 1000, and blocked the setup wizard.
    """
    if not GO2RTC_CONFIG.exists():
        return _writable(GO2RTC_CONFIG.parent)
    try:
        with GO2RTC_CONFIG.open("a"):
            return True
    except OSError:
        return False


def setup_is_complete() -> bool:
    return bool(load_settings().get("setup_complete"))


def adopt_existing_install() -> None:
    """Mark setup done for deployments that were configured before the wizard.

    Without this, upgrading users would be sent back through onboarding for an
    install that already works. It runs only when the flag has never been
    written: once the user has finished or explicitly restarted setup, that
    choice is theirs, and re-adopting here would undo "Run setup again" on the
    next restart.
    """
    try:
        stored = json.loads(SETTINGS_FILE.read_text()) if SETTINGS_FILE.exists() else {}
    except Exception as e:
        # A corrupt file must not take the whole app down at startup;
        # load_settings() already falls back to defaults for it.
        print(f"Could not read {SETTINGS_FILE}: {e}")
        return
    if not isinstance(stored, dict) or "setup_complete" in stored:
        return
    if ring_token_present():
        settings = load_settings()
        settings["setup_complete"] = True
        save_settings(settings)
        print("Existing Ring configuration detected — skipping guided setup")


@app.get("/api/setup/state")
async def setup_state():
    cameras = [d for d in device_states.values() if d.get("type") == "camera"]
    return {
        "complete":           setup_is_complete(),
        "ring_authenticated": ring_token_present(),
        "app_password_set":   bool(load_settings().get("app_password_hash")),
        "cameras_found":      len(cameras),
    }


@app.get("/api/setup/preflight")
async def setup_preflight():
    """Health of everything onboarding depends on, with a fix for each failure."""
    checks: list[dict] = []

    def add(key: str, ok: bool, hint: Message, required: bool = True) -> None:
        label = Message(f"preflight.{key}")
        checks.append({"key": key, "label": label, "label_message": payload(label),
                       "ok": ok, "required": required,
                       "hint": None if ok else hint,
                       "hint_message": None if ok else payload(hint)})

    broker_up = _mqtt_connected or await asyncio.to_thread(_tcp_open, MQTT_HOST, MQTT_PORT)
    # An open port is not enough when the broker rejects our login.
    login_refused = broker_up and not _mqtt_connected and bool(_mqtt_refused)
    broker = f"{MQTT_HOST}:{MQTT_PORT}"
    add("mqtt", broker_up and not login_refused,
        Message("preflight.mqtt_refused", address=broker, reason=_mqtt_refused)
        if login_refused else
        Message("preflight.mqtt_down", address=broker))

    # RTSP alone is not enough: ring-mqtt only starts its RTSP server after it
    # has authenticated with Ring, so on a fresh install this check failed, the
    # wizard's Continue stayed disabled, and the Ring sign-in step — the thing
    # that would bring RTSP up — was unreachable.
    ring_mqtt_ok = (await asyncio.to_thread(_tcp_open, RTSP_HOST, RING_MQTT_UI_PORT)
                    or await asyncio.to_thread(_tcp_open, RTSP_HOST, RTSP_PORT))
    add("ring_mqtt", ring_mqtt_ok, Message("preflight.ring_mqtt_down"))

    go2rtc_ok = False
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            go2rtc_ok = (await client.get(f"{GO2RTC_URL}/api/streams")).status_code < 400
    except Exception:
        pass
    add("go2rtc", go2rtc_ok, Message("preflight.go2rtc_down", address=GO2RTC_URL),
        required=False)

    add("config", _config_writable(),
        Message("preflight.config_readonly", path=str(GO2RTC_CONFIG)))

    add("videos", _writable(VIDEO_PATH),
        Message("preflight.videos_readonly", path=str(VIDEO_PATH)), required=False)

    return {
        "ok": all(c["ok"] for c in checks if c["required"]),
        "checks": checks,
    }


def camera_config_list() -> list[dict]:
    """Every known camera with its name and on/off state.

    device_states only holds what MQTT has published since this process started,
    and ring-mqtt re-announces on its own schedule. Cameras already configured,
    named or disabled are merged in, so a restart never makes a working install
    look empty.
    """
    settings = load_settings()
    names = settings.get("camera_names") or {}
    disabled = set(settings.get("disabled_cameras") or [])

    chime_ids = {d for d, s in device_states.items() if s.get("type") == "chime"}
    camera_ids = ({d for d, s in device_states.items() if s.get("type") == "camera"}
                  # Not every "…_live" stream is from Ring: saving the list would
                  # add a dead ring-mqtt stream for each one that is not.
                  | {d for d in go2rtc_streams().values() if is_ring_camera(d)}
                  | set(names) | disabled) - chime_ids

    def named(device_id: str) -> str:
        return (names.get(device_id)
                or Message("devices.default_camera", id=device_id[-6:].upper()))

    return [
        {
            "device_id":     device_id,
            "name":          named(device_id),
            "name_message":  payload(named(device_id)),
            "enabled":       device_id not in disabled,
            "battery_level": device_states.get(device_id, {}).get("battery_level"),
            "wifi_signal":   device_states.get(device_id, {}).get("wifi_signal"),
            "has_snapshot":  device_id in snapshots,
        }
        for device_id in sorted(camera_ids)
    ]


@app.get("/api/cameras/config")
async def get_camera_config():
    """Camera names and toggles, for the wizard and the settings sheet alike."""
    return camera_config_list()


@app.post("/api/cameras/config")
async def save_camera_config(req: CameraSelectionRequest):
    # File I/O plus a go2rtc API call per camera (5 s timeout each): on the
    # event loop, an unreachable go2rtc froze every request and WebSocket.
    return await asyncio.to_thread(
        apply_camera_selection, req.cameras, req.show_other_cameras)


@app.get("/api/setup/discovered")
async def setup_discovered():
    """Devices seen on MQTT so far, for live progress during onboarding."""
    chime_ids = {d for d, s in device_states.items() if s.get("type") == "chime"}
    cameras = camera_config_list()
    chimes = [
        {
            "device_id":     device_id,
            "name":          (name := Message("devices.default_chime",
                                              id=device_id[-4:].upper())),
            "name_message":  payload(name),
            "enabled":       True,
            "battery_level": device_states[device_id].get("battery_level"),
            "wifi_signal":   device_states[device_id].get("wifi_signal"),
            "has_snapshot":  False,
        }
        for device_id in sorted(chime_ids)
    ]
    return {
        "ring_authenticated": ring_token_present(),
        "mqtt_connected":     _mqtt_connected,
        "cameras":            cameras,
        "chimes":             chimes,
    }


@app.post("/api/setup/test-notification")
async def setup_test_notification(req: TestNotificationRequest):
    """Prove the notification URL works before relying on it for a real event."""
    url = (req.notify_url or load_settings().get("notify_url", "")).strip()
    if not url:
        raise ApiError(400, "errors.no_notify_url")
    _check_language(req.notify_language)
    language = req.notify_language or notify_language(load_settings())
    ok, detail = await post_notification(
        url, "Ring Off", translate(language, "push.test_body"))
    return {"ok": ok, "detail": detail, "detail_message": payload(detail)}


@app.post("/api/setup/complete")
async def setup_finish():
    settings = load_settings()
    settings["setup_complete"] = True
    save_settings(settings)
    return {"success": True}


@app.post("/api/setup/reset")
async def setup_reset():
    """Re-run the wizard from the settings sheet."""
    settings = load_settings()
    settings["setup_complete"] = False
    save_settings(settings)
    return {"success": True}

# ── Ring auth ─────────────────────────────────────────────────────────────────

def _capture_token() -> tuple[Auth, dict]:
    """An Auth that records its token through the public updater callback.

    python-ring-doorbell's third constructor argument exists exactly for this.
    Reading `auth._token` instead worked but depended on a private attribute, so
    a routine dependency bump could have broken Ring sign-in silently.
    """
    captured: dict = {}
    auth = Auth(USER_AGENT, None, captured.update)
    return auth, captured


def _refresh_token_from(auth: Auth, captured: dict) -> str:
    token = captured.get("refresh_token")
    if token:
        return token
    # Older releases only populate the callback on a later refresh.
    token = getattr(auth, "_token", {}).get("refresh_token")
    if not token:
        raise ApiError(502, "errors.no_refresh_token")
    return token


def _ring_error(e: Exception, rejected: str) -> HTTPException:
    """A client-safe message for a failed Ring sign-in; details go to the log.

    The exception text used to be returned as is: library internals and, for
    transport errors, the addresses involved.
    """
    if isinstance(e, HTTPException):
        return e
    print(f"Ring sign-in failed: {e!r}")
    if isinstance(e, AuthenticationError):
        return ApiError(400, rejected)
    return ApiError(502, "errors.ring_unreachable")


@app.post("/api/auth/ring")
async def ring_login(req: RingLoginRequest):
    auth, captured = _capture_token()
    try:
        await auth.async_fetch_token(req.email, req.password)
        save_ring_token(_refresh_token_from(auth, captured))
        await auth.async_close()
        # Talks to the Docker socket, synchronously.
        await asyncio.to_thread(restart_ring_mqtt)
        return {"success": True}
    except Requires2FAError:
        sid = str(uuid.uuid4())
        prune_pending_auth()
        pending_auth[sid] = {"auth": auth, "captured": captured, "email": req.email,
                             "password": req.password, "created": time.time()}
        prune_pending_auth()
        return {"needs_2fa": True, "session_id": sid}
    except Exception as e:
        await _close_quietly(auth)
        raise _ring_error(e, "errors.ring_rejected_login") from None


@app.post("/api/auth/ring/verify")
async def ring_verify(req: RingVerifyRequest):
    prune_pending_auth()
    session = pending_auth.get(req.session_id)
    if not session:
        raise ApiError(400, "errors.session_expired")
    auth: Auth = session["auth"]
    try:
        await auth.async_fetch_token(session["email"], session["password"], req.code)
        save_ring_token(_refresh_token_from(auth, session.get("captured", {})))
        await auth.async_close()
        pending_auth.pop(req.session_id, None)
        session["password"] = None
        await asyncio.to_thread(restart_ring_mqtt)
        return {"success": True}
    except Exception as e:
        # The session is deliberately kept: a mistyped code, or a failure while
        # saving the token, should not force the user back through email and
        # password. Abandoned sessions are cleaned up by their TTL.
        raise _ring_error(e, "errors.ring_rejected_code") from None

# ── Cameras ───────────────────────────────────────────────────────────────────

def is_ring_camera(device_id: str | None) -> bool:
    """Whether a go2rtc stream belongs to a Ring camera.

    The id alone is enough, so a Ring camera stays visible while ring-mqtt is
    down. Ids of another shape count once ring-mqtt has announced them.
    """
    return bool(device_id) and (
        RING_CAMERA_ID_RE.fullmatch(device_id) is not None
        or device_states.get(device_id, {}).get("type") == "camera")


@app.get("/api/cameras")
async def get_cameras():
    # go2rtc uses lazy RTSP connections: producers is only populated while a stream
    # is actively being viewed. Parse go2rtc.yaml directly so device_id is always
    # available regardless of whether anyone is currently streaming.
    await asyncio.to_thread(sync_go2rtc_credentials_if_changed)
    yaml_device_ids = await asyncio.to_thread(go2rtc_streams)
    settings = load_settings()
    friendly_names = settings.get("camera_names") or {}
    show_others = settings.get("show_other_cameras", True)

    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(f"{GO2RTC_URL}/api/streams")
            streams = resp.json()
            cameras = []
            for name, info in streams.items():
                device_id = yaml_device_ids.get(name)
                if not device_id and isinstance(info, dict):
                    for p in info.get("producers", []):
                        m = re.search(r"/([^/]+)_live", p.get("url", ""))
                        if m:
                            device_id = m.group(1)
                            break
                if not show_others and not is_ring_camera(device_id):
                    continue
                label = friendly_names.get(device_id) if device_id else None
                if not label and device_id and name == f"camera_{device_id[-6:]}":
                    # Added automatically and never named, same as in the wizard.
                    label = Message("devices.default_camera", id=device_id[-6:].upper())
                label = label or name.replace("_", " ").title()
                cameras.append({
                    "id": name,
                    "name": label,
                    "name_message": payload(label),
                    "stream": name,
                    "device_id": device_id,
                    "has_snapshot": device_id in snapshots if device_id else False,
                })
            return cameras
    except Exception as e:
        # An empty list here made the dashboard say "No cameras found — is
        # ring-mqtt running?", pointing at the wrong service.
        print(f"go2rtc stream list failed: {e!r}")
        raise ApiError(502, "errors.go2rtc_camera_list") from None

# ── Snapshot ──────────────────────────────────────────────────────────────────

@app.get("/api/snapshot/{device_id}")
async def get_snapshot(device_id: str):
    data = snapshots.get(device_id)
    if not data:
        raise ApiError(404, "errors.no_snapshot")
    return Response(content=data, media_type="image/jpeg",
                    headers={"Cache-Control": "no-cache"})

# ── Events / devices ──────────────────────────────────────────────────────────

@app.get("/api/events")
async def get_events():
    return events


@app.get("/api/devices")
async def get_devices():
    return device_states

# ── Settings / HA ─────────────────────────────────────────────────────────────

def _check_language(language: str | None) -> None:
    if language and language not in LANGUAGES:
        raise ApiError(400, "errors.unknown_language", language=language)


@app.get("/api/settings")
async def get_settings():
    s = load_settings()
    return {
        "ha_url":           s.get("ha_url", ""),
        "ha_token_set":     bool(s.get("ha_token")),
        "record_motion":    s.get("record_motion", True),
        "record_ding":      s.get("record_ding", True),
        "record_audio":     s.get("record_audio", True),
        "record_duration":  s.get("record_duration", 60),
        "retention_days":   s.get("retention_days", 30),
        "notify_url":                s.get("notify_url", ""),
        "notify_language":           notify_language(s) if s.get("notify_language") else "",
        "notify_on_motion":          s.get("notify_on_motion", True),
        "notify_on_ding":            s.get("notify_on_ding", True),
        "notify_on_low_battery":     s.get("notify_on_low_battery", True),
        "low_battery_threshold":     s.get("low_battery_threshold", 20),
        "notify_on_connection_lost": s.get("notify_on_connection_lost", True),
        "ha_entity_filter": s.get("ha_entity_filter", ""),
        "show_other_cameras": s.get("show_other_cameras", True),
        "app_password_set": bool(s.get("app_password_hash")),
    }


@app.post("/api/settings")
async def save_settings_route(req: SettingsRequest):
    for field, url in (("errors.field_ha_url", req.ha_url),
                       ("errors.field_notify_url", req.notify_url)):
        if url.strip() and (error := await outbound_url_error(url)):
            raise ApiError(400, "errors.invalid_url", field=Message(field), reason=error)
    _check_language(req.notify_language)
    current = load_settings()
    # The stored token is only ever sent to the URL it was entered for. A new
    # URL without a new token would otherwise hand the token to whoever chose
    # that URL.
    url_changed = (req.ha_url.strip().rstrip("/")
                   != (current.get("ha_url") or "").strip().rstrip("/"))
    if req.ha_token:
        ha_token = req.ha_token
    elif url_changed:
        ha_token = ""
    else:
        ha_token = current.get("ha_token", "")
    updated = {
        **current,
        "ha_url":           req.ha_url,
        "ha_token":         ha_token,
        "record_motion":    req.record_motion,
        "record_ding":      req.record_ding,
        # A browser tab from before this setting existed does not send it, and
        # must not switch the sound back on.
        "record_audio":     (current.get("record_audio", True)
                             if req.record_audio is None else req.record_audio),
        "record_duration":  max(10, min(300, req.record_duration)),
        "retention_days":   max(0, req.retention_days),
        "notify_url":                req.notify_url,
        "notify_language":           (current.get("notify_language", "")
                                      if req.notify_language is None else req.notify_language),
        "notify_on_motion":          req.notify_on_motion,
        "notify_on_ding":            req.notify_on_ding,
        "notify_on_low_battery":     req.notify_on_low_battery,
        "low_battery_threshold":     max(1, min(100, req.low_battery_threshold)),
        "notify_on_connection_lost": req.notify_on_connection_lost,
        "ha_entity_filter":          req.ha_entity_filter,
    }
    save_settings(updated)
    return {"success": True}


def ha_filter_terms() -> list[str]:
    """Substrings that mark a Home Assistant entity as interesting.

    Configurable because entity names are language-specific — the default list
    used to be hardcoded and included one German word from the author's own
    setup, which matched nothing for anyone else.
    """
    raw = load_settings().get("ha_entity_filter") or ""
    terms = [t.strip().lower() for t in raw.split(",") if t.strip()]
    return terms or ["ring", "doorbell"]


@app.get("/api/ha/entities")
async def get_ha_entities():
    settings = load_settings()
    if not settings.get("ha_url") or not settings.get("ha_token"):
        raise ApiError(400, "errors.ha_not_configured")
    if error := await outbound_url_error(settings["ha_url"]):
        raise ApiError(400, error)
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
            resp = await client.get(
                f"{settings['ha_url'].rstrip('/')}/api/states",
                headers={"Authorization": f"Bearer {settings['ha_token']}"},
            )
            if resp.status_code != 200:
                raise ApiError(502, "errors.ha_status", status=resp.status_code)
            terms = ha_filter_terms()
            return [
                e for e in resp.json()
                if any(term in e["entity_id"].lower()
                       or term in str(e.get("attributes", {})
                                       .get("friendly_name", "")).lower()
                       for term in terms)
            ]
    except HTTPException:
        raise
    except Exception as e:
        print(f"Home Assistant request failed: {e}")
        raise ApiError(502, "errors.ha_unreachable") from None

# ── Recordings browser ────────────────────────────────────────────────────────

@app.get("/api/recordings")
async def get_recordings():
    if not VIDEO_PATH.exists():
        return []
    clips = []
    for device_dir in sorted(VIDEO_PATH.iterdir()):
        if not device_dir.is_dir():
            continue
        for clip in sorted(device_dir.glob("*.mp4"), reverse=True):
            stat = clip.stat()
            clips.append({
                "device_id": device_dir.name,
                "filename":  clip.name,
                "path":      f"{device_dir.name}/{clip.name}",
                "size":      stat.st_size,
                "created":   datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
                "kind":      "ding" if "_ding" in clip.stem else "motion",
            })
    return clips


def _clip_path(device_id: str, filename: str) -> Path:
    """Resolve a clip inside VIDEO_PATH, or raise. Only .mp4 files qualify."""
    for part in (device_id, filename):
        if (not part or part in (".", "..") or ".." in part
                or "/" in part or "\\" in part or part.startswith(".")):
            raise ApiError(400, "errors.invalid_path")
    clip_path = VIDEO_PATH / device_id / filename
    if clip_path.suffix != ".mp4" or not clip_path.is_file():
        raise ApiError(404, "errors.clip_not_found")
    return clip_path


@app.get("/recordings/files/{device_id}/{filename}")
async def serve_recording(device_id: str, filename: str, request: Request):
    clip_path = _clip_path(device_id, filename)

    file_size = clip_path.stat().st_size
    range_header = request.headers.get("range")

    def make_iter(start: int = 0, end: int | None = None):
        chunk_size = 65536
        with open(clip_path, "rb") as f:
            f.seek(start)
            remaining = (end - start + 1) if end is not None else None
            while True:
                to_read = min(chunk_size, remaining) if remaining is not None else chunk_size
                chunk = f.read(to_read)
                if not chunk:
                    break
                yield chunk
                if remaining is not None:
                    remaining -= len(chunk)
                    if remaining <= 0:
                        break

    if range_header:
        # Support Range requests for video scrubbing
        match = re.match(r"bytes=(\d+)-(\d*)", range_header)
        if match:
            start = int(match.group(1))
            end = int(match.group(2)) if match.group(2) else file_size - 1
            end = min(end, file_size - 1)
            if start >= file_size or start > end:
                # Unsatisfiable: a negative length used to reach f.read() and 500.
                return Response(status_code=416,
                                headers={"Content-Range": f"bytes */{file_size}"})
            return StreamingResponse(
                make_iter(start, end),
                status_code=206,
                media_type="video/mp4",
                headers={
                    "Content-Range":  f"bytes {start}-{end}/{file_size}",
                    "Content-Length": str(end - start + 1),
                    "Accept-Ranges":  "bytes",
                },
            )

    return StreamingResponse(
        make_iter(),
        media_type="video/mp4",
        headers={
            "Content-Length":      str(file_size),
            "Accept-Ranges":       "bytes",
            "Content-Disposition": f'inline; filename="{filename}"',
        },
    )


@app.delete("/api/recordings/{device_id}/{filename}")
async def delete_recording(device_id: str, filename: str):
    # Same rules as serving: this used to delete any file in a camera folder.
    _clip_path(device_id, filename).unlink()
    return {"success": True}

# ── MJPEG streaming via ffmpeg ────────────────────────────────────────────────

async def _get_device_id(stream_name: str) -> str | None:
    # go2rtc.yaml first: producers is empty unless the stream is already being
    # viewed, which is exactly when the MJPEG fallback is needed.
    device_id = go2rtc_streams().get(stream_name)
    if device_id:
        return device_id
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(f"{GO2RTC_URL}/api/streams")
            streams = resp.json()
            for p in streams.get(stream_name, {}).get("producers", []):
                m = re.search(r"/([^/]+)_live", p.get("url", ""))
                if m:
                    return m.group(1)
    except Exception:
        pass
    return None


@app.get("/stream/{stream_name}")
async def stream_mjpeg(stream_name: str):
    device_id = await _get_device_id(stream_name)
    if not device_id or not valid_device_id(device_id):
        raise ApiError(404, "errors.no_stream_source", stream=stream_name)

    if not _reserve_mjpeg_slot():
        raise ApiError(503, "errors.too_many_streams")
    release = _MjpegSlot()
    src = rtsp_url(device_id)

    async def generate():
        try:
            async for chunk in _mjpeg_chunks(src):
                yield chunk
        finally:
            release()

    body = generate()
    # If the response never starts iterating (client gone before the headers
    # went out), the finally above never runs; this frees the slot instead.
    weakref.finalize(body, release)
    return StreamingResponse(
        body,
        media_type="multipart/x-mixed-replace; boundary=ffmpeg",
    )


# Each /stream request runs its own ffmpeg and wakes the camera. Cap them so a
# reload loop or a script cannot pile up processes.
MAX_MJPEG_STREAMS = int(os.getenv("MAX_MJPEG_STREAMS", "4"))
_mjpeg_open = 0
_mjpeg_lock = threading.Lock()


def _reserve_mjpeg_slot() -> bool:
    global _mjpeg_open
    with _mjpeg_lock:
        if _mjpeg_open >= MAX_MJPEG_STREAMS:
            return False
        _mjpeg_open += 1
        return True


class _MjpegSlot:
    """Releases one reserved slot, once, however many paths call it."""

    def __init__(self) -> None:
        self._done = False

    def __call__(self) -> None:
        global _mjpeg_open
        with _mjpeg_lock:
            if self._done:
                return
            self._done = True
            _mjpeg_open -= 1


async def _mjpeg_chunks(src: str):
    """ffmpeg's MJPEG output for one RTSP source; the process dies with the stream."""
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg",
        "-loglevel", "error",
        "-rtsp_transport", "tcp",
        # Socket timeout, which also bounds the wait for DESCRIBE: a
        # waking battery camera needs well over 20 s.
        "-timeout", str(int(STREAM_WAKE_TIMEOUT * 1_000_000)),
        "-i", src,
        "-an",
        "-f", "mpjpeg",
        "-q:v", "5",
        "-r", "15",
        "pipe:1",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        while True:
            chunk = await proc.stdout.read(4096)
            if not chunk:
                break
            yield chunk
    finally:
        try:
            proc.kill()
        except Exception:
            pass
        await proc.wait()

# ── go2rtc HTTP proxy ─────────────────────────────────────────────────────────

@app.get("/proxy/go2rtc/{path:path}")
async def proxy_go2rtc(request: Request, path: str):
    # The frontend only loads go2rtc's player script through here. Forwarding
    # arbitrary methods and paths exposed go2rtc's whole REST API — including
    # POST /api/streams, which can register exec: sources — and /api/config,
    # which contains the RTSP credentials.
    if not re.fullmatch(r"[A-Za-z0-9_\-]+\.js", path):
        raise ApiError(404, "errors.not_found")
    url = f"{GO2RTC_URL}/{path}"
    params = dict(request.query_params)
    forward_headers = {
        k: v for k, v in request.headers.items()
        if k.lower() not in ("host", "content-length", "cookie", "authorization")
    }
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.request(
                method="GET",
                url=url,
                params=params,
                headers=forward_headers,
            )
        skip = {"transfer-encoding", "connection", "keep-alive"}
        headers = {k: v for k, v in resp.headers.items() if k.lower() not in skip}
        return Response(content=resp.content, status_code=resp.status_code, headers=headers)
    except Exception as e:
        print(f"go2rtc proxy request failed: {e!r}")
        raise ApiError(502, "errors.go2rtc_unreachable") from None

# ── go2rtc WebSocket proxy (WebRTC video streams) ─────────────────────────────

def _split_host(host_header: str) -> str:
    """'nas:8080' → 'nas', '[fe80::1]:8080' → 'fe80::1'."""
    host = host_header.strip()
    if host.startswith("["):
        return host[1:].split("]", 1)[0]
    if host.count(":") == 1:
        return host.split(":", 1)[0]
    return host


def webrtc_candidates(host_header: str) -> list[str]:
    """ICE candidates pointing at go2rtc's published WebRTC port.

    go2rtc runs on a Docker bridge network and only knows its container IP and,
    via STUN, the public IP — neither of which a browser on the LAN can use. So
    WebRTC never connected: the player fell back to MSE, which macOS/Safari's
    hardware decoder rejects for Ring's H.264 after a second ("played briefly,
    then error"). The browser already told us how it reaches this machine, and
    the compose file publishes 8555 on that same machine.
    """
    host = WEBRTC_CANDIDATE_HOST or _split_host(host_header)
    if not host:
        return []
    try:
        socket.inet_pton(socket.AF_INET6 if ":" in host else socket.AF_INET, host)
        addresses = [host]
    except OSError:
        try:
            infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
            addresses = list(dict.fromkeys(i[4][0] for i in infos))
        except OSError:
            # mDNS names do not resolve inside a container, but browsers resolve
            # .local candidates themselves.
            addresses = [host] if host.endswith(".local") else []
            if not addresses:
                print(f"WebRTC: cannot resolve '{host}' — set WEBRTC_CANDIDATE_HOST")

    candidates = []
    for n, address in enumerate(addresses):
        candidates.append(
            f"candidate:ro{n}u 1 udp 2130706431 {address} {WEBRTC_PORT} typ host")
        candidates.append(
            f"candidate:ro{n}t 1 tcp 1518280447 {address} {WEBRTC_PORT} typ host tcptype passive")
    return candidates


# How long a viewer may wait for a camera to wake up. Battery doorbells were
# measured at up to ~26 s from request to first frame.
STREAM_WAKE_TIMEOUT = float(os.getenv("STREAM_WAKE_TIMEOUT", "60"))


class RtspHold:
    """A DESCRIBE-only RTSP session on ring-mqtt that wakes a camera and keeps
    its stream running while someone watches.

    go2rtc answers its own RTSP requests within a fixed 5 s (`Timeout` in
    go2rtc's pkg/rtsp/conn.go; `#timeout=` only covers dialing and data), but
    ring-mqtt answers DESCRIBE only once the camera delivers video. A battery
    doorbell that takes 20 s or more to wake was therefore never streamable:
    go2rtc gave up, ring-mqtt stopped the half-started stream for lack of
    viewers, and every retry started from scratch.

    ring-mqtt's RTSP server counts a client as a viewer from DESCRIBE until the
    connection closes. So this waits for the DESCRIBE answer without go2rtc's
    limit, then keeps the connection open — answering the server's 5 s idle
    deadline with OPTIONS — until the viewer leaves. If this process dies, the
    socket closes and the stream ends with it; nothing can be left running the
    way ring-mqtt's own 24 h "stream ON" keepalive could.
    """

    KEEPALIVE_INTERVAL = 2.0

    def __init__(self, device_id: str):
        self.device_id = device_id
        self._writer: asyncio.StreamWriter | None = None
        self._tasks: list[asyncio.Task] = []

    def _request(self, method: str, url: str, cseq: int, auth: str) -> bytes:
        extra = "Accept: application/sdp\r\n" if method == "DESCRIBE" else ""
        return (f"{method} {url} RTSP/1.0\r\nCSeq: {cseq}\r\n"
                f"User-Agent: {USER_AGENT}\r\n{extra}{auth}\r\n").encode()

    async def open(self) -> bool:
        """True once the camera's stream is up; False if it could not be woken."""
        parts = urlsplit(rtsp_url(self.device_id))
        host, port = parts.hostname or RTSP_HOST, parts.port or 554
        url = f"rtsp://{host}:{port}{parts.path}"
        auth = ""
        if parts.username or parts.password:
            pair = f"{unquote(parts.username or '')}:{unquote(parts.password or '')}"
            auth = f"Authorization: Basic {base64.b64encode(pair.encode()).decode()}\r\n"

        started = time.monotonic()
        try:
            reader, self._writer = await asyncio.wait_for(
                asyncio.open_connection(host, port), 5)
            self._writer.write(self._request("DESCRIBE", url, 1, auth))
            await self._writer.drain()
            status = await asyncio.wait_for(reader.readline(), STREAM_WAKE_TIMEOUT)
        except Exception as e:
            print(f"Stream wake-up for {self.device_id} failed: {e!r}")
            self.close()
            return False

        if not status.startswith(b"RTSP/1.0 200"):
            print(f"Stream wake-up for {self.device_id}: "
                  f"{status.decode(errors='replace').strip() or 'no answer'}")
            self.close()
            return False

        print(f"Camera {self.device_id} awake after {time.monotonic() - started:.1f}s")
        self._tasks = [asyncio.create_task(self._drain(reader)),
                       asyncio.create_task(self._keepalive(url, auth))]
        return True

    async def _drain(self, reader: asyncio.StreamReader) -> None:
        # The SDP body and OPTIONS replies are of no interest; reading them
        # just keeps the server from blocking on a full socket.
        try:
            while await reader.read(65536):
                pass
        except Exception:
            pass

    async def _keepalive(self, url: str, auth: str) -> None:
        cseq = 2
        try:
            while self._writer is not None:
                await asyncio.sleep(self.KEEPALIVE_INTERVAL)
                self._writer.write(self._request("OPTIONS", url, cseq, auth))
                await self._writer.drain()
                cseq += 1
        except Exception:
            pass

    def close(self) -> None:
        for task in self._tasks:
            task.cancel()
        self._tasks = []
        if self._writer is not None:
            try:
                self._writer.close()
            except Exception:
                pass
            self._writer = None


@app.websocket("/ws/video")
async def video_proxy(websocket: WebSocket, src: str):
    if (not origin_allowed(websocket.headers)
            or not request_is_authorized(websocket.cookies)):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    _ws_sessions[websocket] = websocket.cookies.get(SESSION_COOKIE, "")
    host_header = (websocket.headers.get("x-forwarded-host", "").split(",")[0]
                   or websocket.headers.get("host", ""))
    # Encoded: a raw "&" or "#" in src would inject extra upstream parameters.
    upstream_url = f"{GO2RTC_WS}/api/ws?src={quote(src, safe='')}"

    # The browser's messages are queued, not forwarded directly: its offer
    # arrives at once, but go2rtc may only be asked once the camera is awake.
    # Reading continuously also notices a viewer who leaves while waiting.
    inbox: asyncio.Queue = asyncio.Queue()

    async def read_client():
        try:
            while True:
                message = await websocket.receive()
                if message["type"] == "websocket.disconnect":
                    break
                await inbox.put(message)
        except Exception:
            pass
        finally:
            inbox.put_nowait(None)

    reader_task = asyncio.create_task(read_client())
    device_id = go2rtc_streams().get(src)
    hold = RtspHold(device_id) if device_id and valid_device_id(device_id) else None
    try:
        if hold is not None:
            waking = asyncio.create_task(hold.open())
            await asyncio.wait({waking, reader_task}, return_when=asyncio.FIRST_COMPLETED)
            if not waking.done():
                # The viewer left before the camera woke: stop waking it.
                waking.cancel()
                await asyncio.gather(waking, return_exceptions=True)
                return
            # Not awake within the limit: still try go2rtc, which reports the
            # error to the player instead of leaving it waiting silently.

        async with ws_lib.connect(upstream_url) as upstream:
            async def to_upstream():
                # go2rtc's signaling is JSON *text* frames. Forward whatever
                # frame type actually arrives — iter_bytes() used to raise on
                # text and silently drop the browser's WebRTC offer.
                try:
                    while (message := await inbox.get()) is not None:
                        if message.get("text") is not None:
                            await upstream.send(message["text"])
                        elif message.get("bytes") is not None:
                            await upstream.send(message["bytes"])
                except Exception:
                    pass

            async def to_client():
                try:
                    async for message in upstream:
                        if isinstance(message, bytes):
                            await websocket.send_bytes(message)
                            continue
                        await websocket.send_text(message)
                        # Candidates are only accepted once the answer is set,
                        # so they follow it directly.
                        if '"webrtc/answer"' in message:
                            for candidate in await asyncio.to_thread(
                                    webrtc_candidates, host_header):
                                await websocket.send_text(json.dumps(
                                    {"type": "webrtc/candidate", "value": candidate}))
                except Exception:
                    pass

            # Whichever side ends first ends the session. gather() waited for
            # both: once WebRTC is up go2rtc sends nothing more over this
            # socket, so after the browser left, to_client() blocked forever,
            # the go2rtc consumer stayed open and so did the Ring livestream —
            # draining the doorbell's battery with nobody watching.
            tasks = [asyncio.create_task(to_upstream()),
                     asyncio.create_task(to_client())]
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    except Exception as e:
        print(f"Video proxy error ({src}): {e}")
    finally:
        _ws_sessions.pop(websocket, None)
        reader_task.cancel()
        if hold is not None:
            hold.close()
        try:
            await websocket.close()
        except Exception:
            pass

# ── Events WebSocket ──────────────────────────────────────────────────────────

@app.websocket("/ws/events")
async def events_ws(websocket: WebSocket):
    if (not origin_allowed(websocket.headers)
            or not request_is_authorized(websocket.cookies)):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    _ws_sessions[websocket] = websocket.cookies.get(SESSION_COOKIE, "")
    ws_clients.add(websocket)
    await websocket.send_json({"type": "history", "data": events})
    await websocket.send_json({"type": "device_states", "data": device_states})
    try:
        while True:
            await websocket.receive_text()  # keep-alive
    except (WebSocketDisconnect, Exception):
        pass
    finally:
        ws_clients.discard(websocket)
        _ws_sessions.pop(websocket, None)

# ── Static files ──────────────────────────────────────────────────────────────

# Built by the Docker image at /app/static. Absent when running the backend
# directly for development, where vite serves the frontend on :5173 and proxies
# the API here — mounting unconditionally would crash startup.
STATIC_DIR = Path(os.getenv("STATIC_DIR", "static"))


class FrontendFiles(StaticFiles):
    """Static files with cache headers that survive an update.

    Without Cache-Control, browsers cached index.html heuristically, so after
    an update they kept loading the previous UI — or a blank page once the old
    hashed bundle it referenced was gone. index.html is now revalidated on
    every load (cheap, thanks to the ETag); the hashed bundles under assets/
    never change and may be cached for good.
    """

    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        if path.startswith("assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "no-cache"
        return response


if STATIC_DIR.is_dir():
    app.mount("/", FrontendFiles(directory=str(STATIC_DIR), html=True), name="static")
else:
    print(f"No static directory at '{STATIC_DIR}' — serving API only")
