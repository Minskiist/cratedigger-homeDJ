"""Versio 3.3.1: uuden käyttäjän löydökset (osa E).

- puuttuva tai väärä token: sovellus käynnistyy ja /api/kunto kertoo ongelman
- 👍 ja suosikkiartisti tallentuvat aina, vaikka palvelun suosikkeihin lisäys epäonnistuu
- palvelun nimi ja ominaisuudet Music Assistantista (providers); suosikkilappu vain, jos tuettu
- Yllätä minut harmaana syyn kanssa; käyttäjän tilanteet 409 eivätkä ERROR
- jonovahti odottaa hiljaa soittimen valintaa; selainsoittimet eivät vaikuta valintaan
- esiasetusten englanninkieliset rinnakkaisosoitteet ja varatut nimet; vanhat osoitteet ennallaan
- siirtokansio hyväksyy cratedigger.sqlite3:n
Ei kutsu oikeaa Music Assistantia.
Käyttö:  python tests/v331_testit.py
"""
import asyncio
import json
import logging
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

JUURI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(JUURI))
import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import asetukset as asetukset_mod  # noqa: E402
from app import dj as dj_mod  # noqa: E402
from app import main  # noqa: E402
from app.dj import DJ  # noqa: E402
from app.ma_client import SALLITUT_KOMENNOT, MAClient, MAVirhe  # noqa: E402
from app.profiilit import Lahtopiste, Profiili, Siemen  # noqa: E402
from app.tietokanta import Tietokanta  # noqa: E402

ok = 0


def tarkista(ehto, kuvaus):
    global ok
    print(("OK   " if ehto else "VIKA ") + kuvaus)
    if not ehto:
        sys.exit(1)
    ok += 1


class Loki(logging.Handler):
    def __init__(self):
        super().__init__()
        self.rivit = []

    def emit(self, r):
        self.rivit.append((r.levelname, r.getMessage()))

    def tasolla(self, taso):
        return [m for t, m in self.rivit if t == taso]


loki = Loki()
logging.getLogger("koti-dj").addHandler(loki)
logging.getLogger("koti-dj").setLevel(logging.INFO)


def aja(coro):
    return asyncio.run(coro)


TIDAL = [{"type": "music", "domain": "builtin", "name": "Music Assistant", "available": True,
          "is_streaming_provider": False, "supported_features": ["library_tracks_edit", "playlist_create"]},
         {"type": "music", "domain": "tidal", "name": "Tidal", "available": True, "is_streaming_provider": True,
          "supported_features": ["search", "library_tracks_edit", "library_artists_edit", "similar_artists"]},
         # nettiradiohaku ei kuulu palvelun nimeen
         {"type": "music", "domain": "radiobrowser", "name": "RadioBrowser", "available": True,
          "is_streaming_provider": True, "supported_features": ["browse", "search"]},
         {"type": "player", "domain": "wiim", "name": "WiiM", "available": True}]
TIEDOSTOT = [{"type": "music", "domain": "filesystem_local", "name": "Local files", "available": True,
              "is_streaming_provider": False, "supported_features": ["search", "library_artists", "browse"]}]


class ValeMA:
    """Pieni Music Assistant: tarjoajat, soitin, jono ja valinnainen virhe suosikkien lisäyksessä."""
    url = "http://ma"
    token_puuttuu = False

    def __init__(self, tarjoajat=TIDAL, suosikki_virhe=False, soittimet=None, soi=True):
        self.tarjoajat, self.suosikki_virhe, self.soi = tarjoajat, suosikki_virhe, soi
        self.soittimet = soittimet or [{"player_id": "p1", "name": "Living Room", "type": "player", "available": True,
                                        "playback_state": "playing", "active_source": "p1"}]
        self.kutsut = []

    async def kutsu(self, komento, profiili=None, aikaraja=None, **args):
        self.kutsut.append(komento)
        if komento not in SALLITUT_KOMENNOT and komento != "music/favorites/add_item":
            raise AssertionError(f"ei sallittu: {komento}")
        if komento == "providers":
            if self.tarjoajat is None:
                raise MAVirhe("providers epäonnistui (500)", "ma_command_failed", komento=komento, status=500)
            return self.tarjoajat
        if komento == "players/all":
            return self.soittimet
        if komento == "player_queues/get":
            return {"state": "playing" if self.soi else "idle", "repeat_mode": "off", "shuffle_enabled": False,
                    "elapsed_time": 10, "elapsed_time_last_updated": time.time(),
                    "current_item": {"queue_item_id": "q1", "name": "Artist - Song", "duration": 200,
                                     "media_item": {"uri": "lib://track/1", "name": "Song",
                                                    "artists": [{"name": "Artist"}]}} if self.soi else None}
        if komento == "player_queues/items":
            return []
        if komento == "music/favorites/add_item":
            if self.suosikki_virhe:
                raise MAVirhe("music/favorites/add_item epäonnistui (500)", "ma_command_failed", komento=komento, status=500)
            return None
        if komento == "music/search":
            return {"artists": [], "playlists": [], "tracks": []}
        return None


hak = Path(tempfile.mkdtemp(prefix="cratedigger-v331-"))
tk = Tietokanta(hak / "cratedigger.sqlite3")
alex = Profiili("alex", "Alex", "", [Lahtopiste("Jazz", [Siemen("artisti", "Quartet", "lib://artist/1")])],
                allow_provider_favorites=True)
tk.tallenna_profiilit([alex])


# --- MA-asiakas: puuttuva ja väärä token ---
async def tokenit():
    tyhja = MAClient("http://127.0.0.1:9", "")
    try:
        await tyhja.kutsu("players/all")
        tulos1 = None
    except MAVirhe as e:
        tulos1 = e.koodi
    await tyhja.sulje()

    vaara = MAClient("http://ma", "vaara")
    vaara._http = httpx.AsyncClient(base_url="http://ma", transport=httpx.MockTransport(
        lambda r: httpx.Response(401, text="Authentication required")))
    try:
        await vaara.kutsu("players/all")
        tulos2 = None
    except MAVirhe as e:
        tulos2 = e.koodi
    await vaara.sulje()
    return tulos1, tulos2


k1, k2 = aja(tokenit())
tarkista(k1 == "token_missing", "puuttuva token: virhekoodi token_missing ilman pyyntöä Music Assistantille")
tarkista(k2 == "token_invalid", "401-vastaus: virhekoodi token_invalid")
tarkista("providers" in SALLITUT_KOMENNOT and not any("favorites" in k for k in SALLITUT_KOMENNOT),
         "providers sallittujen listalla (vain luku), suosikkikomennot eivät")

# --- asetukset: puuttuva token ei kaada ---
opt = hak / "options.json"
opt.write_text(json.dumps({"ma_token": "", "ma_url": ""}), encoding="utf-8")
import os  # noqa: E402

os.environ["KOTIDJ_OPTIONS"], os.environ["KOTIDJ_CONFIG_DIR"], os.environ["KOTIDJ_DATA_DIR"] = str(opt), str(hak), str(hak / "d")
try:
    a = asetukset_mod.lataa()
    tarkista(a.ma_token == "", "Home Assistant: puuttuva token ei kaada käynnistystä")
except RuntimeError:
    tarkista(False, "Home Assistant: puuttuva token ei kaada käynnistystä")
finally:
    for k in ("KOTIDJ_OPTIONS", "KOTIDJ_CONFIG_DIR", "KOTIDJ_DATA_DIR"):
        os.environ.pop(k)

# --- /api/kunto ---
main.tila.tk, main.tila.profiilit = tk, tk.profiilit()
main.tila.suora_portti, main.tila.versio = (True, 8000), "3.3.1"


class A:
    lahde = "home-assistant"
    profiilitiedosto = Path("ei-ole.yaml")
    block_holiday_music = False
    blocked_words = ()


main.tila.asetukset = A()
asiakas = TestClient(main.app)
main.tila.ma = MAClient("http://ma", "")
tarkista(asiakas.get("/api/kunto").json() == {"ongelma": "token_missing", "home_assistant": True, "ma_url": "http://ma"},
         "kunto: token_missing")
vaara = MAClient("http://ma", "vaara")
vaara._http = httpx.AsyncClient(base_url="http://ma", transport=httpx.MockTransport(lambda r: httpx.Response(401)))
main.tila.ma = vaara
tarkista(asiakas.get("/api/kunto").json()["ongelma"] == "token_invalid", "kunto: token_invalid")
eivastaa = MAClient("http://ma", "x")
eivastaa._http = httpx.AsyncClient(base_url="http://ma", transport=httpx.MockTransport(
    lambda r: (_ for _ in ()).throw(httpx.ConnectError("ei yhteyttä"))))
main.tila.ma = eivastaa
tarkista(asiakas.get("/api/kunto").json()["ongelma"] == "ma_unreachable", "kunto: ma_unreachable")
kunnossa = MAClient("http://ma", "x")
kunnossa._http = httpx.AsyncClient(base_url="http://ma", transport=httpx.MockTransport(lambda r: httpx.Response(200, json=[])))
main.tila.ma = kunnossa
tarkista(asiakas.get("/api/kunto").json()["ongelma"] is None, "kunto: kunnossa")


# --- palvelu (providers) ---
def uusi_dj(**k):
    return DJ(ValeMA(**k), "Living Room", tk)


p = aja(uusi_dj().palvelu())
tarkista(p == {"nimi": "Tidal", "suosikit": True, "samankaltaiset": True}, "palvelu: Tidal, suosikit ja samankaltaiset")
p = aja(uusi_dj(tarjoajat=TIEDOSTOT).palvelu())
tarkista(p["nimi"] == "Local files" and p["suosikit"] is False and p["samankaltaiset"] is False,
         "palvelu: paikalliset tiedostot, ei suosikkeja eikä samankaltaisia")
p = aja(uusi_dj(tarjoajat=None).palvelu())
tarkista(p["nimi"] is None and p["suosikit"] is False and p["samankaltaiset"] is None,
         "palvelu: providers epäonnistuu → suosikit piiloon, samankaltaisuus ei tiedossa")
d = uusi_dj()
aja(d.palvelu())
aja(d.palvelu())
tarkista(d.ma.kutsut.count("providers") == 1, "palvelu: välimuistissa (yksi providers-kutsu)")

# --- /api/profiilit: suosikkilappu ja Yllätä minut ---
main.tila.dj = uusi_dj(tarjoajat=TIEDOSTOT)
pr = asiakas.get("/api/profiilit").json()[0]
yl = next(l for l in pr["lahtopisteet"] if l.get("yllatys"))
tarkista(pr["tidal_suosikit"] is False, "ilman suosikkitukea: suosikkilappu piilossa, vaikka profiili saa lisätä")
tarkista(yl["kaytettavissa"] is False and yl["syy"] == "not_supported", "Yllätä minut harmaana: palvelu ei tue (not_supported)")
main.tila.dj = uusi_dj()
pr = asiakas.get("/api/profiilit").json()[0]
yl = next(l for l in pr["lahtopisteet"] if l.get("yllatys"))
tarkista(pr["tidal_suosikit"] is True, "Tidal: suosikkilappu näkyy kuten ennen")
tarkista(yl["kaytettavissa"] is False and yl["syy"] == "no_taste", "Yllätä minut harmaana: ei tykkäyksiä (no_taste)")

# Yllätä minut ilman makua: 409 eikä ERROR
loki.rivit.clear()
r = asiakas.post("/api/kaynnista", json={"profiili": "alex", "lahtopiste": dj_mod.YLLATA})
tarkista(r.status_code == 409 and r.json()["detail"]["koodi"] == "surprise_no_favorites",
         "Yllätä minut ilman suosikkeja: 409 surprise_no_favorites")
tarkista(not loki.tasolla("ERROR"), "käyttäjän tilanne ei ole ERROR lokissa")
main.tila.dj = uusi_dj(tarjoajat=TIEDOSTOT)
r = asiakas.post("/api/kaynnista", json={"profiili": "alex", "lahtopiste": dj_mod.YLLATA})
tarkista(r.status_code == 409 and r.json()["detail"]["koodi"] == "surprise_not_supported",
         "Yllätä minut, kun palvelu ei tue: 409 surprise_not_supported (myös esiasetuksesta)")

# --- 👍 ja suosikkiartisti tallentuvat aina ---
main.tila.dj = uusi_dj(suosikki_virhe=True)
r = asiakas.post("/api/tykkaa", json={"profiili": "alex", "uri": "lib://track/1", "tidal": True}).json()
tarkista(r["tykatty"] is True and r["tidal"] is False and r["palvelu_virhe"]["koodi"] == "favorite_add_failed",
         "👍 + palvelu epäonnistuu: tykkäys tallentui, palvelun virhe erikseen")
tarkista(tk.on_tykatty("alex", "artist|song") and not tk.tykkays_tidalissa("alex", "artist|song"),
         "👍 tietokannassa, ei merkitty palvelun suosikiksi")
r = asiakas.post("/api/suosikkiartistit", json={"profiili": "alex", "nimi": "Quartet", "uri": "lib://artist/1",
                                                 "tidal": True}).json()
tarkista(r["lisatty"] is True and r["tidal"] is False and r["palvelu_virhe"]["koodi"] == "favorite_add_failed",
         "suosikkiartisti + palvelu epäonnistuu: artisti tallentui, palvelun virhe erikseen")
main.tila.dj = uusi_dj(tarjoajat=TIEDOSTOT)
ma = main.tila.dj.ma
r = asiakas.post("/api/suosikkiartistit", json={"profiili": "alex", "nimi": "Trio", "uri": "lib://artist/2",
                                                 "tidal": True}).json()
tarkista(r["lisatty"] is True and r["tidal"] is False and "music/favorites/add_item" not in ma.kutsut,
         "palvelu ei tue suosikkeja: palveluun ei yritetä lisätä")
main.tila.dj = uusi_dj()
pr = asiakas.get("/api/profiilit").json()[0]
yl = next(l for l in pr["lahtopisteet"] if l.get("yllatys"))
tarkista(yl["kaytettavissa"] is True and yl["syy"] is None, "Yllätä minut käytettävissä, kun suosikkeja on")


# --- jonovahti odottaa hiljaa soittimen valintaa; selainsoittimet ohitetaan ---
async def vahti():
    selain = {"player_id": "w1", "name": "Web (Chrome on Windows)", "type": "player", "provider": "sendspin"}
    yksi = DJ(ValeMA(soittimet=[selain, {"player_id": "p1", "name": "Living Room", "type": "player",
                                         "playback_state": "idle", "active_source": "p1"}]), "", tk)
    pid = await yksi.player_id()
    kaksi = DJ(ValeMA(soittimet=[selain, {"player_id": "p1", "name": "Living Room", "type": "player"},
                                 {"player_id": "p2", "name": "Kitchen", "type": "player"}]), "", tk)
    vanha = dj_mod.JONOVAHDIN_VALI_S
    dj_mod.JONOVAHDIN_VALI_S = 0.01
    loki.rivit.clear()
    kaksi.kaynnista_vahti()
    await asyncio.sleep(0.3)
    await kaksi.pysayta_vahti()
    dj_mod.JONOVAHDIN_VALI_S = vanha
    try:
        await kaksi.player_id()
        viesti = ""
    except MAVirhe as e:
        viesti = str(e)
    return pid, viesti


pid, viesti = aja(vahti())
tarkista(pid == "p1", "ainoa oikea soitin valitaan automaattisesti (selainsoitin ei lasketa)")
tarkista("Web (" not in viesti and "Kitchen" in viesti, "soitinluettelossa ei selainsoittimia")
odottaa = [m for m in loki.tasolla("INFO") if "odottaa" in m]
tarkista(len(odottaa) == 1 and not loki.tasolla("WARNING") and not loki.tasolla("ERROR"),
         f"jonovahti: yksi tietorivi, ei toistuvia varoituksia ({len(odottaa)} kpl)")

# --- esiasetukset: rinnakkaisosoitteet, vanhat ennallaan, varatut nimet ---
main.tila.dj = uusi_dj()
vanhat = asiakas.get("/esiasetus").text
tarkista("/esiasetus/alex/yllata-minut" in vanhat and "/esiasetus/alex/tykatyt" in vanhat
         and "/esiasetus/alex/jazz" in vanhat, "/esiasetus: suomenkieliset osoitteet ennallaan")
uudet = asiakas.get("/preset").text
tarkista("/preset/alex/surprise-me   Alex · Surprise me" in uudet and "/preset/alex/liked   Alex · Liked" in uudet,
         "/preset: englanninkieliset osoitteet ja nimet")
e = asiakas.get("/api/esiasetukset").json()["esiasetukset"]
y = next(x for x in e if x["nimi"] == dj_mod.YLLATA)
tarkista(y["polku"] == "alex/yllata-minut" and y["polku_en"] == "alex/surprise-me", "api/esiasetukset: polku ja polku_en")
avaimet = []
main._esiasetusvahti.vastaanota = lambda avain, kaynnista, kuvaus: avaimet.append(avain) or True
for osoite in ("/preset/alex/surprise-me", "/esiasetus/alex/yllata-minut", "/preset/alex/liked", "/esiasetus/alex/tykatyt",
               "/preset/alex/yllata-minut", "/esiasetus/alex/surprise-me"):
    tarkista(asiakas.get(osoite).status_code == 200, f"{osoite} toimii")
tarkista(avaimet == ["alex/yllata-minut", "alex/yllata-minut", "alex/tykatyt", "alex/tykatyt",
                     "alex/yllata-minut", "alex/yllata-minut"], "rinnakkaisosoitteet käynnistävät saman lähtöpisteen")
for nimi in ("Surprise me", "LIKED", "Yllätä minut", "Tykätyt"):
    r = asiakas.post("/api/hallinta/profiilit/alex/lahtopisteet",
                     json={"nimi": nimi, "siemenet": [{"tyyppi": "artisti", "nimi": "X", "uri": "lib://artist/9"}]})
    tarkista(r.status_code == 400 and r.json()["detail"]["koodi"] == "startpoint_reserved", f"varattu nimi: {nimi}")

# --- siirtokansio: cratedigger.sqlite3 ---
siirto = hak / "migrate"
siirto.mkdir()
lahde = sqlite3.connect(siirto / "cratedigger.sqlite3")
lahde.execute("CREATE TABLE t (x)")
lahde.execute("INSERT INTO t VALUES (42)")
lahde.commit()
lahde.close()
kohde = hak / "uusi" / "cratedigger.sqlite3"
a2 = asetukset_mod.Asetukset("", "x", "", False, (), Path("ei.yaml"), "home-assistant", kohde, siirto)
tarkista(asetukset_mod.siirra_vanha_tietokanta(a2), "siirtokansion cratedigger.sqlite3 siirretään")
yhteys = sqlite3.connect(kohde)
tarkista(yhteys.execute("SELECT x FROM t").fetchone() == (42,), "siirretty tietokanta luettavissa")
yhteys.close()
tarkista((siirto / "cratedigger.sqlite3.siirretty").exists() and not asetukset_mod.siirra_vanha_tietokanta(a2),
         "siirto vain kerran (.siirretty)")

tk.sulje()
print(f"\n{ok} tarkistusta, KAIKKI OK")
