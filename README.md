<p align="center">
  <img src="logo.png" width="120" alt="Cratedigger logo">
</p>

<p align="center">
  <a href="https://github.com/Minskiist/cratedigger-homeDJ/actions/workflows/tests.yml"><img src="https://github.com/Minskiist/cratedigger-homeDJ/actions/workflows/tests.yml/badge.svg" alt="tests"></a>
</p>

# Cratedigger – a home DJ for Music Assistant

**Pick who is listening and where to start. Cratedigger keeps the music going.**

<p align="center">
  <img src="docs/screenshots/en-who-is-listening.png" width="200" alt="Who's listening?">
  <img src="docs/screenshots/en-starting-points.png" width="200" alt="Starting points">
  <img src="docs/screenshots/en-now-playing.png" width="200" alt="Now playing">
  <img src="docs/screenshots/en-ask-the-dj.png" width="200" alt="Ask the DJ">
</p>

Cratedigger is a Home Assistant app for households where people have very different music taste.
Each person gets a profile with their own starting points (a few seed artists or playlists).
Tap one, and Music Assistant plays endless radio from there. Like 👍 or block 💩 songs as they
play, and the DJ remembers it for that profile only, so nobody messes up anyone else's taste.

Finnish: [README.fi.md](README.fi.md)

## Features

- **Profiles and starting points**: "Me", "You", "Together", each with its own starting points
- **Endless radio** through Music Assistant, from any starting point
- **Request a song** mid-session: play it next and then either continue in the same style or go
  back to the current channel
- **Likes and blocks per profile** (👍 / 💩), plus listening history
- **Surprise me**: new music close to the profile's taste
- **Blocked words**: keep e.g. Christmas songs out of the queue all year
- **Presets**: start a starting point from a URL, for example a WiiM remote button
- **Home Assistant sidebar** with HA login; optional direct port for a phone home screen shortcut
- **English and Finnish** user interface: follows the browser language automatically (Finnish
  browsers get Finnish, everyone else English), or pick a language per device in the settings
- **Safe by design**: an allow-list of Music Assistant commands; the app never edits your
  playlists or removes favourites

## Requirements

- Home Assistant OS (or Supervised), amd64 or aarch64
- [Music Assistant](https://music-assistant.io/) running as a Home Assistant app
- A music service in Music Assistant and a player

**Tested setup:** Tidal + WiiM Ultra. Other services and players should work through Music
Assistant, but they have not been tested yet. Features a service doesn't support are shown as
switched off.

## Installation

1. In Home Assistant go to **Settings → Apps → App store → ⋮ → Repositories** and add
   `https://github.com/Minskiist/cratedigger-homeDJ`
2. Install **Cratedigger**.
3. In Music Assistant create a token: **Settings → Profile → Long-lived access tokens → Create new
   token**. Give it a name (for example `cratedigger`) and copy it right away: it is shown only
   once. Paste it into the app's options (`ma_token`).
4. Start the app and open **Cratedigger** from the sidebar. A short setup asks for a profile,
   a player and 1–3 starting points.

Full documentation: [cratedigger/DOCS.md](cratedigger/DOCS.md)

## Security note

The sidebar uses Home Assistant's login. The optional **direct port (8000) has no login**: when
it is on, anyone on your home network can control the music. It is off by default.

## How it is built

| Part | Tech |
|---|---|
| Backend | Python, FastAPI, Uvicorn, httpx (Music Assistant API) |
| Storage | SQLite: profiles, starting points, likes, blocks, history |
| Frontend | Vanilla HTML, CSS and JavaScript, installable as a PWA |
| Packaging | Home Assistant app (Docker, Supervisor ingress) |
| Tests | 290+ checks in `cratedigger/tests/`, run against a fake Music Assistant |

The code uses Finnish names (for example `profiilit` = profiles, `lahtopisteet` = starting
points, `siemenet` = seeds), because the project started as a family app in Finland.

Run the tests:

```bash
cd cratedigger
pip install -r requirements.txt
for t in tests/v*_testit.py; do python "$t" || break; done
```

## The story

Cratedigger started as **Koti-DJ** ("home DJ"), a gift to my partner. We have very different
music taste, and we wanted one simple app that asks "who is listening?" and then plays the right
kind of music without mixing up our playlists.

I designed and tested it, and the code was written with [Claude Code](https://claude.com/claude-code).
After a weekend of happy listening I turned it into a public version that anyone with Music
Assistant can install.

## Not affiliated

Cratedigger is an independent project. It is not affiliated with Home Assistant, Music Assistant,
Tidal or WiiM. Their names are used only to describe compatibility.

## License

[MIT](LICENSE) © 2026 Minna Purkunen. The Outfit font is under the SIL Open Font License 1.1.
