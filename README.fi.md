<p align="center">
  <img src="logo.png" width="120" alt="Cratedigger-logo">
</p>

<p align="center">
  <a href="https://github.com/Minskiist/cratedigger-homeDJ/actions/workflows/tests.yml"><img src="https://github.com/Minskiist/cratedigger-homeDJ/actions/workflows/tests.yml/badge.svg" alt="tests"></a>
</p>

# Cratedigger – Koti-DJ Music Assistantille

**Valitse, kuka kuuntelee ja mistä lähdetään. Cratedigger pitää musiikin soimassa.**

<p align="center">
  <img src="docs/screenshots/fi-who-is-listening.png" width="200" alt="Kuka kuuntelee?">
  <img src="docs/screenshots/fi-starting-points.png" width="200" alt="Lähtöpisteet">
  <img src="docs/screenshots/fi-now-playing.png" width="200" alt="Nyt soi">
  <img src="docs/screenshots/fi-ask-the-dj.png" width="200" alt="Toivo DJ:ltä">
</p>

Cratedigger on Home Assistant -sovellus kotiin, jossa musiikkimaut eroavat. Jokaisella on oma
profiili ja omat lähtöpisteet (muutama artisti tai soittolista). Napauta lähtöpistettä, niin
Music Assistant soittaa siitä loputonta radiota. Tykkäykset 👍 ja estot 💩 muistetaan
profiilikohtaisesti, joten kukaan ei sotke toisen makua.

English: [README.md](README.md)

## Ominaisuudet

- Profiilit ja lähtöpisteet, loputon radio Music Assistantin kautta
- Toivo DJ:ltä: toive seuraavaksi, sitten samankaltaista tai takaisin nykyiseen kanavaan
- Tykkäykset, estot ja kuunteluhistoria profiileittain
- Yllätä minut: uutta musiikkia lähellä profiilin makua
- Estosanat, esim. joululaulut pois jonosta ympäri vuoden
- Esiasetukset osoitteina (esim. WiiM-kaukosäätimen napit)
- Home Assistantin sivupalkki ja kirjautuminen, valinnainen suora portti
- Käyttöliittymä englanniksi ja suomeksi: kieli valitaan automaattisesti selaimen kielen mukaan
  (suomenkielinen selain → suomi, muut → englanti), tai sen voi valita asetuksista laitekohtaisesti

## Asennus

1. Home Assistantissa: **Asetukset → Sovellukset → Sovelluskauppa → ⋮ → Repositoriot**, lisää
   `https://github.com/Minskiist/cratedigger-homeDJ`
2. Asenna **Cratedigger**.
3. Luo Music Assistantissa token: **Settings → Profile → Long-lived access tokens → Create new
   token**. Anna tokenille nimi (esim. `cratedigger`) ja kopioi se heti talteen: se näytetään vain
   kerran. Liitä se sovelluksen asetukseen `ma_token`.
4. Käynnistä sovellus ja avaa **Cratedigger** sivupalkista.

Ohjeet: [cratedigger/DOCS.fi.md](cratedigger/DOCS.fi.md)

**Testattu kokoonpano:** Tidal + WiiM Ultra.

**Huom:** valinnaisessa suorassa portissa (8000) ei ole kirjautumista. Se on oletuksena pois päältä.

## Tarina

Cratedigger syntyi Koti-DJ:nä, lahjana puolisolleni. Minä suunnittelin ja testasin, koodin
kirjoitti [Claude Code](https://claude.com/claude-code).

## Lisenssi

[MIT](LICENSE) © 2026 Minna Purkunen
