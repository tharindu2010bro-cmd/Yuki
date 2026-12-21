# Yuki

Anime tracker: a single-page web app (GitHub Pages) that is also built into an Android APK with Capacitor.

## Files

| File | What it is |
| --- | --- |
| `index.html` | The whole app |
| `sw.js` | Offline cache for the web version |
| `bridge.js` | Share, file save, vibration and notifications inside the APK |
| `status.html` | Dashboard: service status, config publish, file upload, code editor |
| `yuki-config.json` | Remote config the app reads |
| `widget.py` | Adds widget, background sync, file save and audio service to the Android project |
| `media.py` | Media notification controls |
| `pip.py` | Picture-in-picture |
| `tweaks.py` | Build-time changes to the APK copy of the page |
| `tests/check.js` | Automated checks |

## Release

1. Change the code and raise `YUKI_BUILD` near the top of `index.html` (the app only updates to a higher number).
2. Upload to the draft branch `yuki-edit`, then open a pull request into `main` and check that **Check** passes.
3. Merging to `main` builds the APK (**Build APK**) and replaces the `latest` release.

Changes to `widget.py`, `media.py` or `pip.py` need the new APK to be installed.

## Checks

```
node tests/check.js
```

The checks do not build the APK or test on a phone.

## Data and security

- The library, chat, memory and API keys are stored on the device. Clearing app data deletes them, so save a backup file now and then.
- A backup file can contain API keys and chat if you agree when saving. Do not share such a file.
- For `status.html` use a fine-grained GitHub token limited to this repository, with **Contents: Read and write** only and an expiry date.
