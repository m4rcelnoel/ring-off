# Settings in the web UI

Open **Settings** with the gear icon in the dashboard. Settings are stored in `data/webapp/settings.json` and take effect immediately — no restart needed.

## Language

Ring Off follows your browser's language. Pick another one here, on the login page or in the setup wizard. The choice applies to this browser only. Is your language missing? You can [add it](/translating).

## Ring Account

Shows whether ring-mqtt is signed in to Ring. **Run setup again** replays the [setup wizard](/guide/installation#the-setup-wizard) — useful to re-check the services or sign in to a different Ring account.

## Cameras

Rename cameras or switch them off. All cameras are on by default. A camera you switch off is off everywhere: it disappears from the dashboard, and its motion and doorbell events are no longer logged, pushed or recorded. Push notifications use the names you give here.

**Show other go2rtc cameras** is for a go2rtc that also serves cameras from other brands. It is on by default, so the dashboard shows every stream in go2rtc. Switch it off and save to see Ring cameras only, including when you add more streams to go2rtc later. This only affects the dashboard; your go2rtc configuration stays as it is.

## Video Recording {#recording}

| Setting | Default | Description |
|---|---|---|
| Record on Motion | on | Save a clip when motion is detected |
| Record on Doorbell | on | Save a clip when the doorbell is pressed |
| Record Sound | on | Save the camera's sound with each clip. Off: new clips have no audio track. Check your local laws on audio recording |
| Clip Duration (seconds) | 60 | Length of each clip (10–300) |
| Clip Retention (days) | 30 | Auto-delete recordings older than this (0 = keep forever) |

See [Recording & NAS](/guides/recording).

## Push Notifications {#notifications}

| Setting | Default | Description |
|---|---|---|
| Notification URL | — | ntfy.sh topic URL or Gotify `/message?token=TOKEN` URL |
| Notification Language | English | Language of the push notifications, the same for every recipient. The wizard suggests the language you use it in |
| Notify on Motion | on | Push on motion events |
| Notify on Doorbell | on | Push when the doorbell rings |
| Notify on Low Battery | on | Alert when a battery drops below the threshold |
| Low Battery Threshold (%) | 20 | Battery level that triggers the alert |
| Notify on Connection Lost | on | Alert when a device goes offline |

See [Push notifications](/guides/notifications).

## Home Assistant

| Setting | Default | Description |
|---|---|---|
| URL | — | Your Home Assistant address, e.g. `http://homeassistant.local:8123` |
| Long-Lived Access Token | — | Token created in HA under Profile → Security |
| Entity Filter | `ring, doorbell` | Comma-separated terms matched against entity IDs and friendly names |

See [Home Assistant](/guides/home-assistant).

## App Access {#access}

| Setting | Default | Description |
|---|---|---|
| Password Protection | off | Puts a login screen in front of the dashboard. The password is stored as a bcrypt hash. |

To change it later you need the **Current Password**.
