"""
recorder.py — records Ring RTSP streams to disk on motion/ding events.

Settings are read from a shared JSON file (written by the webapp) on each event,
so changes take effect immediately without restarting the container.
"""

import json
import os
import re
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import paho.mqtt.client as mqtt

MQTT_HOST       = os.getenv("MQTT_HOST",  "mosquitto")
MQTT_PORT       = int(os.getenv("MQTT_PORT", 1883))
MQTT_USER       = os.getenv("MQTT_USER", "")
MQTT_PASSWORD   = os.getenv("MQTT_PASSWORD", "")
RTSP_HOST       = os.getenv("RTSP_HOST",  "ring-mqtt")
RTSP_PORT       = int(os.getenv("RTSP_PORT", 8554))
RTSP_USER_ENV   = os.getenv("RTSP_USER",  "")
RTSP_PASS_ENV   = os.getenv("RTSP_PASS",  "")
RING_MQTT_CONFIG = Path(os.getenv("RING_MQTT_CONFIG", "/ring-mqtt-data/config.json"))
VIDEO_PATH      = Path(os.getenv("VIDEO_PATH", "/videos"))
SETTINGS_FILE   = Path(os.getenv("SETTINGS_FILE", "/app/data/settings.json"))


# Same whitelist as the webapp: the id comes from an MQTT topic and becomes a
# directory name, so ".." or a slash would write clips outside VIDEO_PATH.
DEVICE_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")


def valid_device_id(device_id: str) -> bool:
    return bool(DEVICE_ID_RE.fullmatch(device_id or ""))


def rtsp_credentials() -> tuple[str, str]:
    """Read livestream credentials from ring-mqtt config (preferred) or env vars.

    ring-mqtt owns these credentials and runs its RTSP server unauthenticated
    when they are unset — they are not the Ring account login. Each value
    falls back to its env var on its own, exactly as in the webapp
    (_rtsp_credentials in webapp/main.py); requiring both used to make the two
    services pick different credentials for a half-filled config.
    """
    cfg: dict = {}
    if RING_MQTT_CONFIG.exists():
        try:
            cfg = json.loads(RING_MQTT_CONFIG.read_text())
        except Exception as exc:
            print(f"Could not read {RING_MQTT_CONFIG}: {exc}")
    return (cfg.get("livestream_user") or RTSP_USER_ENV,
            cfg.get("livestream_pass") or RTSP_PASS_ENV)


# Track active recordings per device to avoid duplicates
_active: dict[str, subprocess.Popen] = {}
# Devices with a recording job in flight, from the moment it is accepted until
# its last retry ends. _active alone left gaps — before the worker thread had
# started ffmpeg, and during the sleep between retries — in which a second
# event (motion and ding arrive together on a doorbell press) started a second
# ffmpeg on the same stream.
_busy: set[str] = set()
_lock = threading.Lock()


def load_settings() -> dict:
    defaults = {
        "record_motion": True,
        "record_ding": True,
        "record_audio": True,
        "record_duration": 60,
        "retention_days": 30,
    }
    try:
        if SETTINGS_FILE.exists():
            return {**defaults, **json.loads(SETTINGS_FILE.read_text())}
    except Exception:
        pass
    return defaults


def rtsp_url(device_id: str) -> str:
    """Build the RTSP URL, percent-encoding the credentials.

    An unescaped '@' (as in an email address) or ':' in the userinfo yields a
    URL ffmpeg cannot parse.
    """
    user, passwd = rtsp_credentials()
    userinfo = f"{quote(user, safe='')}:{quote(passwd, safe='')}@" if user or passwd else ""
    return f"rtsp://{userinfo}{RTSP_HOST}:{RTSP_PORT}/{device_id}_live"


RECORD_ATTEMPTS = 3
WAKE_TIMEOUT    = int(os.getenv("STREAM_WAKE_TIMEOUT", "60"))   # seconds
RETRY_DELAY     = 4                       # Ring needs a moment to bring the stream up
MIN_CLIP_BYTES  = 32 * 1024               # smaller than this is not real video
MIN_FREE_BYTES  = 512 * 1024 * 1024       # refuse to fill the disk completely


def free_bytes(path: Path) -> int:
    """Free space on the recordings volume, or -1 if it cannot be determined."""
    try:
        stat = os.statvfs(path)
        return stat.f_bavail * stat.f_frsize
    except OSError:
        return -1


def run_ffmpeg(device_id: str, out: Path, duration: int) -> tuple[bool, str]:
    """Record one clip. Returns (ok, reason) — the reason is empty on success."""
    # The video is copied, the audio encoded again. ring-mqtt's AAC packets
    # arrive without a keyframe flag, and a stream copy waits for one before
    # it writes anything, so "-c copy" left every clip without sound.
    # "-an" drops the audio track entirely when sound is switched off.
    audio = (["-c:a", "aac", "-ac", "1", "-b:a", "64k"]
             if load_settings().get("record_audio", True) else ["-an"])
    cmd = [
        "ffmpeg", "-loglevel", "warning",
        "-rtsp_transport", "tcp",
        # Socket timeout. It also bounds the wait for ring-mqtt's DESCRIBE
        # answer, which comes only once the camera sends video — over 20 s for
        # a waking battery doorbell, so 15 s made every attempt fail.
        "-timeout", str(WAKE_TIMEOUT * 1_000_000),
        "-i", rtsp_url(device_id),
        "-t", str(duration),
        "-c:v", "copy",
        *audio,
        # Index (moov) at the front: without it the browser player shows the
        # first frame and stalls, because the index sits behind all the media.
        "-movflags", "+faststart",
        "-y", str(out),
    ]
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    except Exception as exc:
        return False, f"could not start ffmpeg: {exc}"

    with _lock:
        _active[device_id] = proc
    try:
        # Wall-clock bound: -t alone does not save us if the input never opens.
        _, stderr = proc.communicate(timeout=duration + WAKE_TIMEOUT + 15)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        return False, "ffmpeg overran its time limit and was killed"
    finally:
        with _lock:
            _active.pop(device_id, None)

    if proc.returncode != 0:
        detail = (stderr or b"").decode(errors="replace").strip().splitlines()
        return False, (detail[-1] if detail else f"exit code {proc.returncode}")

    # A zero-exit ffmpeg can still leave an empty file when the stream drops
    # immediately — that used to be logged as "saved".
    if not out.exists():
        return False, "ffmpeg wrote no file"
    if out.stat().st_size < MIN_CLIP_BYTES:
        out.unlink(missing_ok=True)
        return False, "clip was empty"
    return True, ""


def _release(device_id: str) -> None:
    with _lock:
        _busy.discard(device_id)


def publish_recording(client: mqtt.Client | None, device_id: str, kind: str, out: Path) -> None:
    """Announce a finished clip, so Home Assistant can use the file right away.

    The path is relative to the recordings folder: whoever reads the message
    has that folder mounted somewhere else. Not retained — a subscriber that
    restarts would otherwise handle the last clip again.
    """
    if client is None:
        return
    try:
        payload = json.dumps({
            "device_id": device_id,
            "kind": kind,
            "filename": out.name,
            "path": f"{device_id}/{out.name}",
            "size": out.stat().st_size,
        })
        client.publish(f"ring-off/{device_id}/recording", payload, qos=1, retain=False)
    except Exception as exc:
        # The clip is saved either way.
        print(f"[{device_id}] could not announce {out.name}: {exc}")


def record(device_id: str, kind: str, client: mqtt.Client | None = None) -> None:
    if not valid_device_id(device_id):
        print(f"Ignoring event for invalid device id {device_id!r}")
        return
    settings = load_settings()

    # Switched off in the webapp: off means no recordings either.
    if device_id in set(settings.get("disabled_cameras") or []):
        print(f"[{device_id}] camera is switched off, not recording")
        return

    if kind == "motion" and not settings.get("record_motion", True):
        print(f"[{device_id}] motion recording disabled, skipping")
        return
    if kind == "ding" and not settings.get("record_ding", True):
        print(f"[{device_id}] ding recording disabled, skipping")
        return

    duration = int(settings.get("record_duration", 60))

    with _lock:
        if device_id in _busy:
            print(f"[{device_id}] already recording, skipping")
            return
        _busy.add(device_id)

    try:
        cam_dir = VIDEO_PATH / device_id
        cam_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        _release(device_id)
        print(f"[{device_id}] cannot create {VIDEO_PATH / device_id}: {exc}")
        return

    free = free_bytes(VIDEO_PATH)
    if 0 <= free < MIN_FREE_BYTES:
        _release(device_id)
        print(f"[{device_id}] only {free // 1024 // 1024} MB free — not recording")
        return

    # Local time, so filenames line up with what the dashboard shows. Set TZ on
    # the container; without it a container clock is UTC.
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = cam_dir / f"{ts}_{kind}.mp4"

    print(f"[{device_id}] {kind} → recording {out.name} ({duration}s)")

    def run() -> None:
        try:
            _record_with_retries(device_id, out)
        finally:
            _release(device_id)

    def _record_with_retries(device_id: str, out: Path) -> None:
        for attempt in range(1, RECORD_ATTEMPTS + 1):
            ok, reason = run_ffmpeg(device_id, out, duration)
            if ok:
                # Defensive: a retention sweep or an external tool could have
                # removed it already, and this runs on a daemon thread where an
                # exception would vanish.
                size = out.stat().st_size // 1024 if out.exists() else 0
                print(f"[{device_id}] saved {out.name} ({size} KB)")
                publish_recording(client, device_id, kind, out)
                return
            if attempt < RECORD_ATTEMPTS:
                print(f"[{device_id}] attempt {attempt} failed ({reason}) — retrying")
                time.sleep(RETRY_DELAY)
            else:
                print(f"[{device_id}] giving up after {RECORD_ATTEMPTS} attempts: {reason}")

    threading.Thread(target=run, daemon=True).start()


def cleanup_old_recordings() -> None:
    """Background thread: delete clips older than retention_days."""
    while True:
        time.sleep(3600)  # check hourly
        try:
            settings = load_settings()
            retention_days = int(settings.get("retention_days", 30))
            if retention_days <= 0:
                continue
            cutoff = time.time() - (retention_days * 86400)
            deleted = 0
            for device_dir in VIDEO_PATH.iterdir():
                if not device_dir.is_dir():
                    continue
                for clip in device_dir.glob("*.mp4"):
                    if clip.stat().st_mtime < cutoff:
                        clip.unlink()
                        deleted += 1
            if deleted:
                print(f"Retention cleanup: deleted {deleted} clips older than {retention_days} days")
        except Exception as e:
            print(f"Retention cleanup error: {e}")


def on_connect(client: mqtt.Client, userdata, flags, reason_code, properties=None) -> None:
    if reason_code.is_failure:
        print(f"MQTT broker refused the connection ({reason_code}) — "
              "check MQTT_USER and MQTT_PASSWORD")
        return
    print(f"MQTT connected (rc={reason_code})")
    client.subscribe("ring/+/camera/+/motion/state")
    client.subscribe("ring/+/camera/+/ding/state")


def on_message(client: mqtt.Client, userdata, msg: mqtt.MQTTMessage) -> None:
    # errors="replace": an exception here propagates out of loop_forever() and
    # takes the whole recorder down.
    if msg.payload.decode("utf-8", errors="replace").strip() != "ON":
        return
    # ring/<loc>/camera/<device_id>/motion|ding/state
    parts = msg.topic.split("/")
    if len(parts) < 6:
        return
    try:
        record(device_id=parts[3], kind=parts[4], client=client)
    except Exception as exc:
        print(f"[{parts[3]}] could not start recording: {exc}")


def main() -> None:
    VIDEO_PATH.mkdir(parents=True, exist_ok=True)
    print(f"Recorder starting — saving to {VIDEO_PATH}")
    print(f"RTSP: {RTSP_HOST}:{RTSP_PORT}  |  settings: {SETTINGS_FILE}")

    threading.Thread(target=cleanup_old_recordings, daemon=True).start()

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    if MQTT_USER:
        client.username_pw_set(MQTT_USER, MQTT_PASSWORD or None)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(MQTT_HOST, MQTT_PORT, 60)
    client.loop_forever()


if __name__ == "__main__":
    main()
