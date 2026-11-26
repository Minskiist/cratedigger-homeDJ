"""Versio 3.3.0: käyttöliittymän kielet (englanti ja suomi).

- en.json ja fi.json sisältävät samat avaimet ja samat paikkamerkit
- jokainen app.js:n t("...")-avain ja index.html:n data-i18n-avain löytyy käännöksistä
- taustapalvelun virhekoodeilla on käännökset, ja toiveen syy palautetaan koodina
- i18n-ydin (Node): kielen valinta, taivutus, monikko ja virhekoodien kääntäminen
Ei kutsu Music Assistantia.
Käyttö:  python tests/v33_testit.py
"""
import asyncio
import json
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
from app.dj import DJ, EI_SOI_SYYT  # noqa: E402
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


STATIC = JUURI / "static"
en = json.loads((STATIC / "i18n" / "en.json").read_text(encoding="utf-8"))
fi = json.loads((STATIC / "i18n" / "fi.json").read_text(encoding="utf-8"))
appjs = (STATIC / "app.js").read_text(encoding="utf-8")
html = (STATIC / "index.html").read_text(encoding="utf-8")


def tasoita(d):
    """Monikkoarvot {"one", "other"} avaimiksi avain.one / avain.other."""
    tulos = {}
    for k, v in d.items():
        if isinstance(v, dict):
            for m, s in v.items():
                tulos[f"{k}.{m}"] = s
        else:
            tulos[k] = v
    return tulos


def paikkamerkit(s):
    return sorted(set(re.findall(r"\{(\w+)(?::\w+)?\}", s)))


# --- samat avaimet ja paikkamerkit ---
puuttuu_fi = sorted(set(tasoita(en)) - set(tasoita(fi)))
puuttuu_en = sorted(set(tasoita(fi)) - set(tasoita(en)))
tarkista(not puuttuu_fi and not puuttuu_en,
         f"en.json ja fi.json: samat avaimet ({len(tasoita(en))} kpl)"
         + (f" – puuttuu fi: {puuttuu_fi}, puuttuu en: {puuttuu_en}" if puuttuu_fi or puuttuu_en else ""))
eri = [k for k, s in tasoita(en).items() if paikkamerkit(s) != paikkamerkit(tasoita(fi)[k])]
tarkista(not eri, f"samat paikkamerkit molemmissa kielissä{': ' + str(eri) if eri else ''}")
tarkista(all(isinstance(v, str) and v.strip() for v in tasoita(en).values())
         and all(isinstance(v, str) and v.strip() for v in tasoita(fi).values()), "ei tyhjiä käännöksiä")
tarkista(not any(re.search(r"\{\w+:\w+\}", s) for s in tasoita(en).values()),
         "englannissa ei suomen taivutusmerkkejä ({nimi:n})")
monikot_en = {k for k, v in en.items() if isinstance(v, dict)}
tarkista(all(set(en[k]) == {"one", "other"} == set(fi[k]) for k in monikot_en), "monikoissa one ja other")

# --- käytetyt avaimet löytyvät ---
kaytetyt = set(re.findall(r"""\bt\(\s*["']([\w.]+)["']""", appjs))
# t(ehto ? "a" : "b") ja t({ x: "a", y: "b" }[...] || "c")
for lauseke in re.findall(r"\bt\(([^()]*\?[^()]*:[^()]*)\)", appjs) + re.findall(r"\bt\((\{[^}]*\}[^)]*)\)", appjs):
    kaytetyt |= set(re.findall(r"""["']([a-z]+\.[\w.]+)["']""", lauseke))
kaytetyt |= set(re.findall(r'data-i18n(?:-aria|-placeholder)?="([\w.]+)"', html))
tarkista(len(kaytetyt) > 150, f"käytettyjä avaimia löytyi ({len(kaytetyt)})")
puuttuvat = sorted(k for k in kaytetyt if k not in en)
tarkista(not puuttuvat, f"kaikki käytetyt avaimet ovat käännöksissä{': ' + str(puuttuvat) if puuttuvat else ''}")
for syy in ("muu", "ei_toistoa", "ei_saatavilla", "ei_dj"):
    tarkista(f"wish.startedNow.{syy}" in en, f"toiveen syy {syy} käännetty")
tarkista("lang.en" in en and "lang.fi" in en and en["settings.language"] == fi["settings.language"] == "Kieli / Language",
         "kieliasetuksen otsikko on sama molemmilla kielillä")

# --- index.html: ei suomenkielistä näkyvää tekstiä ilman data-i18n-merkintää ---
ilman_kommentteja = re.sub(r"<!--.*?-->", "", html, flags=re.S)
suomi = [r for r in re.findall(r">([^<>]*[äöÄÖ][^<>]*)<", ilman_kommentteja) if r.strip() != "Kieli / Language"]
tarkista(not suomi, f"index.html: oletustekstit englanniksi{': ' + str(suomi) if suomi else ''}")
tarkista('lang="en"' in html and "data-versio=" in html, "index.html: lang en ja versio käännöstiedostojen osoitteisiin")

# --- taustapalvelun virhekoodit ---
koodit = set()
for f in (JUURI / "app").glob("*.py"):
    s = f.read_text(encoding="utf-8")
    koodit |= set(re.findall(r'virhe\(\d+, "([a-z_]+)"', s))
    for m in re.finditer(r"raise (?:MAVirhe|Ristiriita|EiOikeutta)\(", s):
        # koodi on viestin jälkeinen toinen merkkijono: ..."viesti", "koodi"
        k = re.search(r'"\s*,\s*"([a-z][a-z_]*)"\s*[,)]', s[m.end():m.end() + 400])
        if k:
            koodit.add(k.group(1))
    for kohde in ("profile", "startpoint"):
        if 'f"{kohde}_name_missing"' in s:
            koodit |= {f"{kohde}_name_missing", f"{kohde}_name_too_long"}
tarkista(len(koodit) >= 30, f"virhekoodeja löytyi ({len(koodit)})")
ilman = sorted(k for k in koodit if f"error.{k}" not in en)
tarkista(not ilman, f"jokaisella virhekoodilla on käännös{': ' + str(ilman) if ilman else ''}")

hak = Path(tempfile.mkdtemp(prefix="cratedigger-v33-"))
tk = Tietokanta(hak / "cratedigger.sqlite3")
alex = Profiili("alex", "Alex", "", [Lahtopiste("Jazz", [Siemen("artisti", "Quartet", "lib://artist/1")])])
tk.tallenna_profiilit([alex])
main.tila.tk, main.tila.profiilit = tk, tk.profiilit()
asiakas = TestClient(main.app)
r = asiakas.post("/api/kaynnista", json={"profiili": "olematon", "lahtopiste": "Jazz"})
d = r.json()["detail"]
tarkista(r.status_code == 404 and d["koodi"] == "unknown_profile" and d["arvot"] == {"profiili": "olematon"}
         and d["viesti"].startswith("Tuntematon profiili"), "virhe: koodi, arvot ja suomenkielinen varateksti")
r = asiakas.post("/api/hallinta/profiilit", json={"nimi": "   "})
tarkista(r.status_code == 400 and r.json()["detail"]["koodi"] == "profile_name_missing", "virhe: profiilin nimi puuttuu")


class ValeMA:
    url = "http://ma"

    def __init__(self, tila):
        self.tila = tila

    async def kutsu(self, komento, **args):
        assert komento in SALLITUT_KOMENNOT, komento
        if komento == "players/all":
            p = {"player_id": "p1", "name": "Living Room", "type": "player", "available": True,
                 "playback_state": "idle" if self.tila == "ei_toistoa" else "playing", "active_source": "p1"}
            return [p]
        if komento == "player_queues/get":
            return {"state": "idle" if self.tila == "ei_toistoa" else "playing", "repeat_mode": "off",
                    "shuffle_enabled": False, "elapsed_time": 1, "elapsed_time_last_updated": time.time(),
                    "current_item": None}
        if komento == "player_queues/items":
            return []
        return None


async def toive(tila):
    dj = DJ(ValeMA(tila), "Living Room", tk)
    tulos = await dj.toive(alex, "u:1", "Song", "kanava")
    if dj._taydennys:
        dj._taydennys.cancel()
    return tulos


t = asyncio.run(toive("ei_toistoa"))
tarkista(t["tapa"] == "heti" and t["syy"] == "ei_toistoa" and t["syy"] in EI_SOI_SYYT, "toiveen syy palautetaan koodina")

# kansio-osoitteet ja tietokanta ennallaan: automaattisten lähtöpisteiden tunnisteet suomeksi
tarkista('const YLLATA_NIMI = "Yllätä minut";' in appjs and 'const TYKATYT_NIMI = "Tykätyt";' in appjs,
         "automaattisten lähtöpisteiden tunnisteet ennallaan (käännetään vain näytössä)")

# --- i18n-ydin Nodella ---
alku, loppu = appjs.index("// ---- i18n alku"), appjs.index("// ---- i18n loppu")
ydin = appjs[alku:loppu]
skripti = ydin + f"""
const EN = {json.dumps(en, ensure_ascii=False)};
const FI = {json.dumps(fi, ensure_ascii=False)};
const tulos = {{}};
function kokeile(kielet, tallennettu) {{
  globalThis.localStorage = {{ getItem: () => tallennettu, setItem() {{}} }};
  Object.defineProperty(globalThis, "navigator", {{ value: {{ languages: kielet, language: kielet[0] }}, configurable: true }});
  return valittuKieli();
}}
tulos.autoFi = kokeile(["fi-FI", "en"], null);
tulos.autoFiPelkka = kokeile(["fi"], "auto");
tulos.autoSv = kokeile(["sv-SE", "fi"], null);
tulos.autoEn = kokeile(["en-US"], null);
tulos.pakotettuEn = kokeile(["fi-FI"], "en");
tulos.pakotettuFi = kokeile(["en-US"], "fi");
tulos.tuntematon = kokeile(["de"], "xx");
kaannokset = FI; varakaannokset = EN;
tulos.taivutus = [t("dislike.skipped", {{ song: "Blue", name: "Sam" }}), t("fav.intro", {{ name: "Alex" }}),
                  t("data.titleFor", {{ name: "Yhdessä" }})];
tulos.monikko = [t("settings.startpointCount", {{ count: 1 }}), t("settings.startpointCount", {{ count: 3 }})];
tulos.virhe = virheteksti({{ koodi: "profile_exists", viesti: "x", arvot: {{ nimi: "Sam" }} }});
tulos.tuntematonKoodi = virheteksti({{ koodi: "jotain_uutta", viesti: "Varateksti" }});
kaannokset = EN;
tulos.en = [t("dislike.skipped", {{ song: "Blue", name: "Sam" }}), t("settings.startpointCount", {{ count: 1 }}),
            virheteksti({{ koodi: "profile_exists", viesti: "x", arvot: {{ nimi: "Sam" }} }}),
            virheteksti([{{ loc: ["body", "tapa"], msg: "bad" }}])];
kaannokset = {{}};
tulos.vara = t("home.whoIsListening");
tulos.puuttuva = t("ei.ole");
console.log(JSON.stringify(tulos));
"""
try:
    js = hak / "i18n_testi.js"  # tiedostona: Windowsin komentorivi on liian lyhyt käännöksille
    js.write_text(skripti, encoding="utf-8")
    ajo = subprocess.run(["node", str(js)], capture_output=True, text=True, encoding="utf-8", timeout=20)
except FileNotFoundError:
    ajo = None
if ajo is None:
    print("OHI  i18n-ydin (Node.js puuttuu)")
else:
    if ajo.returncode:
        print(ajo.stderr[:2000])
    v = json.loads(ajo.stdout or "{}")
    tarkista([v.get(k) for k in ("autoFi", "autoFiPelkka", "autoSv", "autoEn")] == ["fi", "fi", "en", "en"],
             "Automaattinen: fi* → suomi, muuten englanti (ensimmäinen selaimen kieli)")
    tarkista(v.get("pakotettuEn") == "en" and v.get("pakotettuFi") == "fi" and v.get("tuntematon") == "en",
             "tallennettu valinta (localStorage) ohittaa selaimen kielen")
    tarkista(v.get("taivutus") == ["💩 Ohitettu. Blue ei soi enää Samille.", "Alexin suosikkiartistit: DJ soittaa niitä Tykätyissä.",
                                   "Yhdessä-profiilin tykkäykset ja estot"], "suomi: nimen taivutus paikkamerkissä")
    tarkista(v.get("monikko") == ["1 lähtöpiste", "3 lähtöpistettä"], "suomi: monikko")
    tarkista(v.get("virhe") == "Profiili 'Sam' on jo olemassa." and v.get("tuntematonKoodi") == "Varateksti",
             "virhekoodi käännetään, tuntematon koodi näyttää varatekstin")
    tarkista(v.get("en") == ["💩 Skipped. Blue won't play for Sam again.", "1 starting point",
                             "The profile 'Sam' already exists.", "Invalid request (tapa: bad)"], "englanti")
    tarkista(v.get("vara") == "Who's listening?" and v.get("puuttuva") == "ei.ole", "varakieli englanti, puuttuva avain näkyy avaimena")

tk.sulje()
print(f"\n{ok} tarkistusta, KAIKKI OK")
