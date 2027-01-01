# Einstellungen in der Weboberfläche

Öffne **Einstellungen** über das Zahnrad im Dashboard. Die Einstellungen werden in `data/webapp/settings.json` gespeichert und gelten sofort – ein Neustart ist nicht nötig.

## Sprache {#language}

Ring Off richtet sich nach der Sprache deines Browsers. Eine andere wählst du hier, auf der Anmeldeseite oder im Einrichtungsassistenten. Die Auswahl gilt nur für diesen Browser. Deine Sprache fehlt? So kannst du sie [ergänzen](/de/translating).

## Ring-Konto {#ring-account}

Zeigt, ob ring-mqtt bei Ring angemeldet ist. **Einrichtung erneut starten** startet den [Einrichtungsassistenten](/de/guide/installation#the-setup-wizard) neu – praktisch, um die Dienste erneut zu prüfen oder dich mit einem anderen Ring-Konto anzumelden.

## Kameras {#cameras}

Kameras umbenennen oder ausschalten. Standardmäßig sind alle eingeschaltet. Eine ausgeschaltete Kamera ist überall aus: Sie verschwindet aus dem Dashboard, und ihre Bewegungs- und Klingel-Events werden nicht mehr gespeichert, gemeldet oder aufgenommen. Push-Benachrichtigungen nennen die Namen, die du hier vergibst.

**Andere go2rtc-Kameras anzeigen** ist für ein go2rtc gedacht, über das auch Kameras anderer Hersteller laufen. Standardmäßig ist der Schalter an, und das Dashboard zeigt alle Streams aus go2rtc. Schalte ihn aus und speichere, um nur Ring-Kameras zu sehen – auch dann, wenn du später weitere Streams in go2rtc einträgst. Das betrifft nur das Dashboard, deine go2rtc-Konfiguration bleibt unverändert.

## Videoaufnahme {#recording}

| Einstellung | Standard | Bedeutung |
|---|---|---|
| Bei Bewegung aufnehmen | an | Clip speichern, wenn Bewegung erkannt wird |
| Beim Klingeln aufnehmen | an | Clip speichern, wenn jemand klingelt |
| Ton aufnehmen | an | Ton der Kamera mit aufnehmen. Aus: Neue Clips haben keine Tonspur. Prüfe, ob Tonaufnahmen bei dir erlaubt sind |
| Cliplänge (Sekunden) | 60 | Länge jedes Clips (10–300) |
| Clips behalten (Tage) | 30 | Ältere Aufnahmen automatisch löschen (0 = für immer behalten) |

Siehe [Aufnahmen & NAS](/de/guides/recording).

## Push-Nachrichten {#notifications}

| Einstellung | Standard | Bedeutung |
|---|---|---|
| Benachrichtigungs-URL | – | ntfy.sh-Topic-URL oder Gotify-URL `/message?token=TOKEN` |
| Sprache der Nachrichten | Englisch | Sprache der Push-Nachrichten, gleich für alle Empfänger. Der Assistent schlägt die Sprache vor, in der du ihn verwendest |
| Bei Bewegung benachrichtigen | an | Push bei Bewegung |
| Beim Klingeln benachrichtigen | an | Push, wenn jemand klingelt |
| Bei schwachem Akku benachrichtigen | an | Hinweis, wenn ein Akku unter den Schwellwert fällt |
| Schwellwert für den Akku (%) | 20 | Akkustand, ab dem der Hinweis kommt |
| Bei Verbindungsverlust benachrichtigen | an | Hinweis, wenn ein Gerät offline geht |

Siehe [Push-Benachrichtigungen](/de/guides/notifications).

## Home Assistant {#home-assistant}

| Einstellung | Standard | Bedeutung |
|---|---|---|
| URL | – | Adresse deines Home Assistant, z. B. `http://homeassistant.local:8123` |
| Langlebiger Zugriffstoken | – | Token, den du in HA unter Profil → Sicherheit erstellst |
| Entitätsfilter | `ring, doorbell` | Kommagetrennte Begriffe, die mit Entitäts-IDs und Anzeigenamen abgeglichen werden |

Siehe [Home Assistant](/de/guides/home-assistant).

## Zugriffsschutz {#access}

| Einstellung | Standard | Bedeutung |
|---|---|---|
| Passwortschutz | aus | Schaltet einen Login vor das Dashboard. Das Passwort wird als bcrypt-Hash gespeichert. |

Um es später zu ändern, brauchst du dein **aktuelles Passwort**.
