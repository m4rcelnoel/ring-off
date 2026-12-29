# Ring Off übersetzen

Ring Off gibt es auf Englisch und Deutsch. Du kannst eine weitere Sprache hinzufügen oder eine vorhandene verbessern, **ganz ohne Programmieren**: Jede Sprache ist eine einzelne Textdatei, und eine neue Datei erscheint von selbst in der Sprachauswahl.

## Eine Sprache auf GitHub hinzufügen {#add-a-language}

Du brauchst nur ein GitHub-Konto und einen Browser.

1. Öffne [`webapp/locales/en.json` im Branch `staging`](https://github.com/m4rcelnoel/ring-off/blob/staging/webapp/locales/en.json) und kopiere den Inhalt.
2. Wähle im [Ordner `webapp/locales`](https://github.com/m4rcelnoel/ring-off/tree/staging/webapp/locales) **Add file → Create new file**. GitHub bietet dir einen Fork an, nimm das an.
3. Benenne die Datei nach dem [Sprachcode](https://de.wikipedia.org/wiki/Liste_der_ISO-639-Sprachcodes), zum Beispiel `fr.json` für Französisch oder `pt-BR.json` für brasilianisches Portugiesisch.
4. Füge den Inhalt ein und übersetze die Texte **rechts** vom Doppelpunkt.
5. Speichere mit einem Commit und öffne einen Pull Request gegen **`staging`**.

Willst du nur einen Fehler verbessern, öffne die Datei der Sprache und klicke auf das Stiftsymbol.

::: tip Du musst nicht fertig werden
Lass weg, was du nicht übersetzen kannst, oder setze es auf `""`. Ring Off zeigt diese Texte auf Englisch.
:::

## Regeln für die Texte {#rules}

| In der Datei | Was du tust |
|---|---|
| `"save": "Save Settings"` | Nur die rechte Seite übersetzen. Links steht der Schlüssel, er bleibt unverändert |
| `{camera}`, `{count}` | Platzhalter. Genau so übernehmen, aber dort einsetzen, wo dein Satz sie braucht |
| `<code>…</code>`, `<strong>…</strong>` | Formatierung. Die Tags bleiben erhalten |
| `ring-mqtt`, `go2rtc`, `MQTT_USER`, `docker compose …` | Namen und Befehle. Nicht übersetzen |

Der Abschnitt `push` enthält die Push-Nachrichten. In `errors` und `preflight` stehen Meldungen vom Server.

### Einzahl und Mehrzahl {#plurals}

Texte mit einer Zahl gibt es in mehreren Formen, zum Beispiel `camera_count_one` und `camera_count_other`. Verwende die Formen, die deine Sprache hat. Polnisch braucht etwa vier:

```json
"camera_count_one": "{count} kamera",
"camera_count_few": "{count} kamery",
"camera_count_many": "{count} kamer",
"camera_count_other": "{count} kamery"
```

Mögliche Endungen sind `zero`, `one`, `two`, `few`, `many` und `other`. Welche deine Sprache nutzt, zeigt die [Mehrzahltabelle von Unicode](https://www.unicode.org/cldr/charts/latest/supplemental/language_plural_rules.html) (Spalte „cardinal“).

## Was geprüft wird {#checks}

Jeder Pull Request wird automatisch geprüft. Ungültiges JSON, unbekannte Schlüssel und fehlende Platzhalter oder Tags lassen die Prüfung fehlschlagen, und die Meldung nennt den betroffenen Schlüssel. Fehlende Texte werden nur aufgelistet.

Dieselbe Prüfung läuft auch auf deinem Rechner, sie braucht nur Python:

```bash
python3 scripts/check_locales.py
```

Wie du deine Übersetzung in der App siehst, steht unter [Frontend mit Hot-Reload](/de/development#frontend-hot-reload).

## Gut zu wissen

- Sprachen, die von rechts nach links geschrieben werden, etwa Arabisch oder Hebräisch, brauchen zuerst Änderungen am Layout. [Öffne bitte ein Issue](https://github.com/m4rcelnoel/ring-off/issues), bevor du anfängst.
- Diese Doku ist von der App getrennt. Es gibt sie auf Englisch und Deutsch.

## Für Entwickler {#developers}

- Neue Texte kommen zuerst in `en.json` und dann als `t('abschnitt.schluessel')` in die Komponenten. Der Typecheck lehnt Schlüssel ab, die es nicht gibt, und ein Test meldet Schlüssel, die niemand verwendet.
- Das Backend meldet Fehler auf Englisch und ergänzt `code` und `params`, die der Browser übersetzt. Verwende `ApiError(400, "errors.mein_schluessel", name=wert)` statt `HTTPException`.
- Logs, MQTT-Topics und Dateinamen bleiben englisch, damit Automationen nicht von der Sprache abhängen.
