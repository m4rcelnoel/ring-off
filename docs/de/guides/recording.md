# Aufnahmen & NAS

Der Dienst **recorder** hört über MQTT auf Bewegung und Klingeln und speichert für jedes Ereignis einen Clip mit ffmpeg. Die Webapp listet, spielt und löscht sie im Bereich **Aufnahmen** (am Handy in der unteren Leiste).

## Was aufgenommen wird {#what-gets-recorded}

Einstellbar unter [Einstellungen → Videoaufnahme](/de/configuration/settings#recording):

- **Bei Bewegung aufnehmen** und **Beim Klingeln aufnehmen** – jeden Ereignistyp einzeln an- oder abschalten
- **Ton aufnehmen** – ausschalten, um Clips ohne Tonspur zu speichern
- **Cliplänge** – 10 bis 300 Sekunden, standardmäßig 60
- **Clips behalten** – Clips, die älter als so viele Tage sind, werden automatisch gelöscht (0 behält sie für immer)

Gut zu wissen:

- Clips enthalten **Ton**, wenn die Kamera ihn sendet und **Ton aufnehmen** eingeschaltet ist. Tonaufnahmen sind vielerorts eingeschränkt, prüfe deshalb die Rechtslage am Standort der Kamera. Der Schalter gilt für neue Clips; vorhandene behalten ihren Ton.
- Pro Kamera läuft immer nur eine Aufnahme. Ein Ereignis, das während einer laufenden Aufnahme kommt, wird übersprungen.
- Ein fehlgeschlagener Versuch wird dreimal wiederholt; das Log zeigt die letzte Fehlerzeile von ffmpeg.
- Der Recorder hört auf aufzunehmen, wenn auf dem Aufnahme-Volume weniger als **512 MB** frei sind, und schreibt ins Log, wie viel noch übrig ist.

## Wo die Clips liegen {#where-clips-are-stored}

Standardmäßig in `data/videos/`, ein Ordner pro Kamera:

```
data/videos/
└── <device_id>/
    ├── 20260316_124334_motion.mp4
    └── 20260316_134512_ding.mp4
```

Die Dateinamen nutzen die Ortszeit des Containers – setze [`TZ`](/de/configuration/environment#tz), damit sie zu deiner passen.

## Nachricht für jeden fertigen Clip {#clip-message}

Sobald ein Clip vollständig ist, sendet der Recorder eine Nachricht an `ring-off/<device_id>/recording`:

```json
{
  "device_id": "abc123",
  "kind": "motion",
  "filename": "20260316_124334_motion.mp4",
  "path": "abc123/20260316_124334_motion.mp4",
  "size": 4821504
}
```

`kind` ist `motion` oder `ding`, `size` steht in Bytes, und `path` ist relativ zum Aufnahmeordner. Fehlgeschlagene Aufnahmen senden nichts. Die Nachricht wird nicht gespeichert (kein „retain“), ein neu gestarteter Empfänger bekommt alte Clips also nicht noch einmal.

Ein Beispiel für Home Assistant steht unter [Aufnahmen in Automationen nutzen](/de/guides/home-assistant#use-recordings-in-automations).

## Aufnahmen auf dem NAS speichern {#store-recordings-on-a-nas}

Richte **beide** – Recorder und Webapp – auf deine NAS-Freigabe. Der Recorder schreibt die Clips, die Webapp listet, spielt und löscht sie. Ziehst du nur den Recorder um, werden Clips gespeichert, aber der Bereich Aufnahmen bleibt leer.

Trag das in `docker-compose.override.yml` ein, nicht in `docker-compose.yml`, damit Updates weiter funktionieren:

```yaml
services:
  recorder:
    volumes:
      - /mnt/nas/ring-videos:/videos   # ← dein NAS-Mountpunkt
  webapp:
    volumes:
      - /mnt/nas/ring-videos:/videos   # ← derselbe Ordner
```

```bash
docker compose up -d
```

Compose ersetzt damit das Standard-Mount `./data/videos:/videos`, weil beide auf `/videos` zeigen.

::: tip Vorhandene Clips behalten
Clips werden nicht automatisch verschoben. Kopiere `data/videos/*` in den NAS-Ordner, wenn du sie behalten willst.
:::

Die NAS-Freigabe muss auf dem Docker-Host eingehängt sein (z. B. über `/etc/fstab`), bevor die Container starten, und die Container müssen darauf schreiben dürfen. Sie laufen als UID/GID 1000, nicht als root. Erwartet dein NAS einen anderen Benutzer, setze [`APP_UID` und `APP_GID`](/de/configuration/environment#rarely-needed) bei beiden Diensten.

## Aufnahmen abschalten {#turning-recording-off}

Um Ring Off ganz ohne Aufnahmen zu betreiben, deaktiviere den Recorder in `docker-compose.override.yml`:

```yaml
services:
  recorder:
    profiles: ["disabled"]
```

Aufnahmen fehlen? Siehe [Aufnahmen werden nicht gespeichert](/de/troubleshooting#recordings-are-not-being-saved).
