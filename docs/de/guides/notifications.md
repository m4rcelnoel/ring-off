# Push-Benachrichtigungen

Ring Off kann Hinweise über **ntfy** oder **Gotify** aufs Handy schicken. Füge die URL unter **Einstellungen → Benachrichtigungs-URL** ein und wähle, bei welchen Ereignissen du benachrichtigt werden willst.

## ntfy {#ntfy}

[ntfy.sh](https://ntfy.sh) ist kostenlos und braucht für öffentliche Topics kein Konto.

1. Installiere die ntfy-App und abonniere ein Topic mit einem langen, schwer zu erratenden Namen.
2. Füge die Topic-URL in den Einstellungen ein:

```
https://ntfy.sh/dein-geheimes-topic
```

::: warning Topic-Namen sind Passwörter
Wer den Namen eines öffentlichen ntfy-Topics kennt, kann dessen Nachrichten mitlesen. Nimm einen zufälligen Namen oder betreibe einen eigenen ntfy-Server.
:::

## Gotify {#gotify}

[Gotify](https://gotify.net) betreibst du selbst. Lege in Gotify eine Application an, kopiere deren Token und füge die Message-URL ein:

```
https://gotify.deinhost.de/message?token=DEIN_APP_TOKEN
```

## Welche Ereignisse benachrichtigen {#which-events-notify}

| Einstellung | Standard | Wann |
|---|---|---|
| Beim Klingeln benachrichtigen | an | jemand klingelt |
| Bei Bewegung benachrichtigen | an | Bewegung wird erkannt |
| Bei schwachem Akku benachrichtigen | an | ein Akku fällt unter den **Schwellwert für den Akku** (standardmäßig 20 %) |
| Bei Verbindungsverlust benachrichtigen | an | ein Gerät geht offline |

## Sprache {#language}

Die Nachrichten verschickt der Server, und der weiß nicht, welche Sprache dein Handy spricht. Du wählst sie unter **Einstellungen → Sprache der Nachrichten**; alle Empfänger bekommen denselben Text.

## Testen {#test-it}

Im Schritt **Hinweise** des Einrichtungsassistenten gibt es den Knopf **Testnachricht senden**, der den genauen HTTP-Status meldet. Du erreichst ihn über **Einstellungen → Einrichtung erneut starten**.

Die Nachricht wird vom **Server** verschickt, nicht von deinem Browser – der Benachrichtigungsdienst muss also von dem Rechner aus erreichbar sein, auf dem Ring Off läuft. `localhost` und die eigenen Dienste von Ring Off werden abgelehnt; für einen Server auf demselben Rechner nimm dessen Adresse im Heimnetz.

Es kommt nichts an? Siehe [Push-Benachrichtigungen kommen nicht an](/de/troubleshooting#push-notifications-are-not-delivered).
