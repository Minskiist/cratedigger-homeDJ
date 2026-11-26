# Cratedigger – home DJ for Music Assistant

Choose a profile and a starting point, and Music Assistant plays endless radio from there.
Finnish version: [DOCS.fi.md](DOCS.fi.md).

## Getting started

1. Paste your Music Assistant token into the app options (`ma_token`) and start the app.
2. Open **Cratedigger** from the Home Assistant sidebar. The first time, a short setup asks
   for a profile name, a player and 1–3 starting points.
3. You can edit profiles, starting points and the player later in the settings (⚙ in the top
   corner of the start page). Profile changes are saved automatically.

## Request a song

The requested song plays after the current one, and then either

- **…more like this from here on**: the queue continues as radio based on your request, or
- **…back to the current channel**: the current queue continues after your request.

If nothing is playing through the DJ (the player is silent or in other use), the request starts
right away as radio, and the app tells you so. Cratedigger turns repeat and shuffle off for its own
queue when it starts a starting point or a request, so no song gets stuck on repeat.

## Language

The user interface is in English and Finnish. By default (**Automatic**) it follows the browser
language: a Finnish browser gets Finnish, everything else English. To choose a language yourself,
open **Settings → Kieli / Language** and pick **English** or **Suomi**. The choice is stored in
the browser, so every phone or tablet can use its own language. Profile and starting point names
are your own and are not translated.

[Screenshot: language setting](https://github.com/Minskiist/cratedigger-homeDJ/blob/main/docs/screenshots/en-settings.png)

## Direct port (optional)

The sidebar uses Home Assistant's login. A phone home screen shortcut and presets (for example
WiiM) also need the **direct port**: on the app page go to **Network** → port 8000. It is off by
default, because **the direct port has no login: anyone on your home network can control the
music.** When the port is on, Cratedigger also opens at `http://<home-assistant-host>:8000`, and
the settings page shows the preset URLs.

## Options

- **Music Assistant URL** (`ma_url`): optional. When empty, Cratedigger looks for the Music
  Assistant app in Home Assistant's internal network. If that fails, the log says so; then enter
  the URL, for example `http://<server>:8095`.
- **Music Assistant token** (`ma_token`): required. A long-lived token, created in Music
  Assistant under Settings → Profile.
- **Player** (`ma_player`): the player name in Music Assistant. Optional: you can also choose the
  player on the settings page, which takes precedence. Not needed if you have only one player.
- **Blocked words**: songs whose title or album contains a blocked word are removed from the
  queue in all profiles. Songs you request yourself may still play.
  - `block_holiday_music` (default off): a ready-made Christmas music list (English and Finnish).
  - `blocked_words`: your own words. Partial match, case-insensitive.

Option changes take effect when the app restarts. Blocked words are also shown in Cratedigger's
settings (Music → Blocked words).

## Profiles and starting points

Profiles, starting points and seeds live in the app's database (`/data`, included in backups)
and are edited on the settings page. Seeds (artists and playlists) are found with Music
Assistant's search. Deleting a profile also deletes its likes, blocks, favourite artists and
history, so it asks for confirmation.

You can also import profiles from `profiilit.yaml` in the app's config folder
(`/app_configs/<repo>_cratedigger/`; on older Home Assistant versions
`/addon_configs/<repo>_cratedigger/`): it is imported once, if the database has no profiles yet.
Template: `profiilit.example.yaml`.

Per-profile settings (on the settings page or in the file):

- `allow_provider_favorites` (default off): may the profile add songs and artists to the music
  service's favourites. Add only: removing something in Cratedigger never removes a favourite
  from the service.
- `discovery` (default on): ✨ Surprise me – new music close to the profile's taste.
- `discovery_source_playlist` (optional): a playlist that Surprise me takes its seed artists from.
  Without it, the profile's likes and favourite artists are used.

## Presets (for example a WiiM remote)

Every starting point can be started from `http://<host>:8000/preset/<profile>/<starting-point>`
(Finnish alias: `/esiasetus/...`). All URLs are listed on the settings page for copying and on the
pages `/preset` and `/esiasetus`. The URLs only work when the direct port is on. The profile ID in
the URL does not change if you rename the profile; renaming a starting point does change its URL.
The starting point name becomes lowercase without accents, and spaces become dashes.

Saving in the WiiM Home app: Open Network Stream → Add Stream → Stream URL, then save the stream to
a preset. When you press it, WiiM stops what is playing and tries to play the URL for a few
seconds. Then Cratedigger starts the starting point, so music begins in about 5–10 seconds.

## Moving from Koti-DJ

If there is no database yet and the config folder has the old Koti-DJ's `koti-dj.sqlite3` in a
`migrate/` folder, it is moved over on the first start (likes, blocks, favourite artists,
history). The moved file is renamed with a `.siirretty` ending.

## Licences

Font Outfit: SIL Open Font License 1.1 (`static/fonts/OFL.txt`), Copyright 2021 The Outfit
Project Authors.
