"""Language files, translated push messages and translatable API errors."""

import asyncio
import json
import re
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_locales  # noqa: E402
import i18n  # noqa: E402

SOURCE = {
    "a": "Hello {name}",
    "b": "Run <code>x</code>",
    "n_one": "{count} camera",
    "n_other": "{count} cameras",
}


# ── The files that ship ──────────────────────────────────────────────────────

def test_shipped_language_files_have_no_errors(capsys):
    assert check_locales.main() == 0, capsys.readouterr().out


def test_every_english_text_is_used():
    """A key nobody uses is work for every translator and shown to no one."""
    code = "\n".join(p.read_text() for p in [
        ROOT / "webapp" / "main.py",
        *(ROOT / "webapp" / "frontend" / "src").rglob("*.ts*"),
    ])
    unused = [
        key for key in check_locales.load(i18n.LOCALES_DIR / "en.json")
        if f'"{(stem := check_locales.PLURAL.sub("", key))}"' not in code
        and f"'{stem}'" not in code
        and not re.fullmatch(r"preflight\.(mqtt|ring_mqtt|go2rtc|config|videos)", key)
    ]
    assert unused == []


def test_every_key_the_backend_uses_exists():
    code = (ROOT / "webapp" / "main.py").read_text()
    used = set(re.findall(r'"((?:errors|push|preflight|devices)\.\w+)"', code))
    used.discard("devices.json")   # a file name, not a text
    used |= {f"preflight.{k}" for k in re.findall(r'\badd\("(\w+)"', code)}
    assert len(used) > 40
    assert used - set(i18n.LANGUAGES["en"]) == set()


# ── The check contributors get ───────────────────────────────────────────────

@pytest.mark.parametrize("texts, complaint", [
    ({"zzz": "x"}, "unknown key"),
    ({"a": "Bonjour"}, "{name} is missing"),
    ({"a": "Bonjour {name} {nom}"}, "{nom} does not exist"),
    ({"b": "Lance x"}, "tags"),
    ({"b": "<code>x</code><a href='//evil'>y</a>"}, "tags"),
    ({"a": 5}, "text in quotes"),
    ({"a_few": "{name}"}, "unknown key"),
])
def test_check_finds_mistakes(texts, complaint):
    errors, _ = check_locales.check(SOURCE, texts)
    assert len(errors) == 1 and complaint in errors[0]


def test_check_accepts_other_plural_forms_and_reports_missing_texts():
    errors, missing = check_locales.check(SOURCE, {
        "a": "", "n_one": "jedna kamera", "n_few": "{count} kamery",
        "n_many": "{count} kamer", "n_other": "{count} kamery"})
    assert errors == []
    assert missing == ["a", "b"]


@pytest.mark.parametrize("name, content, code", [
    ("fr.json", '{"a": "Bonjour {name}"}', 0),      # incomplete is fine
    ("pt-BR.json", "{}", 0),
    ("french.json", "{}", 1),
    ("fr.json", '{"a": "x",}', 1),
    ("fr.json", '{"a": "{name}", "a": "{name}"}', 1),
    ("fr.json", '[]', 1),
])
def test_check_exit_code(tmp_path, monkeypatch, name, content, code):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    (tmp_path / "en.json").write_text(json.dumps(SOURCE))
    (tmp_path / name).write_text(content)
    assert check_locales.main(tmp_path) == code


# ── Looking up texts ─────────────────────────────────────────────────────────

@pytest.fixture
def french(monkeypatch):
    """An unfinished third language, as a contributor would add it."""
    monkeypatch.setitem(i18n.LANGUAGES, "fr", {
        "push.ding_body": "On sonne : {camera}",
        "push.motion_title": "{camera.__class__} {0}",
    })


def test_missing_texts_fall_back_to_english(french):
    assert i18n.translate("fr", "push.ding_body", camera="Porte") == "On sonne : Porte"
    assert i18n.translate("fr", "push.ding_title") == "Doorbell"
    assert i18n.translate("xx", "push.ding_title") == "Doorbell"


def test_placeholders_are_plain_substitution(french):
    # A contributed file must not reach into objects, and a camera named like
    # a placeholder must not be expanded again.
    assert i18n.translate("fr", "push.motion_title", camera="x") == "{camera.__class__} {0}"
    assert i18n.translate("en", "push.ding_body", camera="{camera}") == "Doorbell rang at {camera}"


def test_a_broken_file_does_not_stop_the_app(tmp_path, monkeypatch):
    (tmp_path / "en.json").write_text('{"a": {"b": "x", "c": ""}}')
    (tmp_path / "fr.json").write_text("{oops")
    (tmp_path / "it.json").write_text("[]")
    monkeypatch.setattr(i18n, "LOCALES_DIR", tmp_path)
    assert i18n._load() == {"en": {"a.b": "x"}}


# ── Push messages ────────────────────────────────────────────────────────────

@pytest.fixture
def pushes(app, monkeypatch):
    sent = []

    async def capture(url, title, body):
        sent.append((title, body))
        return True, "HTTP 200"
    monkeypatch.setattr(app, "post_notification", capture)
    return sent


@pytest.mark.parametrize("language, expected", [
    ("",   ("Doorbell", "Doorbell rang at Haustür")),
    ("de", ("Es hat geklingelt", "Es hat geklingelt: Haustür")),
    ("xx", ("Doorbell", "Doorbell rang at Haustür")),   # its file was removed
])
def test_push_uses_the_chosen_language(app, pushes, language, expected):
    app.save_settings({**app.SETTINGS_DEFAULTS, "notify_url": "https://ntfy.sh/t",
                       "notify_language": language, "camera_names": {"cam1": "Haustür"}})
    asyncio.run(app.send_notification({"device_id": "cam1", "kind": "ding"}))
    assert pushes == [expected]


def test_unnamed_devices_are_translated_too(app):
    settings = {**app.SETTINGS_DEFAULTS, "notify_language": "de"}
    assert app.device_label("c1", settings) == "Kamera c1"
    assert app.device_label("c1", settings, "chime") == "Gong c1"
    assert app.device_label("c1", dict(app.SETTINGS_DEFAULTS)) == "camera c1"


@pytest.mark.parametrize("title, header", [
    ("Doorbell", "Doorbell"),
    ("Tür", "=?UTF-8?B?VMO8cg==?="),
])
def test_ntfy_title_survives_non_ascii(app, monkeypatch, title, header):
    seen = []
    real = httpx.AsyncClient

    def handler(request):
        seen.append(request.headers["title"])
        return httpx.Response(200)
    monkeypatch.setattr(app.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(handler)))
    ok, _ = asyncio.run(app.post_notification("https://ntfy.example/t", title, "Körper"))
    assert ok and seen == [header]


# ── API ──────────────────────────────────────────────────────────────────────

def test_notify_language_is_saved_kept_and_checked(app):
    client = TestClient(app.app)
    assert client.get("/api/settings").json()["notify_language"] == ""

    assert client.post("/api/settings", json={"notify_language": "de"}).status_code == 200
    # A tab opened before the update does not send the field.
    assert client.post("/api/settings", json={}).status_code == 200
    assert client.get("/api/settings").json()["notify_language"] == "de"

    r = client.post("/api/settings", json={"notify_language": "../../etc"})
    assert r.status_code == 400
    assert r.json()["code"] == "errors.unknown_language"


def test_test_notification_uses_the_language_on_screen(app, pushes):
    r = TestClient(app.app).post("/api/setup/test-notification", json={
        "notify_url": "https://ntfy.sh/t", "notify_language": "de"})
    assert r.json() == {"ok": True, "detail": "HTTP 200", "detail_message": None}
    assert pushes == [("Ring Off", "Testnachricht – Benachrichtigungen funktionieren.")]


def test_errors_carry_english_text_and_key(app):
    r = TestClient(app.app).post("/api/settings", json={"ha_url": "ftp://x"})
    assert r.status_code == 400
    assert r.json() == {
        "detail": "Home Assistant URL: Only http:// and https:// URLs are allowed",
        "code": "errors.invalid_url",
        "params": {
            "field": {"code": "errors.field_ha_url", "params": {}},
            "reason": {"code": "errors.url_scheme", "params": {}},
        },
    }


def test_the_middleware_answers_with_a_key_too(app):
    app.save_settings({**app.SETTINGS_DEFAULTS, "app_password_hash": "x"})
    r = TestClient(app.app).get("/api/settings")
    assert (r.status_code, r.json()["code"]) == (401, "errors.not_authenticated")


def test_dashboard_names_unnamed_cameras_like_the_wizard(app, monkeypatch):
    real = httpx.AsyncClient
    streams = {name: {"producers": [{"url": f"rtsp://x/{device}_live"}]} for name, device in [
        ("camera_def456", "abc123def456"), ("garden_cam", "gard00000001")]}
    monkeypatch.setattr(app.httpx, "AsyncClient", lambda **kw: real(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=streams))))
    unnamed, by_hand = asyncio.run(app.get_cameras())
    assert unnamed["name"] == "Camera DEF456"
    assert unnamed["name_message"] == {
        "code": "devices.default_camera", "params": {"id": "DEF456"}}
    # A stream somebody added to go2rtc.yaml keeps the name they gave it.
    assert (by_hand["name"], by_hand["name_message"]) == ("Garden Cam", None)


def test_preflight_hints_and_default_names_are_translatable(app):
    app.device_states["abc123def456"] = {"id": "abc123def456", "type": "camera"}
    app.device_states["chime0001"] = {"id": "chime0001", "type": "chime"}
    client = TestClient(app.app)

    checks = {c["key"]: c for c in client.get("/api/setup/preflight").json()["checks"]}
    assert checks["mqtt"]["label_message"] == {"code": "preflight.mqtt", "params": {}}
    assert checks["mqtt"]["hint_message"]["code"] == "preflight.mqtt_down"
    assert checks["videos"]["hint_message"] is None

    found = client.get("/api/setup/discovered").json()
    assert found["cameras"][0]["name"] == "Camera DEF456"
    assert found["cameras"][0]["name_message"] == {
        "code": "devices.default_camera", "params": {"id": "DEF456"}}
    assert found["chimes"][0]["name_message"]["params"] == {"id": "0001"}

    app.save_settings({**app.SETTINGS_DEFAULTS, "camera_names": {"abc123def456": "Tür"}})
    assert client.get("/api/cameras/config").json()[0]["name_message"] is None
