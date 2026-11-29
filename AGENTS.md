# Agent-Regeln für den Fork 0llirocks/paperlesspaper-firmware-offline

Diese Datei liegt im Branch `claude` (Ordner `.claude-local/`) und gehört nicht zum Projekt.

## Projektregeln

Die Regeln des Projekts selbst stehen in `../copilot-instructions.md` (Firmware, Web-UI,
Prettier, Design). Sie gelten unverändert:

@../copilot-instructions.md

## Repositories

- `origin` = Fork `0llirocks/paperlesspaper-firmware-offline` (hierhin pushen)
- `upstream` = `paperlesspaper/paperlesspaper-firmware-offline` (nur lesen, **nie pushen**)
- Auf GitHub **nichts** im Upstream-Repo kommentieren, keine Issues/PRs dort anlegen oder
  ändern, außer der Nutzer verlangt es ausdrücklich für genau diesen Schritt.

## Branches (Details: `docs/branching.md`)

- Feature-Branches zweigen von `upstream/dev` ab: `feature/<thema>` bzw. `fix/<thema>`.
- `main` und `dev` im Fork nie direkt bearbeiten und **nie in den Fork pushen**: ein Push auf
  `main`/`dev` startet dort `deploy.yml`, dessen HIL-Job auf einen Runner wartet, den es im Fork
  nicht gibt.
- Agent-Dateien (`AGENTS.md`, `CLAUDE.md`, `.claude/`, Notizen) nur im Branch `claude`, nie in
  einem Feature-Branch.
- Commit-Stil wie upstream: `feat(main) …`, `fix(web) …`, `feat(deploy) …` (Bereich in
  Klammern: `main` = Firmware, `web` = Web-UI, `deploy` = CI/Tests).

## Dinge, die gemeinsam geändert werden müssen

Limits und BLE-UUIDs stehen an mehreren Stellen und werden von
`webtest/test_consistency.py` verglichen:

- Firmware: `src/main.cpp`, `src/types.h`
- Web-UI: `web/src/app.js` (`DEVICE_LIMITS`), `web/src/DeviceBleInterface.js`, `web/src/index.html`
- Simuliertes Gerät: `webtest/simdevice.py`
- Hardware-Tests: `hil/settings.py`
- Doku: `README.md`, `settings_sample.json`

## EEPROM-Belegung (2048 Bytes)

| Adresse | Inhalt |
| :--- | :--- |
| 0–39 / 40–105 | WLAN-SSID / -Passwort |
| 210, 220, 230 | Sleep-Timeout, Orientierung, Anzeigeinhalt |
| 499 | Init-Marker (42) |
| 500 + 5 … 500 + 819 | Settings (`saveSettingsToFlash`) |
| 500 + 820 … | Erweiterungen (Immich, siehe `docs/immich.md`) |

## Werkzeuge

`setup.ps1` gibt es nur für Windows. Auf dem Mac des Nutzers sind dieselben Schritte von Hand
gemacht (upstream-Push gesperrt, `.git/info/exclude`, Verweise, `pre-push`-Hook).

Mac (eingerichtet 2026-11-29):
- Python über pyenv (`eval "$(pyenv init - zsh)"` im selben Bash-Aufruf), Version 3.14 in
  `.python-version`. 3.11 wie in der CI baut nicht mit Homebrews `openssl@4`.
- `.venv/` im Repo-Wurzelordner mit PlatformIO, pytest, Playwright (Chromium installiert).
  `.python-version`, `.venv/`, `.immich.env` stehen in `.git/info/exclude`.
- Node über nvm (v26; CI nutzt 20). Host-Compiler: Apple clang.

```bash
.venv/bin/pio test -e native
.venv/bin/pio run -e epd7          # bzw. epd13
(cd web && npm ci && npm run build)
.venv/bin/python -m pytest webtest -q -p no:cacheprovider
.venv/bin/python .claude-local/tools/immich_check/immich_check.py   # braucht .immich.env
```

Im Bericht immer klar sagen, was ungetestet ist (Display, Lagesensor, BLE mit Gerät, Deep
Sleep, Speicher beim Bildaufbereiten).
