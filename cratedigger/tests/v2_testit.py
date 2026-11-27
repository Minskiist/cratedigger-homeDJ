"""Version 2 ja 3.0.0 testit ilman oikeaa soitinta (keksityt profiilit Alex, Sam, Together).

Käyttää väliaikaista tietokantaa ja Music Assistantia jäljittelevää valeasiakasta, joten
yhtään komentoa ei lähde oikealle Music Assistantille.

Käyttö:  .venv\\Scripts\\python tests\\v2_testit.py
"""

import asyncio
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.dj import DJ, Kaynnistystulos, Ristiriita, kappaletiedot  # noqa: E402
from app.profiilit import Profiili  # noqa: E402
from app.tietokanta import Tietokanta  # noqa: E402

PID = "wiim_uuid:TESTI"
virheet = []


def tarkista(nimi, ehto):
    print(f"  [{'OK' if ehto else 'VIRHE'}] {nimi}")
    if not ehto:
        virheet.append(nimi)


def kohde(qid, artistit, nimi, uri=None, kesto=200):
    return {"queue_item_id": qid, "duration": kesto, "name": f"{'/'.join(artistit)} - {nimi}",
            "media_item": {"uri": uri or f"tidal://track/{qid}", "name": nimi,
                           "artists": [{"name": a} for a in artistit]}}


class ValeMA:
    """Jäljittelee Music Assistantia: yksi jono, soitin DJ:n käytössä."""
    url = "http://vale"

    def __init__(self, kohteet):
        self.kohteet = list(kohteet)
        self.indeksi = 0
        self.kulunut = 10.0
        self.komennot = []

    async def kutsu(self, komento, **args):
        self.komennot.append((komento, args))
        nyt = time.time()
        if komento == "players/all":
            return [{"player_id": PID, "name": "Living Room", "type": "player", "available": True,
                     "playback_state": "playing", "active_source": PID, "volume_level": 30}]
        if komento == "player_queues/get":
            return {"state": "playing", "current_index": self.indeksi,
                    "current_item": self.kohteet[self.indeksi], "elapsed_time": self.kulunut,
                    "elapsed_time_last_updated": nyt}
        if komento == "player_queues/items":
            o, l = args.get("offset", 0), args.get("limit", 25)
            return self.kohteet[o:o + l]
        if komento == "player_queues/delete_item":
            self.kohteet = [k for k in self.kohteet if k["queue_item_id"] != args["item_id_or_index"]]
            return None
        if komento in ("player_queues/play_media", "music/favorites/add_item"):
            return None
        if komento == "providers":  # 3.3.1: musiikkipalvelun nimi ja ominaisuudet
            return [{"type": "music", "domain": "testmusic", "name": "TestMusic", "available": True,
                     "is_streaming_provider": True,
                     "supported_features": ["search", "library_tracks_edit", "library_artists_edit", "similar_artists"]}]
        if komento == "players/cmd/next":
            self.indeksi += 1
            self.kulunut = 0.0
            return None
        raise AssertionError(f"odottamaton komento: {komento}")


async def profiiliasetukset(tk, hak):
    print("12) Profiiliasetukset (3.0.0)")
    from app import asetukset as asetukset_mod
    from app import profiilit as profiilit_mod
    from app.dj import EiOikeutta, tarkista_suosikkioikeus
    from app.ma_client import MAClient, MAVirhe

    uusi = Profiili("uusi", "Uusi", "", [])
    tarkista("oletukset: suosikin lisäys pois, Yllätä minut päällä",
             not uusi.allow_provider_favorites and uusi.discovery and uusi.discovery_source_playlist is None)
    tk.tallenna_profiilit(tk.profiilit() + [uusi])
    try:
        tarkista_suosikkioikeus(tk, "uusi", True)
        tarkista("suosikin lisäys hylätään oletusasetuksilla", False)
    except EiOikeutta:
        tarkista("suosikin lisäys hylätään oletusasetuksilla", True)
    asiakas = MAClient("http://127.0.0.1:9", "x", suosikkioikeus=tk.salliiko_suosikit)
    for prof in ("uusi", "olematon"):
        try:
            await asiakas.kutsu("music/favorites/add_item", profiili=prof, item="x")
            tarkista(f"MA-asiakas hylkää suosikin lisäyksen: {prof}", False)
        except MAVirhe as e:
            tarkista(f"MA-asiakas hylkää suosikin lisäyksen: {prof}", "ei ole sallittu" in str(e))
    await asiakas.sulje()
    tarkista("MA-asiakas ilman oikeustarkistusta hylkää kaikilta",
             not MAClient("http://127.0.0.1:9", "x").suosikkioikeus("sam"))

    # Yllätä minut ilman lähdesoittolistaa: tykkäykset ja suosikkiartistit, ei soittolistahakua
    tk.lisaa_suosikkiartisti("uusi", "Q", "t://artist/Q")

    class Vale(ValeMA):
        async def kutsu(self, komento, **args):
            if komento == "music/artists/similar_artists":
                self.komennot.append((komento, args))
                return [{"name": f"{args['item_id']}{i}", "uri": f"t://artist/{args['item_id']}{i}"} for i in range(4)]
            return await super().kutsu(komento, **args)

    ma = Vale([kohde("q0", ["Z"], "Soi")])
    tulos = await DJ(ma, "Living Room", tk).kaynnista_yllatys(tk.profiili("uusi"))
    tarkista("Yllätä minut ilman lähdesoittolistaa: ei soittolistahakua, lähtö suosikkiartistista",
             not any(c.startswith("music/playlists") for c, _ in ma.komennot)
             and all(s["polku"][0] == "Q" for s in tulos.loydetyt))

    # YAML-tuonti: asetukset ja estosanat
    yaml_tiedosto = hak / "profiilit.yaml"
    yaml_tiedosto.write_text("""
estosanat: [joulu, christmas]
profiilit:
  - id: kim
    nimi: Kim
    allow_provider_favorites: true
    discovery: false
    discovery_source_playlist: Lempparit
    lahtopisteet:
      - nimi: Jazz
        siemenet:
          - artisti: Bill Evans
          - soittolista: Jazz Classics
            uri: lib://playlist/1
""", encoding="utf-8")
    tuodut = profiilit_mod.lataa(yaml_tiedosto)
    tk2 = Tietokanta(hak / "tuonti.sqlite3")
    tarkista("tyhjässä kannassa ei profiileja", not tk2.on_profiileja())
    tk2.tallenna_profiilit(tuodut)
    kim = tk2.profiili("kim")
    tarkista("tuonti säilyttää asetukset",
             kim.allow_provider_favorites and not kim.discovery and kim.discovery_source_playlist == "Lempparit")
    tarkista("tuonti säilyttää lähtöpisteet ja siemenet järjestyksessä",
             [s.nimi for s in kim.lahtopiste("Jazz").siemenet] == ["Bill Evans", "Jazz Classics"]
             and kim.lahtopiste("Jazz").siemenet[1].uri == "lib://playlist/1")
    tarkista("YAML:n vanha estosanat-lista luetaan (ohitetaan tuonnissa)",
             profiilit_mod.lataa_estosanat(yaml_tiedosto) == ["joulu", "christmas"])
    tk2.tallenna_profiilit([])  # korvaa: lähtöpisteet ja siemenet poistuvat mukana
    tarkista("profiilien korvaus siivoaa lähtöpisteet",
             not tk2._hae("SELECT 1 FROM lahtopisteet") and not tk2._hae("SELECT 1 FROM siemenet"))
    tk2.sulje()
    tarkista("ilman estosanat-avainta -> None",
             profiilit_mod.lataa_estosanat(_kirjoita(hak / "e.yaml", "profiilit: []")) is None)
    # Blocked words: valmislista + omat sanat
    tarkista("Holiday music -listassa englanti ja suomi", {"christmas", "joulu"} <= set(profiilit_mod.HOLIDAY_MUSIC))
    tarkista("oletuksena (kaikki pois) ei yhtään estosanaa", profiilit_mod.estosanat(False, ()) == [])
    tarkista("pelkät omat sanat", profiilit_mod.estosanat(False, ("Live", " demo ")) == ["live", "demo"])
    yhd = profiilit_mod.estosanat(True, ("joulu", "Karaoke"))
    tarkista("Holiday music + omat sanat ilman toistoja",
             yhd[:len(profiilit_mod.HOLIDAY_MUSIC)] == list(profiilit_mod.HOLIDAY_MUSIC)
             and yhd.count("joulu") == 1 and yhd[-1] == "karaoke")
    from app.dj import estosana_osuma
    tarkista("oma estosana osuu albumin nimeen",
             estosana_osuma({"kappale": "Song", "albumi": "Greatest Karaoke Hits"}, yhd) == "'karaoke' albumin nimessä")
    tarkista("asetuksen sanat pilkuilla erotettuna (.env)",
             asetukset_mod._sanat("Live, demo,,KARAOKE") == ("live", "demo", "karaoke"))

    # Soitin: ilman asetusta kelpaa vain, jos soittimia on täsmälleen yksi
    dj = DJ(ValeMA([kohde("p", ["A"], "B")]), "", tk)
    tarkista("ainoa soitin valitaan, kun asetus puuttuu", await dj.player_id() == PID and dj.soittimen_nimi == "Living Room")

    class KaksiSoitinta(ValeMA):
        async def kutsu(self, komento, **args):
            if komento == "players/all":
                return [{"player_id": "a", "name": "Keittiö", "type": "player"},
                        {"player_id": "b", "name": "Olohuone", "type": "player"}]
            return await super().kutsu(komento, **args)
    try:
        await DJ(KaksiSoitinta([]), "", tk).player_id()
        tarkista("kaksi soitinta ilman asetusta -> selkeä virhe", False)
    except MAVirhe as e:
        tarkista("kaksi soitinta ilman asetusta -> selkeä virhe", "Keittiö" in str(e) and "Olohuone" in str(e))

    # Music Assistantin automaattinen haku: ei vastausta -> None
    tarkista("automaattinen haku palauttaa None, kun mikään ei vastaa",
             await asetukset_mod.etsi_music_assistant(("http://127.0.0.1:9",)) is None)

    # Vanhan Koti-DJ:n tietokannan siirto
    import sqlite3
    siirto = hak / "migrate"
    siirto.mkdir()
    y = sqlite3.connect(siirto / "koti-dj.sqlite3", isolation_level=None)
    if True:
        y.execute("PRAGMA journal_mode=WAL")
        y.execute("CREATE TABLE tykkaykset (profiili TEXT NOT NULL, avain TEXT NOT NULL, uri TEXT, kappale TEXT,"
                  " artisti TEXT, aika REAL NOT NULL, PRIMARY KEY (profiili, avain))")
        y.execute("INSERT INTO tykkaykset VALUES ('kim','a|b','u','B','A',1)")
    y.close()
    a = asetukset_mod.Asetukset("", "x", "", False, (), hak / "ei.yaml", "testi", hak / "uusi" / "cratedigger.sqlite3", siirto)
    tarkista("siirto tehdään", asetukset_mod.siirra_vanha_tietokanta(a))
    tk3 = Tietokanta(a.tietokanta)
    tarkista("siirretty tykkäys tallessa uudessa kannassa", tk3.on_tykatty("kim", "a|b"))
    tk3.sulje()
    tarkista("siirto vain kerran (lähde nimetty .siirretty)",
             (siirto / "koti-dj.sqlite3.siirretty").exists() and not asetukset_mod.siirra_vanha_tietokanta(a))


def _kirjoita(polku, teksti):
    polku.write_text(teksti, encoding="utf-8")
    return polku


async def main():
    with tempfile.TemporaryDirectory() as hak:
        tk = Tietokanta(Path(hak) / "testi.sqlite3")
        tk.tallenna_profiilit([
            Profiili("alex", "Alex", "", [], discovery=False),
            Profiili("sam", "Sam", "", [], allow_provider_favorites=True, discovery=True,
                     discovery_source_playlist="My Favourites"),
            Profiili("together", "Together", "", [], discovery=False),
        ])

        print("1) Profiilit erillään ja 👍-vaihto")
        ma = ValeMA([kohde("a1", ["LP"], "Lost on You"), kohde("a2", ["Sia"], "Chandelier")])
        dj = DJ(ma, "Living Room", tk)
        dj._aseta_nykyinen(Kaynnistystulos("Alex", "Testi", profiili_id="alex"))
        r = await dj.tykkaa_nyt("alex", "tidal://track/a1")
        tarkista("Alex tykkää -> tykätty", r["tykatty"] is True)
        tarkista("Samilla ei näy Alexin tykkäystä",
                 not tk.on_tykatty("sam", kappaletiedot(ma.kohteet[0])["avain"]))
        n = await dj.nyt_soi()
        tarkista("api/nyt kertoo tykätyksi", n["tykatty"] is True and n["profiili_id"] == "alex")
        r = await dj.tykkaa_nyt("alex", "tidal://track/a1")
        tarkista("toinen painallus perui", r["tykatty"] is False)
        try:
            await dj.tykkaa_nyt("alex", "tidal://track/VANHA")
            tarkista("kappale vaihtui -> hylätään", False)
        except Ristiriita:
            tarkista("kappale vaihtui -> hylätään", True)

        print("2) 💩 ohittaa, estää ja siivoaa jonosta")
        ma = ValeMA([
            kohde("b1", ["Artisti X"], "Eka"),
            kohde("b2", ["Muu"], "Hyvä"),
            kohde("b3", ["Artisti X"], "Eka", uri="library://track/99"),  # sama kappale eri tunnisteella
            kohde("b4", ["Muu2"], "Toinen hyvä"),
        ])
        dj = DJ(ma, "Living Room", tk)
        dj._aseta_nykyinen(Kaynnistystulos("Alex", "Testi", profiili_id="alex"))
        r = await dj.en_tykkaa_nyt("alex", "tidal://track/b1")
        tarkista("ohitti heti (players/cmd/next)", ("players/cmd/next", {"player_id": PID}) in ma.komennot)
        tarkista("sama kappale eri tunnisteella poistettu jonosta",
                 [k["queue_item_id"] for k in ma.kohteet] == ["b1", "b2", "b4"])
        tarkista("vain yksittäisiä poistoja, ei tyhjennystä",
                 all(c in ("players/all", "player_queues/get", "player_queues/items",
                           "player_queues/delete_item", "players/cmd/next") for c, _ in ma.komennot))
        tarkista("ei artistiestoa vielä", r["estetty_artisti"] is None)

        print("3) Kolmas 💩 samalle artistille estää artistin, Peru toimii")
        for i, nimi in enumerate(["Toka", "Kolmas"]):
            ma = ValeMA([kohde(f"c{i}", ["Artisti X", "Feat Y"], nimi), kohde("seur", ["Muu"], "Hyvä")])
            dj = DJ(ma, "Living Room", tk)
            dj._aseta_nykyinen(Kaynnistystulos("Alex", "Testi", profiili_id="alex"))
            r = await dj.en_tykkaa_nyt("alex", f"tidal://track/c{i}")
        tarkista("kolmas 💩 esti artistin", r["estetty_artisti"] == "Artisti X")
        tarkista("Samilla ei estoa", not tk.estetyt_artistit("sam"))
        ma = ValeMA([kohde("d0", ["Muu"], "Soi"), kohde("d1", ["Artisti X"], "Uusi biisi"),
                     kohde("d2", ["Joku", "Artisti X"], "Yhteistyö"), kohde("d3", ["Muu"], "Jää")])
        dj = DJ(ma, "Living Room", tk)
        dj._aseta_nykyinen(Kaynnistystulos("Alex", "Testi", profiili_id="alex"))
        await dj.vahdi_kerran()
        tarkista("vahti poisti estetyn artistin kappaleet (myös vierailijana)",
                 [k["queue_item_id"] for k in ma.kohteet] == ["d0", "d3"])
        tarkista("Peru perui artistieston", dj.peru_artistiesto("alex", r["artistiavain"]))
        tarkista("eston jälkeen ei enää estettyjä artisteja", not tk.estetyt_artistit("alex"))
        ma = ValeMA([kohde("e0", ["Artisti X"], "Neljäs"), kohde("e1", ["Muu"], "x")])
        dj = DJ(ma, "Living Room", tk)
        dj._aseta_nykyinen(Kaynnistystulos("Alex", "Testi", profiili_id="alex"))
        r = await dj.en_tykkaa_nyt("alex", None)
        tarkista("perumisen jälkeen yksi 💩 ei heti estä uudelleen", r["estetty_artisti"] is None)

        print("4) Samin jonoon ei koske Alexin estot")
        ma = ValeMA([kohde("f0", ["Muu"], "Soi"), kohde("f1", ["Artisti X"], "Eka")])
        dj = DJ(ma, "Living Room", tk)
        dj._aseta_nykyinen(Kaynnistystulos("Sam", "Testi", profiili_id="sam"))
        await dj.vahdi_kerran()
        tarkista("Samin jono ennallaan", len(ma.kohteet) == 2)

        print("5) Kuunteluhistoria")
        ma = ValeMA([kohde("h0", ["A"], "Yksi", kesto=200), kohde("h1", ["B"], "Kaksi"),
                     kohde("h2", ["C"], "Kolme")])
        dj = DJ(ma, "Living Room", tk)
        dj._aseta_nykyinen(Kaynnistystulos("Together", "Testi", profiili_id="together"))
        ma.kulunut = 50
        await dj.vahdi_kerran()
        ma.kulunut = 195
        await dj.vahdi_kerran()
        ma.indeksi, ma.kulunut = 1, 3      # vaihtui itsestään lopussa -> loppuun
        await dj.vahdi_kerran()
        await dj.ohjaa("seuraava")        # käsin ohitus -> ohitettu
        await dj.vahdi_kerran()
        h = list(reversed(tk.historia("together")))
        tarkista("historia: Yksi loppuun, Kaksi ohitettu",
                 [(r["kappale"], r["tulos"]) for r in h[:2]] == [("Yksi", "loppuun"), ("Kaksi", "ohitettu")])
        tarkista("historia: Kolme soi yhä (ei päättynyt)", h[2]["kappale"] == "Kolme" and h[2]["tulos"] is None)
        tarkista("Alexin historiaan ei kirjautunut Together-kuuntelua",
                 all(r["profiili"] == "alex" for r in tk.historia("alex")))

        print("6) Soitin muussa käytössä: ei arvioita, vahti ei koske jonoon")
        ma = ValeMA([kohde("m0", ["Artisti X"], "Vanha"), kohde("m1", ["Artisti X"], "Estetty")])
        alkuperainen = ma.kutsu

        async def vanhentunut(komento, **args):  # jonon aika ei etene -> "muu"
            tulos = await alkuperainen(komento, **args)
            if komento == "player_queues/get":
                tulos["elapsed_time_last_updated"] = time.time() - 300
            return tulos
        ma.kutsu = vanhentunut
        dj = DJ(ma, "Living Room", tk)
        dj._aseta_nykyinen(Kaynnistystulos("Alex", "Testi", profiili_id="alex"))
        tk.esta_kappale("alex", kappaletiedot(ma.kohteet[1]))
        for nimi, f in (("👍", dj.tykkaa_nyt), ("💩", dj.en_tykkaa_nyt)):
            try:
                await f("alex", None)
                tarkista(f"{nimi} hylätään muussa käytössä", False)
            except Ristiriita:
                tarkista(f"{nimi} hylätään muussa käytössä", True)
        await dj.vahdi_kerran()
        tarkista("vahti ei poistanut eikä ohittanut mitään",
                 len(ma.kohteet) == 2 and not any(c in ("player_queues/delete_item", "players/cmd/next")
                                                  for c, _ in ma.komennot))

        print("7) Joululauluesto (osa B)")
        from app.profiilit import HOLIDAY_MUSIC
        def albumilla(k, albumi):
            k["media_item"]["album"] = {"name": albumi}
            return k
        ma = ValeMA([
            kohde("j0", ["Happoradio"], "Joulun rauhaa"),                 # soiva joululaulu -> ohitetaan
            kohde("j1", ["Wham!"], "Last Christmas"),
            albumilla(kohde("j2", ["Mariah Carey"], "All I Want"), "Merry Christmas"),  # albumin nimi
            kohde("j3", ["Michael Bublé"], "It's Beginning To Look A Lot Like X-Mas"),
            kohde("j4", ["Apulanta"], "Armo"),
            kohde("j5", ["Toivottu"], "Jingle Bells"),                    # itse toivottu -> saa soida
        ])
        dj = DJ(ma, "Living Room", tk)
        dj.nykyinen = None                     # esto toimii myös ilman aktiivista profiilia
        dj.estosanat = list(HOLIDAY_MUSIC)
        dj._toivotut.add("tidal://track/j5")
        await dj.vahdi_kerran()
        tarkista("soiva joululaulu ohitettu", ("players/cmd/next", {"player_id": PID}) in ma.komennot)
        tarkista("tulevista poistettu nimi- ja albumiosumat, toive ja muut jäivät",
                 [k["queue_item_id"] for k in ma.kohteet] == ["j0", "j4", "j5"])
        from app.dj import estosana_osuma
        tarkista("kirjainkoko ja osittainen osuma ('Joulupukki')",
                 estosana_osuma({"kappale": "JOULUPUKKI"}, ["joulu"]) is not None)
        tarkista("ei osumaa tavalliseen kappaleeseen",
                 estosana_osuma({"kappale": "Che Guevara", "albumi": "Happoradio"}, HOLIDAY_MUSIC) is None)

        print("8) Suosikkiartistit ja Tykätyt (osa C)")
        from app.dj import TYKATYT
        tarkista("Samilla ei tykättyjä -> Tykätyt harmaana", not tk.on_tykattyja("sam"))
        tarkista("lisäys onnistuu", tk.lisaa_suosikkiartisti("sam", "Diana Krall", "tidal://artist/1"))
        tarkista("sama artisti uudelleen ei tuplaannu",
                 not tk.lisaa_suosikkiartisti("sam", "diana krall", "tidal://artist/1"))
        tarkista("Samin suosikki ei näy Alexlla",
                 all(a["artisti"] != "Diana Krall" for a in tk.suosikkiartistit("alex")))
        tarkista("suosikkiartisti riittää Tykätyt-lähtöpisteeseen", tk.on_tykattyja("sam"))
        for i in range(14):
            tk.tykkaa("sam", {"avain": f"a|k{i}", "uri": f"tidal://track/k{i}", "kappale": f"k{i}", "artisti": "a"})
        s1, s2 = tk.tykatyt_siemenet("sam"), tk.tykatyt_siemenet("sam")
        tarkista("enintään 10 siementä", len(s1) == 10)
        tarkista("otos vaihtelee", {s["uri"] for s in s1} != {s["uri"] for s in s2}
                 or {s["uri"] for s in s1} != {s["uri"] for s in tk.tykatyt_siemenet("sam")})
        ma = ValeMA([kohde("t0", ["A"], "B")])
        dj = DJ(ma, "Living Room", tk)
        tulos = await dj.kaynnista_tykatyt(Profiili("sam", "Sam", "", []))
        play = [a for c, a in ma.komennot if c == "player_queues/play_media"]
        tarkista("Tykätyt käynnisti radion 10 siemenellä",
                 len(play) == 1 and len(play[0]["media"]) == 10 and play[0]["radio_mode"] is True)
        tarkista("aktiiviseksi lähtöpisteeksi Tykätyt", tulos.lahtopiste == TYKATYT
                 and tk.tila("aktiivinen_lahtopiste") == TYKATYT)
        tarkista("poisto", tk.poista_suosikkiartisti("sam", "diana krall")
                 and not tk.suosikkiartistit("sam"))

        print("9) Tidal-suosikki vain Samille, vain lisäys (osa D)")
        from app.dj import EiOikeutta
        from app.ma_client import MAClient, MAVirhe
        oikea = MAClient("http://127.0.0.1:9", "ei-tunnistetta",  # ei koskaan ehdi verkkoon
                         suosikkioikeus=tk.salliiko_suosikit)
        for nimi, komento, prof in (("Alex", "music/favorites/add_item", "alex"),
                                    ("Together", "music/favorites/add_item", "together"),
                                    ("ilman profiilia", "music/favorites/add_item", None),
                                    ("poisto Samillakin", "music/favorites/remove_item", "sam")):
            try:
                await oikea.kutsu(komento, profiili=prof, item="x")
                tarkista(f"MA-asiakas hylkää: {nimi}", False)
            except MAVirhe:
                tarkista(f"MA-asiakas hylkää: {nimi}", True)
        try:  # Samilla asetus päällä: portti päästää läpi, kutsu kaatuu vasta yhteyteen
            await oikea.kutsu("music/favorites/add_item", profiili="sam", item="x")
        except MAVirhe as e:
            tarkista("MA-asiakas päästää läpi profiilin, jolla allow_provider_favorites", "ei vastaa" in str(e))
        await oikea.sulje()
        for prof in ("alex", "together"):
            ma = ValeMA([kohde("td0", ["Tony Furtado"], "Raleigh and Spencer")])
            dj = DJ(ma, "Living Room", tk)
            dj._aseta_nykyinen(Kaynnistystulos("x", "Testi", profiili_id=prof))
            try:
                await dj.tykkaa_nyt(prof, None, tidal=True)
                tarkista(f"DJ hylkää 👍+Tidal profiilille {prof}", False)
            except EiOikeutta:
                tarkista(f"DJ hylkää 👍+Tidal profiilille {prof}",
                         not any(c == "music/favorites/add_item" for c, _ in ma.komennot)
                         and not tk.on_tykatty(prof, kappaletiedot(ma.kohteet[0])["avain"]))
        ma = ValeMA([kohde("td1", ["Tony Furtado"], "Raleigh and Spencer")])
        dj = DJ(ma, "Living Room", tk)
        dj._aseta_nykyinen(Kaynnistystulos("Sam", "Testi", profiili_id="sam"))
        r = await dj.tykkaa_nyt("sam", None, tidal=True)
        lisays = [a for c, a in ma.komennot if c == "music/favorites/add_item"]
        tarkista("Sam: lisäyskomento lähti oikealla kohteella",
                 r["tidal"] and lisays == [{"profiili": "sam", "item": "tidal://track/td1"}])
        r = await dj.tykkaa_nyt("sam", None)
        tarkista("Sam perui 👍: DJ:stä pois, Tidal-suosikki pysyy (ei poistokomentoa)",
                 r["tykatty"] is False and r["tidal_pysyy"] is True
                 and not any("remove" in c for c, _ in ma.komennot))
        ma = ValeMA([kohde("td2", ["Muu"], "Kappale")])
        dj = DJ(ma, "Living Room", tk)
        dj._aseta_nykyinen(Kaynnistystulos("Sam", "Testi", profiili_id="sam"))
        await dj.tykkaa_nyt("sam", None)
        tarkista("ilman valintaa ei mitään Tidaliin", not any(c == "music/favorites/add_item" for c, _ in ma.komennot))

        print("   vanhan tietokannan päivitys")
        import sqlite3
        vanha = Path(hak) / "vanha.sqlite3"
        y = sqlite3.connect(vanha)
        y.executescript("CREATE TABLE tykkaykset (profiili TEXT NOT NULL, avain TEXT NOT NULL, uri TEXT, kappale TEXT,"
                        " artisti TEXT, aika REAL NOT NULL, PRIMARY KEY (profiili, avain));"
                        "INSERT INTO tykkaykset VALUES ('alex','dua lipa|levitating','u','Levitating','Dua Lipa',1);")
        y.close()
        tk2 = Tietokanta(vanha)
        tarkista("vanha tykkäys säilyi ja tidal-sarake lisättiin",
                 tk2.on_tykatty("alex", "dua lipa|levitating")
                 and not tk2.tykkays_tidalissa("alex", "dua lipa|levitating"))
        tk2.sulje()

        print("10) Yllätä minut Samille (osa E)")
        from app.dj import YLLATA
        # Samankaltaisuusverkko: suosikit A, B, C (soittolistalta) ja D (DJ:n suosikkiartisti)
        verkko = {
            "A": ["B", "X1", "X2", "X3"], "B": ["A", "X4", "X5"], "C": ["X6", "D"], "D": ["A"],
            "X1": ["Y1", "Y2", "A"], "X2": ["Y3", "B"], "X3": ["Y4"], "X4": ["Y5", "Y6"],
            "X5": ["Y7"], "X6": ["Y8", "Y9", "C"],
        }

        class YllatysMA(ValeMA):
            async def kutsu(self, komento, **args):
                self.komennot.append((komento, args))
                if komento == "music/playlists/library_items":
                    return [{"name": "My Favourites", "item_id": "16", "provider": "library"}]
                if komento == "music/playlists/playlist_tracks":
                    return [{"artists": [{"name": n, "uri": f"t://artist/{n}"}]} for n in ("A", "B", "C")]
                if komento == "music/artists/similar_artists":
                    return [{"name": n, "uri": f"t://artist/{n}"} for n in verkko.get(args["item_id"], [])]
                if komento == "music/search":  # DJ:n tykättyjen artistien tunnisteet
                    q = args["search_query"]
                    return {"artists": [{"name": q, "uri": f"t://artist/{q}"}]}
                self.komennot.pop()
                return await super().kutsu(komento, **args)

        for r in tk.tykkaykset("sam"):  # aiempien testien tykkäykset pois: suosikit = A, B, C, D
            tk.peru_tykkays("sam", r["avain"])
        tk.lisaa_suosikkiartisti("sam", "D", "t://artist/D")
        ma = YllatysMA([kohde("y0", ["Z"], "Soi")])
        dj = DJ(ma, "Living Room", tk)
        sam = tk.profiili("sam")
        tulos = await dj.kaynnista_yllatys(sam)
        nimet = [s["nimi"] for s in tulos.loydetyt]
        tarkista("siemenissä ei suosikkeja (A, B, C, D)", not set(nimet) & {"A", "B", "C", "D"})
        tarkista(f"5–8 siementä (nyt {len(nimet)})", 5 <= len(nimet) <= 8)
        tarkista("jokaisella siemenellä polku suosikista", all(s["polku"][0] in "ABCD" and len(s["polku"]) >= 2
                                                              for s in tulos.loydetyt))
        play = [a for c, a in ma.komennot if c == "player_queues/play_media"]
        tarkista("radio käynnistettiin valituista", play and play[-1]["media"] == [s["uri"] for s in tulos.loydetyt])
        tarkista("ei kirjoituksia: vain luku- ja toistokomentoja",
                 {c for c, _ in ma.komennot} <= {"music/playlists/library_items", "music/playlists/playlist_tracks",
                                                 "music/artists/similar_artists", "music/search",
                                                 "players/all", "player_queues/play_media",
                                                 "player_queues/get"})  # 3.2.0: toisto/sekoitus luetaan
        # Uutuussuodatin: soinut kappale ja suosikkiartistin kappale pois jonosta
        tk.aloita_historia("sam", "vanha", {"avain": "y5|tuttu", "kappale": "Tuttu", "artisti": "Y5"})
        dj._uutuussuodatin["avaimet"] = tk.soineet_avaimet("sam")
        ma.kohteet = [kohde("u0", ["Y1"], "Soi"), kohde("u1", ["Y5"], "Tuttu"), kohde("u2", ["A"], "Suosikin biisi"),
                      kohde("u3", ["Y9"], "Uusi")]
        ma.indeksi = 0
        await dj.vahdi_kerran()
        tarkista("Yllätä-istunnossa soinut ja suosikkiartistin kappale poistettu",
                 [k["queue_item_id"] for k in ma.kohteet] == ["u0", "u3"])
        dj._aseta_nykyinen(Kaynnistystulos("Sam", "Suosikit", profiili_id="sam"))
        tarkista("muu lähtöpiste poistaa uutuussuodattimen", dj._uutuussuodatin is None)
        try:
            await dj.kaynnista_yllatys(tk.profiili("alex"))  # discovery pois
            tarkista("Yllätä minut hylätään, kun discovery on pois", False)
        except Exception:
            tarkista("Yllätä minut hylätään, kun discovery on pois", True)

        print("11) Aktiivinen profiili säilyy uudelleenkäynnistyksessä")
        DJ(ValeMA([kohde("z", ["A"], "B")]), "Living Room", tk)._aseta_nykyinen(
            Kaynnistystulos("Sam", TYKATYT, profiili_id="sam"))
        dj2 = DJ(ValeMA([kohde("z", ["A"], "B")]), "Living Room", tk)  # "uudelleenkäynnistys"
        tarkista("profiili palautui tietokannasta (viimeksi asetettu: sam / Tykätyt)",
                 dj2.nykyinen and dj2.nykyinen.profiili_id == "sam" and dj2.nykyinen.lahtopiste == TYKATYT)
        await profiiliasetukset(tk, Path(hak))
        tk.sulje()

    print("\nKAIKKI OK" if not virheet else f"\nVIRHEITÄ: {len(virheet)}")
    return 0 if not virheet else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
