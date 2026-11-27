"""Versio 3.1.0: asetussivun rajapinta, ohjatun aloituksen kulku ja sivupalkin (ingress) suojaus.

Ei kutsu Music Assistantia eikä soita mitään: DJ korvataan testiversiolla, ja tietokanta on
väliaikaisessa kansiossa. Lopuksi käynnistetään palvelin (app.palvelin) Home Assistant -tilassa
väliaikaisilla asetuksilla ja tarkistetaan molemmat portit.

Käyttö:  python tests/v31_testit.py
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

JUURI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(JUURI))
from fastapi.testclient import TestClient  # noqa: E402

from app import asetukset as asetukset_mod  # noqa: E402
from app import main  # noqa: E402
from app.profiilit import Lahtopiste, Profiili, Siemen  # noqa: E402
from app.tietokanta import Tietokanta  # noqa: E402

ok = 0


def tarkista(ehto, kuvaus):
    global ok
    print(("OK   " if ehto else "VIKA ") + kuvaus)
    if not ehto:
        sys.exit(1)
    ok += 1


class TestiDJ:
    """Music Assistantin tilalle: soittimet ja haut keksityillä nimillä."""

    def __init__(self):
        self.soittimen_nimi = ""

    async def soittimet(self):
        return ["Kitchen", "Living Room"]

    async def palvelu(self):  # 3.3.1
        return {"nimi": "TestMusic", "suosikit": True, "samankaltaiset": True}

    def vaihda_soitin(self, nimi):
        self.soittimen_nimi = nimi

    async def hae_artistit(self, q):
        return [{"uri": "library://artist/1", "nimi": "Test Artist", "kansikuva": None}]

    async def hae_soittolistat(self, q):
        return [{"uri": "library://playlist/7", "nimi": "My Favourites", "omistaja": "", "kansikuva": None}]


class A:
    lahde = "home-assistant"
    profiilitiedosto = Path("ei-ole.yaml")
    block_holiday_music = False
    blocked_words = ()


hak = Path(tempfile.mkdtemp(prefix="cratedigger-v31-"))
tk = Tietokanta(hak / "cratedigger.sqlite3")
main.tila.tk = tk
main.tila.asetukset = A()
main.tila.dj = TestiDJ()
main.tila.suora_portti = (True, None)
main.tila.profiilit = tk.profiilit()
c = TestClient(main.app)  # ilman with-lohkoa: elinkaari (Music Assistant) ei käynnisty

# --- ohjattu aloitus: tyhjä tietokanta ---
a = c.get("/api/asetukset").json()
tarkista(a["profiilit"] == [] and c.get("/api/profiilit").json() == [], "aluksi ei profiileja (ohjattu aloitus)")
tarkista(a["suora_portti"] == {"tiedossa": True, "portti": None}, "suora portti pois päältä")
tarkista(c.get("/api/esiasetukset").json()["suora_portti"] is None, "esiasetuksissa ei porttia")

v = c.post("/api/hallinta/profiilit", json={"nimi": "  Älex  "})
tarkista(v.status_code == 200 and v.json()["id"] == "alex" and v.json()["nimi"] == "Älex",
         "profiili luotu: tunniste ilman ääkkösiä, nimi siistitty")
tarkista(c.post("/api/hallinta/profiilit", json={"nimi": "älex"}).status_code == 409, "sama nimi hylätään")
tarkista(c.post("/api/hallinta/profiilit", json={"nimi": "   "}).status_code == 400, "tyhjä nimi hylätään")
tarkista(c.post("/api/hallinta/profiilit", json={"nimi": "x" * 41}).status_code == 400, "liian pitkä nimi hylätään")
tarkista(c.post("/api/hallinta/profiilit", json={"nimi": "Alex!"}).json()["id"] == "alex-2",
         "samaan tunnisteeseen päätyvä nimi saa uuden tunnisteen")
uusi = c.get("/api/asetukset").json()["profiilit"][0]
tarkista(uusi["discovery"] is True and uusi["allow_provider_favorites"] is False,
         "uuden profiilin oletukset: Yllätä minut päällä, suosikit pois")

s = c.get("/api/soittimet").json()
tarkista(s["soittimet"] == ["Kitchen", "Living Room"], "soitinlista Music Assistantista")
tarkista(c.post("/api/asetukset/soitin", json={"nimi": "Garage"}).status_code == 400, "tuntematon soitin hylätään")
tarkista(c.post("/api/asetukset/soitin", json={"nimi": "Living Room"}).status_code == 200
         and tk.tila("soitin") == "Living Room" and main.tila.dj.soittimen_nimi == "Living Room",
         "soitin tallennettu tietokantaan ja vaihdettu")

art = c.get("/api/haku/siemenartistit", params={"q": "test"}).json()["artistit"][0]
pl = c.get("/api/haku/soittolistat", params={"q": "fav"}).json()["soittolistat"][0]
tarkista(c.get("/api/haku/soittolistat", params={"q": " "}).json() == {"soittolistat": []}, "tyhjä haku")
polku = "/api/hallinta/profiilit/alex/lahtopisteet"
v = c.post(polku, json={"nimi": "Jazz", "siemenet": [
    {"tyyppi": "artisti", "nimi": art["nimi"], "uri": art["uri"]},
    {"tyyppi": "soittolista", "nimi": pl["nimi"], "uri": pl["uri"]},
    {"tyyppi": "artisti", "nimi": art["nimi"], "uri": art["uri"]}]})
tarkista(v.status_code == 200, "lähtöpiste lisätty")
lid = v.json()["id"]
p = tk.profiili("alex")
tarkista([s.uri for s in p.lahtopisteet[0].siemenet] == ["library://artist/1", "library://playlist/7"],
         "siemenet tallessa uri-tunnisteineen, toisto poistettu")
tarkista(c.post(polku, json={"nimi": "jazz"}).status_code == 409, "samanniminen lähtöpiste hylätään")
tarkista(c.post(polku, json={"nimi": "Tykätyt"}).status_code == 400, "automaattinen nimi (Tykätyt) hylätään")
tarkista(c.post(polku, json={"nimi": "Yllätä minut"}).status_code == 400, "automaattinen nimi (Yllätä minut) hylätään")
tarkista(c.post(polku, json={"nimi": "X", "siemenet": [{"tyyppi": "albumi", "nimi": "a", "uri": "u"}]}
                ).status_code == 422, "tuntematon siementyyppi hylätään")
tarkista(c.post(polku, json={"nimi": "Rock", "siemenet": [
    {"tyyppi": "artisti", "nimi": "Band", "uri": "library://artist/2"}]}).status_code == 200, "toinen lähtöpiste")

lp = c.get("/api/profiilit").json()[0]["lahtopisteet"]
tarkista([l["nimi"] for l in lp] == ["Jazz", "Rock", "Yllätä minut", "Tykätyt"] and lp[0]["kaytettavissa"],
         "aloitusnäkymä: uudet lähtöpisteet, Yllätä minut ja Tykätyt")

# --- muokkaus ---
v = c.put(f"{polku}/{lid}", json={"nimi": "Jazz-ilta", "siemenet": [
    {"tyyppi": "soittolista", "nimi": "My Favourites", "uri": "library://playlist/7"}]})
tarkista(v.status_code == 200 and [l.nimi for l in tk.profiili("alex").lahtopisteet] == ["Jazz-ilta", "Rock"],
         "lähtöpiste nimetty uudelleen, järjestys säilyi")
tarkista([s.tyyppi for s in tk.profiili("alex").lahtopisteet[0].siemenet] == ["soittolista"], "siemenet korvattu")
tarkista(c.put(f"{polku}/{lid}", json={"nimi": "Rock"}).status_code == 409, "uudelleennimeäminen olemassa olevaksi hylätään")
tarkista(c.put(f"/api/hallinta/profiilit/alex-2/lahtopisteet/{lid}", json={"nimi": "Varastettu"}).status_code == 404,
         "toisen profiilin lähtöpistettä ei voi muokata")
tarkista(c.delete(f"/api/hallinta/profiilit/alex-2/lahtopisteet/{lid}").status_code == 404,
         "toisen profiilin lähtöpistettä ei voi poistaa")

v = c.put("/api/hallinta/profiilit/alex", json={"nimi": "Alexandra", "kuvaus": " jazz  ja rock ",
                                                "allow_provider_favorites": True, "discovery": False,
                                                "discovery_source_playlist": " Faves "})
p = tk.profiili("alex")
tarkista(v.status_code == 200 and p.nimi == "Alexandra" and p.kuvaus == "jazz ja rock", "profiili nimetty uudelleen")
tarkista(p.allow_provider_favorites and not p.discovery and p.discovery_source_playlist == "Faves",
         "profiiliasetukset tallessa")
tarkista(tk.salliiko_suosikit("alex"), "suosikkioikeus päivittyi myös tarkistukseen")
tarkista(c.get("/api/esiasetukset").json()["esiasetukset"][0]["polku"] == "alex/jazz-ilta",
         "tunniste ei muuttunut uudelleennimeämisessä (esiasetukset toimivat)")
tarkista(c.put("/api/hallinta/profiilit/alex", json={"nimi": "alex!"}).status_code == 409,
         "toisen profiilin nimi hylätään")
tarkista(c.put("/api/hallinta/profiilit/eioo", json={"nimi": "X"}).status_code == 404, "tuntematon profiili")

# --- poisto: lähtöpiste ja profiili tietoineen ---
rock = tk.profiili("alex").lahtopisteet[1].id
tarkista(c.delete(f"{polku}/{rock}").status_code == 200 and len(tk.profiili("alex").lahtopisteet) == 1,
         "lähtöpiste poistettu")
tk.tykkaa("alex", {"avain": "a|b", "uri": "u", "kappale": "b", "artisti": "a"})
tk.tykkaa("alex-2", {"avain": "a|b", "uri": "u", "kappale": "b", "artisti": "a"})
tk.lisaa_suosikkiartisti("alex", "Band", "library://artist/2")
tk.esta_kappale("alex", {"avain": "c|d", "uri": "u2", "kappale": "d", "artisti": "c", "artistiavain": "c"})
tk.aloita_historia("alex", "q1", {"avain": "a|b"})
tarkista(c.delete("/api/hallinta/profiilit/alex").status_code == 200, "profiili poistettu")
tarkista(tk.profiili("alex") is None and not tk.tykkaykset("alex") and not tk.suosikkiartistit("alex")
         and not tk.estetyt_kappaleet("alex") and not tk.historia("alex"), "profiilin kaikki tiedot poistuivat")
tarkista(tk._hae("SELECT COUNT(*) AS n FROM siemenet")[0]["n"] == 0, "siemenet poistuivat (cascade)")
tarkista(len(tk.tykkaykset("alex-2")) == 1, "toisen profiilin tiedot säilyivät")
tarkista(c.delete("/api/hallinta/profiilit/alex").status_code == 404, "jo poistettu: 404")

# --- esiasetusosoitteet, kun suora portti on päällä ---
main.tila.suora_portti = (True, 8000)
e = c.get("/api/esiasetukset").json()
tarkista(e["suora_portti"] == 8000 and [x["polku"] for x in e["esiasetukset"]] == ["alex-2/yllata-minut", "alex-2/tykatyt"],
         "esiasetusosoitteet ja portti")

# --- tallenna_profiilit (YAML-tuonti) säilyttää lähtöpisteiden tunnisteet tietokannassa ---
tk.tallenna_profiilit([Profiili("sam", "Sam", "", [Lahtopiste("Pop", [Siemen("artisti", "X", "u")])])])
tarkista(tk.profiili("sam").lahtopisteet[0].id is not None, "tuodun lähtöpisteen tunniste luetaan")

# --- sivupalkin portti: vain Supervisorin osoitteesta ---
main.tila.profiilit = tk.profiilit()
ingress = TestClient(main.app, base_url="http://testserver:8099")
tarkista(ingress.get("/api/asetukset").status_code == 403, "sivupalkin portti hylkää muut kuin Supervisorin")
supervisor = TestClient(main.app, base_url="http://testserver:8099", client=("172.30.32.2", 50000))
tarkista(supervisor.get("/api/asetukset").status_code == 200, "Supervisorin pyyntö sivupalkin porttiin kelpaa")
tarkista(c.get("/api/asetukset").status_code == 200, "suora portti ei vaadi Supervisoria")
tk.sulje()


# --- palvelin oikeasti käyntiin Home Assistant -tilassa: kaksi porttia ---
def vapaa(portti):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", portti)) != 0


def hae(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status
    except urllib.error.HTTPError as virhe:
        return virhe.code


if vapaa(8000) and vapaa(8099):
    ha = Path(tempfile.mkdtemp(prefix="cratedigger-v31-ha-"))
    (ha / "options.json").write_text(json.dumps({"ma_url": "http://127.0.0.1:9", "ma_token": "testi"}))
    env = {**os.environ, "KOTIDJ_OPTIONS": str(ha / "options.json"), "KOTIDJ_CONFIG_DIR": str(ha),
           "KOTIDJ_DATA_DIR": str(ha / "data"), "PYTHONIOENCODING": "utf-8"}
    env.pop("SUPERVISOR_TOKEN", None)
    palvelin = subprocess.Popen([sys.executable, "-m", "app.palvelin"], cwd=JUURI, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        for _ in range(60):
            if not vapaa(8000):
                break
            time.sleep(0.25)
        time.sleep(0.5)
        tarkista(hae("http://127.0.0.1:8000/api/profiilit") == 200, "palvelin: suora portti 8000 vastaa")
        tarkista(hae("http://127.0.0.1:8099/api/profiilit") == 403,
                 "palvelin: sivupalkin portti 8099 hylkää muun kuin Supervisorin")
    finally:
        palvelin.terminate()
        tuloste = palvelin.communicate(timeout=10)[0].decode("utf-8", "replace")
    tarkista("ports 8099, 8000" in tuloste, "palvelin kuunteli molempia portteja")
else:
    print("OHITETTU palvelintesti: portti 8000 tai 8099 on varattu tällä koneella")

print(f"\n{ok} tarkistusta, KAIKKI OK")
