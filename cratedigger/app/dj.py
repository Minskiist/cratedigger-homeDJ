"""DJ-logiikka: soittimen tunnistus, siementen haku, radion käynnistys ja Nyt soi -tila."""

import asyncio
import logging
import random
import time
from dataclasses import dataclass, field

from .ma_client import KoodattuVirhe, MAClient, MAVirhe
from .profiilit import Lahtopiste, Profiili, Siemen
from .tietokanta import Tietokanta, kappaleavain, normalisoi

log = logging.getLogger("koti-dj.dj")

TYKATYT = "Tykätyt"         # jokaisen profiilin automaattinen lähtöpiste (2.2.0)
YLLATA = "Yllätä minut"     # löytölähtöpiste (2.4.0), profiiliasetus discovery (3.0.0)
YLLATA_LAHTOJA = 3          # montako suosikkiartistia lähtöpisteeksi
YLLATA_LAAJENNA = 3         # monelleko 1. askeleen artistille haetaan 2. askel
YLLATA_SIEMENIA = (5, 8)    # montako artistia siemeniksi (vähintään, enintään)
JONOVAHDIN_VALI_S = 4      # kuinka usein jonovahti katsoo jonon
JONOVAHDIN_ULOTTUVUUS = 30  # montako tulevaa kohdetta tarkistetaan
LOPPUUN_MARGINAALI_S = 20   # kappale kuunneltiin loppuun, jos jäljellä oli alle tämän
# Toivetavat (3.2.0): molemmat soivat nykyisen kappaleen jälkeen.
TOIVETAVAT = ("samankaltainen", "kanava")
TAYDENNYS_VIIVE_S = 15      # toiveradion jälkeen: näin monen sekunnin päästä tarkistetaan jono
PALVELUN_VALIMUISTI_S = 600  # providers-tiedot (3.3.1)
# Tilanteet, joissa käyttäjän pitää ensin tehdä jotain (valita soitin, antaa token): jonovahti
# odottaa hiljaa eikä kirjaa toistuvia varoituksia (3.3.1).
ODOTUSKOODIT = ("choose_player", "token_missing", "token_invalid")
EI_SOI_SYYT = {             # miksi toive alkoi heti: koodi käyttöliittymälle, teksti lokiin
    "muu": "soitin oli muussa käytössä",
    "ei_toistoa": "mikään ei soinut",
    "ei_saatavilla": "soitin ei vastannut",
}


class Ristiriita(KoodattuVirhe):
    """Toiminto ei sovi tilanteeseen (esim. soitin muussa käytössä). HTTP 409."""


def _normalisoi(nimi: str) -> str:
    return nimi.casefold().strip().rstrip(".").strip()


@dataclass
class Kaynnistystulos:
    profiili: str
    lahtopiste: str
    loydetyt: list[dict] = field(default_factory=list)
    puuttuvat: list[str] = field(default_factory=list)
    profiili_id: str = ""


class DJ:
    def __init__(self, ma: MAClient, soittimen_nimi: str, tk: Tietokanta | None = None):
        self.ma = ma
        self.soittimen_nimi = soittimen_nimi
        self.tk = tk
        self._player_id: str | None = None
        # Mitä viimeksi käynnistettiin. Tallennetaan tietokantaan, jotta profiili (jonka
        # estot ja historia ovat käytössä) säilyy myös sovelluksen uudelleenkäynnistyksen yli.
        self.nykyinen: Kaynnistystulos | None = None
        if tk and tk.tila("aktiivinen_profiili_id"):
            self.nykyinen = Kaynnistystulos(
                profiili=tk.tila("aktiivinen_profiili") or "",
                lahtopiste=tk.tila("aktiivinen_lahtopiste") or "",
                profiili_id=tk.tila("aktiivinen_profiili_id"),
            )
        # Jonovahdin ja historian tila
        self._historia: dict | None = None  # {"rivi", "jonokohde", "kulunut"}
        self._merkitty_tulos: dict[str, str] = {}  # jonokohde -> "ohitettu" | "estetty"
        self._vahti: asyncio.Task | None = None
        # Blocked words (2.1.0 joululauluesto, 3.0.0 yleinen): kaikki profiilit. Asetetaan asetuksista.
        self.estosanat: list[str] = []
        # Itse toivottuja kappaleita (Toivo DJ:ltä) ei poisteta: toive on tietoinen valinta.
        self._toivotut: set[str] = set()
        # Yllätä minut -istunnon suodatin (2.4.0): jo soineet kappaleet ja suosikkiartistit pois.
        self._uutuussuodatin: dict | None = None
        self._edellinen_kaytto: str | None = None  # käyttötilan vaihdot lokiin
        # "Muussa käytössä" pysyy päällä, kunnes on selvä näyttö DJ:n jonon soinnista.
        self._muu_lukittu = False
        self._viim_jonoaika: tuple[float, float] | None = None  # (päivitetty, kulunut)
        # 3.2.0: jonon (toistotila, sekoitus) muutosten seuranta ja toivejonon täydennys
        self._jonoasetukset: tuple[str | None, bool] | None = None
        self._taydennys: asyncio.Task | None = None
        # 3.3.1: musiikkipalvelun tiedot (providers, välimuistissa) ja jonovahdin odotustila
        self._palvelu: dict | None = None
        self._palvelu_haettu = 0.0
        self._vahti_odottaa: str | None = None

    # ---- musiikkipalvelu (3.3.1) ----

    async def palvelu(self) -> dict:
        """Musiikkipalvelun nimi ja ominaisuudet Music Assistantista (providers, vain luku).
        {"nimi": "Tidal" | None, "suosikit": bool, "samankaltaiset": bool | None}
        suosikit: voiko kappaleita ja artisteja lisätä palvelun suosikkeihin (library_*_edit).
        samankaltaiset: tukeeko palvelu samankaltaisia artisteja (Yllätä minut); None = ei tiedossa.
        Haetaan enintään 10 minuutin välein; virhetilanteessa ominaisuudet piilotetaan."""
        if self._palvelu is not None and time.monotonic() - self._palvelu_haettu < PALVELUN_VALIMUISTI_S:
            return self._palvelu
        try:
            tarjoajat = await self.ma.kutsu("providers") or []
        except MAVirhe as e:
            log.info("Musiikkipalvelun tietoja ei saatu (%s): suosikkien lisäys piilotetaan", e)
            return {"nimi": None, "suosikit": False, "samankaltaiset": None}
        palvelut = [p for p in tarjoajat if p.get("type") == "music" and p.get("available", True)
                    and p.get("is_streaming_provider") and "search" in (p.get("supported_features") or [])]
        if not palvelut:  # esim. vain paikalliset tiedostot
            palvelut = [p for p in tarjoajat if p.get("type") == "music" and p.get("domain") != "builtin"
                        and "search" in (p.get("supported_features") or [])]
        # Varsinaiset musiikkipalvelut ensin: suosikit tai samankaltaiset artistit (esim. Tidal). Pelkkä
        # radiohaku (RadioBrowser) ei kuulu nimeen.
        kirjastot = [p for p in palvelut if {"library_tracks_edit", "similar_artists"} & set(p.get("supported_features") or [])]
        palvelut = kirjastot or palvelut[:1]
        ominaisuudet = set().union(*(set(p.get("supported_features") or []) for p in palvelut)) if palvelut else set()
        self._palvelu = {
            "nimi": " / ".join(dict.fromkeys(str(p.get("name")) for p in palvelut if p.get("name"))) or None,
            "suosikit": bool(palvelut) and {"library_tracks_edit", "library_artists_edit"} <= ominaisuudet,
            "samankaltaiset": "similar_artists" in ominaisuudet,
        }
        self._palvelu_haettu = time.monotonic()
        log.info("Musiikkipalvelu: %s (suosikit %s, samankaltaiset artistit %s)", self._palvelu["nimi"] or "-",
                 _paalla(self._palvelu["suosikit"]), _paalla(self._palvelu["samankaltaiset"]))
        return self._palvelu

    # ---- soitin ----

    async def player_id(self) -> str:
        """Soittimen koko tunniste. Haetaan players/all-listasta nimellä.

        players/get_by_name voi palauttaa samannimisen protokollasoittimen
        (esim. Chromecast tai DLNA), jolla ei ole jonoa, joten sitä ei käytetä.
        """
        if self._player_id is None:
            soittimet = [p for p in await self.ma.kutsu("players/all")
                         if p.get("type") == "player" and not _selainsoitin(p)]
            if not self.soittimen_nimi:
                # Asetus puuttuu: kelpaa vain, jos Music Assistantissa on täsmälleen yksi soitin.
                if len(soittimet) != 1:
                    nimet = ", ".join(sorted(str(p.get("name")) for p in soittimet)) or "ei yhtään"
                    raise MAVirhe(f"Valitse soitin Cratediggerin asetussivulla (⚙). "
                                  f"Music Assistantin soittimet: {nimet}.", "choose_player", soittimet=nimet)
                self.soittimen_nimi = soittimet[0].get("name") or ""
                log.info("Soitinta ei ole asetettu; Music Assistantissa on vain yksi: '%s'", self.soittimen_nimi)
            osumat = [p for p in soittimet if p.get("name") == self.soittimen_nimi]
            if len(osumat) != 1:
                raise MAVirhe(
                    f"Soitinta '{self.soittimen_nimi}' ei löytynyt yksiselitteisesti ({len(osumat)} osumaa).",
                    "player_ambiguous", nimi=self.soittimen_nimi, osumia=len(osumat))
            self._player_id = osumat[0]["player_id"]
            log.info("Soitin '%s' = %s", self.soittimen_nimi, self._player_id)
        return self._player_id

    async def soittimet(self) -> list[str]:
        """Music Assistantin soittimien nimet (asetussivun soitinvalinta). Selainsoittimet
        (Music Assistantin "Web (…)"-soittimet) jätetään pois (3.2.0)."""
        return sorted({str(p.get("name")) for p in await self.ma.kutsu("players/all")
                       if p.get("type") == "player" and p.get("name") and not _selainsoitin(p)},
                      key=str.casefold)

    def vaihda_soitin(self, nimi: str) -> None:
        """Asetussivulta valittu soitin. Tunniste haetaan uudelleen seuraavalla kutsulla."""
        if nimi != self.soittimen_nimi:
            log.info("Soitin vaihdettu: '%s' -> '%s'", self.soittimen_nimi, nimi)
        self.soittimen_nimi = nimi
        self._player_id = None

    # ---- siemenet ----

    async def _hae_artisti(self, nimi: str) -> dict | None:
        tulos = await self.ma.kutsu("music/search", search_query=nimi, media_types=["artist"], limit=10)
        haettu = _normalisoi(nimi)
        return next((a for a in tulos.get("artists", []) if _normalisoi(a.get("name", "")) == haettu), None)

    async def _hae_soittolista(self, nimi: str) -> dict | None:
        haettu = _normalisoi(nimi)
        kirjasto = await self.ma.kutsu("music/playlists/library_items", search=nimi, limit=25)
        osuma = next((p for p in kirjasto or [] if _normalisoi(p.get("name", "")) == haettu), None)
        if osuma:
            return osuma
        tulos = await self.ma.kutsu("music/search", search_query=nimi, media_types=["playlist"], limit=10)
        return next((p for p in tulos.get("playlists", []) if _normalisoi(p.get("name", "")) == haettu), None)

    async def hae_siemen(self, siemen: Siemen) -> dict | None:
        if siemen.uri:
            return {"name": siemen.nimi, "uri": siemen.uri}
        try:
            if siemen.tyyppi == "artisti":
                return await self._hae_artisti(siemen.nimi)
            return await self._hae_soittolista(siemen.nimi)
        except MAVirhe as e:
            log.warning("Siemenen '%s' haku epäonnistui: %s", siemen.nimi, e)
            return None

    # ---- käynnistys ----

    def valitse(self, profiili: Profiili, lahtopiste: Lahtopiste) -> Lahtopiste:
        if not lahtopiste.satunnainen:
            return lahtopiste
        vaihtoehdot = [l for l in profiili.lahtopisteet if not l.satunnainen and l.siemenet]
        if not vaihtoehdot:
            raise MAVirhe("Yllätettävää ei ole: profiililla ei ole lähtöpisteitä, joissa on siemeniä.", "random_no_startpoints")
        valittu = random.choice(vaihtoehdot)
        log.info("Yllätä minut -> %s", valittu.nimi)
        return valittu

    async def kaynnista(self, profiili: Profiili, lahtopiste: Lahtopiste) -> Kaynnistystulos:
        lahtopiste = self.valitse(profiili, lahtopiste)
        tulos = Kaynnistystulos(profiili=profiili.nimi, lahtopiste=lahtopiste.nimi, profiili_id=profiili.id)

        uris = []
        for siemen in lahtopiste.siemenet:
            item = await self.hae_siemen(siemen)
            if item and item.get("uri"):
                uris.append(item["uri"])
                tulos.loydetyt.append({"tyyppi": siemen.tyyppi, "nimi": item.get("name"), "uri": item["uri"]})
            else:
                tulos.puuttuvat.append(f"{siemen.tyyppi}: {siemen.nimi}")
                log.warning("[%s / %s] siementä ei löytynyt: %s '%s'",
                            profiili.nimi, lahtopiste.nimi, siemen.tyyppi, siemen.nimi)

        if not uris:
            raise MAVirhe(f"Lähtöpisteelle '{lahtopiste.nimi}' ei löytynyt yhtään siementä.", "seeds_not_found",
                          nimi=lahtopiste.nimi)
        await self._kaynnista_radio(tulos, uris)
        return tulos

    async def _kaynnista_radio(self, tulos: Kaynnistystulos, uris: list[str]) -> None:
        # Radiotila: MA muuntaa siemenet loputtomaksi dynaamiseksi
        # radio_playlist://-jonoksi (todettu vaiheessa 2), joten musiikki ei lopu.
        await self._toisto_ja_sekoitus_pois(await self.player_id())
        await self.ma.kutsu(
            "player_queues/play_media",
            queue_id=await self.player_id(),
            media=uris,
            option="replace",
            radio_mode=True,
        )
        log.info("[%s / %s] käynnistetty %d siemenellä", tulos.profiili, tulos.lahtopiste, len(uris))
        self._aseta_nykyinen(tulos)
        self._vapauta_muu()

    async def kaynnista_tykatyt(self, profiili: Profiili) -> Kaynnistystulos:
        """Tykätyt-lähtöpiste: siemeninä profiilin 👍-kappaleet ja suosikkiartistit
        (enintään 10, satunnaisesti valittuna)."""
        siemenet = self.tk.tykatyt_siemenet(profiili.id) if self.tk else []
        if not siemenet:
            raise MAVirhe("Tykätyt: profiililla ei ole vielä tykkäyksiä eikä suosikkiartisteja.", "liked_empty")
        tulos = Kaynnistystulos(profiili=profiili.nimi, lahtopiste=TYKATYT, loydetyt=siemenet,
                                profiili_id=profiili.id)
        log.info("[%s / %s] siemenet: %s", profiili.nimi, TYKATYT, ", ".join(s["nimi"] for s in siemenet))
        await self._kaynnista_radio(tulos, [s["uri"] for s in siemenet])
        return tulos

    # ---- Yllätä minut (versio 2.4.0; profiiliasetus discovery 3.0.0) ----

    async def _suosikkiartistit_yllatykseen(self, profiili: Profiili) -> list[dict]:
        """Profiilin suosikkiartistit: lähdesoittolista (asetus discovery_source_playlist, jos
        annettu), DJ:n tykätyt ja suosikkiartistit. Palauttaa [{nimi, uri, lahde}], uri voi puuttua."""
        profiili_id = profiili.id
        artistit: dict[str, dict] = {}

        def lisaa(nimi, uri, lahde):
            avain = normalisoi(nimi)
            if avain and (avain not in artistit or (uri and not artistit[avain]["uri"])):
                artistit[avain] = {"nimi": nimi, "uri": uri, "lahde": lahde}

        lahdelista = profiili.discovery_source_playlist
        soittolista = await self._hae_soittolista(lahdelista) if lahdelista else None
        if soittolista:
            kappaleet = await self.ma.kutsu(
                "music/playlists/playlist_tracks", item_id=str(soittolista["item_id"]),
                provider_instance_id_or_domain=soittolista.get("provider") or "library") or []
            for k in kappaleet:
                for a in k.get("artists", []):
                    lisaa(a.get("name"), a.get("uri"), lahdelista)
        elif lahdelista:
            log.warning("Yllätä minut: soittolistaa '%s' ei löytynyt", lahdelista)
        if self.tk:
            for r in self.tk.tykkaykset(profiili_id):
                for nimi in (r.get("artisti") or "").split(", "):
                    lisaa(nimi, None, "DJ:n tykätyt")
            for r in self.tk.suosikkiartistit(profiili_id):
                lisaa(r["artisti"], r["uri"], "suosikkiartistit")
        return list(artistit.values())

    async def _samankaltaiset(self, artisti: dict, maara: int = 10) -> list[dict]:
        uri = artisti.get("uri")
        if not uri:
            loydetty = await self._hae_artisti(artisti["nimi"])
            uri = (loydetty or {}).get("uri")
            artisti["uri"] = uri
        if not uri or "://artist/" not in uri:
            return []
        provider, item_id = uri.split("://artist/", 1)
        try:
            tulos = await self.ma.kutsu("music/artists/similar_artists", item_id=item_id,
                                        provider_instance_id_or_domain=provider, limit=maara) or []
        except MAVirhe as e:
            log.warning("Yllätä minut: samankaltaisia ei saatu artistille %s: %s", artisti["nimi"], e)
            return []
        return [{"nimi": a["name"], "uri": a["uri"]} for a in tulos if a.get("name") and a.get("uri")]

    async def kaynnista_yllatys(self, profiili: Profiili) -> Kaynnistystulos:
        """Uutta musiikkia lähellä profiilin makua: 3 suosikkiartistia -> samankaltaiset ->
        niiden samankaltaiset. Suosikit pois, 5–8 artistia siemeniksi."""
        if not profiili.discovery:
            raise MAVirhe("Yllätä minut (uutuudet) ei ole käytössä tässä profiilissa.", "surprise_disabled")
        suosikit = await self._suosikkiartistit_yllatykseen(profiili)
        if not suosikit:
            raise MAVirhe("Yllätä minut: suosikkiartisteja ei löytynyt.", "surprise_no_favorites")
        tutut = {normalisoi(a["nimi"]) for a in suosikit}
        lahdot = random.sample(suosikit, min(YLLATA_LAHTOJA, len(suosikit)))

        # 1. askel: samankaltaiset jokaiselle lähtöartistille (rinnakkain)
        askel1 = await asyncio.gather(*(self._samankaltaiset(a) for a in lahdot))
        polut: dict[str, dict] = {}  # artistiavain -> {nimi, uri, polku, askel}
        laajennettavat = []
        for lahto, samat in zip(lahdot, askel1):
            for s in samat:
                avain = normalisoi(s["nimi"])
                if avain not in polut:
                    polut[avain] = {**s, "polku": [lahto["nimi"], s["nimi"]], "askel": 1}
            uudet = [s for s in samat if normalisoi(s["nimi"]) not in tutut]
            laajennettavat += [(lahto, s) for s in random.sample(uudet, min(YLLATA_LAAJENNA, len(uudet)))]

        # 2. askel: samankaltaisten samankaltaiset (rinnakkain)
        askel2 = await asyncio.gather(*(self._samankaltaiset(s) for _, s in laajennettavat))
        for (lahto, valissa), samat in zip(laajennettavat, askel2):
            for s in samat:
                avain = normalisoi(s["nimi"])
                if avain not in polut:  # jo 1. askeleessa löytynyt pitää lyhyemmän polkunsa
                    polut[avain] = {**s, "polku": [lahto["nimi"], valissa["nimi"], s["nimi"]], "askel": 2}

        # Suodatus: suosikit pois. Kaukaisempia (2. askel) suositaan.
        ehdokkaat = [p for a, p in polut.items() if a not in tutut]
        kaukaiset = [p for p in ehdokkaat if p["askel"] == 2]
        laheiset = [p for p in ehdokkaat if p["askel"] == 1]
        maara = min(random.randint(*YLLATA_SIEMENIA), len(ehdokkaat))
        valitut = random.sample(kaukaiset, min(maara, len(kaukaiset)))
        valitut += random.sample(laheiset, min(maara - len(valitut), len(laheiset)))
        if not valitut:
            raise MAVirhe("Yllätä minut: uusia artisteja ei löytynyt. Yritä uudelleen.", "surprise_no_new_artists")

        log.info("[%s / %s] lähtö: %s | ehdokkaita %d (2. askel %d), suosikkeja suodatettu %d",
                 profiili.nimi, YLLATA, ", ".join(a["nimi"] for a in lahdot), len(ehdokkaat),
                 len(kaukaiset), len(polut) - len(ehdokkaat))
        for v in valitut:
            log.info("[%s / %s] hyppy: %s", profiili.nimi, YLLATA, " → ".join(v["polku"]))

        tulos = Kaynnistystulos(
            profiili=profiili.nimi, lahtopiste=YLLATA, profiili_id=profiili.id,
            loydetyt=[{"tyyppi": "artisti", "nimi": v["nimi"], "uri": v["uri"], "polku": v["polku"]} for v in valitut],
        )
        suodatin = {
            "avaimet": self.tk.soineet_avaimet(profiili.id) if self.tk else set(),
            "artistit": tutut,
        }
        await self._kaynnista_radio(tulos, [v["uri"] for v in valitut])
        self._uutuussuodatin = suodatin  # vasta onnistuneen käynnistyksen jälkeen
        return tulos

    async def hae_artistit(self, haku: str, maara: int = 10) -> list[dict]:
        """Artistihaku (Lisää suosikkiartisti)."""
        tulos = await self.ma.kutsu("music/search", search_query=haku, media_types=["artist"], limit=maara)
        return [
            {"uri": a["uri"], "nimi": a.get("name"), "kansikuva": _kuva_url(_ensimmainen_kuva(a))}
            for a in (tulos or {}).get("artists", [])[:maara] if a.get("uri") and a.get("name")
        ]

    async def hae_soittolistat(self, haku: str, maara: int = 10) -> list[dict]:
        """Soittolistahaku (lähtöpisteen siemenet): ensin oma kirjasto, sitten musiikkipalvelut."""
        kirjasto = await self.ma.kutsu("music/playlists/library_items", search=haku, limit=maara) or []
        tulos = await self.ma.kutsu("music/search", search_query=haku, media_types=["playlist"], limit=maara)
        nahdyt, listat = set(), []
        for p in list(kirjasto) + list((tulos or {}).get("playlists", [])):
            if not p.get("uri") or not p.get("name") or p["uri"] in nahdyt:
                continue
            nahdyt.add(p["uri"])
            listat.append({"uri": p["uri"], "nimi": p["name"], "omistaja": p.get("owner") or "",
                           "kansikuva": _kuva_url(_ensimmainen_kuva(p))})
        return listat[:maara * 2]

    def _aseta_nykyinen(self, tulos: Kaynnistystulos) -> None:
        if tulos.lahtopiste != YLLATA:
            self._uutuussuodatin = None  # uutuussuodatin vain Yllätä minut -istunnossa
        self.nykyinen = tulos
        if self.tk:
            self.tk.aseta_tila("aktiivinen_profiili_id", tulos.profiili_id)
            self.tk.aseta_tila("aktiivinen_profiili", tulos.profiili)
            self.tk.aseta_tila("aktiivinen_lahtopiste", tulos.lahtopiste)

    def _vapauta_muu(self) -> None:
        """DJ käynnisti itse musiikin: soitin on taas DJ:n käytössä."""
        self._muu_lukittu = False
        self._viim_jonoaika = None

    def _lukitse_muu(self, kaytto: str, syy: str, jono: dict) -> tuple[str, str]:
        """Pitää "muu"-tilan päällä satunnaisten päivitysten yli.

        Ulkoisen soiton aikana MA päivittää jonon aikaa vain silloin tällöin (esim. kappaleen
        vaihtuessa), jolloin jono näyttää hetken tuoreelta. Lukko aukeaa vasta, kun
        - DJ itse käynnistää musiikin (_vapauta_muu), tai
        - toisto loppuu, tai
        - jonon aika etenee kahdella peräkkäisellä tiheällä päivityksellä (normaali MA-toisto).
        """
        paivitetty = jono.get("elapsed_time_last_updated")
        kulunut = jono.get("elapsed_time") or 0.0
        edellinen, self._viim_jonoaika = self._viim_jonoaika, (
            (float(paivitetty), float(kulunut)) if paivitetty is not None else None)

        if kaytto == "muu":
            self._muu_lukittu = True
            return kaytto, syy
        if kaytto == "ei_toistoa":
            self._muu_lukittu = False
            return kaytto, syy
        if not self._muu_lukittu:
            return kaytto, syy
        # kaytto == "dj", mutta lukko päällä: vaaditaan näyttö etenevästä jonosta.
        nyt = self._viim_jonoaika
        if edellinen and nyt and nyt[0] > edellinen[0]:
            vali = nyt[0] - edellinen[0]
            if vali <= TIHEA_PAIVITYS_S and nyt[1] > edellinen[1]:
                self._muu_lukittu = False
                return "dj", f"MA:n jono etenee taas ({edellinen[1]:.0f} s -> {nyt[1]:.0f} s)"
        return "muu", "odotetaan näyttöä MA:n jonon etenemisestä"

    # ---- toiveet (versio 1.1) ----

    async def hae_kappaleet(self, haku: str, maara: int = 10) -> list[dict]:
        """Kappalehaku toivenäkymää varten. Palauttaa enintään `maara` kappaletta."""
        tulos = await self.ma.kutsu("music/search", search_query=haku, media_types=["track"], limit=maara)
        kappaleet = []
        for t in (tulos or {}).get("tracks", [])[:maara]:
            if not t.get("uri") or t.get("is_playable") is False:
                continue
            albumi = t.get("album") or {}
            kappaleet.append({
                "uri": t["uri"],
                "kappale": t.get("name"),
                "versio": t.get("version") or None,
                "artisti": ", ".join(a.get("name", "") for a in t.get("artists", [])) or None,
                "albumi": albumi.get("name"),
                "kansikuva": _kuva_url(_ensimmainen_kuva(t) or albumi.get("image")),
            })
        return kappaleet

    async def _soiko_jotain(self, player_id: str) -> bool:
        """Soiko DJ:n oma jono? Muussa käytössä oleva soitin ei kelpaa: toive ei saa
        mennä vanhentuneen jonon perään, jota kukaan ei kuule."""
        return (await self.nyt_soi()).get("kaytto") == "dj"

    async def toive(self, profiili: Profiili, uri: str, kappale: str, tapa: str) -> dict:
        """Toivekappale (3.2.0). Molemmat tavat soivat nykyisen kappaleen jälkeen:

        - "samankaltainen": toive soi seuraavaksi, ja sen jälkeen jono jatkuu toiveesta lähtevänä
          radiona (option "replace_next" + radio_mode). Nykyinen kappale ei katkea.
        - "kanava": toive soi seuraavaksi (option "next"), ja nykyinen jono jatkuu sen jälkeen.

        Jos DJ:n jono ei soi (ei toistoa tai soitin muussa käytössä), toive alkaa heti radiona
        (tapa "heti"), ja syy palautetaan käyttäjälle näytettäväksi. Ei hiljaisia vaihtoja.
        Palauttaa {"tapa": toteutunut tapa, "syy": syyn koodi tai None}. Koodit (3.3.0): "muu",
        "ei_toistoa", "ei_saatavilla" tai "ei_dj"; käyttöliittymä kääntää ne.
        """
        if tapa not in TOIVETAVAT:
            raise MAVirhe(f"Tuntematon toivetapa: {tapa}", "unknown_wish_mode", tapa=tapa)
        self._toivotut.add(uri)
        pid = await self.player_id()
        kaytto = (await self.nyt_soi()).get("kaytto")
        syy = None if kaytto == "dj" else (kaytto if kaytto in EI_SOI_SYYT else "ei_dj")
        await self._toisto_ja_sekoitus_pois(pid)

        nykyinen = Kaynnistystulos(
            profiili=profiili.nimi, lahtopiste=f"Toive: {kappale}",
            loydetyt=[{"tyyppi": "kappale", "nimi": kappale, "uri": uri}], profiili_id=profiili.id)
        if syy:
            log.info("[%s] toive alkaa heti radiona, koska %s (valittu tapa: %s)", profiili.nimi,
                     EI_SOI_SYYT.get(syy, "DJ:n jono ei soinut"), tapa)
            await self.ma.kutsu("player_queues/play_media", queue_id=pid, media=[uri],
                                option="replace", radio_mode=True)
            self._vapauta_muu()
            self._aseta_nykyinen(nykyinen)
            tapa = "heti"
        elif tapa == "samankaltainen":
            await self.ma.kutsu("player_queues/play_media", queue_id=pid, media=[uri],
                                option="replace_next", radio_mode=True)
            # Jono vaihtuu toiveradioksi (estot ja historia toivojan profiilille).
            self._aseta_nykyinen(nykyinen)
        else:
            await self.ma.kutsu("player_queues/play_media", queue_id=pid, media=[uri], option="next")
        log.info("[%s] toive (%s): %s  %s", profiili.nimi, tapa, kappale, uri)
        if tapa in ("heti", "samankaltainen"):
            self._tarkista_jono_myohemmin(profiili, uri)
        return {"tapa": tapa, "syy": syy}

    # ---- toisto, sekoitus ja yhden kappaleen jonot (3.2.0) ----

    async def _toisto_ja_sekoitus_pois(self, pid: str) -> None:
        """DJ:n oma jono soi aina järjestyksessä ilman toistoa: toisto tai sekoitus (esim. Music
        Assistantin tai Home Assistantin mediakortista) jättäisi toiveen pyörimään tai sekoittaisi
        radion. Koskee vain DJ:n omaa soitinta. Virhe ei estä käynnistystä.

        3.2.1: dynaamisessa jonossa (radio_playlist, kenttä is_dynamic) Music Assistant ei salli
        sekoituksen muuttamista ("Cannot change shuffle while the queue is in dynamic mode"), joten
        sitä ei yritetä. Dynaaminen jono etenee silti järjestyksessä."""
        try:
            jono = await self.ma.kutsu("player_queues/get", queue_id=pid) or {}
        except MAVirhe as e:
            log.warning("Jonon tilaa ei saatu: %s", e)
            return
        toisto, sekoitus = jono.get("repeat_mode"), bool(jono.get("shuffle_enabled"))
        if toisto not in (None, "off"):
            log.warning("Jonon toistotila oli päällä (%s): asetetaan pois", toisto)
            try:
                await self.ma.kutsu("player_queues/repeat", queue_id=pid, repeat_mode="off")
                toisto = "off"
            except MAVirhe as e:
                log.warning("Toistotilaa ei saatu pois päältä: %s", e)
        if sekoitus and jono.get("is_dynamic"):
            log.info("Jonon sekoitus on päällä, mutta jono on dynaaminen: Music Assistant ei salli "
                     "muutosta, joten sitä ei yritetä")
        elif sekoitus:
            log.warning("Jonon sekoitus oli päällä: asetetaan pois")
            try:
                await self.ma.kutsu("player_queues/shuffle", queue_id=pid, shuffle_enabled=False)
                sekoitus = False
            except MAVirhe as e:
                log.warning("Sekoitusta ei saatu pois päältä: %s", e)
        # Jonovahti vertaa tähän: kirjataan todellinen tila, ettei jäljelle jäänyt sekoitus
        # näytä myöhemmin muualta tulleelta muutokselta.
        self._jonoasetukset = (toisto or "off", sekoitus)

    def _seuraa_jonoasetuksia(self, jono: dict) -> None:
        """Jonovahti: kirjaa lokiin, jos jonon toisto- tai sekoitustila muuttuu muualta."""
        if "repeat_mode" not in jono and "shuffle_enabled" not in jono:
            return
        nyt = (jono.get("repeat_mode"), bool(jono.get("shuffle_enabled")))
        if self._jonoasetukset is not None and nyt != self._jonoasetukset:
            log.warning("Jonon asetukset muuttuivat muualta: toisto %s -> %s, sekoitus %s -> %s",
                        self._jonoasetukset[0], nyt[0], _paalla(self._jonoasetukset[1]), _paalla(nyt[1]))
        self._jonoasetukset = nyt

    def _tarkista_jono_myohemmin(self, profiili: Profiili, uri: str) -> None:
        if self._taydennys and not self._taydennys.done():
            self._taydennys.cancel()
        self._taydennys = asyncio.create_task(self._tayta_jono_tarvittaessa(profiili, uri),
                                              name="toivejonon tarkistus")

    async def _tayta_jono_tarvittaessa(self, profiili: Profiili, uri: str,
                                       viive: float | None = None) -> str | None:
        """Ei yhden kappaleen jonoja: jos toiveen jälkeen jonossa ei hetken päästä ole muita
        kappaleita (radio ei löytänyt samankaltaisia), jono täydennetään profiilin Tykätyt- tai
        ensimmäisellä lähtöpisteellä. Palauttaa täydennykseen käytetyn lähtöpisteen nimen."""
        await asyncio.sleep(TAYDENNYS_VIIVE_S if viive is None else viive)
        try:
            pid = await self.player_id()
            jono = await self.ma.kutsu("player_queues/get", queue_id=pid) or {}
            alku = int(jono.get("current_index") or 0)
            kohteet = await self.ma.kutsu("player_queues/items", queue_id=pid, limit=50, offset=alku) or []
            urit = [kappaletiedot(k).get("uri") for k in kohteet]
            if uri not in urit:
                return None  # toive on jo soinut tai jono on vaihtunut
            if len(urit) - urit.index(uri) - 1 > 0:
                return None
            nimi, siemenet = await self._taydennyksen_siemenet(profiili)
            if not siemenet:
                log.warning("[%s] Toiveen jälkeen jonossa ei ole muita kappaleita, eikä profiililla ole "
                            "lähtöpistettä täydennykseen", profiili.nimi)
                return None
            await self.ma.kutsu("player_queues/play_media", queue_id=pid, media=siemenet,
                                option="add", radio_mode=True)
            log.warning("[%s] Toiveen jälkeen jonossa ei ollut muita kappaleita: täydennettiin "
                        "lähtöpisteellä %s (%d siementä)", profiili.nimi, nimi, len(siemenet))
            return nimi
        except MAVirhe as e:
            log.warning("[%s] Toivejonon tarkistus epäonnistui: %s", profiili.nimi, e)
            return None

    async def _taydennyksen_siemenet(self, profiili: Profiili) -> tuple[str, list[str]]:
        if self.tk and self.tk.on_tykattyja(profiili.id):
            return TYKATYT, [s["uri"] for s in self.tk.tykatyt_siemenet(profiili.id)]
        for l in profiili.lahtopisteet:
            if l.satunnainen or not l.siemenet:
                continue
            urit = [k["uri"] for k in [await self.hae_siemen(s) for s in l.siemenet] if k and k.get("uri")]
            if urit:
                return l.nimi, urit
        return "", []

    # ---- ohjaus ----

    async def ohjaa(self, toiminto: str) -> None:
        komennot = {
            "tauko": "players/cmd/pause",
            "jatka": "players/cmd/play",
            "tauko_jatka": "players/cmd/play_pause",
            "seuraava": "players/cmd/next",
        }
        if toiminto not in komennot:
            raise MAVirhe(f"Tuntematon toiminto: {toiminto}", "unknown_action", toiminto=toiminto)
        if toiminto == "seuraava":
            jono = await self.ma.kutsu("player_queues/get", queue_id=await self.player_id()) or {}
            self.ohitettu_kasin((jono.get("current_item") or {}).get("queue_item_id"))
        await self.ma.kutsu(komennot[toiminto], player_id=await self.player_id())

    async def aseta_aanenvoimakkuus(self, taso: int) -> None:
        taso = max(0, min(100, int(taso)))
        await self.ma.kutsu("players/cmd/volume_set", player_id=await self.player_id(), volume_level=taso)

    # ---- Nyt soi ----

    async def nyt_soi(self) -> dict:
        """Nyt soi -tila. Kenttä "kaytto" kertoo, kuka soitinta käyttää:

        - "dj":             Music Assistantin jono soi tai on tauolla (normaali Nyt soi)
        - "muu":            soitin on muussa käytössä (esim. Tidal-sovellus, Spotify, AirPlay, linjatulo)
        - "ei_toistoa":     mikään ei soi
        - "ei_saatavilla":  soitin ei vastaa
        """
        pid = await self.player_id()
        soitin = next((p for p in await self.ma.kutsu("players/all") if p.get("player_id") == pid), {})
        perus = {
            "aanenvoimakkuus": soitin.get("volume_level"),
            "profiili": None, "lahtopiste": None,
            "kappale": None, "artisti": None, "albumi": None, "kansikuva": None,
            "kesto": None, "kulunut": None, "lahde_nimi": None,
        }
        tila = soitin.get("playback_state") or soitin.get("state")

        if not soitin or soitin.get("available") is False:
            return {**perus, "kaytto": "ei_saatavilla", "tila": tila}

        jono = await self.ma.kutsu("player_queues/get", queue_id=pid) or {}
        self._seuraa_jonoasetuksia(jono)
        kaytto, syy = _kayttotila(soitin, pid, jono)
        kaytto, syy = self._lukitse_muu(kaytto, syy, jono)
        if kaytto != self._edellinen_kaytto:
            log.info("Soittimen käyttötila: %s (%s)", kaytto, syy)
            self._edellinen_kaytto = kaytto

        if kaytto == "muu":
            # Ulkoinen lähde. Näytetään lähteen nimi ja MA:n kertoma kappale, jos se on
            # ulkoisen lähteen oma (ei MA:n jonon vanha kappale).
            media = soitin.get("current_media") or {}
            ulkoinen = soitin.get("active_source") not in (pid, None) and media.get("queue_item_id") is None
            return {
                **perus,
                "kaytto": "muu",
                "tila": tila,
                "lahde_nimi": _lahteen_nimi(soitin),
                "kappale": media.get("title") if ulkoinen else None,
                "artisti": media.get("artist") if ulkoinen else None,
                "albumi": media.get("album") if ulkoinen else None,
                "kansikuva": _ulkoinen_kuva(media.get("image_url"), self.ma.url) if ulkoinen else None,
            }

        if kaytto == "ei_toistoa":
            return {**perus, "kaytto": "ei_toistoa", "tila": tila}

        kohde = jono.get("current_item") or {}
        media = kohde.get("media_item") or {}
        tiedot = kappaletiedot(kohde)
        profiili_id = self.nykyinen.profiili_id if self.nykyinen else None
        return {
            **perus,
            "kaytto": "dj",
            "tila": tila or jono.get("state"),
            "kappale": media.get("name") or kohde.get("name"),
            "artisti": ", ".join(a.get("name", "") for a in media.get("artists", [])) or None,
            "albumi": (media.get("album") or {}).get("name"),
            "kansikuva": _kuva_url(kohde.get("image") or {}),
            "kesto": kohde.get("duration"),
            "kulunut": jono.get("elapsed_time"),
            "profiili": self.nykyinen.profiili if self.nykyinen else None,
            "lahtopiste": self.nykyinen.lahtopiste if self.nykyinen else None,
            # versio 2: 👍/💩
            "profiili_id": profiili_id,
            "uri": tiedot.get("uri"),
            "tykatty": bool(self.tk and profiili_id and tiedot.get("avain")
                            and self.tk.on_tykatty(profiili_id, tiedot["avain"])),
        }

    # ---- 👍 ja 💩 (versio 2.0.0) ----

    async def _nykyinen_kappale(self, uri: str | None) -> dict:
        """Nykyinen kappale DJ:n jonosta. Ristiriita, jos soitin ei ole DJ:n käytössä
        tai kappale vaihtui sillä välin, kun nappia painettiin."""
        n = await self.nyt_soi()
        if n.get("kaytto") != "dj":
            raise Ristiriita("Soitin on muussa käytössä tai mikään ei soi.", "nothing_from_dj")
        jono = await self.ma.kutsu("player_queues/get", queue_id=await self.player_id()) or {}
        kohde = jono.get("current_item") or {}
        tiedot = kappaletiedot(kohde)
        if not tiedot.get("avain") or tiedot["avain"] == "|":
            raise Ristiriita("Nykyistä kappaletta ei tunnistettu.", "track_unknown")
        if uri and tiedot.get("uri") != uri:
            raise Ristiriita("Kappale vaihtui juuri. Yritä uudelleen.", "track_changed")
        return tiedot

    async def tykkaa_nyt(self, profiili_id: str, uri: str | None, tidal: bool = False) -> dict:
        """👍: vaihtaa nykyisen kappaleen tykkäyksen päälle tai pois. Palauttaa uuden tilan.

        tidal=True (vain profiilit, joilla allow_provider_favorites): tykkäys lisätään myös
        musiikkipalvelun suosikkeihin. Peruminen ei koskaan poista suosikkia palvelusta."""
        tarkista_suosikkioikeus(self.tk, profiili_id, tidal)
        tiedot = await self._nykyinen_kappale(uri)
        if self.tk.on_tykatty(profiili_id, tiedot["avain"]):
            oli_tidalissa = self.tk.tykkays_tidalissa(profiili_id, tiedot["avain"])
            self.tk.peru_tykkays(profiili_id, tiedot["avain"])
            log.info("[%s] 👍 peruttu: %s – %s", profiili_id, tiedot["artisti"], tiedot["kappale"])
            return {"tykatty": False, "kappale": tiedot["kappale"], "tidal_pysyy": oli_tidalissa}
        # 3.3.1: 👍 tallentuu aina. Palvelun suosikkeihin lisäys on erillinen yritys, jonka
        # epäonnistuminen kerrotaan omana ilmoituksenaan (palvelu_virhe).
        palvelu_virhe = None
        if tidal:
            try:
                await self.lisaa_tidal_suosikiksi(profiili_id, tiedot["uri"], f"{tiedot['artisti']} – {tiedot['kappale']}")
            except MAVirhe as e:
                tidal, palvelu_virhe = False, e.detail()
        self.tk.tykkaa(profiili_id, tiedot, tidal=tidal)
        log.info("[%s] 👍 %s – %s%s", profiili_id, tiedot["artisti"], tiedot["kappale"], " (+ musiikkipalvelun suosikit)" if tidal else "")
        return {"tykatty": True, "kappale": tiedot["kappale"], "tidal": tidal, "palvelu_virhe": palvelu_virhe}

    async def lisaa_tidal_suosikiksi(self, profiili_id: str, uri: str, kuvaus: str) -> None:
        """Lisää kohteen (kappale tai artisti) musiikkipalvelun suosikkeihin Music Assistantin kautta.
        Vain lisäys, vain profiilit, joilla allow_provider_favorites. Tarkistus tehdään sekä täällä
        että MA-asiakkaassa."""
        tarkista_suosikkioikeus(self.tk, profiili_id, True)
        if not uri:
            raise MAVirhe("Kohteella ei ole tunnistetta, suosikiksi lisäys ei onnistu.", "favorite_no_uri")
        nimi = (await self.palvelu()).get("nimi") or ""
        try:
            await self.ma.kutsu("music/favorites/add_item", profiili=profiili_id, item=uri)
        except MAVirhe as e:
            log.warning("[%s] musiikkipalvelun suosikkeihin lisäys epäonnistui: %s (%s): %s", profiili_id, kuvaus, uri, e)
            raise MAVirhe(f"Musiikkipalvelu ei hyväksynyt suosikkia: {e}", "favorite_add_failed", palvelu=nimi) from e
        log.info("[%s] lisätty musiikkipalvelun suosikkeihin: %s (%s)", profiili_id, kuvaus, uri)

    async def en_tykkaa_nyt(self, profiili_id: str, uri: str | None) -> dict:
        """💩: estää kappaleen profiililta, ohittaa sen heti ja siivoaa sen jonosta.
        Kolmas 💩 samalle artistille estää artistin."""
        tiedot = await self._nykyinen_kappale(uri)
        estetty_artisti = self.tk.esta_kappale(profiili_id, tiedot)
        log.info("[%s] 💩 %s – %s", profiili_id, tiedot["artisti"], tiedot["kappale"])
        if estetty_artisti:
            log.info("[%s] artisti estetty (3 x 💩): %s", profiili_id, estetty_artisti)
        self._merkitty_tulos[tiedot["jonokohde"]] = "estetty"
        await self.ma.kutsu("players/cmd/next", player_id=await self.player_id())
        # Saman kappaleen tai artistin muut esiintymät pois jonosta saman tien.
        if profiili_id == (self.nykyinen.profiili_id if self.nykyinen else None):
            await self._siivoa_jono(ohita_nykyinen=True)
        return {
            "kappale": tiedot["kappale"],
            "estetty_artisti": estetty_artisti,
            "artistiavain": tiedot["artistiavain"] if estetty_artisti else None,
        }

    def peru_artistiesto(self, profiili_id: str, artistiavain: str) -> bool:
        ok = self.tk.peru_artistiesto(profiili_id, artistiavain)
        if ok:
            log.info("[%s] artistiesto peruttu: %s", profiili_id, artistiavain)
        return ok

    def ohitettu_kasin(self, jonokohde: str | None) -> None:
        """Seuraava-nappi: kirjataan historiaan ohitukseksi."""
        if jonokohde:
            self._merkitty_tulos.setdefault(jonokohde, "ohitettu")

    # ---- jonovahti ja kuunteluhistoria (versio 2.0.0) ----

    def kaynnista_vahti(self) -> None:
        if self._vahti is None or self._vahti.done():
            self._vahti = asyncio.create_task(self._vahtisilmukka(), name="jonovahti")

    async def pysayta_vahti(self) -> None:
        if self._vahti:
            self._vahti.cancel()
            try:
                await self._vahti
            except asyncio.CancelledError:
                pass

    async def _vahtisilmukka(self) -> None:
        log.info("Jonovahti käynnissä (%d s välein)", JONOVAHDIN_VALI_S)
        virheita = 0
        while True:
            try:
                await self.vahdi_kerran()
                virheita = 0
                if self._vahti_odottaa:
                    log.info("Jonovahti jatkaa (%s ratkesi)", self._vahti_odottaa)
                    self._vahti_odottaa = None
            except asyncio.CancelledError:
                raise
            except Exception as e:  # vahti ei saa koskaan kaatua
                koodi = getattr(e, "koodi", None)
                if koodi in ODOTUSKOODIT:
                    if self._vahti_odottaa != koodi:
                        log.info("Jonovahti odottaa: %s", e)
                        self._vahti_odottaa = koodi
                    await asyncio.sleep(JONOVAHDIN_VALI_S)
                    continue
                virheita += 1
                if virheita in (1, 10) or virheita % 100 == 0:
                    log.warning("Jonovahti: %s (%d. virhe peräkkäin)", e, virheita)
            await asyncio.sleep(JONOVAHDIN_VALI_S)

    async def vahdi_kerran(self) -> None:
        """Yksi jonovahdin kierros: kuunteluhistoria ja estettyjen poisto."""
        n = await self.nyt_soi()
        if n.get("kaytto") != "dj":
            # Ulkoinen soitto tai hiljaisuus: DJ:n kappale ei soi. Ei kosketa jonoon.
            self._paata_historia("keskeytetty")
            return
        jono = await self.ma.kutsu("player_queues/get", queue_id=await self.player_id()) or {}
        kohde = jono.get("current_item") or {}
        self._paivita_historia(kappaletiedot(kohde), jono)
        await self._siivoa_jono()

    def _paivita_historia(self, tiedot: dict, jono: dict) -> None:
        if not self.tk or not self.nykyinen or not tiedot.get("jonokohde"):
            return
        h = self._historia
        if h and h["jonokohde"] == tiedot["jonokohde"]:
            if jono.get("state") == "playing":
                h["kulunut"] = max(h["kulunut"], float(jono.get("elapsed_time") or 0))
            return
        self._paata_historia(None)
        self._historia = {
            "rivi": self.tk.aloita_historia(self.nykyinen.profiili_id, tiedot["jonokohde"], tiedot),
            "jonokohde": tiedot["jonokohde"],
            "kesto": tiedot.get("kesto"),
            "kulunut": float(jono.get("elapsed_time") or 0),
        }

    def _paata_historia(self, oletus: str | None) -> None:
        """Päättää käynnissä olevan historiarivin. oletus=None: kappale vaihtui jonossa."""
        h, self._historia = self._historia, None
        if not h or not self.tk:
            return
        tulos = self._merkitty_tulos.pop(h["jonokohde"], None)
        if tulos is None:
            kesto = h.get("kesto") or 0
            loppuun = kesto and h["kulunut"] >= kesto - LOPPUUN_MARGINAALI_S
            # Jos kappale vaihtui jonossa itsestään ennen loppua, se ohitettiin muualta
            # (esim. Music Assistantin sovelluksesta tai kaukosäätimellä).
            tulos = "loppuun" if loppuun else (oletus or "ohitettu")
        self.tk.paata_historia(h["rivi"], h["kulunut"], tulos)

    def _eston_syy(self, t: dict, suodatin) -> str | None:
        """Miksi kappale ei saa soida: estosana (Blocked words, kaikki profiilit) tai profiilin oma esto."""
        if t.get("uri") in self._toivotut:
            return None
        sana = estosana_osuma(t, self.estosanat)
        if sana:
            return f"estosana: {sana}"
        if self._uutuussuodatin:
            if t.get("avain") in self._uutuussuodatin["avaimet"]:
                return "Yllätä minut: soinut jo aiemmin"
            if t.get("artistiavain") in self._uutuussuodatin["artistit"]:
                return "Yllätä minut: suosikkiartisti"
        return suodatin.syy(t) if suodatin else None

    async def _siivoa_jono(self, ohita_nykyinen: bool = False) -> None:
        """Poistaa jonosta tulevat kappaleet, jotka estosana (Blocked words) tai aktiivisen profiilin
        estot kieltävät. Jos nykyinen kappale on estetty (ehti alkaa ennen poistoa), se ohitetaan."""
        suodatin = (self.tk.estosuodatin(self.nykyinen.profiili_id)
                    if self.tk and self.nykyinen else None)
        if not suodatin and not self.estosanat and not self._uutuussuodatin:
            return
        profiili_id = self.nykyinen.profiili_id if self.nykyinen else "-"
        pid = await self.player_id()
        jono = await self.ma.kutsu("player_queues/get", queue_id=pid) or {}
        indeksi = jono.get("current_index")
        if indeksi is None:
            return
        kohteet = await self.ma.kutsu("player_queues/items", queue_id=pid,
                                      limit=JONOVAHDIN_ULOTTUVUUS + 1, offset=indeksi) or []
        if not kohteet:
            return
        nykyinen, tulevat = kohteet[0], kohteet[1:]

        if not ohita_nykyinen:
            t = kappaletiedot(nykyinen)
            syy = self._eston_syy(t, suodatin)
            if syy and t["jonokohde"] not in self._merkitty_tulos:
                log.info("[%s] jonovahti ohittaa soivan: %s – %s | albumi: %s (%s)",
                         profiili_id, t["artisti"], t["kappale"], t.get("albumi"), syy)
                self._merkitty_tulos[t["jonokohde"]] = "estetty"
                await self.ma.kutsu("players/cmd/next", player_id=pid)

        for kohde in tulevat:
            t = kappaletiedot(kohde)
            syy = self._eston_syy(t, suodatin)
            if syy and t.get("jonokohde"):
                # Vain tämä yksi kohde, ei koskaan koko jonoa.
                await self.ma.kutsu("player_queues/delete_item", queue_id=pid, item_id_or_index=t["jonokohde"])
                log.info("[%s] jonovahti poisti: %s – %s | albumi: %s (%s)",
                         profiili_id, t["artisti"], t["kappale"], t.get("albumi"), syy)


# Music Assistantin WiiM-integraatio tunnistaa ulkoisista lähteistä vain AirPlayn ja Spotifyn.
# Jos WiiM soittaa esim. Tidal-sovelluksesta lähetettyä musiikkia, MA väittää yhä oman jononsa
# soivan ja näyttää jonon vanhaa kappaletta. Silloin jonon oma soittoaika ei kuitenkaan etene:
# sen aikaleima (elapsed_time_last_updated) vanhenee. Soittimen aikaleimaan ei voi luottaa,
# koska WiiM raportoi myös ulkoisen kappaleen soittokohdan.
# Kun MA oikeasti soittaa, WiiM-integraatio päivittää soittokohdan 5 s välein ja jonon aika
# päivittyy samalla, joten 15 s on reilu raja. Ulkoisen soiton aikana päivitykset tulevat
# vain satunnaisesti (esim. kappaleen vaihtuessa).
VANHENTUNUT_S = 15
TIHEA_PAIVITYS_S = 12  # kahden päivityksen väli, joka kertoo normaalista MA-toistosta


SELAINSOITTIMIEN_TARJOAJAT = ("sendspin", "builtin_player")


def _selainsoitin(soitin: dict) -> bool:
    """Music Assistantin selainsoitin (avoin Music Assistant -välilehti), ei kodin soitin."""
    return (soitin.get("provider") in SELAINSOITTIMIEN_TARJOAJAT
            or (soitin.get("device_info") or {}).get("model") == "Web Player"
            or str(soitin.get("name") or "").startswith("Web ("))


def _paalla(arvo: bool) -> str:
    return "päällä" if arvo else "pois"


def _kayttotila(soitin: dict, pid: str, jono: dict, nyt: float | None = None) -> tuple[str, str]:
    """Palauttaa (käyttötila, syy lokia varten)."""
    import time
    tila = soitin.get("playback_state") or soitin.get("state")
    lahde = soitin.get("active_source")
    if lahde not in (pid, None):
        if tila in ("playing", "paused"):
            return "muu", f"aktiivinen lähde {lahde}"
        return "ei_toistoa", f"tila {tila}, lähde {lahde}"
    if tila not in ("playing", "paused") or lahde is None:
        return "ei_toistoa", f"tila {tila}"
    if tila == "playing":
        nyt = time.time() if nyt is None else nyt
        paivitetty = jono.get("elapsed_time_last_updated")
        ika = None if paivitetty is None else nyt - float(paivitetty)
        if jono.get("state") != "playing" or ika is None or ika > VANHENTUNUT_S:
            ika_txt = "?" if ika is None else f"{ika:.0f} s"
            return "muu", (f"MA:n jono ei etene: jonon tila {jono.get('state')}, "
                           f"jonon aika päivitetty {ika_txt} sitten")
    return "dj", f"MA:n jono, tila {tila}"


def _lahteen_nimi(soitin: dict) -> str | None:
    lahde = soitin.get("active_source")
    if not lahde or lahde == soitin.get("player_id"):
        return None  # MA ei tiedä, mikä lähde on käytössä
    nimi = next((s.get("name") for s in soitin.get("source_list") or [] if s.get("id") == lahde), None)
    return None if (nimi or lahde).lower() == "unknown" else (nimi or lahde)


def _ulkoinen_kuva(url: str | None, ma_url: str) -> str | None:
    """Ulkoisen lähteen kansikuva. MA:n omat kuvaproxy-osoitteet haetaan oman välityksen kautta."""
    if not url:
        return None
    if url.startswith(ma_url + "/imageproxy"):
        from urllib.parse import urlencode
        return "api/kansikuva?" + urlencode({"url": url})
    return url if url.startswith(("http://", "https://")) else None


class EiOikeutta(KoodattuVirhe):
    """Toiminto ei ole sallittu tälle profiilille (HTTP 403)."""


def tarkista_suosikkioikeus(tk: Tietokanta | None, profiili_id: str, lisays: bool) -> None:
    """Suosikin lisäys musiikkipalveluun vain profiileille, joilla allow_provider_favorites on päällä
    (oletus pois). Sama tarkistus tehdään erikseen myös MA-asiakkaassa."""
    if lisays and not (tk and tk.salliiko_suosikit(profiili_id)):
        log.warning("Hylätty suosikin lisäys musiikkipalveluun profiilille %r", profiili_id)
        raise EiOikeutta("Tämä profiili ei saa lisätä suosikkeja musiikkipalveluun.", "favorites_not_allowed")


def kappaletiedot(kohde: dict) -> dict:
    """Jonon kohteesta (QueueItem) tunnistetiedot tykkäyksiä, estoja ja historiaa varten."""
    if not kohde:
        return {}
    media = kohde.get("media_item") or {}
    artistit = [a.get("name", "") for a in media.get("artists", []) if a.get("name")]
    nimi = media.get("name")
    if not nimi:
        # Varalla: jonon nimi muodossa "Artisti - Kappale"
        nimi = (kohde.get("name") or "").split(" - ", 1)[-1]
    ensisijainen = artistit[0] if artistit else None
    return {
        "jonokohde": kohde.get("queue_item_id"),
        "uri": media.get("uri"),
        "kappale": nimi,
        "artisti": ", ".join(artistit) or None,
        "ensisijainen_artisti": ensisijainen,
        "artistiavain": normalisoi(ensisijainen) or None,
        "artistiavaimet": [normalisoi(a) for a in artistit],
        "avain": kappaleavain(ensisijainen, nimi),
        "kesto": kohde.get("duration"),
        "albumi": (media.get("album") or {}).get("name"),
    }


def estosana_osuma(t: dict, estosanat: list[str]) -> str | None:
    """Palauttaa osuneen estosanan ja paikan, jos kappaleen tai albumin nimessä on estosana."""
    for paikka, teksti in (("kappale", t.get("kappale")), ("albumi", t.get("albumi"))):
        teksti = (teksti or "").casefold()
        for sana in estosanat:
            if sana and sana in teksti:
                return f"'{sana}' {'kappaleen' if paikka == 'kappale' else 'albumin'} nimessä"
    return None


def _ensimmainen_kuva(item: dict) -> dict | None:
    kuvat = (item.get("metadata") or {}).get("images") or []
    return next((k for k in kuvat if k.get("type") == "thumb"), kuvat[0] if kuvat else None)


def _kuva_url(kuva: dict | None) -> str | None:
    """Suoraan verkossa oleva kuva sellaisenaan, muuten oman kuvaproxyn kautta."""
    if not kuva or not kuva.get("path"):
        return None
    if kuva.get("remotely_accessible"):
        return kuva["path"]
    from urllib.parse import urlencode
    return "api/kansikuva?" + urlencode({"path": kuva["path"], "provider": kuva.get("provider", "")})
