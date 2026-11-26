"""Versio 3.2.1: sekoitus dynaamisessa jonossa, vanhat toivetavat, välimuisti ja 422-virheet.

Ei kutsu oikeaa Music Assistantia: vale-MA jäljittelee Music Assistantin käytöstä
("Cannot change shuffle while the queue is in dynamic mode").
Käyttö:  python tests/v321_testit.py
"""
import asyncio
import logging
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

JUURI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(JUURI))
from fastapi.testclient import TestClient  # noqa: E402

from app import main  # noqa: E402
from app.dj import DJ  # noqa: E402
from app.ma_client import SALLITUT_KOMENNOT, MAVirhe  # noqa: E402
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

    def sisaltaa(self, teksti, taso=None):
        return any(teksti in m and (taso is None or t == taso) for t, m in self.rivit)


loki = Loki()
logging.getLogger("koti-dj").addHandler(loki)
logging.getLogger("koti-dj").setLevel(logging.INFO)

PID = "wiim_1"


class ValeMA:
    url = "http://ma"

    def __init__(self, toisto="off", sekoitus=False, dynaaminen=False):
        self.kutsut = []
        self.toisto, self.sekoitus, self.dynaaminen = toisto, sekoitus, dynaaminen

    async def kutsu(self, komento, **args):
        self.kutsut.append((komento, args))
        if komento not in SALLITUT_KOMENNOT:
            raise AssertionError(f"ei sallittu: {komento}")
        if komento == "players/all":
            return [{"player_id": PID, "name": "Living Room", "type": "player", "available": True,
                     "playback_state": "playing", "active_source": PID}]
        if komento == "player_queues/get":
            return {"state": "playing", "repeat_mode": self.toisto, "shuffle_enabled": self.sekoitus,
                    "is_dynamic": self.dynaaminen, "current_index": 0, "elapsed_time": 10,
                    "elapsed_time_last_updated": time.time(),
                    "current_item": {"queue_item_id": "q", "name": "Song", "duration": 200,
                                     "media_item": {"uri": "u:nyt", "name": "Song"}}}
        if komento == "player_queues/items":
            return []
        if komento == "player_queues/repeat":
            self.toisto = args["repeat_mode"]
        if komento == "player_queues/shuffle":
            if self.dynaaminen:  # kuten Music Assistant 2.10
                raise MAVirhe("player_queues/shuffle epäonnistui (500): Internal server error")
            self.sekoitus = args["shuffle_enabled"]
        return None

    def komennot(self):
        return [k for k, _ in self.kutsut]


hak = Path(tempfile.mkdtemp(prefix="cratedigger-v321-"))
tk = Tietokanta(hak / "cratedigger.sqlite3")
alex = Profiili("alex", "Alex", "", [Lahtopiste("Jazz", [Siemen("artisti", "Quartet", "lib://artist/1")])])
tk.tallenna_profiilit([alex])


def aja(coro):
    return asyncio.run(coro)


# --- sekoitus dynaamisessa jonossa: ei yritetä, info-loki ---
ma = ValeMA(sekoitus=True, dynaaminen=True)
dj = DJ(ma, "Living Room", tk)
loki.rivit.clear()
aja(dj._toisto_ja_sekoitus_pois(PID))
tarkista("player_queues/shuffle" not in ma.komennot(), "dynaaminen jono: sekoitusta ei yritetä muuttaa")
tarkista(loki.sisaltaa("jono on dynaaminen", "INFO"), "dynaaminen jono: tietorivi lokiin")
tarkista(not any(t == "WARNING" for t, _ in loki.rivit), "dynaaminen jono: ei varoituksia")
tarkista(dj._jonoasetukset == ("off", True), "jonovahti tietää, että sekoitus jäi päälle")
loki.rivit.clear()
aja(dj.nyt_soi())
tarkista(not loki.sisaltaa("muuttuivat muualta"), "jäänyt sekoitus ei näy muualta tulleena muutoksena")

# toisto poistetaan silti dynaamisessa jonossa
ma = ValeMA(toisto="one", sekoitus=True, dynaaminen=True)
dj = DJ(ma, "Living Room", tk)
aja(dj._toisto_ja_sekoitus_pois(PID))
tarkista(ma.toisto == "off" and "player_queues/shuffle" not in ma.komennot(),
         "dynaaminen jono: toisto pois, sekoitukseen ei kosketa")

# tavallinen jono: sekoitus pois kuten ennen
ma = ValeMA(sekoitus=True)
dj = DJ(ma, "Living Room", tk)
loki.rivit.clear()
aja(dj._toisto_ja_sekoitus_pois(PID))
tarkista(ma.sekoitus is False and dj._jonoasetukset == ("off", False), "tavallinen jono: sekoitus pois")
tarkista(loki.sisaltaa("sekoitus oli päällä", "WARNING"), "tavallinen jono: varoitus lokiin kuten ennen")

# epäonnistunut sekoitus ei estä toistotilan poistoa eikä kaada
ma = ValeMA(toisto="all", sekoitus=True)


async def kaatuva(komento, _alkup=ma.kutsu, **args):
    if komento == "player_queues/shuffle":
        raise MAVirhe("player_queues/shuffle epäonnistui (500)")
    return await _alkup(komento, **args)


ma.kutsu = kaatuva
dj = DJ(ma, "Living Room", tk)
loki.rivit.clear()
aja(dj._toisto_ja_sekoitus_pois(PID))
tarkista(ma.toisto == "off" and loki.sisaltaa("Sekoitusta ei saatu pois"), "virhe sekoituksessa: toisto silti pois, varoitus")

# --- vanhat toivetavat ---
main.tila.tk, main.tila.profiilit = tk, tk.profiilit()
saadut = []


class ValeDJ:
    async def toive(self, profiili, uri, kappale, tapa):
        saadut.append(tapa)
        return {"tapa": tapa, "syy": None}


main.tila.dj = ValeDJ()
asiakas = TestClient(main.app)
for vanha, uusi in (("seuraava", "kanava"), ("radio", "samankaltainen")):
    loki.rivit.clear()
    r = asiakas.post("/api/toive", json={"profiili": "alex", "uri": "u", "kappale": "k", "tapa": vanha})
    tarkista(r.status_code == 200 and saadut[-1] == uusi and r.json()["tapa"] == uusi,
             f"vanha tapa {vanha!r} käsitellään tapana {uusi!r}")
    tarkista(loki.sisaltaa(f"Vanha toivetapa '{vanha}'", "INFO"), f"vanha tapa {vanha!r} lokiin")
for tapa in ("samankaltainen", "kanava"):
    r = asiakas.post("/api/toive", json={"profiili": "alex", "uri": "u", "kappale": "k", "tapa": tapa})
    tarkista(r.status_code == 200 and saadut[-1] == tapa, f"nykyinen tapa {tapa!r} toimii")
r = asiakas.post("/api/toive", json={"profiili": "alex", "uri": "u", "kappale": "k", "tapa": "jokin"})
tarkista(r.status_code == 422 and isinstance(r.json()["detail"], list), "tuntematon tapa: 422, detail on lista")

# --- välimuisti ---
main.tila.versio = "9.9.9"
r = asiakas.get("/")
tarkista(r.headers.get("cache-control") == "no-cache", "index.html: Cache-Control no-cache")
tarkista("static/app.js?v=9.9.9" in r.text and "static/style.css?v=9.9.9" in r.text and "__VERSIO__" not in r.text,
         "index.html: versio tiedostojen osoitteissa")
tarkista(asiakas.get("/manifest.webmanifest").headers.get("cache-control") == "no-cache", "manifest: no-cache")
tarkista(asiakas.get("/static/app.js?v=9.9.9").headers.get("cache-control") == "public, max-age=86400",
         "versioitu app.js saa säilyä välimuistissa")
tarkista(asiakas.get("/static/app.js").headers.get("cache-control") == "no-cache", "versioton tiedosto: no-cache")
tarkista(asiakas.get("/static/icons/logo.svg").headers.get("cache-control") == "no-cache", "kuvake: no-cache")
main.tila.versio = None
v = re.search(r"app\.js\?v=([^\"]+)\"", asiakas.get("/").text)
tarkista(v and v.group(1).isdigit(), "ilman Supervisorin versiota: tiedostojen muutosaika osoitteessa")

# --- app.js: 422-virhe luettavaksi (ajetaan Nodella, jos se on asennettu) ---
koodi = (JUURI / "static" / "app.js").read_text(encoding="utf-8")
# 3.3.0: virheteksti käyttää käännöksiä, joten mukaan otetaan koko i18n-ydin ja suomen käännökset.
alku = koodi.index("// ---- i18n alku")
loppu = koodi.index("// ---- i18n loppu")
fi_json = (JUURI / "static" / "i18n" / "fi.json").read_text(encoding="utf-8")
testi = koodi[alku:loppu] + f"kaannokset = {fi_json};\nvarakaannokset = kaannokset;\n" + """
const e422 = virheteksti([{type: "string_pattern_mismatch", loc: ["body", "tapa"], msg: "String should match pattern"}]);
console.log(JSON.stringify([e422, virheteksti("Soitin ei vastaa"), virheteksti({msg: "x"}), virheteksti(null)]));
"""
try:
    js = hak / "virheteksti_testi.js"  # tiedostona: Windowsin komentorivi on liian lyhyt käännöksille
    js.write_text(testi, encoding="utf-8")
    tulos = subprocess.run(["node", str(js)], capture_output=True, text=True, encoding="utf-8", timeout=20)
except FileNotFoundError:
    tulos = None
if tulos is None:
    print("OHI  app.js:n virheteksti (Node.js puuttuu)")
else:
    import json
    arvot = json.loads(tulos.stdout or "null")
    tarkista(arvot == ["Virheellinen pyyntö (tapa: String should match pattern)", "Soitin ei vastaa", "x", ""],
             "app.js: 422-virheen lista luettavaksi tekstiksi")
    tarkista("[object Object]" not in tulos.stdout, "app.js: ei [object Object]")

tk.sulje()
print(f"\n{ok} tarkistusta, KAIKKI OK")
