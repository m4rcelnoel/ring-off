# Home Assistant

Ring Off can show your Ring-related Home Assistant entities in its own **HA** panel.

## Connect Home Assistant

1. In Home Assistant, open your **Profile → Security** and create a **Long-Lived Access Token**.
2. In Ring Off, open **Settings** and enter your HA address under **Home Assistant → URL**, e.g. `http://homeassistant.local:8123`.
3. Paste the token into **Long-Lived Access Token** and save. If you change the URL later, enter the token again.

The **HA** panel in the sidebar (bottom bar on phones) then lists matching entities.

## Entity filter

By default the panel shows entities whose ID or friendly name contains `ring` or `doorbell`. If yours are named differently — for example in another language — adjust **Entity Filter** in Settings. It takes comma-separated terms:

```
ring, doorbell, klingel, haustür
```

## Sharing the MQTT broker

Home Assistant can also read ring-mqtt's devices directly over MQTT. You have two options:

- **Use Home Assistant's broker for everything** — see [Existing MQTT broker](/guides/mqtt-broker).
- **Publish Ring Off's bundled broker** to Home Assistant — add a password first, then publish port 1883. See [Securing Mosquitto](/configuration/ports#securing-mosquitto).

## Use recordings in automations

Ring Off sends an [MQTT message](/guides/recording#clip-message) when a clip is finished. Home Assistant can react to it, for example to analyse the clip and attach it to a notification.

**1. Connect Home Assistant to the same broker** as Ring Off — see [Sharing the MQTT broker](#sharing-the-mqtt-broker).

**2. Make the clips available** under `/media/ring-off` in Home Assistant. The message contains only the path, not the video.

- **Home Assistant in Docker on the same host** — add a volume to the Home Assistant container:

  ```yaml
  volumes:
    - /path/to/ring-off/data/videos:/media/ring-off:ro
  ```

- **Home Assistant OS or another machine** — share the recordings folder over the network (SMB or NFS), then add it in Home Assistant under **Settings → System → Storage** as network storage named `ring-off`, with usage **Media**.

**3. Create the automation.** This example uses the [LLM Vision](https://llmvision.gitbook.io/getting-started/) integration; leave that action out and write your own `message` if you only want the video:

```yaml
triggers:
  - trigger: mqtt
    topic: ring-off/+/recording
actions:
  - action: llmvision.video_analyzer
    data:
      provider: YOUR_PROVIDER_ID
      message: Briefly describe what happens in this doorbell video.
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

Good to know:

- The message arrives after the clip has ended. For faster notifications, shorten **Clip Duration** in [Settings](/configuration/settings#recording).
- The companion app accepts videos up to 50 MB.
