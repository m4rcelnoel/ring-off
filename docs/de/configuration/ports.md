# Ports & Sicherheit

## Ports der Dienste {#service-ports}

Nur zwei Ports sind freigegeben. Alles andere läuft über das Docker-Netzwerk.

| Dienst | Port | Freigegeben | Zweck |
|---|---|---|---|
| webapp | **8080** | ja | Weboberfläche + API |
| go2rtc | **8555** tcp+udp | ja | WebRTC-Video – der Browser verbindet sich hier direkt für das Live-Bild |
| go2rtc | 1984 | nein | Oberfläche und API von go2rtc; die Webapp leitet weiter, was sie braucht |
| mosquitto | 1883 | nein | MQTT-Broker |
| ring-mqtt | 8554 | nein | RTSP-Streams |
| ring-mqtt | 55123 | nein | Eigene Token-Oberfläche von ring-mqtt – der Einrichtungsassistent ersetzt sie |

::: warning 8555 braucht beide Protokolle
WebRTC bevorzugt UDP und weicht auf TCP aus. Wer nur eines freigibt, sperrt Browser in Netzen aus, die das andere blockieren.
:::

Ring Off sagt dem Browser, dass er Port 8555 unter demselben Hostnamen erreicht, mit dem du das Dashboard geöffnet hast. Nutzt du einen Reverse Proxy auf einem **anderen** Rechner, setze [`WEBRTC_CANDIDATE_HOST`](/de/configuration/environment#commonly-changed) bei der Webapp auf die IP des Docker-Hosts.

### Warum die anderen geschlossen bleiben {#why-the-others-stay-closed}

Der Broker erlaubt anonyme Verbindungen, und die Token-Oberfläche von ring-mqtt hat gar keine Anmeldung. Wer sie freigibt, gibt jedem in deinem Netz deine Ring-Topics und Kamerabilder. Jeder Port ist eine Zeile `ports:` in `docker-compose.override.yml`, falls du ihn brauchst:

```yaml
services:
  mosquitto:
    ports:
      - "1883:1883"   # vorher ein Passwort setzen, siehe unten
```

## Mosquitto absichern {#securing-mosquitto}

Die mitgelieferte `config/mosquitto.conf` erlaubt anonyme Verbindungen im lokalen Docker-Netz. Bevor du Port 1883 freigibst – etwa für Home Assistant –, schalte die Anmeldung ein.

**1. Passwortdatei anlegen**, während der Broker läuft. Sie liegt in `data/mosquitto/` und übersteht damit Updates:

```bash
docker exec -it ring-mosquitto mosquitto_passwd -c /mosquitto/data/passwd myuser
```

**2. Eigene Broker-Config anlegen**, neben der mitgelieferten, damit `git pull` nie damit kollidiert:

```ini
# config/mosquitto.local.conf
listener 1883
allow_anonymous false
password_file /mosquitto/data/passwd
persistence true
persistence_location /mosquitto/data/
log_dest stdout
```

**3. Config einbinden und Port freigeben:**

```yaml
# docker-compose.override.yml
services:
  mosquitto:
    volumes:
      - ./config/mosquitto.local.conf:/mosquitto/config/mosquitto.conf:ro
    ports:
      - "1883:1883"   # nur, wenn etwas außerhalb von Docker den Broker braucht
```

**4. Allen drei Diensten die Zugangsdaten geben.** Webapp und Recorder lesen sie aus `.env` neben `docker-compose.yml`:

```ini
# .env
MQTT_USER=myuser
MQTT_PASSWORD='mypassword'
```

ring-mqtt liest sie aus `mqtt_url` in `data/ring-mqtt/config.json`: `mqtt://myuser:mypassword@mosquitto:1883`. Sonderzeichen im Passwort müssen dort URL-kodiert sein (`@` wird zu `%40`), in `.env` nicht. Verwende keinen Doppelpunkt im Passwort: ring-mqtt kann ihn nicht lesen, auch nicht kodiert.

**5. Übernehmen:**

```bash
docker compose up -d
```

```bash
docker compose restart ring-mqtt
```

In `docker compose logs webapp recorder` sollte `MQTT connected` stehen. `MQTT broker refused the connection` heißt: Die Zugangsdaten fehlen oder sind falsch.

::: tip Auch die Befehle zur Fehlersuche brauchen die Anmeldung
Ergänze `-u myuser -P mypassword` bei den `mosquitto_sub`-Befehlen unter [Fehlerbehebung](/de/troubleshooting).
:::

## Dashboard-Passwort {#dashboard-password}

Schalte **Password Protection** in den [Einstellungen](/de/configuration/settings#access) ein, um einen Login vor das Dashboard zu schalten. Wenn Ring Off von außerhalb deines Heimnetzes erreichbar ist, solltest du das tun – und einen Reverse Proxy mit HTTPS davorsetzen.

## Benutzer der Container {#container-users}

Webapp, Recorder und go2rtc laufen nicht als root, sondern als UID/GID 1000. Beim Start übergeben Webapp und Recorder ihre Dateien in `data/` und `config/go2rtc.yaml` an diesen Benutzer. Einen anderen Benutzer für diese beiden legst du mit [`APP_UID` und `APP_GID`](/de/configuration/environment#rarely-needed) fest.

## Docker-Socket {#docker-socket}

Die Webapp bindet `/var/run/docker.sock` **nicht** ein. Das wäre Zugriff mit Root-Rechten auf den Host – und genau dieser Container verarbeitet Eingaben aus dem Browser.

Früher war er nötig, um go2rtc bei einer neuen Kamera und ring-mqtt nach einer Ring-Anmeldung neu zu starten. Beides braucht es nicht mehr:

- go2rtc wird über seine REST-API aktualisiert.
- ring-mqtt wird aus seinem eigenen Container heraus neu gestartet: `config/ring-mqtt-init.sh` wartet auf den Token, den der Assistent schreibt, und startet ring-mqtt innerhalb weniger Sekunden neu. (Einmal ohne Token gestartet, liest ring-mqtt seine Zustandsdatei nie von selbst neu ein.)

Willst du trotzdem, dass die Webapp Container selbst neu startet, binde den Socket in `docker-compose.override.yml` ein:

```yaml
services:
  webapp:
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock
```
