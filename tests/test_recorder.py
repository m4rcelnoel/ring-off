"""The recorder builds its own RTSP URLs and must agree with the webapp."""

import json

import pytest


@pytest.fixture
def rec(tmp_path, monkeypatch):
    import recorder

    monkeypatch.setattr(recorder, "RING_MQTT_CONFIG", tmp_path / "config.json")
    monkeypatch.setattr(recorder, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(recorder, "VIDEO_PATH", tmp_path / "videos")
    monkeypatch.setattr(recorder, "RTSP_USER_ENV", "")
    monkeypatch.setattr(recorder, "RTSP_PASS_ENV", "")
    return recorder


def test_no_credentials_produces_no_userinfo(rec):
    assert rec.rtsp_url("abc123") == "rtsp://ring-mqtt:8554/abc123_live"


def test_credentials_are_percent_encoded(rec):
    rec.RING_MQTT_CONFIG.write_text(json.dumps(
        {"livestream_user": "ring/user", "livestream_pass": "p@ss:w0rd!"}))
    assert rec.rtsp_url("abc123") == (
        "rtsp://ring%2Fuser:p%40ss%3Aw0rd%21@ring-mqtt:8554/abc123_live"
    )


def test_env_fallback_encodes_the_at_sign(rec, monkeypatch):
    monkeypatch.setattr(rec, "RTSP_USER_ENV", "me@example.com")
    monkeypatch.setattr(rec, "RTSP_PASS_ENV", "hunter2")
    assert rec.rtsp_url("abc") == "rtsp://me%40example.com:hunter2@ring-mqtt:8554/abc_live"


def test_ring_mqtt_config_wins_over_the_environment(rec, monkeypatch):
    monkeypatch.setattr(rec, "RTSP_USER_ENV", "env-user")
    monkeypatch.setattr(rec, "RTSP_PASS_ENV", "env-pass")
    rec.RING_MQTT_CONFIG.write_text(json.dumps(
        {"livestream_user": "cfg-user", "livestream_pass": "cfg-pass"}))
    assert "cfg-user:cfg-pass@" in rec.rtsp_url("abc")


def test_a_corrupt_config_falls_back_to_the_environment(rec, monkeypatch):
    monkeypatch.setattr(rec, "RTSP_USER_ENV", "env-user")
    monkeypatch.setattr(rec, "RTSP_PASS_ENV", "env-pass")
    rec.RING_MQTT_CONFIG.write_text("{not json")
    assert "env-user:env-pass@" in rec.rtsp_url("abc")


def test_settings_defaults_apply_without_a_file(rec):
    settings = rec.load_settings()
    assert settings["record_motion"] is True
    assert settings["record_duration"] == 60


def test_settings_are_read_from_the_shared_file(rec):
    """The webapp writes this file; the recorder re-reads it on every event."""
    rec.SETTINGS_FILE.write_text(json.dumps({"record_duration": 120}))
    assert rec.load_settings()["record_duration"] == 120
    assert rec.load_settings()["record_ding"] is True


def test_recording_respects_the_motion_toggle(rec, monkeypatch):
    rec.SETTINGS_FILE.write_text(json.dumps({"record_motion": False}))
    started = []
    monkeypatch.setattr(rec.subprocess, "Popen", lambda *a, **k: started.append(a))

    rec.record("abc123", "motion")

    assert started == []


def test_recording_respects_the_ding_toggle(rec, monkeypatch):
    rec.SETTINGS_FILE.write_text(json.dumps({"record_ding": False}))
    started = []
    monkeypatch.setattr(rec.subprocess, "Popen", lambda *a, **k: started.append(a))

    rec.record("abc123", "ding")

    assert started == []


# ── Failure handling ──────────────────────────────────────────────────────────

class FakeProc:
    """Stands in for an ffmpeg process."""
    def __init__(self, returncode=0, stderr=b"", writes=None, out=None):
        self.returncode, self._stderr = returncode, stderr
        if writes is not None and out is not None:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(writes)

    def communicate(self, timeout=None):
        return b"", self._stderr

    def poll(self):
        return self.returncode

    def kill(self):
        pass


def test_a_nonzero_exit_is_a_failure(rec, monkeypatch, tmp_path):
    out = tmp_path / "clip.mp4"
    monkeypatch.setattr(rec.subprocess, "Popen",
                        lambda *a, **k: FakeProc(returncode=1, stderr=b"Connection refused"))
    ok, reason = rec.run_ffmpeg("cam", out, 5)
    assert ok is False
    assert "Connection refused" in reason


def test_an_empty_clip_is_a_failure(rec, monkeypatch, tmp_path):
    """ffmpeg can exit 0 having written nothing — that was logged as "saved"."""
    out = tmp_path / "clip.mp4"
    monkeypatch.setattr(rec.subprocess, "Popen",
                        lambda *a, **k: FakeProc(returncode=0, writes=b"tiny", out=out))
    ok, reason = rec.run_ffmpeg("cam", out, 5)
    assert ok is False
    assert "empty" in reason
    assert not out.exists(), "the stub file should be cleaned up"


def test_a_missing_file_is_a_failure(rec, monkeypatch, tmp_path):
    monkeypatch.setattr(rec.subprocess, "Popen", lambda *a, **k: FakeProc(returncode=0))
    ok, reason = rec.run_ffmpeg("cam", tmp_path / "clip.mp4", 5)
    assert ok is False and "no file" in reason


def test_a_real_clip_succeeds(rec, monkeypatch, tmp_path):
    out = tmp_path / "clip.mp4"
    payload = b"x" * (rec.MIN_CLIP_BYTES + 1)
    monkeypatch.setattr(rec.subprocess, "Popen",
                        lambda *a, **k: FakeProc(returncode=0, writes=payload, out=out))
    assert rec.run_ffmpeg("cam", out, 5) == (True, "")


def test_a_hung_ffmpeg_is_killed(rec, monkeypatch, tmp_path):
    class Hung(FakeProc):
        def communicate(self, timeout=None):
            if timeout is not None:
                raise rec.subprocess.TimeoutExpired("ffmpeg", timeout)
            return b"", b""

    monkeypatch.setattr(rec.subprocess, "Popen", lambda *a, **k: Hung())
    ok, reason = rec.run_ffmpeg("cam", tmp_path / "clip.mp4", 1)
    assert ok is False and "time limit" in reason


def test_recording_retries_before_giving_up(rec, monkeypatch, tmp_path):
    """Ring streams often are not up yet the instant an event fires."""
    monkeypatch.setattr(rec, "RETRY_DELAY", 0)
    monkeypatch.setattr(rec, "VIDEO_PATH", tmp_path)
    attempts = []

    def fail(device_id, out, duration):
        attempts.append(device_id)
        return False, "stream not ready"

    monkeypatch.setattr(rec, "run_ffmpeg", fail)
    rec.record("cam", "motion")
    for t in rec.threading.enumerate():
        if t is not rec.threading.current_thread():
            t.join(timeout=5)

    assert len(attempts) == rec.RECORD_ATTEMPTS


def test_a_full_disk_stops_recording(rec, monkeypatch, tmp_path):
    monkeypatch.setattr(rec, "VIDEO_PATH", tmp_path)
    monkeypatch.setattr(rec, "free_bytes", lambda path: 1024)
    started = []
    monkeypatch.setattr(rec, "run_ffmpeg", lambda *a: started.append(a) or (True, ""))

    rec.record("cam", "motion")

    assert started == []


def test_unknown_free_space_does_not_block_recording(rec, monkeypatch, tmp_path):
    monkeypatch.setattr(rec, "VIDEO_PATH", tmp_path)
    monkeypatch.setattr(rec, "free_bytes", lambda path: -1)
    monkeypatch.setattr(rec, "run_ffmpeg", lambda *a: (True, ""))
    rec.record("cam", "motion")
    for t in rec.threading.enumerate():
        if t is not rec.threading.current_thread():
            t.join(timeout=5)


def test_a_second_event_during_retries_does_not_start_a_second_recording(rec, monkeypatch, tmp_path):
    """Motion and ding arrive together on a doorbell press; one ffmpeg per stream."""
    monkeypatch.setattr(rec, "VIDEO_PATH", tmp_path)
    monkeypatch.setattr(rec, "free_bytes", lambda path: -1)
    release = rec.threading.Event()
    started = []

    def slow(device_id, out, duration):
        started.append(device_id)
        release.wait(5)
        return True, ""

    monkeypatch.setattr(rec, "run_ffmpeg", slow)
    rec.record("cam", "motion")
    rec.record("cam", "ding")
    release.set()
    for t in rec.threading.enumerate():
        if t is not rec.threading.current_thread():
            t.join(timeout=5)

    assert started == ["cam"]
    # Released afterwards, so the next event records again.
    assert "cam" not in rec._busy


def test_a_non_utf8_payload_does_not_crash_the_recorder(rec):
    class Msg:
        topic = "ring/loc/camera/cam/motion/state"
        payload = b"\xff\xfe"

    rec.on_message(None, None, Msg())     # must not raise


def test_clips_are_written_with_faststart(rec, monkeypatch, tmp_path):
    """Browsers stall on MP4s whose index sits at the end (PR #2)."""
    seen = {}

    class Proc:
        returncode = 1
        def communicate(self, timeout=None):
            return b"", b"stop"

    def popen(cmd, **kw):
        seen["cmd"] = cmd
        return Proc()

    monkeypatch.setattr(rec.subprocess, "Popen", popen)
    rec.run_ffmpeg("cam", tmp_path / "x.mp4", 5)
    cmd = seen["cmd"]
    assert cmd[cmd.index("-movflags") + 1] == "+faststart"
    assert cmd.index("-movflags") < cmd.index(str(tmp_path / "x.mp4"))


def test_clips_keep_their_sound(rec, monkeypatch, tmp_path):
    """A stream copy of ring-mqtt's AAC track writes no audio at all."""
    seen = {}

    class Proc:
        returncode = 1
        def communicate(self, timeout=None):
            return b"", b"stop"

    def popen(cmd, **kw):
        seen["cmd"] = cmd
        return Proc()

    monkeypatch.setattr(rec.subprocess, "Popen", popen)
    rec.run_ffmpeg("cam", tmp_path / "x.mp4", 5)
    cmd = seen["cmd"]
    assert cmd[cmd.index("-c:v") + 1] == "copy"
    assert cmd[cmd.index("-c:a") + 1] == "aac"
    assert "-c" not in cmd
    assert "-an" not in cmd

    # Switched off: no audio track at all.
    rec.SETTINGS_FILE.write_text(json.dumps({"record_audio": False}))
    rec.run_ffmpeg("cam", tmp_path / "x.mp4", 5)
    assert "-an" in seen["cmd"]
    assert "-c:a" not in seen["cmd"]


# ── Audit N-07, N-08, N-12 ────────────────────────────────────────────────────

@pytest.mark.parametrize("device_id", ["..", "../x", "a/b", ""])
def test_unsafe_device_ids_are_not_recorded(rec, monkeypatch, device_id):
    started = []
    monkeypatch.setattr(rec.subprocess, "Popen", lambda *a, **k: started.append(a))
    rec.record(device_id, "ding")
    assert started == []
    assert not rec.VIDEO_PATH.exists() or list(rec.VIDEO_PATH.iterdir()) == []


def test_a_disabled_camera_is_not_recorded(rec, monkeypatch):
    rec.SETTINGS_FILE.write_text(json.dumps({"disabled_cameras": ["abc123"]}))
    started = []
    monkeypatch.setattr(rec.subprocess, "Popen", lambda *a, **k: started.append(a))
    rec.record("abc123", "ding")
    assert started == []


@pytest.mark.parametrize("cfg", [
    {"livestream_user": "cfg-user"},
    {"livestream_pass": "cfg-pass"},
    {"livestream_user": "cfg-user", "livestream_pass": "cfg-pass"},
    {},
])
def test_recorder_and_webapp_pick_the_same_credentials(rec, app, ring_config, monkeypatch, cfg):
    monkeypatch.setattr(rec, "RTSP_USER_ENV", "env-user")
    monkeypatch.setattr(rec, "RTSP_PASS_ENV", "env-pass")
    monkeypatch.setattr(app, "RTSP_USER", "env-user")
    monkeypatch.setattr(app, "RTSP_PASS", "env-pass")
    ring_config(**cfg)
    rec.RING_MQTT_CONFIG.write_text(app.RING_MQTT_CONFIG.read_text())
    assert rec.rtsp_credentials() == app._rtsp_credentials()


# ── Broker login and the message about a finished clip ────────────────────────

class FakeClient:
    def __init__(self, *args, **kwargs):
        self.published = []
        self.login = None
        self.subscribed = []

    def publish(self, topic, payload, qos=0, retain=False):
        self.published.append((topic, json.loads(payload), qos, retain))

    def username_pw_set(self, user, password=None):
        self.login = (user, password)

    def subscribe(self, topic):
        self.subscribed.append(topic)

    def connect(self, *args):
        pass

    def loop_forever(self):
        pass


def _join_threads(rec):
    for t in rec.threading.enumerate():
        if t is not rec.threading.current_thread():
            t.join(timeout=5)


def _deliver(rec, client, kind="motion"):
    class Msg:
        topic = f"ring/loc/camera/cam/{kind}/state"
        payload = b"ON"

    rec.on_message(client, None, Msg())
    _join_threads(rec)


def test_a_finished_clip_is_announced(rec, monkeypatch):
    def save(device_id, out, duration):
        out.write_bytes(b"x" * 100)
        return True, ""

    monkeypatch.setattr(rec, "free_bytes", lambda path: -1)
    monkeypatch.setattr(rec, "run_ffmpeg", save)
    client = FakeClient()
    _deliver(rec, client, "ding")

    clip = next((rec.VIDEO_PATH / "cam").glob("*.mp4"))
    assert client.published == [("ring-off/cam/recording", {
        "device_id": "cam",
        "kind": "ding",
        "filename": clip.name,
        "path": f"cam/{clip.name}",
        "size": 100,
    }, 1, False)]


def test_a_failed_recording_is_not_announced(rec, monkeypatch):
    monkeypatch.setattr(rec, "RETRY_DELAY", 0)
    monkeypatch.setattr(rec, "free_bytes", lambda path: -1)
    monkeypatch.setattr(rec, "run_ffmpeg", lambda *a: (False, "stream not ready"))
    client = FakeClient()
    _deliver(rec, client)
    assert client.published == []


def test_a_failing_announcement_keeps_the_clip_and_frees_the_camera(rec, monkeypatch):
    def save(device_id, out, duration):
        out.write_bytes(b"x")
        return True, ""

    class Broken(FakeClient):
        def publish(self, *args, **kwargs):
            raise RuntimeError("queue full")

    monkeypatch.setattr(rec, "free_bytes", lambda path: -1)
    monkeypatch.setattr(rec, "run_ffmpeg", save)
    _deliver(rec, Broken())
    assert list((rec.VIDEO_PATH / "cam").glob("*.mp4"))
    assert "cam" not in rec._busy


@pytest.mark.parametrize("user, password, login", [
    ("", "", None),
    ("ring", "p@ss:word", ("ring", "p@ss:word")),
    ("ring", "", ("ring", None)),
])
def test_the_recorder_logs_in_to_the_broker(rec, monkeypatch, user, password, login):
    client = FakeClient()
    monkeypatch.setattr(rec, "MQTT_USER", user)
    monkeypatch.setattr(rec, "MQTT_PASSWORD", password)
    monkeypatch.setattr(rec.mqtt, "Client", lambda *a, **k: client)
    monkeypatch.setattr(rec, "cleanup_old_recordings", lambda: None)
    rec.main()
    assert client.login == login


def test_a_refused_login_is_logged_and_not_subscribed(rec, capsys):
    from paho.mqtt.packettypes import PacketTypes
    from paho.mqtt.reasoncodes import ReasonCode

    client = FakeClient()
    rec.on_connect(client, None, None, ReasonCode(PacketTypes.CONNACK, "Not authorized"))
    assert client.subscribed == []
    assert "MQTT_USER" in capsys.readouterr().out
    rec.on_connect(client, None, None, ReasonCode(PacketTypes.CONNACK, "Success"))
    assert len(client.subscribed) == 2
