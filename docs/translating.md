# Translating Ring Off

Ring Off comes in English and German. You can add another language or improve an existing one **without any programming**: each language is one text file, and a new file appears in the language menu by itself.

## Add a language on GitHub {#add-a-language}

You only need a GitHub account and a browser.

1. Open [`webapp/locales/en.json` on the `staging` branch](https://github.com/m4rcelnoel/ring-off/blob/staging/webapp/locales/en.json) and copy its content.
2. In the [`webapp/locales` folder](https://github.com/m4rcelnoel/ring-off/tree/staging/webapp/locales), choose **Add file → Create new file**. GitHub offers to create a fork, accept that.
3. Name the file after the [language code](https://en.wikipedia.org/wiki/List_of_ISO_639_language_codes), for example `fr.json` for French or `pt-BR.json` for Brazilian Portuguese.
4. Paste the content and translate the texts on the **right** of each colon.
5. Commit, then open a pull request against **`staging`**.

To fix a mistake, open the file of that language and click the pencil icon instead.

::: tip You don't have to finish
Leave out what you can't translate, or set it to `""`. Ring Off shows those texts in English.
:::

## Rules for the texts {#rules}

| In the file | What to do |
|---|---|
| `"save": "Save Settings"` | Translate only the right side. The left side is the key and stays as it is |
| `{camera}`, `{count}` | Placeholders. Keep them exactly, but put them wherever your sentence needs them |
| `<code>…</code>`, `<strong>…</strong>` | Formatting. Keep the tags |
| `ring-mqtt`, `go2rtc`, `MQTT_USER`, `docker compose …` | Names and commands. Don't translate |

The `push` section contains the push notifications. `errors` and `preflight` contain messages from the server.

### Singular and plural {#plurals}

Texts with a number come in several forms, for example `camera_count_one` and `camera_count_other`. Use the forms your language has. Polish, for instance, needs four:

```json
"camera_count_one": "{count} kamera",
"camera_count_few": "{count} kamery",
"camera_count_many": "{count} kamer",
"camera_count_other": "{count} kamery"
```

The possible endings are `zero`, `one`, `two`, `few`, `many` and `other`. The [Unicode plural table](https://www.unicode.org/cldr/charts/latest/supplemental/language_plural_rules.html) lists which ones your language uses (column "cardinal").

## What gets checked {#checks}

Every pull request is checked automatically. Invalid JSON, unknown keys and missing placeholders or tags make the check fail, and the message names the key to look at. Missing texts are only listed.

You can run the same check on your computer; it needs nothing but Python:

```bash
python3 scripts/check_locales.py
```

To see your translation in the app, follow [Frontend hot-reload](/development#frontend-hot-reload).

## Good to know

- Languages written from right to left, such as Arabic or Hebrew, need changes to the layout first. Please [open an issue](https://github.com/m4rcelnoel/ring-off/issues) before you start.
- These docs are separate from the app. They exist in English and German.

## For developers {#developers}

- New texts go into `en.json` first, then into the components as `t('section.key')`. The typecheck rejects keys that don't exist, and a test reports keys nobody uses.
- The backend answers errors in English and adds `code` and `params`, which the browser translates. Raise `ApiError(400, "errors.my_key", name=value)` instead of `HTTPException`.
- Logs, MQTT topics and file names stay in English, so automations don't depend on the language.
