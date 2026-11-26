"""Versio 3.2.0: toivekorjaus (bugi 21.11.), toisto ja sekoitus pois, yhden kappaleen jonon täydennys,
selainsoittimien suodatus ja asetussivun uudet tiedot.

Ei kutsu oikeaa Music Assistantia: vale-MA muistaa jonon tilan ja kirjaa komennot.
Käyttö:  python tests/v32_testit.py
"""
import asyncio
import logging
import sys
import tempfile
import time
from pathlib import Path

JUURI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(JUURI))
from fastapi.testclient import TestClient  # noqa: E402

from app import dj as dj_mod  # noqa: E402
from app import main  # noqa: E402
from app.dj import DJ  # noqa: E402
from app.ma_client import SALLITUT_KOMENNOT  # noqa: E402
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
        self.rivit.append(r.getMessage())


loki = Loki()
logging.getLogger("koti-dj").addHandler(loki)
logging.getLogger("koti-dj").setLevel(logging.INFO)

PID = "wiim_1"


def kohde(uri, nimi="Song"):
    return {"queue_item_id": f"q-{uri}", "name": nimi, "duration": 200,
            "media_item": {"uri": uri, "name": nimi, "artists": [{"name": "Artist"}]}}


class ValeMA:
    """Pieni Music Assistant: soittimet, jonon tila, jonon kohteet ja komentojen kirjaus."""
    url = "http://ma"

    def __init__(self, tila="dj", toisto="off", sekoitus=False, jonossa=("u:nyt", "u:2", "u:3")):
        self.kutsut = []
        self.toisto, self.sekoitus = toisto, sekoitus
        self.kohteet = [kohde(u) for u in jonossa]
        self.aseta(tila)

    def aseta(self, tila):
        self.soitin = {"player_id": PID, "name": "Living Room", "type": "player", "available": True,
                       "playback_state": "playing", "active_source": PID, "volume_level": 20}
        self.jonotila = "playing"
        if tila == "ei_toistoa":
            self.soitin["playback_state"] = "idle"
            self.jonotila = "idle"
        elif tila == "muu":
            self.soitin["active_source"] = "hdmi"

    async def kutsu(self, komento, **args):
        self.kutsut.append((komento, args))
        if komento not in SALLITUT_KOMENNOT:
            raise AssertionError(f"ei sallittu: {komento}")
        if komento == "players/all":
            return [self.soitin,
                    {"player_id": "web1", "name": "Web (Chrome on Windows)", "type": "player",
                     "provider": "sendspin", "device_info": {"model": "Web Player"}},
                    {"player_id": "k", "name": "Kitchen", "type": "player", "provider": "wiim"}]
        if komento == "player_queues/get":
            return {"state": self.jonotila, "repeat_mode": self.toisto, "shuffle_enabled": self.sekoitus,
                    "current_index": 0, "elapsed_time": 10, "elapsed_time_last_updated": time.time(),
                    "current_item": self.kohteet[0] if self.kohteet else None}
        if komento == "player_queues/items":
            return self.kohteet[args.get("offset", 0):][:args.get("limit", 50)]
        if komento == "player_queues/repeat":
            self.toisto = args["repeat_mode"]
        if komento == "player_queues/shuffle":
            self.sekoitus = args["shuffle_enabled"]
        return None

    def play_media(self):
        return [a for k, a in self.kutsut if k == "player_queues/play_media"]

    def komennot(self):
        return [k for k, _ in self.kutsut]


hak = Path(tempfile.mkdtemp(prefix="cratedigger-v32-"))
tk = Tietokanta(hak / "cratedigger.sqlite3")
alex = Profiili("alex", "Alex", "", [Lahtopiste("Satunnainen", [], True),
                                     Lahtopiste("Jazz", [Siemen("artisti", "Quartet", "lib://artist/1")])])
tk.tallenna_profiilit([alex])


def uusi_dj(**k):
    ma = ValeMA(**k)
    return ma, DJ(ma, "Living Room", tk)


def aja(coro):
    return asyncio.run(coro)


async def toive(dj, tapa, uri="u:toive"):
    tulos = await dj.toive(alex, uri, "Toive", tapa)
    if dj._taydennys:
        dj._taydennys.cancel()
    return tulos


# --- sallitut komennot ---
tarkista({"player_queues/repeat", "player_queues/shuffle"} <= SALLITUT_KOMENNOT, "toisto ja sekoitus sallittujen listalla")
tarkista(not any("favorites" in k for k in SALLITUT_KOMENNOT), "suosikkikomennot eivät ole tavallisella listalla")

# --- toive, kun DJ:n jono soi ---
ma, dj = uusi_dj()
t = aja(toive(dj, "samankaltainen"))
pm = ma.play_media()[-1]
tarkista(t == {"tapa": "samankaltainen", "syy": None}, "samankaltainen: tapa säilyy, ei syytä")
tarkista(pm["option"] == "replace_next" and pm.get("radio_mode") is True and pm["media"] == ["u:toive"],
         "samankaltainen: replace_next + radio_mode (nykyinen kappale ei katkea)")
tarkista(dj.nykyinen.lahtopiste == "Toive: Toive" and dj.nykyinen.profiili_id == "alex",
         "samankaltainen: jono vaihtuu toiveradioksi toivojan profiilille")

ma, dj = uusi_dj()
dj.nykyinen = dj_mod.Kaynnistystulos(profiili="Alex", lahtopiste="Jazz", profiili_id="alex")
t = aja(toive(dj, "kanava"))
pm = ma.play_media()[-1]
tarkista(t["tapa"] == "kanava" and pm["option"] == "next" and "radio_mode" not in pm,
         "kanava: option next ilman radiota (nykyinen jono jatkuu)")
tarkista(dj.nykyinen.lahtopiste == "Jazz", "kanava: lähtöpiste ei vaihdu")

# --- toive, kun mikään ei soi tai soitin on muussa käytössä: ei hiljaisia vaihtoja ---
# 3.3.0: syy palautetaan koodina (käyttöliittymä kääntää), lokiin suomeksi.
for tila, syy in (("ei_toistoa", "mikään ei soinut"), ("muu", "soitin oli muussa käytössä")):
    for tapa in ("samankaltainen", "kanava"):
        ma, dj = uusi_dj(tila=tila)
        loki.rivit.clear()
        t = aja(toive(dj, tapa))
        pm = ma.play_media()[-1]
        tarkista(t == {"tapa": "heti", "syy": tila}, f"{tila}, {tapa}: alkaa heti, syyn koodi palautetaan ({tila})")
        tarkista(pm["option"] == "replace" and pm.get("radio_mode") is True, f"{tila}, {tapa}: heti radiona")
        tarkista(any("alkaa heti radiona" in r and syy in r for r in loki.rivit), f"{tila}, {tapa}: syy lokissa ({syy})")

# 3.2.1: vanhat tavat (radio, seuraava) muunnetaan uusiksi, ks. v321_testit.py
r = TestClient(main.app).post("/api/toive", json={"profiili": "alex", "uri": "u", "kappale": "k", "tapa": "jokin"})
tarkista(r.status_code == 422, "tuntematon toivetapa hylätään")

# --- toisto ja sekoitus pois ennen käynnistystä ---
ma, dj = uusi_dj(toisto="one", sekoitus=True)
loki.rivit.clear()
aja(toive(dj, "samankaltainen"))
k = ma.komennot()
tarkista(("player_queues/repeat", {"queue_id": PID, "repeat_mode": "off"}) in ma.kutsut, "toive: toisto pois")
tarkista(("player_queues/shuffle", {"queue_id": PID, "shuffle_enabled": False}) in ma.kutsut, "toive: sekoitus pois")
tarkista(k.index("player_queues/shuffle") < k.index("player_queues/play_media"), "toive: pois ennen jonoon lisäystä")
tarkista(any("toistotila oli päällä (one)" in r for r in loki.rivit)
         and any("sekoitus oli päällä" in r for r in loki.rivit), "toive: lokiin, että ne olivat päällä")

ma, dj = uusi_dj(toisto="all", sekoitus=True)
aja(dj.kaynnista(alex, alex.lahtopisteet[1]))
k = ma.komennot()
tarkista(ma.toisto == "off" and ma.sekoitus is False, "lähtöpiste: toisto ja sekoitus pois")
tarkista(k.index("player_queues/repeat") < k.index("player_queues/play_media"), "lähtöpiste: pois ennen käynnistystä")

ma, dj = uusi_dj()
aja(toive(dj, "kanava"))
tarkista("player_queues/repeat" not in ma.komennot() and "player_queues/shuffle" not in ma.komennot(),
         "valmiiksi pois: ei turhia komentoja")

# --- jonovahti kirjaa muutokset muualta ---
ma, dj = uusi_dj()
aja(dj.nyt_soi())
loki.rivit.clear()
ma.toisto = "one"
aja(dj.nyt_soi())
tarkista(any("muuttuivat muualta: toisto off -> one" in r for r in loki.rivit), "vahti: toiston muutos lokiin")
loki.rivit.clear()
aja(dj.nyt_soi())
tarkista(not any("muuttuivat" in r for r in loki.rivit), "vahti: sama tila ei toistu lokissa")
ma.sekoitus = True
aja(dj.nyt_soi())
tarkista(any("sekoitus pois -> päällä" in r for r in loki.rivit), "vahti: sekoituksen muutos lokiin")
loki.rivit.clear()
aja(toive(dj, "kanava"))
aja(dj.nyt_soi())
tarkista(not any("muuttuivat muualta" in r for r in loki.rivit), "DJ:n oma muutos ei näy muualta tulleena")

# --- yhden kappaleen jono täydennetään ---
ma, dj = uusi_dj(jonossa=("u:toive",))
loki.rivit.clear()
nimi = aja(dj._tayta_jono_tarvittaessa(alex, "u:toive", viive=0))
pm = ma.play_media()[-1]
tarkista(nimi == "Jazz" and pm["option"] == "add" and pm.get("radio_mode") is True
         and pm["media"] == ["lib://artist/1"], "ilman tykkäyksiä: täydennys ensimmäisellä lähtöpisteellä (satunnainen ohitetaan)")
tarkista(any("ei ollut muita kappaleita" in r for r in loki.rivit), "täydennys lokiin")

tk.tykkaa("alex", {"avain": "a|b", "uri": "u:tykatty", "kappale": "b", "artisti": "a"})
ma, dj = uusi_dj(jonossa=("u:nyt", "u:toive"))
nimi = aja(dj._tayta_jono_tarvittaessa(alex, "u:toive", viive=0))
tarkista(nimi == "Tykätyt" and ma.play_media()[-1]["media"] == ["u:tykatty"], "tykkäyksillä: täydennys Tykätyt-lähtöpisteellä")

ma, dj = uusi_dj(jonossa=("u:toive", "u:radio1", "u:radio2"))
tarkista(aja(dj._tayta_jono_tarvittaessa(alex, "u:toive", viive=0)) is None and not ma.play_media(),
         "radio löysi kappaleita: ei täydennystä")
ma, dj = uusi_dj(jonossa=("u:muu",))
tarkista(aja(dj._tayta_jono_tarvittaessa(alex, "u:toive", viive=0)) is None and not ma.play_media(),
         "toive ei enää jonossa: ei täydennystä")

tyhja = Profiili("sam", "Sam", "", [])
tk.tallenna_profiilit([alex, tyhja])
ma, dj = uusi_dj(jonossa=("u:toive",))
loki.rivit.clear()
tarkista(aja(dj._tayta_jono_tarvittaessa(tyhja, "u:toive", viive=0)) is None and not ma.play_media()
         and any("eikä profiililla ole" in r for r in loki.rivit), "ei lähtöpisteitä: varoitus lokiin, ei kaatumista")


async def ajastettu():
    """Toiveradion jälkeen tarkistus käynnistyy itsestään."""
    dj_mod.TAYDENNYS_VIIVE_S = 0.05
    ma, dj = uusi_dj(tila="ei_toistoa", jonossa=("u:toive",))
    await dj.toive(alex, "u:toive", "Toive", "kanava")
    await asyncio.sleep(0.3)
    return ma


ma = aja(ajastettu())
tarkista([a["option"] for a in ma.play_media()] == ["replace", "add"], "toiveradion jälkeen jono tarkistetaan ja täydennetään")

# --- soitinlista ilman selainsoittimia ---
ma, dj = uusi_dj()
tarkista(aja(dj.soittimet()) == ["Kitchen", "Living Room"], "selainsoittimet (Web …) suodatettu pois")


# --- asetussivun uudet tiedot ---
class A:
    lahde = "home-assistant"
    profiilitiedosto = Path("ei-ole.yaml")
    block_holiday_music = True
    blocked_words = ("karaoke",)


main.tila.tk, main.tila.asetukset, main.tila.dj = tk, A(), uusi_dj()[1]
main.tila.profiilit, main.tila.suora_portti, main.tila.versio = tk.profiilit(), (True, 8000), "3.2.0"
a = TestClient(main.app).get("/api/asetukset").json()
tarkista(a["versio"] == "3.2.0" and a["estosanat"]["holiday_music"] is True and a["estosanat"]["omat"] == ["karaoke"],
         "asetussivu: versio ja estosanat")
tarkista(a["esiasetuksia"] == 6, "asetussivu: esiasetusten määrä (Alex 4, Sam 2)")
tk.sulje()
print(f"\n{ok} tarkistusta, KAIKKI OK")
