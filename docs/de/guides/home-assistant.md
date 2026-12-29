# Home Assistant

Ring Off kann deine Ring-bezogenen Entitäten aus Home Assistant in einem eigenen **HA**-Bereich anzeigen.

## Home Assistant verbinden {#connect-home-assistant}

1. Öffne in Home Assistant dein **Profil → Sicherheit** und erstelle einen **langlebigen Zugriffstoken** (Long-Lived Access Token).
2. Öffne in Ring Off die **Einstellungen** und trage unter **Home Assistant → URL** deine HA-Adresse ein, z. B. `http://homeassistant.local:8123`.
3. Füge den Token unter **Langlebiger Zugriffstoken** ein und speichere. Änderst du später die URL, gib den Token erneut ein.

Der Bereich **HA** in der Seitenleiste (am Handy in der unteren Leiste) zeigt dann die passenden Entitäten.

## Entitätsfilter {#entity-filter}

Standardmäßig zeigt der Bereich Entitäten, deren ID oder Anzeigename `ring` oder `doorbell` enthält. Heißen deine anders – etwa auf Deutsch –, passe **Entitätsfilter** in den Einstellungen an. Er nimmt kommagetrennte Begriffe:

```
ring, doorbell, klingel, haustür
```

## Den MQTT-Broker teilen {#sharing-the-mqtt-broker}

Home Assistant kann die Geräte von ring-mqtt auch direkt über MQTT lesen. Dafür gibt es zwei Wege:

- **Den Broker von Home Assistant für alles nutzen** – siehe [Eigener MQTT-Broker](/de/guides/mqtt-broker).
- **Den mitgelieferten Broker für Home Assistant freigeben** – erst ein Passwort setzen, dann Port 1883 freigeben. Siehe [Mosquitto absichern](/de/configuration/ports#securing-mosquitto).

## Aufnahmen in Automationen nutzen {#use-recordings-in-automations}

Ring Off sendet eine [MQTT-Nachricht](/de/guides/recording#clip-message), sobald ein Clip fertig ist. Home Assistant kann darauf reagieren und den Clip zum Beispiel auswerten und an eine Benachrichtigung hängen.

**1. Verbinde Home Assistant mit demselben Broker** wie Ring Off – siehe [Den MQTT-Broker teilen](#sharing-the-mqtt-broker).

**2. Mach die Clips** in Home Assistant unter `/media/ring-off` verfügbar. Die Nachricht enthält nur den Pfad, nicht das Video.

- **Home Assistant in Docker auf demselben Host** – ergänze ein Volume beim Home-Assistant-Container:

  ```yaml
  volumes:
    - /path/to/ring-off/data/videos:/media/ring-off:ro
  ```

- **Home Assistant OS oder ein anderer Rechner** – gib den Aufnahmeordner im Netzwerk frei (SMB oder NFS) und füge ihn in Home Assistant unter **Einstellungen → System → Speicher** als Netzwerkspeicher mit dem Namen `ring-off` und der Verwendung **Medien** hinzu.

**3. Lege die Automation an.** Das Beispiel nutzt die Integration [LLM Vision](https://llmvision.gitbook.io/getting-started/). Willst du nur das Video, lass diese Aktion weg und schreib eine eigene `message`:

```yaml
triggers:
  - trigger: mqtt
    topic: ring-off/+/recording
actions:
  - action: llmvision.video_analyzer
    data:
      provider: YOUR_PROVIDER_ID
      message: Beschreibe kurz, was in diesem Video der Türklingel passiert.
      video_file: "/media/ring-off/{{ trigger.payload_json.path }}"
      include_filename: false
      max_frames: 5
      max_tokens: 1000
    response_variable: analysis
  - action: notify.mobile_app_YOUR_PHONE
    data:
      title: Ring
      message: "{{ analysis.response_text }}"
      data:
        video: "/media/local/ring-off/{{ trigger.payload_json.path }}"
```

Gut zu wissen:

- Die Nachricht kommt erst, wenn der Clip zu Ende ist. Für schnellere Benachrichtigungen verkürze **Cliplänge** in den [Einstellungen](/de/configuration/settings#recording).
- Die Companion-App nimmt Videos bis 50 MB an.
