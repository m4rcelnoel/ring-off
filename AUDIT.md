# Audit Ring Off – Sicherheit, Bugs, Betrieb

Stand: 18.12.2026 · Branch `staging` (Commit `462ab4a`) · geprüft: `webapp/`, `recorder/`, `config/`, Compose-Dateien, CI, Frontend

---

## 1. Zusammenfassung

**Überblick.** Ring Off ist eine selbst gehostete Docker-Compose-Anwendung für Ring-Türklingeln. Ein FastAPI-Backend (`webapp/main.py`, ~2000 Zeilen, Python 3.11) liefert ein React/Vite/TypeScript-Frontend aus und stellt REST- und WebSocket-Endpunkte bereit (Einstellungen, Ring-Login mit 2FA, Kameras, Events, Aufnahmen, Home-Assistant-Proxy, go2rtc-Proxy). Gerätedaten kommen über `ring-mqtt` (Ring-Cloud → MQTT/RTSP) und einen anonymen Mosquitto-Broker. Live-Video läuft über `go2rtc` (WebRTC auf Port 8555), Clips nimmt ein eigener `recorder`-Dienst mit ffmpeg auf. Zustand wird in JSON-Dateien gespeichert (`settings.json`, `events.json`, `go2rtc.yaml`, `ring-state.json`), Sessions und Login-Versuche nur im Speicher. Es gibt genau eine Rolle: wer das optionale App-Passwort kennt, oder ohne Passwort jeder, der Port 8080 erreicht. Externe Dienste sind die Ring-Cloud, optional Home Assistant und ntfy/Gotify. Nur 8080 und 8555 sind veröffentlicht.

**Gesamteindruck.** Der Code ist sorgfältig kommentiert, viele frühere Probleme sind schon behoben: Path Traversal bei Aufnahmen, offener go2rtc-Proxy, Docker-Socket, atomare Settings-Writes, WebSocket-Authentifizierung. 184 Tests laufen grün, und Dependency-Audits finden nichts. Die Schwachstelle ist das Vertrauensmodell: Das App-Passwort ist optional, und der Wizard bietet „Leave blank to skip“ an. Ohne Passwort ist die komplette API für jeden im LAN offen, einschließlich eines Eingabefelds, über das sich bestätigt Code als root ausführen lässt. Dazu kommen kleinere Bugs rund um Passwörter und Sessions.

**Anzahl je Schweregrad**

| Kritisch | Hoch | Mittel | Niedrig |
|---|---|---|---|
| 1 | 1 | 4 | 12 |

**Die 5 dringendsten Punkte**

1. **K-01:** `device_id` aus `POST /api/cameras/config` wird ungeprüft in `go2rtc.yaml` geschrieben. Per Zeilenumbruch lässt sich eine `exec:`-Quelle einschleusen. Nach dem nächsten go2rtc-Neustart läuft beliebiger Code als **root** im go2rtc-Container. Ohne App-Passwort geht das ohne jede Authentifizierung.
2. **H-01:** Ohne App-Passwort ist alles für jeden im LAN offen. Bestätigt: Der Home-Assistant-Token lässt sich auf einen fremden Server umleiten, und der Event-WebSocket nimmt Verbindungen von beliebigen Origins an (Cross-Site WebSocket Hijacking).
3. **M-01:** Passwörter über 72 Byte führen zu HTTP 500 beim Setzen und beim Login. Die UI zeigt dann „Unexpected token 'I' … is not valid JSON“. Ursache ist das ungepinnte `bcrypt>=4.0`, das jetzt als 5.x installiert wird.
4. **M-02:** SSRF über `POST /api/setup/test-notification` und `ha_url`: Das Backend schickt Anfragen an interne Dienste (go2rtc-API, ring-mqtt) und spiegelt Fehlerantworten zurück.
5. **M-03 / M-04:** Login-Sperre und Session-Handling. Die IP-basierte Sperre blockiert auch das richtige Passwort, und hinter einem Reverse Proxy kann jeder den Besitzer aussperren. Nach einem Passwortwechsel bleibt die UI in einem kaputten Zustand. Einen Logout-Button gibt es nicht.

---

## 2. Übersichtstabelle

| ID | Schweregrad | Kategorie | Titel | Datei:Zeile | Status | Aufwand |
|---|---|---|---|---|---|---|
| K-01 | Kritisch | Sicherheit / Injection | YAML-Injection in go2rtc.yaml → Codeausführung als root im go2rtc-Container | webapp/main.py:634 | Bestätigt | S |
| H-01 | Hoch | Sicherheit / AuthN | Ohne App-Passwort komplette API offen (HA-Token-Abfluss, CSWSH, Ring-Konto tauschen) | webapp/main.py:887 | Bestätigt | M |
| M-01 | Mittel | Bug / Abhängigkeit | Passwörter > 72 Byte → HTTP 500, unverständliche UI-Meldung | webapp/main.py:1038, 1072 | Bestätigt | S |
| M-02 | Mittel | Sicherheit / SSRF | SSRF über Test-Benachrichtigung und HA-URL, Fehlerantworten werden gespiegelt | webapp/main.py:1264, 1477 | Bestätigt | S |
| M-03 | Mittel | Sicherheit / Rate-Limit | Login-Sperre pro IP sperrt auch korrektes Passwort; hinter Proxy globale Aussperrung | webapp/main.py:1033 | Bestätigt (Proxy-Fall: Verdacht) | S |
| M-04 | Mittel | Frontend / Session | Kein Logout, keine Reaktion auf 401, offene WebSockets überleben Session-Widerruf | webapp/frontend/src/components/Dashboard.tsx:69 | Bestätigt | M |
| N-01 | Niedrig | Sicherheit / Header | Keine Security-Header (CSP, X-Frame-Options, nosniff) | webapp/main.py:1959 | Bestätigt | S |
| N-02 | Niedrig | Sicherheit / CSRF | CSRF auf Endpunkte ohne Body; ältere FastAPI-Versionen erlauben JSON-CSRF | webapp/main.py:1275, 1283 | Bestätigt / Verdacht | S |
| N-03 | Niedrig | Infrastruktur | Container laufen als root, Fremd-Images und Python-Abhängigkeiten ungepinnt | webapp/Dockerfile:28, docker-compose.yml:22 | Bestätigt | S |
| N-04 | Niedrig | Performance | Blockierende Sync-I/O (httpx, Dateien, Docker) im Event-Loop | webapp/main.py:536, 1362 | Bestätigt (Code) | M |
| N-05 | Niedrig | Fehlerbehandlung | Interne Fehlermeldungen werden an den Client gegeben | webapp/main.py:1332, 1494 | Bestätigt | S |
| N-06 | Niedrig | Fehlerbehandlung | Verschluckte Fehler: Kamera-Liste leer statt Fehler, Löschfehler ignoriert | webapp/main.py:1388 | Bestätigt | S |
| N-07 | Niedrig | Bug / Logik | Ausgeblendete Kameras lösen weiter Events, Push und Aufnahmen aus; Push nennt Geräte-ID statt Namen | webapp/main.py:764 | Bestätigt (Absicht: Verdacht) | S |
| N-08 | Niedrig | Sicherheit / Pfade | Ungeprüfte `device_id` in Dateipfaden (Snapshot-Löschung, Recorder-Verzeichnis) | webapp/main.py:255, recorder/recorder.py:174 | Bestätigt (Code) | S |
| N-09 | Niedrig | Bug / Race | `broadcast()` iteriert über `ws_clients` über `await` hinweg | webapp/main.py:349 | Verdacht | S |
| N-10 | Niedrig | Ressourcen | Unbegrenzte ffmpeg-Prozesse pro `/stream/…`-Request, unbegrenztes `_login_attempts` | webapp/main.py:1614, 114 | Bestätigt (Code) | S |
| N-11 | Niedrig | Datenschutz | Ring-Passwort einer abgebrochenen 2FA bleibt unbegrenzt im Speicher | webapp/main.py:1004, 1328 | Bestätigt (Code) | S |
| N-12 | Niedrig | Wartbarkeit | Doppelter Code, divergierende RTSP-Credential-Logik, Lücken bei Tests und Lint | webapp/main.py:799/853, recorder/recorder.py:30 | Bestätigt | M |

---

## 3. Details je Befund

### K-01 · Kritisch · YAML-Injection in go2rtc.yaml → Codeausführung als root

**Problem.** `apply_camera_selection()` baut aus der vom Client gelieferten `device_id` eine Zeile und schreibt sie unescaped in `config/go2rtc.yaml`. Ein Zeilenumbruch in `device_id` erzeugt einen zusätzlichen Stream-Eintrag mit beliebiger Quelle, auch `exec:`. go2rtc führt `exec:`-Quellen aus Konfigurationsdateien aus.

**Fundstelle.** `webapp/main.py:633–656`
```python
src = rtsp_url(sel.device_id, GO2RTC_RTSP_HOST)          # device_id ungeprüft
entry = f"  {slug}: {src}\n"
...
GO2RTC_CONFIG.write_text("".join(out))
```
`CameraSelection.device_id: str` (Zeile 953) hat keine Validierung. Derselbe Muster-Schreibvorgang steht in `_check_auto_discovery()` (Zeile 706), dort mit `device_id` aus MQTT-Topics.

**Nachweis (praktisch nachgestellt, isolierte Umgebung, ohne App-Passwort).**
1. Request:
   ```bash
   curl -XPOST http://127.0.0.1:28080/api/cameras/config -H 'Content-Type: application/json' \
     --data-binary '{"cameras":[{"device_id":"aaaaaa\n  pwned: exec:sh -c \"id > /tmp/pwned_by_audit; sleep 30\"#","name":"Front","enabled":true}]}'
   ```
   Antwort `{"enabled":1,"disabled":0}`. `go2rtc.yaml` enthält danach die Zeile `pwned: exec:sh -c "id > /tmp/pwned_by_audit; …"#_live`.
2. go2rtc-Container neu gestartet, wie bei Host-Neustart oder `docker compose pull && up -d`.
3. Stream ausgelöst über den App-eigenen Proxy `ws://…/ws/video?src=pwned` (Skript `audit/ws_trigger.py pwned`).
4. **Erwartet:** Request wird abgewiesen (400). **Tatsächlich:** `/tmp/pwned_by_audit` im go2rtc-Container enthält `uid=0(root) gid=0(root) …`.

Gegenprüfung: Mit gesetztem App-Passwort liefert derselbe Request ohne Session `401`. Die Lücke ist dann nur noch für angemeldete Nutzer erreichbar. Ohne Passwort, und das erlaubt der Wizard ausdrücklich, reicht LAN-Zugriff. Die Hintertür bleibt in der Datei liegen und wird beim nächsten Update aktiv. Die Einstufung bleibt deshalb **Kritisch**.

**Auswirkung.** Ein Gerät im selben Netz, etwa ein kompromittiertes IoT-Gerät oder ein Gast im WLAN, schreibt einmalig den Eintrag. Beim nächsten Neustart oder Update läuft sein Code als root im go2rtc-Container. Von dort erreicht er den anonymen MQTT-Broker (Events fälschen, mitlesen), die RTSP-Streams aller Kameras und das Internet. Er kann also Kamerabilder ausleiten und Daten verändern.

**Lösung.**
```python
DEVICE_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")

class CameraSelection(BaseModel):
    device_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    ...
```
Zusätzlich in `_check_auto_discovery()` und `rtsp_url()` dieselbe Prüfung als Defense-in-Depth (`if not DEVICE_ID_RE.fullmatch(device_id): return`). Besser wäre es, `go2rtc.yaml` mit `yaml.safe_dump` zu erzeugen statt per String-Konkatenation. Damit gehen aber Kommentare verloren, deshalb reicht die Whitelist.

**Prüfung.** Neuer Test in `tests/test_camera_selection.py`: POST mit `device_id` aus `"x\n  y: exec:id"`, `"../x"` und `""` → 422, und `go2rtc.yaml` bleibt unverändert. Den Exploit von oben gegen den Audit-Stack wiederholen.

---

### H-01 · Hoch · Ohne App-Passwort ist die komplette API offen

**Problem.** Das App-Passwort ist optional (`SetupWizard.tsx:436` „Dashboard password (optional)“, „Leave blank to skip“). Ohne Passwort gibt `request_is_authorized()` immer `True` zurück. Dann darf jeder, der Port 8080 erreicht:
- `ha_url` ändern, ohne den Token neu einzugeben. Der gespeicherte HA-Long-Lived-Token geht danach an die neue URL. Ein HA-Token bedeutet in der Regel Vollzugriff auf Home Assistant, also auch Schlösser und Alarmanlage.
- den Ring-Login durch ein eigenes Konto ersetzen (`/api/auth/ring`), Aufnahmen löschen, Kameras umkonfigurieren (siehe K-01) und selbst ein Passwort setzen, um den Besitzer auszusperren.
- per **Cross-Site WebSocket Hijacking** mitlesen: `/ws/events` und `/ws/video` prüfen keinen `Origin`. Eine beliebige Webseite, die der Nutzer im Heimnetz öffnet, kann sich mit `ws://<LAN-IP>:8080/ws/events` verbinden und Events und Gerätezustände lesen. Browser senden für WebSockets keine CORS-Preflights.
- Es gibt keine Prüfung des `Host`-Headers. DNS-Rebinding gegen eine passwortlose Instanz ist daher plausibel, wurde aber nicht praktisch getestet.

**Fundstelle.** `webapp/main.py:881–889`, `1441`, `1834–1841`, `1934–1939`
```python
def request_is_authorized(cookies) -> bool:
    if not load_settings().get("app_password_hash"):
        return True
...
"ha_token": req.ha_token if req.ha_token else current.get("ha_token", ""),   # Token bleibt, URL wechselt
```

**Nachweis (praktisch).**
1. `POST /api/settings {"ha_url":"http://mock:9000","ha_token":"AUDIT-TEST-TOKEN-123"}`. Damit richtet der Besitzer HA ein.
2. Als „Angreifer“ ohne Token: `POST /api/settings {"ha_url":"http://mock:9000/attacker"}` → `{"success":true}`.
3. `GET /api/ha/entities`. Der Mock-Server protokolliert `GET /attacker/api/states auth_present=True auth_prefix='Bearer AUDIT'`. **Erwartet:** Token nur an die ursprünglich bestätigte URL. **Tatsächlich:** Der Token geht an die neue URL.
4. WebSocket mit `Origin: http://evil.example` auf `/ws/events` → verbunden, erste Nachricht `{"type":"history",…}`. Mit gesetztem Passwort und ohne Cookie → HTTP 403. Der Origin-Check fehlt aber auch dann.

Gegenprüfung: Mit Passwort sind alle geprüften Pfade mit 401 geschützt (`/api/*`, `/stream/*`, `/recordings/*`, `/proxy/*`, WebSockets). Cookies sind `SameSite=Lax`, Cross-Site-WebSockets bekommen dann keine Session. Der Befund betrifft also nur passwortlose Instanzen. Die sind aber ausdrücklich vorgesehen und laut Doku der Default („Password Protection | off“). Herabgestuft von Kritisch auf **Hoch**, weil LAN-Zugriff oder ein Besuch der Angreiferseite nötig ist.

**Auswirkung.** Ein Gast im WLAN oder ein kompromittiertes Gerät übernimmt mit drei Requests den Home-Assistant-Zugang. Eine präparierte Webseite liest im Hintergrund mit, wann geklingelt wird.

**Lösung.**
1. Passwort im Wizard verpflichtend machen. Alternativ ohne Passwort nur Zugriffe von `127.0.0.1` oder aus einer konfigurierbaren Allowlist zulassen.
2. Beim Ändern von `ha_url` den Token verwerfen oder Neueingabe verlangen:
   ```python
   url_changed = req.ha_url.rstrip("/") != current.get("ha_url", "").rstrip("/")
   "ha_token": req.ha_token or ("" if url_changed else current.get("ha_token", "")),
   ```
3. Origin-Prüfung für WebSockets und zustandsändernde Requests:
   ```python
   def same_origin(headers) -> bool:
       origin = headers.get("origin")
       return origin is None or urlsplit(origin).netloc == headers.get("host")
   ```
   In `video_proxy`/`events_ws` vor `accept()` aufrufen, in `AuthMiddleware` für Methoden ≠ GET.
4. Optional `TrustedHostMiddleware` gegen DNS-Rebinding, mit konfigurierbaren Hostnamen.

**Prüfung.** Tests: WebSocket mit fremdem `Origin` → Close 1008. `ha_url` ändern ohne Token → `ha_token` leer. Wizard ohne Passwort → Abschluss nicht möglich bzw. Zugriff nur von localhost.

---

### M-01 · Mittel · Passwörter über 72 Byte → HTTP 500

**Problem.** `bcrypt` ab 5.0 wirft `ValueError` für Passwörter über 72 Byte. Die requirements erlauben `bcrypt>=4.0`, das Image enthält 5.1.0. Weder `set-password` noch `login` fangen den Fehler ab. Das Frontend versucht danach, die Text-Antwort „Internal Server Error“ als JSON zu parsen (`lib/api.ts:7`).

**Fundstelle.** `webapp/main.py:1038`, `1068`, `1072`; `webapp/frontend/src/lib/api.ts:7`
```python
if not bcrypt.checkpw(req.password.encode(), password_hash.encode()):
...
settings["app_password_hash"] = bcrypt.hashpw(req.password.encode(), bcrypt.gensalt()).decode()
```

**Nachweis (praktisch, Playwright + curl).**
- `POST /api/app/set-password` mit 100 Zeichen → `500`. Log: `ValueError: password cannot be longer than 72 bytes`.
- Login-Formular mit 100 Zeichen → UI zeigt `Unexpected token 'I', "Internal S"... is not valid JSON` (Screenshot `audit/screenshots/desktop-02-login-longpw.png`, mobil `mobile-02-login-longpw.png`).
- Einstellungen → Passwort ändern mit 100 Zeichen → 500 (`desktop-06-password-100chars.png`).

**Auswirkung.** Wer einen langen generierten Passwort-Manager-Wert nutzt, kann kein Passwort setzen und bekommt eine kryptische Meldung. Im Wizard passiert das im letzten Schritt.

**Lösung.** Länge validieren, z. B. `password: str = Field(min_length=1, max_length=72)` mit Prüfung auf `len(pw.encode()) <= 72` und verständlicher 422-Meldung. Alternativ vorab mit SHA-256 + base64 hashen. Das ändert aber bestehende Hashes und braucht eine Migration. In `api.ts` nicht-JSON-Antworten abfangen (`res.headers.get('content-type')` prüfen). Python-Abhängigkeiten pinnen, siehe N-03.

**Prüfung.** Test: set-password und login mit 73 Byte → 422 mit Meldung, kein 500. UI-Test: Fehlermeldung lesbar.

---

### M-02 · Mittel · SSRF über Test-Benachrichtigung und HA-URL

**Problem.** `notify_url` (aus dem Request oder den Settings) und `ha_url` werden ungeprüft vom Backend aufgerufen. Bei HTTP-Fehlern gibt `post_notification()` die ersten 200 Zeichen der Antwort zurück, bei Verbindungsfehlern die Exception. Das Backend sitzt im Docker-Netz und erreicht damit Dienste, die bewusst nicht veröffentlicht sind.

**Fundstelle.** `webapp/main.py:367–380`, `1264–1272`, `1476–1479`
```python
return False, f"HTTP {resp.status_code} — {resp.text[:200]}"
```

**Nachweis (praktisch).** Über `POST /api/setup/test-notification`:
- `http://go2rtc:1984/api/config` → go2rtc versucht, seine Konfiguration mit dem POST-Body zu überschreiben, Antwort `HTTP 500 — yaml: unmarshal errors …`. Der Body ist fest vorgegeben, ein Überschreiben mit eigenem Inhalt war daher nicht möglich.
- `http://ring-mqtt:55123/` → HTML-Fehlerseite von ring-mqtt wird zurückgegeben.
- `http://mosquitto:1883/` → Port-Scan-Ergebnis („Server disconnected …“).

Gegenprüfung: Da Methode (POST) und Body fest sind, ließ sich darüber keine go2rtc-Stream-Registrierung (PUT) erreichen. Deshalb **Mittel** und nicht Hoch. Mit Passwort braucht man eine Anmeldung, ohne Passwort ist die Lücke offen (H-01).

**Auswirkung.** Interne Dienste lassen sich scannen und mit POST ansprechen, Fehlerinhalte werden gelesen. Zusammen mit H-01 erreicht ein LAN-Angreifer Dienste, die laut Compose-Kommentar bewusst intern bleiben sollen.

**Lösung.** Nur `http(s)`, Ziel-Host auflösen und private, Loopback- und Link-Local-Bereiche sowie Docker-Dienstnamen ablehnen. Für HA sind private Adressen legitim, also dort eine Allowlist oder den expliziten Hinweis „HA im LAN erlaubt, Docker-interne Dienste nicht“. Fehlerdetails nur als Statuscode zurückgeben, keinen Antworttext.

**Prüfung.** Test: `notify_url=http://go2rtc:1984/…` → 400. Antworttext eines 500 erscheint nicht im `detail`.

---

### M-03 · Mittel · Login-Sperre pro IP blockiert auch das richtige Passwort

**Problem.** Nach 10 Fehlversuchen in 5 Minuten antwortet `/api/app/login` für diese IP mit 429, **auch bei korrektem Passwort**. Die IP ist `request.client.host`. Hinter einem Reverse Proxy (für HTTPS in der Doku vorgesehen, `WEBRTC_CANDIDATE_HOST`) haben alle Clients die IP des Proxys. Dann sperrt jeder, der zehnmal falsch rät, den Besitzer für 5 Minuten aus, und das wiederholt.

**Fundstelle.** `webapp/main.py:989–1001`, `1033–1036`

**Nachweis.** Praktisch: 10× falsches Passwort → `401 … 429`, danach korrektes Passwort → `429`. Ein `X-Forwarded-For` hat keinen Einfluss (gut). Den Proxy-Fall habe ich nicht aufgebaut, er ist **Verdacht**. Zur Klärung fehlt ein Test hinter nginx/Traefik in einem anderen Container.

**Auswirkung.** Gezielte Aussperrung des Besitzers bei Proxy-Betrieb. Ohne Proxy nur Selbstaussperrung nach Vertippen.

**Lösung.** Sperre mit exponentiellem Delay statt hartem Block, oder Sperre pro (IP, Erfolg) so, dass ein korrektes Passwort weiter funktioniert, wenn nur 10 Versuche erlaubt sind. Bei Proxy-Betrieb uvicorn mit `--proxy-headers --forwarded-allow-ips=<proxy>` starten und dokumentieren. `_login_attempts` regelmäßig vollständig bereinigen (siehe N-10).

**Prüfung.** Test: 10 Fehlversuche, dann richtiges Passwort → 200 (bzw. definierter Delay).

---

### M-04 · Mittel · Kein Logout, keine 401-Behandlung, WebSockets überleben Widerruf

**Problem.**
1. Die API hat `/api/app/logout`, das Frontend hat **keinen Logout-Button** (`grep logout` im Frontend: kein Treffer). Die Session hält 30 Tage.
2. `set-password` löscht alle Sessions, auch die eigene (`app_sessions.clear()`, Zeile 1079). Die UI reagiert darauf nicht. Danach zeigt das Dashboard „No cameras found — is ring-mqtt running?“, weil `/api/cameras` 401 liefert. Es gibt einen unbehandelten Promise-Fehler `Not authenticated`, und der Indikator bleibt auf „Live“.
3. WebSockets prüfen die Session nur beim Handshake. Ein widerrufenes Gerät empfängt über `/ws/events` weiter Events, bis die Verbindung abbricht.

**Fundstelle.** `webapp/main.py:1079`, `1934–1949`; `webapp/frontend/src/components/Dashboard.tsx:67–71` (kein `catch`); `webapp/frontend/src/App.tsx:12–16`

**Nachweis (Playwright).** Login → Einstellungen → Passwort ändern → Dashboard aktualisieren: Screenshot `audit/screenshots/desktop-07-after-pw-change.png` zeigt „No cameras found“ und „Live“. Log: `HTTP 401 GET /api/cameras`, `pageerror: Not authenticated`. Kein Logout-Element gefunden.

**Auswirkung.** Nach einem Passwortwechsel wirkt die App kaputt. Auf einem geteilten Gerät kann man sich nicht abmelden. Ein Passwortwechsel wegen Verdachts beendet bestehende Live-Verbindungen nicht.

**Lösung.** Logout-Button in Settings. Zentrale 401-Behandlung in `api.ts`, die auf das Login zurückführt (Event oder `location.reload()`). Bei `set-password` eine neue Session für den aufrufenden Client ausstellen. Sessions der WebSockets periodisch prüfen bzw. bei `app_sessions.clear()` alle `ws_clients` schließen.

**Prüfung.** Playwright: Passwort ändern → UI bleibt angemeldet oder zeigt Login, keine Konsolenfehler. Nach dem Widerruf schließt der Server den WebSocket.

---

### N-01 · Niedrig · Keine Security-Header

**Problem/Nachweis.** `curl -I /` liefert weder `Content-Security-Policy` noch `X-Frame-Options`, `X-Content-Type-Options` oder `Referrer-Policy` (praktisch geprüft). Die App lässt sich in fremde Seiten einbetten (Clickjacking).
**Fundstelle.** `webapp/main.py:1959–1975` (nur `Cache-Control`).
**Lösung.** Middleware mit `X-Frame-Options: DENY` (bzw. `frame-ancestors 'none'`), `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin` und einer CSP. Die CSP muss `connect-src 'self' ws: wss:` sowie `media-src blob:` für go2rtc erlauben. Vor dem Ausrollen im Browser testen.
**Prüfung.** `curl -I` zeigt die Header, Live-Video funktioniert weiter.

### N-02 · Niedrig · CSRF auf Endpunkte ohne Body

**Problem.** `POST /api/setup/complete`, `/api/setup/reset` und `/api/app/logout` brauchen keinen Body. Ohne Passwort lassen sie sich per einfachem Cross-Site-Formular auslösen. Praktisch bestätigt: `Origin: http://evil.example`, `application/x-www-form-urlencoded` → `{"success":true}`. JSON-Endpunkte sind geschützt, weil FastAPI 0.168 standardmäßig `Content-Type: application/json` verlangt (praktisch geprüft: Body ohne Content-Type → 422). `requirements.txt` erlaubt aber `fastapi>=0.115`, und ältere Versionen parsen JSON auch ohne Content-Type. Dann wäre jeder Endpunkt, auch K-01, per CSRF erreichbar (**Verdacht**, nicht mit Altversion getestet).
**Lösung.** Origin-Check aus H-01, Mindestversion von FastAPI anheben/pinnen.

### N-03 · Niedrig · Container als root, ungepinnte Images und Abhängigkeiten

**Problem.**
- `webapp/Dockerfile` und `recorder/Dockerfile` haben kein `USER`, beide Prozesse laufen als root. Der go2rtc-Container lief im Test ebenfalls als root (siehe K-01).
- `tsightler/ring-mqtt`, `alexxit/go2rtc` und `eclipse-mosquitto:2` haben keine feste Version bzw. keinen Digest. Ein Upstream-Update ändert ungeprüft das Verhalten.
- Python-Abhängigkeiten nur mit `>=`. Ein konkreter Schaden ist schon eingetreten: `bcrypt` 5.x (M-01). Lokal liefen die Tests mit Python 3.14, das Image nutzt 3.11.
- GitHub Actions sind per Tag statt per Commit-SHA referenziert.
- Mosquitto `allow_anonymous true` ist intern vertretbar. Wer 1883 für Home Assistant veröffentlicht, folgt nur einem Kommentar („set a password first“), ohne erzwungene Absicherung.
**Lösung.** `RUN useradd -u 1000 app` + `USER app` (Schreibrechte auf `/app/data`, `/videos`, `/config` beachten). Image-Tags/Digests pinnen, `requirements.lock` (pip-compile) bauen, Dependabot für pip/docker/actions.

### N-04 · Niedrig · Blockierende I/O im Event-Loop

**Problem (Code).** In `async def`-Handlern laufen synchrone Aufrufe: `apply_camera_selection()` nutzt `httpx.Client` mit 5 s Timeout pro Stream (`main.py:526–552`, aufgerufen in `save_camera_config`, Zeile 1237). `get_cameras()` ruft `sync_go2rtc_credentials()` (Datei-I/O + sync httpx) bei **jedem** Aufruf (Zeile 1362). `ring_login()` ruft `restart_ring_mqtt()` → `docker.from_env()`. Ist go2rtc nicht erreichbar, blockiert der gesamte Server einschließlich aller WebSockets für N×5 s.
**Lösung.** `await asyncio.to_thread(...)` bzw. `httpx.AsyncClient`. Credential-Sync nur beim Start und bei Änderung von `config.json` (mtime).

### N-05 · Niedrig · Interne Fehlerdetails in Antworten

**Problem.** `HTTPException(400, str(e))` beim Ring-Login (`main.py:1332`, `1353`), `f"Could not reach Home Assistant: {e}"` (1494), go2rtc-Proxy (1685). Praktisch gesehen: `Could not reach Home Assistant: string indices must be integers, not 'str'`.
**Lösung.** Generische Meldungen an den Client, Details nur ins Log.

### N-06 · Niedrig · Verschluckte Fehler

**Problem.** `/api/cameras` fängt **jede** Exception und liefert `[]` (`main.py:1388`). Das gilt bei go2rtc-Ausfall genauso wie bei JSON-Fehlern. Die UI meldet dann „No cameras found — is ring-mqtt running?“ und schickt den Nutzer zur falschen Ursache. `RecordingsPanel.tsx:87` ignoriert Löschfehler kommentarlos („// ignore“). `Dashboard.loadCameras` hat kein `catch` (M-04).
**Lösung.** Fehler als 502 mit klarer Meldung durchreichen, im UI einen Fehlerzustand anzeigen.

### N-07 · Niedrig · Ausgeblendete Kameras lösen weiter Events, Push und Aufnahmen aus

**Problem/Nachweis.** Kamera `dev000001` über `/api/cameras/config` auf `enabled:false` gesetzt, danach `ding` per MQTT: Der Mock erhält `POST /ntfy-topic … 'Doorbell rang at camera dev000001'`, und der Recorder startet eine Aufnahme. `on_message` (`main.py:764`) und `recorder.record()` prüfen `disabled_cameras` nicht. Außerdem nennt die Push-Nachricht die Geräte-ID statt des vergebenen Namens (`main.py:395–403`). Die Doku sagt nur „hide them from the dashboard“, ob das so gewollt ist, ist **Verdacht**. Zur Klärung fehlt die Produktentscheidung.
**Lösung.** Entscheiden und dokumentieren. Falls „aus“ wirklich aus heißen soll: Check in Webapp und Recorder. Den Namen aus `camera_names` in Benachrichtigungen verwenden.

### N-08 · Niedrig · Ungeprüfte `device_id` in Dateipfaden

**Problem (Code).** `forget_device()` löscht `SNAPSHOT_DIR / f"{device_id}.jpg"` mit `device_id` aus dem API-Request (`main.py:255`). Mit `../` lassen sich beliebige `*.jpg` im Container löschen. Der Recorder legt `VIDEO_PATH / device_id` mit `device_id` aus dem MQTT-Topic an (`recorder.py:174`), ein Topic-Segment `..` schreibt Clips außerhalb des Kameraordners. MQTT ist intern, daher Niedrig. Die Whitelist aus K-01 behebt beides.

### N-09 · Niedrig · Race in `broadcast()` (Verdacht)

**Problem.** `for ws in ws_clients: await ws.send_json(...)` (`main.py:349`). Fügt `events_ws` während eines `await` einen Client hinzu oder entfernt ihn, wirft Python `RuntimeError: Set changed size during iteration`, und das Event erreicht die restlichen Clients nicht. Der Versuch mit 400 Verbindungsauf- und -abbauten bei 300 Events hat den Fehler **nicht** ausgelöst. Bei schnellen Clients suspendiert `send_json` offenbar nicht. Zur Klärung fehlt ein Test mit gedrosseltem Client (Backpressure).
**Lösung.** `for ws in list(ws_clients):`.

### N-10 · Niedrig · Unbegrenzte Ressourcen

**Problem (Code).** Jeder `GET /stream/{name}` startet einen eigenen ffmpeg-Prozess ohne Obergrenze (`main.py:1614–1650`) und weckt jedes Mal die Batteriekamera. `_login_attempts` wird pro IP nur beim nächsten Versuch derselben IP bereinigt und wächst sonst unbegrenzt. `pending_auth` siehe N-11.
**Lösung.** Semaphore pro Stream/global, Login-Versuche zeitbasiert global aufräumen.

### N-11 · Niedrig · Ring-Passwort bleibt bei abgebrochener 2FA im Speicher

**Problem (Code).** `pending_auth` speichert E-Mail und **Klartext-Passwort** des Ring-Kontos (`main.py:1328`). `prune_pending_auth()` wird nur bei einem weiteren Login- oder Verify-Aufruf ausgeführt (Zeilen 1327, 1337). Bricht der Nutzer ab, bleibt das Passwort bis zum Neustart im Speicher, nicht nur die dokumentierten 5 Minuten.
**Lösung.** Periodisches Aufräumen (Hintergrundtask) oder Passwort nach dem ersten Request verwerfen. `async_fetch_token` mit 2FA-Code braucht es zwar erneut, die Session könnte aber den OTP-Flow der Lib nutzen. Mindestens TTL aktiv durchsetzen.

Datenschutz sonst: Events speichern nur Geräte-IDs und Zeitstempel. Logs enthalten keine Zugangsdaten. Aufnahmen und Events lassen sich löschen (Retention, Einzel-Löschen). Benachrichtigungen gehen nur an den vom Nutzer gewählten Dienst. Unauffällig.

### N-12 · Niedrig · Wartbarkeit

- `_check_auto_discovery()` wird für `info/state` zweimal aufgerufen (`main.py:799` und `853`).
- RTSP-URL- und Credential-Logik existiert doppelt mit **unterschiedlicher Semantik**: Die Webapp nimmt `livestream_user` und `livestream_pass` einzeln mit Env-Fallback (`main.py:430–431`), der Recorder nur, wenn beide gesetzt sind (`recorder.py:41`). Bei halb gesetzter Konfiguration verwenden die beiden Dienste unterschiedliche Credentials.
- Keine Tests für die Eingabevalidierung von `device_id`, Origin-Checks und Passwortlänge, keine Frontend-Tests, kein Linter in CI. ruff (Standardregeln E/F/B/S): 52 Hinweise, überwiegend `try-except-pass` (18) und Zeilenlänge. Eine Fundstelle ist ein ungenutzter Import.
- `main.py` mit ~2000 Zeilen in einer Datei.

---

## 4. Empfohlene Reihenfolge der Behebung

**Schnelle Gewinne (jeweils < 1 h):**
1. **K-01**: Regex-Whitelist für `device_id` in `CameraSelection`, `_check_auto_discovery`, `rtsp_url` (behebt auch N-08).
2. **H-01 Teil 2**: HA-Token beim Wechsel von `ha_url` verwerfen.
3. **H-01 Teil 3**: Origin-Check für WebSockets und Nicht-GET-Requests (behebt auch N-02).
4. **M-01**: Passwortlänge validieren, `api.ts` gegen Nicht-JSON härten.
5. **N-09**: `list(ws_clients)`.
6. **N-01**: Security-Header-Middleware.

**Danach (vor dem nächsten Release):**
7. **H-01 Teil 1**: Passwortpflicht im Wizard bzw. Localhost-only ohne Passwort, mit Migrationshinweis für Bestandsinstallationen.
8. **M-02**: SSRF-Filter für Benachrichtigungs- und HA-URL.
9. **M-04**: Logout-Button, 401-Handling, WebSockets bei Session-Widerruf schließen.
10. **M-03**: Login-Sperre überarbeiten, Proxy-Header dokumentieren.
11. **N-03**: Abhängigkeiten und Images pinnen, Non-root-User.

**Später:** N-04, N-05, N-06, N-07 (nach Produktentscheidung), N-10, N-11, N-12.

---

## 5. Nicht geprüft bzw. nur teilweise geprüft

- **Ring-Login mit 2FA gegen die echte Ring-Cloud**: nicht ausgeführt, weil das ein Produktivsystem wäre und echte Zugangsdaten bräuchte. Nur der Code ist geprüft.
- **Live-Video (WebRTC/MSE/MJPEG) und echte Aufnahmen**: Im Audit-Stack gab es keine echte Kamera und keinen Ring-Token, die RTSP-Streams existierten nicht. Geprüft sind Stream-Wake-Logik, Proxy und Recorder-Retry nur im Code bzw. über die Fehlerpfade. Der Recorder brach wie erwartet nach drei Versuchen ab.
- **Home-Assistant-Panel mit echtem HA**: nur mit einem Mock-Server getestet. React escapet die gerenderten Entity-Namen, ein XSS-Payload im Mock blieb wirkungslos.
- **DNS-Rebinding** (H-01) und **Betrieb hinter Reverse Proxy** (M-03): nicht praktisch aufgebaut, als Verdacht markiert.
- **Upstream-Images** (`ring-mqtt`, `go2rtc`, `mosquitto`): nicht auditiert, nur deren Einbindung.
- **Barrierefreiheit**: nur stichprobenartig (Buttons mit `title`, Labels mit `htmlFor` vorhanden). Kein Screenreader- oder Kontrast-Audit.
- **Docs-Site und Landing-Page (`site/`, `docs/`)**: nur `npm audit` (0 Funde), kein inhaltliches Review.
- **Backups**: Das Projekt bietet keine Backup-Funktion. Die Daten liegen als Bind-Mounts unter `data/`, Sicherung ist Sache des Betreibers.

### Ausgeführte Checks

| Check | Ergebnis |
|---|---|
| `pytest` (184 Tests) | alle grün, lokal Python 3.14 statt 3.11 wie im Image |
| `npx tsc --noEmit` (Frontend) | ohne Fehler |
| `pip-audit` (webapp + recorder) | keine bekannten Schwachstellen |
| `npm audit` (Frontend, Docs) | 0 Schwachstellen |
| `ruff` (E,F,B,S) | 52 Hinweise, siehe N-12 |
| `gitleaks` (Git-Historie, 33 Commits) | keine Funde |
| `gitleaks` (Arbeitsverzeichnis) | 4 Funde in `data/ring-mqtt/ring-state.json`, Zeile 1 (Typ `generic-api-key`, `jwt`): Laufzeit-Token des lokalen Stacks, per `.gitignore` ausgeschlossen, nie committet. Kein Befund. |
| Frontend-Lint | nicht ausgeführt, kein ESLint im Projekt konfiguriert |

### Testumgebung

- Compose-Projekt **`audit-ringoff`** (nicht `audit`, weil auf dieser Maschine schon ein anderes Projekt namens `audit` läuft), Datei `audit/docker-compose.audit.yml`. Eigene Containernamen, eigene Daten unter `audit/env/`, nur `127.0.0.1:28080` veröffentlicht, kein Ring-Token, Benachrichtigungen und HA gegen einen lokalen Mock (`audit/mock/server.py`). Der laufende Entwicklungs-Stack `ring-*` blieb unangetastet.
- UI-Tests: `audit/ui_test.py` (Playwright, Chromium, Desktop 1440×900 und Mobil 375×812), Screenshots in `audit/screenshots/`.
- Nach dem Audit entfernt: Container, Netzwerk, die gebauten Images `ring-off-webapp:audit`/`ring-off-recorder:audit` und `audit/env/`. Zum erneuten Start vorher `audit/env/{config,data/{mosquitto,ring-mqtt,webapp,videos}}` anlegen und `config/go2rtc.yaml.example` sowie `config/mosquitto.conf` nach `audit/env/config/` kopieren.
