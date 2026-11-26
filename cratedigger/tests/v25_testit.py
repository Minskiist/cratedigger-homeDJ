"""Versio 2.5.0: esiasetusten testit. Ei kutsu Music Assistantia eikä soita mitään."""
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fastapi.testclient import TestClient  # noqa: E402

from app import esiasetukset as e  # noqa: E402
from app import main, profiilit  # noqa: E402

ok = 0


def tarkista(ehto, kuvaus):
    global ok
    print(("OK   " if ehto else "VIKA ") + kuvaus)
    if not ehto:
        sys.exit(1)
    ok += 1


# --- osoiteavaimet ---
for nimi, odotettu in [("Suosikit", "suosikit"), ("Yllätä minut", "yllata-minut"),
                       ("Voimalliset naisäänet", "voimalliset-naisaanet"), ("Tykätyt", "tykatyt"),
                       ("Audiofiilisetti", "audiofiilisetti"), ("Vilma Jää -henkinen", "vilma-jaa-henkinen")]:
    tarkista(e.osoiteavain(nimi) == odotettu, f"{nimi!r} → {odotettu}")
tarkista(e.hiljainen_wav()[:4] == b"RIFF", "hiljainen WAV alkaa RIFF")


# --- vahti: toistot ohitetaan, käynnistys vasta hiljaisuuden jälkeen ---
async def vahtitesti():
    e.HILJAISUUS, e.TOISTORAJA, e.ENIMMAISODOTUS = 0.6, 3.0, 5.0
    v = e.Esiasetusvahti()
    kaynnistyksia = []

    async def k():
        kaynnistyksia.append(time.monotonic())

    alku = time.monotonic()
    tulokset = [v.vastaanota("sam/pop", k, "testi")]
    for _ in range(10):  # WiiM-tyylinen ryöppy 0,1 s välein
        await asyncio.sleep(0.1)
        tulokset.append(v.vastaanota("sam/pop", k, "testi"))
    tarkista(tulokset[0] and not any(tulokset[1:]), "vain ensimmäinen pyyntö ajastaa")
    tarkista(not kaynnistyksia, "ei käynnistystä kesken ryöpyn")
    await asyncio.sleep(1.0)
    tarkista(len(kaynnistyksia) == 1, "yksi käynnistys ryöpyn jälkeen")
    tarkista(kaynnistyksia[0] - alku >= 1.0 + 0.6 - 0.05, "käynnistys vasta hiljaisuuden jälkeen")
    tarkista(not v.vastaanota("sam/pop", k, "testi"), "sama osoite toistorajan sisällä ohitetaan")
    await asyncio.sleep(1.2)
    tarkista(v.vastaanota("sam/pop", k, "testi"), "uusi painallus toistorajan jälkeen käynnistää")
    tarkista(v.vastaanota("yhdessa/jazz", k, "testi"), "toinen esiasetus korvaa odottavan")
    await asyncio.sleep(1.0)
    tarkista(len(kaynnistyksia) == 2, "korvattu ei käynnistynyt, uusin käynnistyi")

    # loputon ryöppy: käynnistys viimeistään enimmäisodotuksen jälkeen
    e.ENIMMAISODOTUS = 1.5
    v2, kaynnistyksia[:] = e.Esiasetusvahti(), []
    alku = time.monotonic()
    v2.vastaanota("a/b", k, "testi")
    while time.monotonic() - alku < 2.5:
        await asyncio.sleep(0.2)
        v2.vastaanota("a/b", k, "testi")
    tarkista(len(kaynnistyksia) == 1 and kaynnistyksia[0] - alku < 2.0, "enimmäisodotus katkaisee")

asyncio.run(vahtitesti())

# --- reitit (ilman elinkaarta: ei Music Assistantia) ---
juuri = Path(__file__).resolve().parent.parent


class A:
    profiilitiedosto = juuri / "profiilit.example.yaml"


class Tk:
    def on_tykattyja(self, _):
        return False


main.tila.asetukset = A()
main.tila.profiilit = profiilit.lataa(A.profiilitiedosto)  # keksityt profiilit Alex ja Sam
main.tila.tk = Tk()
kutsut = []


async def vale_kaynnistys(profiili_id, nimi):
    kutsut.append((profiili_id, nimi))


main._kaynnista_lahtopiste = vale_kaynnistys
e.HILJAISUUS = 0.3
from contextlib import asynccontextmanager  # noqa: E402


@asynccontextmanager
async def ei_elinkaarta(_app):  # ei Music Assistant -yhteyttä testissä
    yield

main.app.router.lifespan_context = ei_elinkaarta
asiakas = TestClient(main.app).__enter__()  # yksi tapahtumasilmukka koko testille
lista = asiakas.get("/esiasetus").text
for osa in ["/esiasetus/alex/jazz", "/esiasetus/alex/classical", "/esiasetus/alex/yllata-minut",
            "/esiasetus/alex/tykatyt", "/esiasetus/sam/pop", "/esiasetus/sam/yllata-minut"]:
    tarkista(osa in lista, f"listassa {osa}")
lista_en = asiakas.get("/preset").text
tarkista("/preset/alex/jazz" in lista_en and "/esiasetus/" not in lista_en, "/preset listaa englanninkieliset osoitteet")
v = asiakas.get("/esiasetus/alex/tykatyt")
tarkista(v.status_code == 200 and "Alex · Tykätyt" in v.text, "esiasetus vastaa 200 ja kertoo lähtöpisteen")
tarkista(asiakas.head("/esiasetus/alex/tykatyt").status_code == 200, "HEAD hyväksytään")
tarkista(asiakas.get("/esiasetus/alex/olematon").status_code == 404, "tuntematon lähtöpiste -> 404")
tarkista(asiakas.get("/esiasetus/kukaan/jazz").status_code == 404, "tuntematon profiili -> 404")
tarkista(asiakas.get("/esiasetus/ALEX/Jazz").status_code == 200, "kirjainkoko ei haittaa")
tarkista(asiakas.get("/preset/sam/pop").status_code == 200, "/preset/... toimii kuten /esiasetus/...")
tarkista(asiakas.head("/preset/sam/pop").status_code == 200, "/preset HEAD hyväksytään")
import time as _t
_t.sleep(1.0)
tarkista(kutsut == [("sam", "Pop")], "nopeasti peräkkäin: vain viimeisin esiasetus käynnistyi (Sam · Pop)")
print(f"\n{ok} tarkistusta OK")
