"""Ring token storage, settings, recordings and the auth middleware."""

import asyncio
import json

import pytest
from fastapi import HTTPException


# ── Ring token ────────────────────────────────────────────────────────────────

def test_token_is_written_where_ring_mqtt_reads_it(app):
    """ring-mqtt loads the token from ring-state.json; config.json has no
    ring_token field, so writing it there left ring-mqtt unauthenticated
    while the dashboard reported success."""
    app.save_ring_token("TOKEN123")

    state = json.loads(app.RING_MQTT_STATE.read_text())
    assert state["ring_token"] == "TOKEN123"
    assert set(state) == {"ring_token", "systemId", "devices"}
    assert len(state["systemId"]) == 64, "ring-mqtt expects a sha256 hex systemId"


def test_saving_a_token_creates_the_directory(app):
    assert not app.RING_MQTT_STATE.parent.exists()
    app.save_ring_token("TOKEN123")
    assert app.RING_MQTT_STATE.exists()


def test_existing_state_is_preserved(app):
    app.RING_MQTT_STATE.parent.mkdir(parents=True)
    app.RING_MQTT_STATE.write_text(json.dumps(
        {"ring_token": "old", "systemId": "abc", "devices": {"d": 1}}))

    app.save_ring_token("new")

    state = json.loads(app.RING_MQTT_STATE.read_text())
    assert state["ring_token"] == "new"
    assert state["systemId"] == "abc"
    assert state["devices"] == {"d": 1}


def test_token_presence(app, ring_config):
    assert app.ring_token_present() is False
    app.save_ring_token("TOKEN123")
    assert app.ring_token_present() is True


def test_older_ring_mqtt_config_token_still_counts(app, ring_config):
    ring_config(ring_token="legacy")
    assert app.ring_token_present() is True


# ── Settings ──────────────────────────────────────────────────────────────────

def save(app, **overrides):
    request = app.SettingsRequest(**overrides)
    asyncio.run(app.save_settings_route(request))
    return app.load_settings()


def test_sound_can_be_switched_off_and_stays_off(app):
    assert asyncio.run(app.get_settings())["record_audio"] is True
    assert save(app, record_audio=False)["record_audio"] is False
    # An older open tab does not send the field.
    assert save(app)["record_audio"] is False
    assert asyncio.run(app.get_settings())["record_audio"] is False
    assert save(app, record_audio=True)["record_audio"] is True


def test_clip_duration_is_clamped(app):
    assert save(app, record_duration=5)["record_duration"] == 10
    assert save(app, record_duration=9000)["record_duration"] == 300


def test_retention_cannot_be_negative(app):
    assert save(app, retention_days=-5)["retention_days"] == 0


def test_battery_threshold_is_clamped(app):
    assert save(app, low_battery_threshold=0)["low_battery_threshold"] == 1
    assert save(app, low_battery_threshold=500)["low_battery_threshold"] == 100


def test_ha_token_is_kept_when_not_resubmitted(app):
    """The UI sends the token only when it changes."""
    save(app, ha_url="http://ha:8123", ha_token="secret")
    assert save(app, ha_url="http://ha:8123")["ha_token"] == "secret"


def test_settings_response_hides_the_ha_token(app):
    save(app, ha_url="http://ha:8123", ha_token="secret")
    body = asyncio.run(app.get_settings())
    assert body["ha_token_set"] is True
    assert "ha_token" not in body


# ── Recordings ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("device_id,filename", [
    ("..", "clip.mp4"),
    ("cam", "../../etc/passwd"),
    ("cam/nested", "clip.mp4"),
    ("cam", "a/b.mp4"),
])
def test_path_traversal_is_rejected(app, device_id, filename):
    with pytest.raises(HTTPException) as err:
        asyncio.run(app.delete_recording(device_id, filename))
    assert err.value.status_code == 400


def test_deleting_a_missing_clip_is_a_404(app):
    with pytest.raises(HTTPException) as err:
        asyncio.run(app.delete_recording("cam", "nope.mp4"))
    assert err.value.status_code == 404


def test_recordings_are_listed_with_their_kind(app):
    clips = app.VIDEO_PATH / "cam1"
    clips.mkdir(parents=True)
    (clips / "20260101_120000_motion.mp4").write_bytes(b"x")
    (clips / "20260101_130000_ding.mp4").write_bytes(b"yy")

    listed = {c["filename"]: c for c in asyncio.run(app.get_recordings())}

    assert listed["20260101_120000_motion.mp4"]["kind"] == "motion"
    assert listed["20260101_130000_ding.mp4"]["kind"] == "ding"
    assert listed["20260101_130000_ding.mp4"]["size"] == 2


def test_recordings_are_empty_without_a_video_directory(app):
    assert asyncio.run(app.get_recordings()) == []


# ── Auth middleware ───────────────────────────────────────────────────────────

def client(app):
    from fastapi.testclient import TestClient
    return TestClient(app.app)      # no context manager: skips lifespan/MQTT


def test_everything_is_open_without_a_password(app):
    assert client(app).get("/api/status").status_code == 200


def test_api_is_blocked_once_a_password_is_set(app):
    asyncio.run(app.set_password(app.SetPasswordRequest(password="hunter2")))
    assert client(app).get("/api/settings").status_code == 401


def test_login_endpoints_stay_reachable_when_locked(app):
    asyncio.run(app.set_password(app.SetPasswordRequest(password="hunter2")))
    assert client(app).get("/api/app/status").status_code == 200


def test_a_correct_password_unlocks_the_api(app):
    asyncio.run(app.set_password(app.SetPasswordRequest(password="hunter2")))
    session = client(app)

    assert session.post("/api/app/login", json={"password": "hunter2"}).status_code == 200
    assert session.get("/api/settings").status_code == 200


def test_a_wrong_password_is_rejected(app):
    asyncio.run(app.set_password(app.SetPasswordRequest(password="hunter2")))
    response = client(app).post("/api/app/login", json={"password": "wrong"})
    assert response.status_code == 401


def test_clearing_the_password_reopens_the_api(app):
    asyncio.run(app.set_password(app.SetPasswordRequest(password="hunter2")))
    asyncio.run(app.set_password(
        app.SetPasswordRequest(password="", current_password="hunter2")))
    assert client(app).get("/api/settings").status_code == 200


# ── Password changes ──────────────────────────────────────────────────────────

def test_changing_a_password_requires_the_current_one(app):
    """A session alone is not enough — a borrowed browser would qualify."""
    asyncio.run(app.set_password(app.SetPasswordRequest(password="hunter2")))
    with pytest.raises(HTTPException) as err:
        asyncio.run(app.set_password(app.SetPasswordRequest(password="new-one")))
    assert err.value.status_code == 403


def test_a_wrong_current_password_is_rejected(app):
    asyncio.run(app.set_password(app.SetPasswordRequest(password="hunter2")))
    with pytest.raises(HTTPException) as err:
        asyncio.run(app.set_password(
            app.SetPasswordRequest(password="new-one", current_password="guess")))
    assert err.value.status_code == 403


def test_the_first_password_needs_no_current_one(app):
    asyncio.run(app.set_password(app.SetPasswordRequest(password="hunter2")))
    assert app.load_settings()["app_password_hash"]


def test_changing_the_password_invalidates_existing_sessions(app):
    asyncio.run(app.set_password(app.SetPasswordRequest(password="hunter2")))
    session = client(app)
    session.post("/api/app/login", json={"password": "hunter2"})
    assert session.get("/api/settings").status_code == 200

    asyncio.run(app.set_password(
        app.SetPasswordRequest(password="different", current_password="hunter2")))

    assert session.get("/api/settings").status_code == 401


# ── Login throttling and session expiry ───────────────────────────────────────

def test_repeated_failures_lock_the_client_out(app):
    """Without this the bcrypt hash can be brute-forced at full speed."""
    asyncio.run(app.set_password(app.SetPasswordRequest(password="hunter2")))
    session = client(app)

    for _ in range(app.LOGIN_MAX_TRIES):
        assert session.post("/api/app/login", json={"password": "wrong"}).status_code == 401

    locked = session.post("/api/app/login", json={"password": "wrong"})
    assert locked.status_code == 429

    # Even the correct password is refused while locked out.
    assert session.post("/api/app/login", json={"password": "hunter2"}).status_code == 429


def test_a_successful_login_clears_the_failure_count(app):
    asyncio.run(app.set_password(app.SetPasswordRequest(password="hunter2")))
    session = client(app)

    session.post("/api/app/login", json={"password": "wrong"})
    session.post("/api/app/login", json={"password": "hunter2"})

    assert app._login_attempts == {}


def test_old_failures_fall_out_of_the_window(app, monkeypatch):
    asyncio.run(app.set_password(app.SetPasswordRequest(password="hunter2")))
    stale = app.time.time() - app.LOGIN_WINDOW - 1
    app._login_attempts["testclient"] = [stale] * app.LOGIN_MAX_TRIES
    assert app._login_blocked("testclient") is False


def test_an_expired_session_stops_working(app):
    asyncio.run(app.set_password(app.SetPasswordRequest(password="hunter2")))
    session = client(app)
    session.post("/api/app/login", json={"password": "hunter2"})
    assert session.get("/api/settings").status_code == 200

    for token in list(app.app_sessions):
        app.app_sessions[token] = app.time.time() - 1

    assert session.get("/api/settings").status_code == 401
    assert app.app_sessions == {}, "expired sessions should be pruned, not just refused"


# ── Pending 2FA sessions ──────────────────────────────────────────────────────

def test_abandoned_2fa_sessions_are_dropped(app):
    """They hold the Ring email and password in plaintext."""
    app.pending_auth["old"] = {"auth": None, "email": "a@b.c", "password": "secret",
                               "created": app.time.time() - app.PENDING_AUTH_TTL - 1}
    app.pending_auth["fresh"] = {"auth": None, "email": "a@b.c", "password": "secret",
                                 "created": app.time.time()}

    app.prune_pending_auth()

    assert "old" not in app.pending_auth
    assert "fresh" in app.pending_auth


# ── Settings cache ────────────────────────────────────────────────────────────

def test_settings_are_cached_between_reads(app):
    app.save_settings({**app.SETTINGS_DEFAULTS, "record_duration": 90})
    assert app.load_settings()["record_duration"] == 90
    assert app.load_settings()["record_duration"] == 90


def test_an_external_edit_is_picked_up(app):
    """settings.json is documented as hand-editable."""
    app.save_settings({**app.SETTINGS_DEFAULTS, "record_duration": 90})
    assert app.load_settings()["record_duration"] == 90

    import time as _time
    _time.sleep(0.01)
    app.SETTINGS_FILE.write_text(json.dumps({"record_duration": 120}))

    assert app.load_settings()["record_duration"] == 120


def test_callers_cannot_mutate_the_cache(app):
    app.save_settings({**app.SETTINGS_DEFAULTS, "record_duration": 90})
    first = app.load_settings()
    first["record_duration"] = 999
    assert app.load_settings()["record_duration"] == 90


# ── Version ───────────────────────────────────────────────────────────────────

def test_the_ring_user_agent_carries_the_app_version(app):
    """It was pinned at "ring-off/1.1" and never moved again."""
    assert app.USER_AGENT == f"ring-off/{app.APP_VERSION}"
    assert "1.1" not in app.USER_AGENT or app.APP_VERSION == "1.1"


def test_the_version_can_be_overridden_by_the_environment(app, monkeypatch):
    monkeypatch.setenv("APP_VERSION", "9.9.9")
    assert app._app_version() == "9.9.9"


def test_the_version_falls_back_to_dev(app, monkeypatch):
    monkeypatch.delenv("APP_VERSION", raising=False)
    monkeypatch.setattr(app, "__file__", "/nonexistent/main.py")
    assert app._app_version() == "dev"


# ── Home Assistant entity filter ──────────────────────────────────────────────

def test_the_default_filter_is_language_neutral(app):
    """It used to hardcode one German word from the author's own setup."""
    assert app.ha_filter_terms() == ["ring", "doorbell"]


def test_the_filter_is_configurable(app):
    app.save_settings({**app.SETTINGS_DEFAULTS, "ha_entity_filter": "Haustür, Klingel"})
    assert app.ha_filter_terms() == ["haustür", "klingel"]


def test_a_blank_filter_falls_back_to_the_default(app):
    app.save_settings({**app.SETTINGS_DEFAULTS, "ha_entity_filter": "  ,  "})
    assert app.ha_filter_terms() == ["ring", "doorbell"]


def test_entities_are_matched_on_id_and_friendly_name(app, monkeypatch):
    app.save_settings({**app.SETTINGS_DEFAULTS, "ha_url": "http://ha:8123",
                       "ha_token": "t", "ha_entity_filter": "haustür"})

    states = [
        {"entity_id": "binary_sensor.haustuer", "attributes": {"friendly_name": "Haustür"}},
        {"entity_id": "light.kitchen", "attributes": {"friendly_name": "Kitchen"}},
        {"entity_id": "sensor.haustür_battery", "attributes": {}},
    ]

    class Response:
        status_code = 200
        @staticmethod
        def json(): return states

    class Client:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def get(self, url, headers=None): return Response()

    monkeypatch.setattr(app.httpx, "AsyncClient", lambda **kw: Client())
    found = {e["entity_id"] for e in asyncio.run(app.get_ha_entities())}
    assert found == {"binary_sensor.haustuer", "sensor.haustür_battery"}


# ── Frontend cache headers ────────────────────────────────────────────────────

def test_index_is_revalidated_and_assets_are_immutable(tmp_path):
    """A cached index.html kept serving the old UI after an update."""
    import main
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html></html>")
    (tmp_path / "assets" / "index-abc123.js").write_text("console.log(1)")
    site = FastAPI()
    site.mount("/", main.FrontendFiles(directory=str(tmp_path), html=True))
    client = TestClient(site)

    assert client.get("/").headers["cache-control"] == "no-cache"
    assert "immutable" in client.get("/assets/index-abc123.js").headers["cache-control"]
