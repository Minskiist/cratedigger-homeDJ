"""Music Assistantin HTTP-rajapinnan asiakas (POST /api).

Turvasääntö: vain alla luetellut komennot ovat sallittuja. Sovellus saa hakea,
lukea ja ohjata toistoa, mutta ei koskaan
  - kutsua suosikkikomentoja (music/favorites/...)
  - luoda, muokata tai poistaa soittolistoja
  - muuttaa Music Assistantin tai Home Assistantin asetuksia.
Uuden komennon lisääminen listaan on tietoinen päätös.
"""

import logging
from collections.abc import Callable

import httpx

log = logging.getLogger("koti-dj.ma")

SALLITUT_KOMENNOT = frozenset({
    # luku ja haku
    "players/all",
    "player_queues/get",
    "music/search",
    "music/playlists/library_items",
    # toiston ohjaus
    "player_queues/play_media",
    "players/cmd/play",
    "players/cmd/pause",
    "players/cmd/play_pause",
    "players/cmd/next",
    "players/cmd/volume_set",
    # versio 2.0.0: jonon vahti (💩-estot). Vain yksittäisen kohteen poisto, ei jonon tyhjennystä.
    "player_queues/items",
    "player_queues/delete_item",
    # versio 2.4.0: Yllätä minut (vain luku)
    "music/artists/similar_artists",
    "music/playlists/playlist_tracks",
    # versio 3.2.0: DJ:n oman jonon toisto ja sekoitus pois päältä, kun DJ käynnistää lähtöpisteen
    # tai toiveen (vain asetus pois; jono soi aina järjestyksessä ilman toistoa).
    "player_queues/repeat",
    "player_queues/shuffle",
    # versio 3.3.1 (luvalla lisätty, vain luku): musiikkipalvelun nimi ja ominaisuudet (vain luku), jotta
    # suosikkilappu ja Yllätä minut näytetään vain, jos palvelu tukee niitä.
    "providers",
})


# AINOA poikkeus säännöstä, ettei musiikkipalveluun kirjoiteta (2.3.0, profiiliasetus 3.0.0).
# Suosikin LISÄYS on sallittu vain profiileille, joilla asetus allow_provider_favorites on päällä
# (oletus pois). Komentoa ei ole tavallisella sallittujen listalla: se menee läpi vain, kun kutsun
# mukana on profiili, jolle asetus sallii sen. Suosikin poisto (music/favorites/remove_item) on
# kielletty kaikilta.
PROFIILIRAJATUT_KOMENNOT = frozenset({"music/favorites/add_item"})


# Radion kokoaminen monesta artistista vie vanhalla läppärillä yli 30 s (todettu 2.4.0:ssa:
# 7 artistia > 30 s), joten toiston käynnistykselle annetaan enemmän aikaa.
ODOTUSAJAT = {
    "player_queues/play_media": 120,
}


class KoodattuVirhe(Exception):
    """Virhe, jonka käyttöliittymä kääntää (3.3.0): koodi + arvot. Viesti on suomenkielinen
    varateksti lokia ja vanhoja asiakkaita varten."""
    oletuskoodi: str | None = None

    def __init__(self, viesti: str = "", koodi: str | None = None, **arvot):
        super().__init__(viesti)
        self.koodi = koodi or self.oletuskoodi
        self.arvot = arvot

    def detail(self) -> dict:
        return {"koodi": self.koodi, "viesti": str(self), "arvot": self.arvot}


class MAVirhe(KoodattuVirhe, RuntimeError):
    pass


class MAClient:
    def __init__(self, url: str, token: str, suosikkioikeus: Callable[[str | None], bool] | None = None):
        self.url = url.rstrip("/")
        self.token_puuttuu = not (token or "").strip()
        # Kertoo, saako profiili lisätä suosikkeja (profiilin asetus tietokannasta). Ilman sitä ei saa.
        self.suosikkioikeus = suosikkioikeus or (lambda _profiili: False)
        self._http = httpx.AsyncClient(
            base_url=self.url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=30,
        )

    async def sulje(self) -> None:
        await self._http.aclose()

    async def kutsu(self, komento: str, *, profiili: str | None = None, aikaraja: float | None = None, **args):
        """Lähettää komennon. `profiili` vaaditaan profiilirajatuille komennoille
        (suosikin lisäys musiikkipalveluun) eikä sitä lähetetä Music Assistantille.
        `aikaraja` sekunteina (oletus 30 s, ks. ODOTUSAJAT)."""
        if komento in PROFIILIRAJATUT_KOMENNOT:
            if not profiili or not self.suosikkioikeus(profiili):
                log.warning("Hylätty: %s profiilille %r (allow_provider_favorites pois päältä)", komento, profiili)
                raise MAVirhe(f"Komento '{komento}' ei ole sallittu tälle profiilille.", "command_not_allowed",
                              komento=komento)
        elif komento not in SALLITUT_KOMENNOT:
            raise MAVirhe(f"Komento '{komento}' ei ole sallittujen listalla.", "command_not_allowed", komento=komento)
        if self.token_puuttuu:
            raise MAVirhe("Music Assistantin tunniste (token) puuttuu.", "token_missing")
        try:
            vastaus = await self._http.post("/api", json={"command": komento, "args": args},
                                            timeout=aikaraja or ODOTUSAJAT.get(komento, 30))
        except httpx.TimeoutException as e:
            raise MAVirhe(f"Music Assistant ei vastannut ajoissa komentoon {komento}", "ma_timeout",
                          komento=komento) from e
        except httpx.HTTPError as e:
            raise MAVirhe(f"Music Assistant ei vastaa: {e}", "ma_unreachable", virhe=str(e)) from e
        if vastaus.status_code in (401, 403):
            # 3.3.1: väärä tai poistettu token käyttäjälle ymmärrettävänä virheenä
            raise MAVirhe(f"Music Assistant hylkäsi tunnisteen ({komento}: {vastaus.status_code}).", "token_invalid",
                          komento=komento, status=vastaus.status_code)
        if vastaus.status_code != 200:
            raise MAVirhe(f"{komento} epäonnistui ({vastaus.status_code}): {vastaus.text[:300]}", "ma_command_failed",
                          komento=komento, status=vastaus.status_code)
        return vastaus.json() if vastaus.content else None

    async def hae_kuva(self, polku: str, provider: str, koko: int = 500) -> tuple[bytes, str]:
        """Hakee kansikuvan MA:n kuvaproxyn kautta (kuville, jotka eivät ole suoraan verkossa)."""
        vastaus = await self._http.get(
            "/imageproxy", params={"path": polku, "provider": provider, "size": koko}
        )
        vastaus.raise_for_status()
        return vastaus.content, vastaus.headers.get("content-type", "image/jpeg")

    async def hae_kuva_osoitteesta(self, osoite: str) -> tuple[bytes, str]:
        """Hakee MA:n oman kuvaproxy-osoitteen (esim. ulkoisen lähteen kansikuva)."""
        if not osoite.startswith(self.url + "/imageproxy"):
            raise MAVirhe("Vain Music Assistantin kuvaproxy on sallittu.")
        vastaus = await self._http.get(osoite)
        vastaus.raise_for_status()
        return vastaus.content, vastaus.headers.get("content-type", "image/jpeg")
