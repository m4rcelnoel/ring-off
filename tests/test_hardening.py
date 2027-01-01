"""Regressions for the fixes from the December 2026 security audit (AUDIT.md)."""

import asyncio

import pytest
from starlette.websockets import WebSocketDisconnect


def client(app):
    from fastapi.testclient import TestClient
    return TestClient(app.app)      # no context manager: skips lifespan/MQTT


# ── K-01: device ids must not shape go2rtc.yaml or file paths ────────────────

@pytest.mark.parametrize("device_id", [
    'aaaaaa\n  pwned: exec:sh -c "id"#',
    "../../etc/x",
    "",
    "a b",
    "x" * 65,
])
def test_camera_config_rejects_unsafe_device_ids(app, device_id):
    app.ensure_go2rtc_config()
    before = app.GO2RTC_CONFIG.read_text()
    r = client(app).post("/api/cameras/config", json={
        "cameras": [{"device_id": device_id, "name": "Front", "enabled": True}]})
    assert r.status_code == 422
    assert app.GO2RTC_CONFIG.read_text() == before


def test_camera_config_accepts_ring_style_ids(app):
    r = client(app).post("/api/cameras/config", json={
        "cameras": [{"device_id": "aabbcc112233", "name": "Front", "enabled": True}]})
    assert r.status_code == 200
    assert app.go2rtc_streams() == {"front": "aabbcc112233"}


def test_auto_discovery_ignores_unsafe_device_ids(app):
    app.ensure_go2rtc_config()
    before = app.GO2RTC_CONFIG.read_text()
    app._check_auto_discovery("abc\n  pwned: exec:id")
    assert app.GO2RTC_CONFIG.read_text() == before


def test_rtsp_url_refuses_unsafe_device_ids(app):
    with pytest.raises(ValueError):
        app.rtsp_url("abc\nx")


def test_forget_device_cannot_escape_the_snapshot_dir(app):
    app.SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    victim = app.SNAPSHOT_DIR.parent / "victim.jpg"
    victim.write_bytes(b"x")
    app.forget_device("../victim")
    assert victim.exists()


# ── H-01: the HA token only goes to the URL it was entered for ───────────────

def _settings(app, **values):
    r = client(app).post("/api/settings", json=values)
    assert r.status_code == 200
    return app.load_settings()


def test_changing_the_ha_url_drops_the_saved_token(app):
    _settings(app, ha_url="http://ha.local:8123", ha_token="secret")
    assert _settings(app, ha_url="http://attacker:9000")["ha_token"] == ""


def test_keeping_the_ha_url_keeps_the_saved_token(app):
    _settings(app, ha_url="http://ha.local:8123", ha_token="secret")
    assert _settings(app, ha_url="http://ha.local:8123/")["ha_token"] == "secret"


def test_a_new_url_with_a_new_token_is_accepted(app):
    _settings(app, ha_url="http://ha.local:8123", ha_token="secret")
    assert _settings(app, ha_url="http://ha2.local:8123",
                     ha_token="other")["ha_token"] == "other"


# ── H-01: no cross-site WebSocket hijacking ───────────────────────────────────

@pytest.mark.parametrize("path", ["/ws/events", "/ws/video?src=front"])
def test_websockets_refuse_a_foreign_origin(app, path):
    with pytest.raises(WebSocketDisconnect) as exc:
        with client(app).websocket_connect(
                path, headers={"Origin": "http://evil.example"}) as ws:
            ws.receive_json()
    assert exc.value.code == 1008


def test_websocket_accepts_its_own_origin(app):
    # TestClient always sends Host: testserver.
    with client(app).websocket_connect(
            "/ws/events", headers={"Origin": "http://testserver"}) as ws:
        assert ws.receive_json()["type"] == "history"


def test_websocket_accepts_the_forwarded_host(app):
    with client(app).websocket_connect("/ws/events", headers={
            "Origin": "https://ring.example.com",
            "X-Forwarded-Host": "ring.example.com"}) as ws:
        assert ws.receive_json()["type"] == "history"


def test_websocket_accepts_configured_origins(app, monkeypatch):
    monkeypatch.setattr(app, "ALLOWED_ORIGINS", {"https://ring.example.com"})
    with client(app).websocket_connect(
            "/ws/events", headers={"Origin": "https://ring.example.com/"}) as ws:
        assert ws.receive_json()["type"] == "history"


def test_websocket_refuses_a_null_origin(app):
    with pytest.raises(WebSocketDisconnect):
        with client(app).websocket_connect(
                "/ws/events", headers={"Origin": "null"}) as ws:
            ws.receive_json()


# ── M-01: over-long passwords are a clear 422, not a 500 ─────────────────────

def test_set_password_rejects_more_than_72_bytes(app):
    r = client(app).post("/api/app/set-password", json={"password": "x" * 73})
    assert r.status_code == 422
    assert "72 bytes" in r.json()["detail"]
    assert not app.load_settings().get("app_password_hash")


def test_set_password_counts_bytes_not_characters(app):
    r = client(app).post("/api/app/set-password", json={"password": "ü" * 37})
    assert r.status_code == 422


def test_set_password_accepts_exactly_72_bytes(app):
    r = client(app).post("/api/app/set-password", json={"password": "x" * 72})
    assert r.status_code == 200


def test_login_rejects_more_than_72_bytes(app):
    asyncio.run(app.set_password(app.SetPasswordRequest(password="hunter2")))
    r = client(app).post("/api/app/login", json={"password": "x" * 100})
    assert r.status_code == 422


# ── N-09: broadcast survives clients joining or leaving mid-send ──────────────

def test_broadcast_tolerates_the_client_set_changing(app):
    received = []

    class Slow:
        def __init__(self, name):
            self.name = name
        async def send_json(self, message):
            received.append(self.name)
            # A client joining while this send is suspended.
            app.ws_clients.add(Slow(f"late-{self.name}"))
            await asyncio.sleep(0)

    app.ws_clients.clear()
    app.ws_clients.update({Slow("a"), Slow("b")})
    asyncio.run(app.broadcast({"type": "x"}))
    assert sorted(received) == ["a", "b"]
    app.ws_clients.clear()


# ── N-01: security headers ────────────────────────────────────────────────────

def test_responses_carry_security_headers(app):
    r = client(app).get("/api/app/status")
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["Referrer-Policy"] == "same-origin"
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]


def test_unauthenticated_responses_carry_security_headers_too(app):
    asyncio.run(app.set_password(app.SetPasswordRequest(password="hunter2")))
    r = client(app).get("/api/settings")
    assert r.status_code == 401
    assert r.headers["X-Frame-Options"] == "DENY"


# ── M-02: no SSRF into the stack's own services ───────────────────────────────

@pytest.mark.parametrize("url", [
    "http://go2rtc:1984/api/config",
    "http://ring-mqtt:55123/",
    "http://mosquitto:1883/",
    "http://localhost:8080/",
    "http://127.0.0.1:1984/",
    "http://[::1]/",
    "http://169.254.169.254/latest/meta-data/",
    "file:///etc/passwd",
    "gopher://example.com/",
])
def test_test_notification_refuses_internal_targets(app, url, monkeypatch):
    called = []
    monkeypatch.setattr(app.httpx, "AsyncClient",
                        lambda **kw: called.append(kw) or pytest.fail("fetched"))
    r = client(app).post("/api/setup/test-notification", json={"notify_url": url})
    assert r.status_code == 200
    assert r.json()["ok"] is False
    assert called == []


def test_names_resolving_to_internal_services_are_refused(app, monkeypatch):
    async def resolve(host):
        return {"172.20.0.5"} if host in ("go2rtc", "evil.example") else set()
    monkeypatch.setattr(app, "_resolve", resolve)
    error = asyncio.run(app.outbound_url_error("http://evil.example/x"))
    assert error is not None


def test_lan_addresses_stay_allowed(app):
    # Self-hosted ntfy/Gotify and Home Assistant live on the LAN.
    assert asyncio.run(app.outbound_url_error("http://192.168.1.20:8123")) is None
    assert asyncio.run(app.outbound_url_error("https://ntfy.sh/topic")) is None


def test_settings_refuse_internal_urls(app):
    r = client(app).post("/api/settings", json={"notify_url": "http://go2rtc:1984/api"})
    assert r.status_code == 400
    r = client(app).post("/api/settings", json={"ha_url": "http://ring-mqtt:55123"})
    assert r.status_code == 400


def test_error_bodies_are_not_echoed(app, monkeypatch):
    class Resp:
        status_code = 500
        text = "SECRET internal error page"

    class Client:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url, **kw): return Resp()

    monkeypatch.setattr(app.httpx, "AsyncClient", lambda **kw: Client())
    ok, detail = asyncio.run(app.post_notification("https://ntfy.example/t", "T", "B"))
    assert ok is False and detail == "HTTP 500"


def test_ha_errors_do_not_leak_details(app, monkeypatch):
    _settings(app, ha_url="http://192.168.1.20:8123", ha_token="secret")

    class Client:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def get(self, url, **kw): raise OSError("Connection refused [Errno 111]")

    monkeypatch.setattr(app.httpx, "AsyncClient", lambda **kw: Client())
    r = client(app).get("/api/ha/entities")
    assert r.status_code == 502
    assert "Errno" not in r.json()["detail"]


# ── M-03: strangers cannot lock the owner out ─────────────────────────────────

def _lock(app, password="hunter2"):
    asyncio.run(app.set_password(app.SetPasswordRequest(password=password)))


def test_a_known_device_logs_in_despite_a_lockout(app):
    _lock(app)
    owner = client(app)
    assert owner.post("/api/app/login", json={"password": "hunter2"}).status_code == 200
    assert owner.cookies.get(app.DEVICE_COOKIE)
    owner.post("/api/app/logout", json={})

    stranger = client(app)       # same IP ("testclient"), no device cookie
    for _ in range(app.LOGIN_MAX_TRIES):
        stranger.post("/api/app/login", json={"password": "wrong"})
    assert stranger.post("/api/app/login", json={"password": "hunter2"}).status_code == 429

    assert owner.post("/api/app/login", json={"password": "hunter2"}).status_code == 200


def test_a_device_cookie_has_its_own_failure_budget(app):
    _lock(app)
    device = client(app)
    device.post("/api/app/login", json={"password": "hunter2"})
    for _ in range(app.LOGIN_MAX_TRIES):
        assert device.post("/api/app/login", json={"password": "wrong"}).status_code == 401
    assert device.post("/api/app/login", json={"password": "hunter2"}).status_code == 429


def test_a_forged_device_cookie_is_ignored(app):
    _lock(app)
    stranger = client(app)
    stranger.cookies.set(app.DEVICE_COOKIE, "made-up")
    for _ in range(app.LOGIN_MAX_TRIES):
        stranger.post("/api/app/login", json={"password": "wrong"})
    fresh = client(app)
    assert fresh.post("/api/app/login", json={"password": "hunter2"}).status_code == 429


def test_changing_the_password_forgets_other_devices(app):
    _lock(app)
    other = client(app)
    other.post("/api/app/login", json={"password": "hunter2"})
    old_device = other.cookies.get(app.DEVICE_COOKIE)

    me = client(app)
    me.post("/api/app/login", json={"password": "hunter2"})
    me.post("/api/app/set-password",
            json={"password": "new-pass", "current_password": "hunter2"})
    assert app._trusted_device(old_device) is None
    assert app._trusted_device(me.cookies.get(app.DEVICE_COOKIE))


def test_stale_login_failures_are_pruned_for_every_client(app):
    stale = app.time.time() - app.LOGIN_WINDOW - 1
    app._login_attempts["ip:10.0.0.1"] = [stale]
    app._record_login_failure("ip:10.0.0.2")
    assert "ip:10.0.0.1" not in app._login_attempts


# ── M-04: sessions after a password change, logout, revoked WebSockets ───────

def test_password_change_keeps_the_changing_browser_logged_in(app):
    _lock(app)
    me, other = client(app), client(app)
    me.post("/api/app/login", json={"password": "hunter2"})
    other.post("/api/app/login", json={"password": "hunter2"})

    r = me.post("/api/app/set-password",
                json={"password": "new-pass", "current_password": "hunter2"})
    assert r.status_code == 200
    assert me.get("/api/settings").status_code == 200
    assert other.get("/api/settings").status_code == 401


def test_logout_closes_the_browsers_websocket(app):
    _lock(app)
    me = client(app)
    me.post("/api/app/login", json={"password": "hunter2"})
    with me.websocket_connect("/ws/events") as ws:
        assert ws.receive_json()["type"] == "history"
        ws.receive_json()                                    # device_states
        token = me.cookies.get(app.SESSION_COOKIE)
        app.app_sessions.pop(token)                          # revoked elsewhere
        asyncio.run(app.close_revoked_websockets())
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
        assert exc.value.code == 1008


def test_password_change_closes_other_websockets_but_not_mine(app):
    _lock(app)
    me, other = client(app), client(app)
    me.post("/api/app/login", json={"password": "hunter2"})
    other.post("/api/app/login", json={"password": "hunter2"})
    with me.websocket_connect("/ws/events") as mine, \
            other.websocket_connect("/ws/events") as theirs:
        for ws in (mine, theirs):
            ws.receive_json()
            ws.receive_json()
        me.post("/api/app/set-password",
                json={"password": "new-pass", "current_password": "hunter2"})
        with pytest.raises(WebSocketDisconnect):
            theirs.receive_json()
        assert len(app._ws_sessions) == 1
        assert list(app._ws_sessions.values()) == [me.cookies.get(app.SESSION_COOKIE)]


# ── N-02: no cross-site POSTs, with or without a body ─────────────────────────

@pytest.mark.parametrize("path", [
    "/api/setup/reset", "/api/setup/complete", "/api/app/logout", "/api/app/login",
])
def test_cross_site_posts_are_refused(app, path):
    r = client(app).post(path, headers={"Origin": "http://evil.example"},
                         data={"x": "1"})
    assert r.status_code == 403
    assert not app.load_settings().get("setup_complete")


def test_cross_site_posts_without_origin_are_refused_by_fetch_metadata(app):
    r = client(app).post("/api/setup/complete", headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403


def test_same_origin_posts_still_work(app):
    r = client(app).post("/api/setup/complete", json={},
                         headers={"Origin": "http://testserver",
                                  "Sec-Fetch-Site": "same-origin"})
    assert r.status_code == 200


def test_non_browser_clients_without_origin_still_work(app):
    assert client(app).post("/api/setup/complete", json={}).status_code == 200


def test_cross_site_gets_are_not_blocked(app):
    # Reads are not state changes; embedding /api/... cross-site is harmless here.
    r = client(app).get("/api/app/status", headers={"Origin": "http://evil.example"})
    assert r.status_code == 200


# ── N-04: blocking work stays off the event loop ─────────────────────────────

def _no_running_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return True
    return False


def test_saving_the_camera_selection_runs_in_a_worker_thread(app, monkeypatch):
    seen = []
    monkeypatch.setattr(app, "apply_camera_selection",
                        lambda *sel: seen.append(_no_running_loop()) or {"enabled": 0, "disabled": 0})
    r = client(app).post("/api/cameras/config", json={"cameras": []})
    assert r.status_code == 200
    assert seen == [True]


def test_credential_sync_only_runs_when_its_inputs_change(app, ring_config, monkeypatch):
    calls = []
    monkeypatch.setattr(app, "sync_go2rtc_credentials", lambda: calls.append(1))
    ring_config(livestream_user="u", livestream_pass="p")
    app.sync_go2rtc_credentials_if_changed()
    app.sync_go2rtc_credentials_if_changed()
    assert len(calls) == 1

    import os
    st = app.RING_MQTT_CONFIG.stat()
    os.utime(app.RING_MQTT_CONFIG, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    app.sync_go2rtc_credentials_if_changed()
    assert len(calls) == 2


class FakeRingAuth:
    """Replaces ring_doorbell's token fetch; `outcome` is a token or an exception."""
    outcome: object = None

    def __init__(self, user_agent, token, updater):
        self.updater = updater
        self.closed = False

    async def async_fetch_token(self, email, password, code=None):
        if isinstance(FakeRingAuth.outcome, BaseException):
            raise FakeRingAuth.outcome
        self.updater({"refresh_token": FakeRingAuth.outcome})

    async def async_close(self):
        self.closed = True


def test_ring_login_restarts_ring_mqtt_off_the_event_loop(app, monkeypatch):
    seen = []
    FakeRingAuth.outcome = "token-from-a-fake"
    monkeypatch.setattr(app, "Auth", FakeRingAuth)
    monkeypatch.setattr(app, "restart_ring_mqtt", lambda: seen.append(_no_running_loop()))
    r = client(app).post("/api/auth/ring", json={"email": "a@example.com", "password": "pw"})
    assert r.status_code == 200
    assert seen == [True]


# ── N-05: no internal error text in responses ────────────────────────────────

def test_rejected_ring_credentials_get_a_generic_message(app, monkeypatch):
    from ring_doorbell import AuthenticationError
    FakeRingAuth.outcome = AuthenticationError("invalid_grant: secret internals")
    monkeypatch.setattr(app, "Auth", FakeRingAuth)
    r = client(app).post("/api/auth/ring", json={"email": "a@example.com", "password": "pw"})
    assert r.status_code == 400
    assert r.json()["detail"] == "Ring rejected the email or password"


def test_ring_transport_errors_do_not_leak_details(app, monkeypatch):
    FakeRingAuth.outcome = OSError("Cannot connect to host 10.1.2.3:443")
    monkeypatch.setattr(app, "Auth", FakeRingAuth)
    r = client(app).post("/api/auth/ring", json={"email": "a@example.com", "password": "pw"})
    assert r.status_code == 502
    assert "10.1.2.3" not in r.text


def test_go2rtc_proxy_errors_do_not_leak_details(app, monkeypatch):
    monkeypatch.setattr(app, "GO2RTC_URL", "http://127.0.0.1:9")
    r = client(app).get("/proxy/go2rtc/video-rtc.js")
    assert r.status_code == 502
    assert r.json()["detail"] == "go2rtc unreachable"


# ── N-06: errors are reported, not turned into an empty list ─────────────────

def test_camera_list_reports_an_unreachable_go2rtc(app, monkeypatch):
    monkeypatch.setattr(app, "GO2RTC_URL", "http://127.0.0.1:9")
    r = client(app).get("/api/cameras")
    assert r.status_code == 502
    assert "go2rtc" in r.json()["detail"]
    assert "127.0.0.1" not in r.text


# ── N-07: a switched-off camera is off; messages use the camera's name ───────

def _store(app, **values):
    settings = app.load_settings()
    settings.update(values)
    app.save_settings(settings)


def test_a_disabled_camera_records_no_events(app, mqtt_handler):
    _store(app, disabled_cameras=["cam000001"])
    mqtt_handler("ring/loc/camera/cam000001/ding/state", "ON")
    mqtt_handler("ring/loc/camera/cam000001/snapshot/image", b"\xff\xd8jpeg")
    assert app.events == []
    assert "cam000001" not in app.snapshots

    mqtt_handler("ring/loc/camera/cam000002/ding/state", "ON")
    assert [e["device_id"] for e in app.events] == ["cam000002"]


def test_a_disabled_camera_sends_no_push(app, monkeypatch):
    sent = []

    async def capture(url, title, body):
        sent.append(body)
        return True, "HTTP 200"
    monkeypatch.setattr(app, "post_notification", capture)
    _store(app, notify_url="http://192.168.1.5/topic", disabled_cameras=["cam000001"])
    asyncio.run(app.send_notification({"device_id": "cam000001", "kind": "ding"}))
    assert sent == []


def test_push_messages_use_the_camera_name(app, monkeypatch):
    sent = []

    async def capture(url, title, body):
        sent.append(body)
        return True, "HTTP 200"
    monkeypatch.setattr(app, "post_notification", capture)
    _store(app, notify_url="http://192.168.1.5/topic",
              camera_names={"cam000001": "Front Door"})
    asyncio.run(app.send_notification({"device_id": "cam000001", "kind": "ding"}))
    assert sent == ["Doorbell rang at Front Door"]


def test_device_alerts_use_the_camera_name(app, mqtt_handler, monkeypatch):
    alerts = []
    monkeypatch.setattr(app, "schedule", lambda coro: alerts.append(coro.cr_frame.f_locals) or coro.close())
    monkeypatch.setattr(app, "_check_auto_discovery", lambda device_id: None)
    _store(app, camera_names={"cam000001": "Front Door"})
    mqtt_handler("ring/loc/camera/cam000001/info/state", '{"batteryLevel": 5}')
    mqtt_handler("ring/loc/camera/cam000001/status", "offline")
    bodies = [a["body"] for a in alerts if "body" in a]
    assert bodies == ["Battery at 5% on Front Door", "Connection lost to Front Door"]


# ── N-10: a cap on concurrent MJPEG ffmpeg processes ─────────────────────────

def test_mjpeg_streams_are_capped_and_slots_come_back(app, monkeypatch):
    import gc
    from fastapi import HTTPException

    async def device_id(name):
        return "abc123"

    async def chunks(src):
        yield b"frame"
    monkeypatch.setattr(app, "_get_device_id", device_id)
    monkeypatch.setattr(app, "_mjpeg_chunks", chunks)
    monkeypatch.setattr(app, "MAX_MJPEG_STREAMS", 2)

    async def scenario():
        first = await app.stream_mjpeg("front")
        second = await app.stream_mjpeg("front")
        with pytest.raises(HTTPException) as err:
            await app.stream_mjpeg("front")
        assert err.value.status_code == 503

        # A finished stream gives its slot back...
        assert [c async for c in first.body_iterator] == [b"frame"]
        assert app._mjpeg_open == 1
        # ...and so does one that was never iterated at all.
        del second
        gc.collect()
        assert app._mjpeg_open == 0

    asyncio.run(scenario())


# ── N-11: abandoned 2FA sign-ins do not keep the Ring password ───────────────

def _pending(app, sid, age):
    import time
    app.pending_auth[sid] = {"auth": FakeRingAuth(None, None, None), "email": "a@example.com",
                             "password": "ring-password", "created": time.time() - age}
    return app.pending_auth[sid]


def test_expired_2fa_sessions_are_dropped_and_their_password_cleared(app):
    old = _pending(app, "old", app.PENDING_AUTH_TTL + 1)
    _pending(app, "new", 0)
    app.prune_pending_auth()
    assert set(app.pending_auth) == {"new"}
    assert old["password"] is None


def test_unfinished_2fa_sessions_are_capped(app):
    for i in range(app.PENDING_AUTH_MAX + 2):
        _pending(app, f"s{i}", 100 - i)        # s0 is the oldest
    app.prune_pending_auth()
    assert len(app.pending_auth) == app.PENDING_AUTH_MAX
    assert "s0" not in app.pending_auth and "s1" not in app.pending_auth


def test_the_ttl_is_enforced_without_another_login(app):
    _pending(app, "old", app.PENDING_AUTH_TTL + 1)

    async def scenario():
        task = asyncio.create_task(app.prune_pending_auth_forever(interval=0.01))
        await asyncio.sleep(0.05)
        task.cancel()

    asyncio.run(scenario())
    assert app.pending_auth == {}


# ── N-12: one discovery call per info message ────────────────────────────────

def test_info_state_triggers_discovery_once(app, mqtt_handler, monkeypatch):
    calls = []
    monkeypatch.setattr(app, "_check_auto_discovery", calls.append)
    mqtt_handler("ring/loc/camera/cam000001/info/state", '{"batteryLevel": 80}')
    assert calls == ["cam000001"]


def test_mqtt_topics_with_unsafe_device_ids_are_ignored(app, mqtt_handler):
    mqtt_handler("ring/loc/camera/../ding/state", "ON")
    mqtt_handler("ring/loc/camera/../snapshot/image", b"\xff\xd8jpeg")
    mqtt_handler("ring/loc/camera/../info/state", '{"batteryLevel": 5}')
    assert app.events == []
    assert app.snapshots == {}
    assert app.device_states == {}
