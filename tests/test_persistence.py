"""Event, snapshot and device persistence, and the recorder's failure handling."""

import json

import pytest


# ── Events ────────────────────────────────────────────────────────────────────

def test_events_survive_a_restart(app, mqtt_handler):
    """The feed was memory-only, so every container update emptied it."""
    mqtt_handler("ring/loc/camera/cam1/motion/state", "ON")
    assert app.EVENTS_FILE.exists()

    app.events.clear()
    app.load_events()

    assert len(app.events) == 1
    assert app.events[0]["device_id"] == "cam1"


def test_the_stored_feed_is_capped(app, mqtt_handler):
    for i in range(app.MAX_EVENTS + 25):
        mqtt_handler(f"ring/loc/camera/cam{i}/motion/state", "ON")
    assert len(json.loads(app.EVENTS_FILE.read_text())) == app.MAX_EVENTS


def test_a_corrupt_event_file_is_ignored(app):
    app.EVENTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    app.EVENTS_FILE.write_text("{not json")
    app.load_events()
    assert app.events == []


def test_loading_events_without_a_file_is_harmless(app):
    app.load_events()
    assert app.events == []


# ── Snapshots ─────────────────────────────────────────────────────────────────

def test_snapshots_survive_a_restart(app, mqtt_handler):
    """Thumbnails 404'd after a restart until MQTT happened to republish."""
    jpeg = b"\xff\xd8\xff\xe0 image data"
    mqtt_handler("ring/loc/camera/cam1/snapshot/image", jpeg)

    app.snapshots.clear()
    app.load_snapshots()

    assert app.snapshots["cam1"] == jpeg


def test_a_newer_snapshot_replaces_the_stored_one(app, mqtt_handler):
    mqtt_handler("ring/loc/camera/cam1/snapshot/image", b"\xff\xd8old")
    mqtt_handler("ring/loc/camera/cam1/snapshot/image", b"\xff\xd8new")

    app.snapshots.clear()
    app.load_snapshots()

    assert app.snapshots["cam1"] == b"\xff\xd8new"


# ── Devices ───────────────────────────────────────────────────────────────────

CHIME = "ring/loc/chime/chime1/info/state"


def restart(app):
    app.device_states.clear()
    app._device_seen.clear()
    app.load_devices()


def test_chimes_and_battery_survive_a_restart(app, mqtt_handler):
    """ring-mqtt repeats them only every five minutes, so chimes were gone."""
    mqtt_handler(CHIME, json.dumps({"wirelessSignal": -50, "wirelessNetwork": "home"}))
    mqtt_handler("ring/loc/camera/cam1/info/state", json.dumps({"batteryLevel": 49}))
    before = json.loads(json.dumps(app.device_states))

    restart(app)

    assert app.device_states == before
    assert app.device_states["chime1"]["type"] == "chime"


def test_a_device_not_seen_for_a_week_is_not_restored(app, mqtt_handler):
    """Otherwise a chime removed from the Ring account would stay forever."""
    mqtt_handler(CHIME, "{}")
    stored = json.loads(app.DEVICES_FILE.read_text())
    stored["chime1"]["seen"] -= app.DEVICE_MAX_AGE + 1
    app.DEVICES_FILE.write_text(json.dumps(stored))

    restart(app)
    assert app.device_states == {}

    mqtt_handler(CHIME, "{}")
    assert "chime1" in app.device_states


def test_unchanged_reports_are_not_written_every_time(app, mqtt_handler, monkeypatch):
    writes = []
    monkeypatch.setattr(app, "save_devices", lambda: writes.append(1))
    mqtt_handler(CHIME, json.dumps({"wirelessSignal": -50}))
    mqtt_handler(CHIME, json.dumps({"wirelessSignal": -50}))
    assert len(writes) == 1
    mqtt_handler(CHIME, json.dumps({"wirelessSignal": -60}))
    assert len(writes) == 2
    # Now and then anyway: the age decides whether it is restored.
    app._device_seen["chime1"] -= app.DEVICE_SAVE_INTERVAL + 1
    mqtt_handler(CHIME, json.dumps({"wirelessSignal": -60}))
    assert len(writes) == 3


def test_a_switched_off_camera_is_not_restored(app, mqtt_handler):
    mqtt_handler("ring/loc/camera/cam1/info/state", json.dumps({"batteryLevel": 49}))
    app.save_settings({**app.load_settings(), "disabled_cameras": ["cam1"]})
    restart(app)
    assert app.device_states == {}


def test_forgetting_a_device_also_removes_it_from_disk(app, mqtt_handler):
    mqtt_handler("ring/loc/camera/cam1/info/state", json.dumps({"batteryLevel": 49}))
    app.forget_device("cam1")
    assert json.loads(app.DEVICES_FILE.read_text()) == {}


def test_signing_in_again_starts_with_no_devices(app, mqtt_handler):
    """The chimes of another Ring account must not linger."""
    mqtt_handler(CHIME, "{}")
    app.save_ring_token("token")
    restart(app)
    assert app.device_states == {}


@pytest.mark.parametrize("content", [
    "{not json", "[]", '{"a": 1}', '{"a": {"seen": "x", "state": {}}}',
    '{"a": {"seen": 9999999999, "state": {"type": "other"}}}'])
def test_a_damaged_device_file_is_ignored(app, content):
    app.DEVICES_FILE.parent.mkdir(parents=True, exist_ok=True)
    app.DEVICES_FILE.write_text(content)
    app.load_devices()
    assert app.device_states == {}


# ── Forgetting a device ───────────────────────────────────────────────────────

def test_disabling_a_camera_clears_its_state(app, mqtt_handler):
    mqtt_handler("ring/loc/camera/cam1/info/state", json.dumps({"batteryLevel": 10}))
    mqtt_handler("ring/loc/camera/cam1/snapshot/image", b"\xff\xd8jpeg")
    mqtt_handler("ring/loc/camera/cam1/status", "offline")
    assert "cam1" in app.device_states

    app.forget_device("cam1")

    assert "cam1" not in app.device_states
    assert "cam1" not in app.snapshots
    assert "cam1" not in app._device_availability
    assert "cam1" not in app._low_battery_notified
    assert not (app.SNAPSHOT_DIR / "cam1.jpg").exists()
