"""Cratedigger (Koti-DJ) -taustapalvelu (FastAPI).

Käynnistys:  .venv\\Scripts\\python -m app.palvelin   (portit: ks. app/palvelin.py)
"""

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from . import asetukset as asetukset_mod
from . import profiilit as profiilit_mod
from .asetukset import JUURI
from .dj import DJ, ODOTUSKOODIT, TYKATYT, YLLATA, EiOikeutta, Ristiriita, tarkista_suosikkioikeus
from .esiasetukset import OLETUSVASTAUS, VASTAUKSET, Esiasetusvahti, hiljainen_wav, osoiteavain
from .ma_client import KoodattuVirhe, MAClient, MAVirhe
from .tietokanta import Tietokanta, normalisoi

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# Jonovahti kyselee Music Assistantia 4 s välein. httpx:n rivi jokaisesta pyynnöstä hukuttaisi
# lokiin olennaiset rivit (poistot, estot), joten siitä kirjataan vain varoitukset ja virheet.
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("koti-dj")

STATIC = JUURI / "static"


class Tila:
    asetukset: asetukset_mod.Asetukset
    ma: MAClient
    dj: DJ
    tk: Tietokanta
    profiilit: list[profiilit_mod.Profiili]
    suora_portti: tuple[bool, int | None] = (False, None)  # (tiedossa, isännän portti)
    versio: str | None = None  # asetussivun alalaitaan


tila = Tila()


@asynccontextmanager
async def elinkaari(app: FastAPI):
    tila.asetukset = asetukset_mod.lataa()
    asetukset_mod.siirra_vanha_tietokanta(tila.asetukset)
    tila.tk = Tietokanta(tila.asetukset.tietokanta)
    _tuo_profiilit_kerran()
    tila.profiilit = tila.tk.profiilit()
    ma_url = tila.asetukset.ma_url or await asetukset_mod.etsi_music_assistant()
    if not ma_url:
        ma_url = asetukset_mod.MA_EHDOKKAAT[-1]
        log.error("Music Assistantia ei löytynyt automaattisesti. Aseta osoite asetukseen ma_url. "
                  "Yritetään osoitetta %s.", ma_url)
    # Suosikin lisäys musiikkipalveluun: MA-asiakas tarkistaa profiilin asetuksen itse (2. kerros).
    tila.ma = MAClient(ma_url, tila.asetukset.ma_token, suosikkioikeus=tila.tk.salliiko_suosikit)
    # Soitin: asetussivulla valittu (tietokannassa) menee sovelluksen ma_player-asetuksen edelle.
    tila.dj = DJ(tila.ma, tila.tk.tila("soitin") or tila.asetukset.ma_player, tila.tk)
    _paivita_estosanat()
    tiedot = await asetukset_mod.sovelluksen_tiedot(tila.asetukset)
    tila.suora_portti, tila.versio = (tiedot.tiedossa, tiedot.suora_portti), tiedot.versio
    tiedossa, portti = tila.suora_portti
    log.info("Suora portti (ilman kirjautumista): %s",
             "tila ei tiedossa" if not tiedossa else f"isännän portti {portti}" if portti else "pois päältä")
    try:
        await tila.dj.player_id()
    except MAVirhe as e:
        if e.koodi in ODOTUSKOODIT:
            log.info("Odotetaan asetusta: %s", e)
        else:
            log.error("Soitinta ei saatu selville käynnistyksessä: %s", e)
    tila.dj.kaynnista_vahti()
    yield
    await tila.dj.pysayta_vahti()
    await tila.ma.sulje()
    tila.tk.sulje()


app = FastAPI(title="Cratedigger", lifespan=elinkaari)


@app.middleware("http")
async def ingress_vahti(request: Request, seuraava):
    """Sivupalkin portti (ingress) hyväksyy pyynnöt vain Supervisorilta: Home Assistant on silloin
    jo tarkistanut kirjautumisen. Muualta tuleva pyyntö samaan porttiin hylätään."""
    palvelin = request.scope.get("server") or (None, None)
    if palvelin[1] == asetukset_mod.INGRESS_PORTTI and (request.client is None
                                                         or request.client.host != asetukset_mod.INGRESS_IP):
        return PlainTextResponse("Forbidden", status_code=403)
    return await seuraava(request)


def _tuo_profiilit_kerran() -> None:
    """profiilit.yaml on tuontimuoto: tuodaan vain, jos tietokannassa ei ole profiileja."""
    tiedosto = tila.asetukset.profiilitiedosto
    if tila.tk.on_profiileja():
        return
    if not tiedosto.is_file():
        log.info("Profiileja ei ole: käyttöliittymä näyttää ohjatun aloituksen. (Vaihtoehtoisesti "
                 "tiedosto %s tuodaan käynnistyksessä, malli: profiilit.example.yaml.)", tiedosto)
        return
    _tuo_profiilit(tiedosto)


def _tuo_profiilit(tiedosto) -> int:
    profiilit = profiilit_mod.lataa(tiedosto)
    tila.tk.tallenna_profiilit(profiilit)
    if profiilit_mod.lataa_estosanat(tiedosto) is not None:
        log.info("%s: estosanat-lista ohitetaan. Versiosta 3.0.0 estosanat ovat sovelluksen asetuksissa "
                 "(block_holiday_music, blocked_words).", tiedosto.name)
    log.info("Tuotiin %d profiilia tiedostosta %s tietokantaan", len(profiilit), tiedosto.name)
    return len(profiilit)


def _paivita_estosanat() -> None:
    """Blocked words: Holiday music -valmislista (block_holiday_music, oletus pois) ja omat sanat
    (blocked_words). Koskee kaikkia profiileja; itse toivotut kappaleet saavat soida."""
    a = tila.asetukset
    tila.dj.estosanat = profiilit_mod.estosanat(a.block_holiday_music, a.blocked_words)
    log.info("Blocked words: %d sanaa (Holiday music %s, omia %d)", len(tila.dj.estosanat),
             "päällä" if a.block_holiday_music else "pois", len(a.blocked_words))


# 3.3.1: tilanteet, jotka käyttäjä voi itse ratkaista (tykkää ensin, valitse soitin, anna token).
# Ne eivät ole palvelinvirheitä: HTTP 409 ja tietorivi lokiin.
KAYTTAJAN_TILANTEET = {"liked_empty", "surprise_disabled", "surprise_no_favorites", "surprise_no_new_artists",
                       "surprise_not_supported", "random_no_startpoints", "seeds_not_found", *ODOTUSKOODIT}


def _virhe(e: MAVirhe) -> HTTPException:
    if e.koodi in KAYTTAJAN_TILANTEET:
        log.info("%s", e)
        return HTTPException(status_code=409, detail=e.detail())
    log.error("%s", e)
    return HTTPException(status_code=502, detail=e.detail())


def virhe(status: int, koodi: str, viesti: str, **arvot) -> HTTPException:
    """Käyttäjälle näkyvä virhe (3.3.0): käyttöliittymä kääntää koodin, viesti on suomenkielinen
    varateksti. Arvot (esim. nimi) täydennetään käännökseen."""
    return HTTPException(status, detail={"koodi": koodi, "viesti": viesti, "arvot": arvot})


def _koodattu(status: int, e: KoodattuVirhe) -> HTTPException:
    return HTTPException(status, detail=e.detail())


# ---------- sivu ----------

# 3.2.1: välimuisti. Ilman Cache-Control-otsaketta selain arvioi itse, kauanko tiedosto kelpaa, ja
# puhelin saattoi päivityksen jälkeen näyttää vanhaa sivua. Siksi:
#   - index.html ja manifest: no-cache (selain tarkistaa aina, onko uudempi)
#   - static/app.js?v=<versio> ja static/style.css?v=<versio>: versio osoitteessa, saa säilyä
#   - muut staattiset tiedostot ilman versiota: no-cache (ETagin ansiosta tarkistus on kevyt)
EI_VALIMUISTIA = {"Cache-Control": "no-cache"}
VERSIO_MERKKI = "__VERSIO__"  # index.html: static/app.js?v=__VERSIO__


def _sivun_versio() -> str:
    """Versio tiedostojen osoitteisiin. Jos Supervisor ei kertonut versiota, käytetään tiedostojen
    muutosaikaa, joten osoite vaihtuu silti jokaisen päivityksen myötä."""
    if tila.versio:
        return tila.versio
    ajat = [int((STATIC / n).stat().st_mtime) for n in ("app.js", "style.css") if (STATIC / n).exists()]
    return str(max(ajat, default=0))


@app.get("/", include_in_schema=False)
async def etusivu():
    index = STATIC / "index.html"
    if index.exists():
        sivu = index.read_text(encoding="utf-8").replace(VERSIO_MERKKI, _sivun_versio())
        return HTMLResponse(sivu, headers=EI_VALIMUISTIA)
    return PlainTextResponse("Cratedigger: taustapalvelu toimii, mutta käyttöliittymä (static/) puuttuu.")


@app.get("/manifest.webmanifest", include_in_schema=False)
async def manifest():
    # Tarjoillaan juuresta, jotta aloitusnäytön kuvakkeen laajuus (scope) on koko sovellus.
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json",
                        headers=EI_VALIMUISTIA)


@app.middleware("http")
async def staattisten_valimuisti(request: Request, seuraava):
    vastaus = await seuraava(request)
    if request.url.path.startswith("/static/") and vastaus.status_code in (200, 304):
        if request.query_params.get("v"):
            vastaus.headers["Cache-Control"] = "public, max-age=86400"
        else:
            vastaus.headers["Cache-Control"] = "no-cache"
    return vastaus


if STATIC.exists():
    app.mount("/static", StaticFiles(directory=STATIC), name="static")


# ---------- kunto ja musiikkipalvelu (3.3.1) ----------

@app.get("/api/kunto")
async def kunto():
    """Onko Cratedigger käyttövalmis? ongelma: None, "token_missing", "token_invalid" tai
    "ma_unreachable". Käyttöliittymä näyttää ongelmasta ohjesivun (molemmilla kielillä)."""
    ongelma = None
    if tila.ma.token_puuttuu:
        ongelma = "token_missing"
    else:
        try:
            await tila.ma.kutsu("players/all", aikaraja=8)
        except MAVirhe as e:
            ongelma = e.koodi if e.koodi in ("token_invalid", "token_missing") else "ma_unreachable"
    return {"ongelma": ongelma, "home_assistant": tila.asetukset.lahde == "home-assistant", "ma_url": tila.ma.url}


@app.get("/api/palvelu")
async def palvelu():
    """Musiikkipalvelun nimi ja ominaisuudet (suosikkilappu, Yllätä minut)."""
    return await tila.dj.palvelu()


# ---------- profiilit ----------

def _yllatyksen_syy(p: profiilit_mod.Profiili, palvelu: dict) -> str | None:
    """Miksi Yllätä minut ei ole käytettävissä (3.3.1): "not_supported" (palvelu ei tarjoa
    samankaltaisia artisteja), "no_taste" (ei tykkäyksiä, suosikkiartisteja eikä lähdesoittolistaa)
    tai None (käytettävissä)."""
    if palvelu.get("samankaltaiset") is False:
        return "not_supported"
    if not (tila.tk.on_tykattyja(p.id) or p.discovery_source_playlist):
        return "no_taste"
    return None


@app.get("/api/profiilit")
async def profiilit():
    palvelu = await tila.dj.palvelu()
    return [
        {
            "id": p.id,
            "nimi": p.nimi,
            "kuvaus": p.kuvaus,
            # Näytetäänkö "Lisää myös suosikkeihin" (profiiliasetus allow_provider_favorites).
            # Taustapalvelu tarkistaa oikeuden joka tapauksessa itse.
            "tidal_suosikit": p.allow_provider_favorites and palvelu["suosikit"],
            "lahtopisteet": [
                {"nimi": l.nimi, "satunnainen": l.satunnainen, "kaytettavissa": l.kaytettavissa,
                 # 3.2.0: siemenet tiilen alle
                 "siemenet": ", ".join(s.nimi for s in l.siemenet)}
                for l in p.lahtopisteet
                if l.nimi != TYKATYT and not (p.discovery and l.nimi == YLLATA)
            ] + [
                # Yllätä minut (profiiliasetus discovery): uutta musiikkia lähellä profiilin makua.
                {"nimi": YLLATA, "satunnainen": True, "yllatys": True,
                 "kaytettavissa": _yllatyksen_syy(p, palvelu) is None, "syy": _yllatyksen_syy(p, palvelu)}
                for _ in [1] if p.discovery
            ] + [
                # Automaattinen lähtöpiste: harmaana, kunnes profiililla on tykkäys tai suosikkiartisti.
                {"nimi": TYKATYT, "satunnainen": False, "tykatyt": True,
                 "kaytettavissa": tila.tk.on_tykattyja(p.id)},
            ],
        }
        for p in tila.profiilit
    ]


@app.post("/api/profiilit/lataa")
async def lataa_profiilit():
    try:
        # Versio 3.0.0: tuo profiilit.yaml uudelleen tietokantaan (korvaa profiilit ja
        # lähtöpisteet; tykkäykset, estot ja historia säilyvät).
        _tuo_profiilit(tila.asetukset.profiilitiedosto)
        tila.profiilit = tila.tk.profiilit()
        _paivita_estosanat()
    except Exception as e:  # virheellinen YAML ei saa kaataa palvelua
        raise virhe(400, "profiles_yaml_invalid", f"profiilit.yaml ei kelpaa: {e}", virhe=str(e))
    return {"profiileja": len(tila.profiilit)}


# ---------- käynnistys ----------

_yllatys_lukko = asyncio.Lock()


class Kaynnistys(BaseModel):
    profiili: str
    lahtopiste: str


@app.post("/api/kaynnista")
async def kaynnista(pyynto: Kaynnistys):
    return await _kaynnista_lahtopiste(pyynto.profiili, pyynto.lahtopiste)


async def _kaynnista_lahtopiste(profiili_id: str, nimi: str) -> dict:
    """Yhteinen käynnistys käyttöliittymälle ja esiasetuksille. Virheet HTTPExceptionina."""
    pyynto = Kaynnistys(profiili=profiili_id, lahtopiste=nimi)
    profiili = next((p for p in tila.profiilit if p.id == pyynto.profiili), None)
    if not profiili:
        raise virhe(404, "unknown_profile", f"Tuntematon profiili: {pyynto.profiili}", profiili=pyynto.profiili)
    if pyynto.lahtopiste == YLLATA and profiili.discovery:
        # Kokoaminen kestää noin puoli minuuttia; toinen painallus (esim. toiselta puhelimelta)
        # ei käynnistä uutta kokoamista päällekkäin.
        if (await tila.dj.palvelu()).get("samankaltaiset") is False:
            raise virhe(409, "surprise_not_supported", "Yllätä minut: musiikkipalvelu ei tarjoa samankaltaisia artisteja.")
        if _yllatys_lukko.locked():
            raise virhe(409, "surprise_in_progress", "Yllätystä kootaan jo, odota hetki.")
        async with _yllatys_lukko:
            try:
                tulos = await tila.dj.kaynnista_yllatys(profiili)
            except MAVirhe as e:
                raise _virhe(e)
        return {"profiili": tulos.profiili, "lahtopiste": tulos.lahtopiste,
                "loydetyt": tulos.loydetyt, "puuttuvat": []}
    if pyynto.lahtopiste == TYKATYT:
        if not tila.tk.on_tykattyja(profiili.id):
            raise virhe(409, "liked_empty", "Tykätyt: tykkää ensin jostain kappaleesta tai lisää suosikkiartisti.")
        try:
            tulos = await tila.dj.kaynnista_tykatyt(profiili)
        except MAVirhe as e:
            raise _virhe(e)
        return {"profiili": tulos.profiili, "lahtopiste": tulos.lahtopiste,
                "loydetyt": tulos.loydetyt, "puuttuvat": []}
    lahtopiste = profiili.lahtopiste(pyynto.lahtopiste)
    if not lahtopiste:
        raise virhe(404, "unknown_startpoint", f"Tuntematon lähtöpiste: {pyynto.lahtopiste}",
                    nimi=pyynto.lahtopiste)
    if not lahtopiste.kaytettavissa:
        raise virhe(409, "startpoint_no_seeds", f"Lähtöpisteellä '{lahtopiste.nimi}' ei ole vielä siemeniä.",
                    nimi=lahtopiste.nimi)
    try:
        tulos = await tila.dj.kaynnista(profiili, lahtopiste)
    except MAVirhe as e:
        raise _virhe(e)
    return {
        "profiili": tulos.profiili,
        "lahtopiste": tulos.lahtopiste,
        "loydetyt": tulos.loydetyt,
        "puuttuvat": tulos.puuttuvat,
    }


# ---------- esiasetukset (versio 2.5.0) ----------

_esiasetusvahti = Esiasetusvahti()


# 3.3.1: automaattisten lähtöpisteiden englanninkieliset rinnakkaisosoitteet ja nimet. Suomenkieliset
# osoitteet (yllata-minut, tykatyt) pysyvät ennallaan, jotta tallennetut esiasetukset toimivat.
ENGLANNIKSI = {YLLATA: ("surprise-me", "Surprise me"), TYKATYT: ("liked", "Liked")}
VARATUT_NIMET = {n.casefold() for n in (YLLATA, TYKATYT, *(e[1] for e in ENGLANNIKSI.values()))}
VARATUT_AVAIMET = {osoiteavain(YLLATA), osoiteavain(TYKATYT), *(e[0] for e in ENGLANNIKSI.values())}


def _englanniksi(nimi: str) -> tuple[str, str]:
    """(osoitteen osa, nimi) englanninkieliselle /preset-osoitteelle."""
    return ENGLANNIKSI.get(nimi, (osoiteavain(nimi), nimi))


def _lahtopisteiden_nimet(p: profiilit_mod.Profiili) -> list[str]:
    """Kaikki profiilin lähtöpisteet kuten käyttöliittymässä, myös Yllätä minut ja Tykätyt."""
    nimet = [l.nimi for l in p.lahtopisteet
             if l.nimi != TYKATYT and not (p.discovery and l.nimi == YLLATA)]
    if p.discovery:
        nimet.append(YLLATA)
    return nimet + [TYKATYT]


def _esiasetusvastaus() -> str:
    tiedosto = tila.asetukset.profiilitiedosto.parent / "esiasetus-vastaus.txt"
    try:
        arvo = tiedosto.read_text(encoding="utf-8").strip().lower()
    except OSError:
        return OLETUSVASTAUS
    return arvo if arvo in VASTAUKSET else OLETUSVASTAUS


@app.get("/esiasetus", response_class=PlainTextResponse)
@app.get("/preset", response_class=PlainTextResponse)
async def esiasetusosoitteet(request: Request):
    """Lista osoitteista, jotka voi tallentaa WiiM Homen Open Network Streamiin.
    /esiasetus listaa suomenkieliset osoitteet, /preset englanninkieliset (sama toiminta)."""
    pohja = str(request.base_url).rstrip("/")
    if request.url.path.rstrip("/").endswith("/preset"):
        rivit = [f"{pohja}/preset/{p.id}/{_englanniksi(n)[0]}   {p.nimi} · {_englanniksi(n)[1]}"
                 for p in tila.profiilit for n in _lahtopisteiden_nimet(p)]
    else:
        rivit = [f"{pohja}/esiasetus/{p.id}/{osoiteavain(n)}   {p.nimi} · {n}"
                 for p in tila.profiilit for n in _lahtopisteiden_nimet(p)]
    return "\n".join(rivit) + "\n"


@app.api_route("/esiasetus/{profiili_id}/{avain}", methods=["GET", "HEAD"])
@app.api_route("/preset/{profiili_id}/{avain}", methods=["GET", "HEAD"])
async def esiasetus(profiili_id: str, avain: str):
    profiili = next((p for p in tila.profiilit if p.id == profiili_id.lower()), None)
    nimi = next((n for n in _lahtopisteiden_nimet(profiili)
                 if avain.lower() in (osoiteavain(n), _englanniksi(n)[0])), None) if profiili else None
    if not nimi:
        log.warning("Esiasetus: tuntematon osoite /esiasetus/%s/%s", profiili_id, avain)
        raise HTTPException(404, "Tuntematon esiasetus. Osoitteet: /esiasetus")

    async def kaynnista() -> None:
        await _kaynnista_lahtopiste(profiili.id, nimi)

    kuvaus = f"{profiili.nimi} · {nimi}"
    _esiasetusvahti.vastaanota(f"{profiili.id}/{osoiteavain(nimi)}", kaynnista, kuvaus)
    vastaus = _esiasetusvastaus()
    if vastaus == "404":
        return Response(status_code=404)
    if vastaus == "aani":
        return Response(content=hiljainen_wav(), media_type="audio/wav")
    return PlainTextResponse(f"Koti-DJ käynnistää: {kuvaus}\n")


# ---------- toiveet (versio 1.1) ----------

def _profiili(profiili_id: str) -> profiilit_mod.Profiili:
    profiili = next((p for p in tila.profiilit if p.id == profiili_id), None)
    if not profiili:
        raise virhe(404, "unknown_profile", f"Tuntematon profiili: {profiili_id}", profiili=profiili_id)
    return profiili


@app.get("/api/haku")
async def haku(q: str, profiili: str):
    # Versiossa 1.1 profiili ei vielä vaikuta tuloksiin, mutta se tarkistetaan ja kulkee mukana.
    _profiili(profiili)
    q = q.strip()
    if not q:
        return {"kappaleet": []}
    try:
        return {"kappaleet": await tila.dj.hae_kappaleet(q)}
    except MAVirhe as e:
        raise _virhe(e)


class Toive(BaseModel):
    profiili: str
    uri: str
    kappale: str
    # 3.2.0: "samankaltainen" (toive seuraavaksi, sitten radio siitä) tai "kanava" (toive
    # seuraavaksi, sitten nykyinen jono jatkuu). Vastauksen tapa "heti", jos mikään ei soinut DJ:n kautta.
    tapa: str = Field(pattern="^(samankaltainen|kanava)$")

    @field_validator("tapa", mode="before")
    @classmethod
    def _vanha_tapa(cls, arvo):
        # 3.2.1: välimuistissa oleva vanha sivu (ennen 3.2.0) lähettää vanhoja tapoja.
        uusi = VANHAT_TOIVETAVAT.get(arvo)
        if uusi:
            log.info("Vanha toivetapa %r käsitellään tapana %r (selaimessa vanha sivu)", arvo, uusi)
            return uusi
        return arvo


# Ennen 3.2.0: "seuraava" = toive seuraavaksi ja jono jatkuu, "radio" = radio toiveesta.
VANHAT_TOIVETAVAT = {"seuraava": "kanava", "radio": "samankaltainen"}


@app.post("/api/toive")
async def toive(pyynto: Toive):
    profiili = _profiili(pyynto.profiili)
    try:
        tulos = await tila.dj.toive(profiili, pyynto.uri, pyynto.kappale, pyynto.tapa)
    except MAVirhe as e:
        raise _virhe(e)
    return {**tulos, "kappale": pyynto.kappale}


# ---------- Nyt soi ja ohjaus ----------

@app.get("/api/nyt")
async def nyt():
    try:
        return await tila.dj.nyt_soi()
    except MAVirhe as e:
        raise _virhe(e)


@app.post("/api/ohjaus/{toiminto}")
async def ohjaus(toiminto: str):
    try:
        # Ei ohjata toistoa, jota DJ ei hallitse (esim. Tidal-sovelluksesta lähetetty musiikki).
        if (await tila.dj.nyt_soi()).get("kaytto") == "muu":
            raise virhe(409, "player_in_other_use", "Soitin on muussa käytössä, joten DJ ei ohjaa sitä.")
        await tila.dj.ohjaa(toiminto)
    except MAVirhe as e:
        raise _virhe(e)
    return {"ok": True}


# ---------- 👍 ja 💩 (versio 2.0.0) ----------

class Arvio(BaseModel):
    profiili: str
    uri: str | None = None  # kappale, joka näkyi ruudulla; estää väärän kappaleen arvion
    tidal: bool = False     # "Lisää myös suosikkeihin" (allow_provider_favorites)


@app.post("/api/tykkaa")
async def tykkaa(pyynto: Arvio):
    _profiili(pyynto.profiili)
    tidal = pyynto.tidal and (await tila.dj.palvelu())["suosikit"]
    try:
        return await tila.dj.tykkaa_nyt(pyynto.profiili, pyynto.uri, tidal=tidal)
    except EiOikeutta as e:
        raise _koodattu(403, e)
    except Ristiriita as e:
        raise _koodattu(409, e)
    except MAVirhe as e:
        raise _virhe(e)


@app.post("/api/en-tykkaa")
async def en_tykkaa(pyynto: Arvio):
    profiili = _profiili(pyynto.profiili)
    try:
        tulos = await tila.dj.en_tykkaa_nyt(pyynto.profiili, pyynto.uri)
    except Ristiriita as e:
        raise _koodattu(409, e)
    except MAVirhe as e:
        raise _virhe(e)
    return {**tulos, "profiili_nimi": profiili.nimi}


class ArtistiestonPeruminen(BaseModel):
    profiili: str
    artistiavain: str


@app.post("/api/estot/artisti/peru")
async def peru_artistiesto(pyynto: ArtistiestonPeruminen):
    _profiili(pyynto.profiili)
    return {"peruttu": tila.dj.peru_artistiesto(pyynto.profiili, pyynto.artistiavain)}


# ---------- suosikkiartistit ja profiilin asetussivu (versio 2.2.0) ----------

@app.get("/api/haku/artistit")
async def haku_artistit(q: str, profiili: str):
    _profiili(profiili)
    q = q.strip()
    if not q:
        return {"artistit": []}
    try:
        artistit = await tila.dj.hae_artistit(q)
    except MAVirhe as e:
        raise _virhe(e)
    suosikit = {a["artistiavain"] for a in tila.tk.suosikkiartistit(profiili)}
    for a in artistit:
        a["suosikki"] = normalisoi(a["nimi"]) in suosikit
    return {"artistit": artistit}


class Suosikkiartisti(BaseModel):
    profiili: str
    nimi: str = Field(min_length=1)
    uri: str = Field(min_length=1)
    tidal: bool = False  # "Lisää myös suosikkeihin" (allow_provider_favorites)


@app.post("/api/suosikkiartistit")
async def lisaa_suosikkiartisti(pyynto: Suosikkiartisti):
    profiili = _profiili(pyynto.profiili)
    tidal = pyynto.tidal and (await tila.dj.palvelu())["suosikit"]
    palvelu_virhe = None
    try:
        tarkista_suosikkioikeus(tila.tk, profiili.id, tidal)
        # Musiikkipalveluun vain, jos profiilin asetus sallii ja käyttäjä valitsi; muuten vain DJ:n tietokantaan.
        # 3.3.1: DJ:n suosikkiartisti tallentuu aina; palvelun epäonnistuminen kerrotaan erikseen.
        if tidal:
            try:
                await tila.dj.lisaa_tidal_suosikiksi(profiili.id, pyynto.uri, f"artisti {pyynto.nimi}")
            except MAVirhe as e:
                tidal, palvelu_virhe = False, e.detail()
    except EiOikeutta as e:
        raise _koodattu(403, e)
    uusi = tila.tk.lisaa_suosikkiartisti(profiili.id, pyynto.nimi, pyynto.uri, tidal=tidal)
    log.info("[%s] suosikkiartisti %s: %s", profiili.id, "lisätty" if uusi else "oli jo", pyynto.nimi)
    return {"lisatty": uusi, "nimi": pyynto.nimi, "tidal": tidal, "palvelu_virhe": palvelu_virhe}


class ProfiilinKohde(BaseModel):
    profiili: str
    avain: str = Field(min_length=1)  # kappaleen avain tai artistiavain


@app.post("/api/suosikkiartistit/poista")
async def poista_suosikkiartisti(pyynto: ProfiilinKohde):
    _profiili(pyynto.profiili)
    # Vain DJ:n listalta. Tidal-suosikkia ei koskaan poisteta (tidal_pysyy kertoo käyttäjälle).
    tidalissa = tila.tk.suosikkiartisti_tidalissa(pyynto.profiili, pyynto.avain)
    return {"poistettu": tila.tk.poista_suosikkiartisti(pyynto.profiili, pyynto.avain), "tidal_pysyy": tidalissa}


@app.post("/api/tykkaykset/poista")
async def poista_tykkays(pyynto: ProfiilinKohde):
    _profiili(pyynto.profiili)
    tidalissa = tila.tk.tykkays_tidalissa(pyynto.profiili, pyynto.avain)
    tila.tk.peru_tykkays(pyynto.profiili, pyynto.avain)
    return {"poistettu": True, "tidal_pysyy": tidalissa}


@app.post("/api/estot/kappale/peru")
async def peru_kappale_esto(pyynto: ProfiilinKohde):
    _profiili(pyynto.profiili)
    ok = tila.tk.peru_kappale_esto(pyynto.profiili, pyynto.avain)
    if ok:
        log.info("[%s] kappaleen esto peruttu: %s", pyynto.profiili, pyynto.avain)
    return {"peruttu": ok}


@app.get("/api/profiili/{profiili_id}")
async def profiilin_tiedot(profiili_id: str):
    """Profiilin asetussivu: suosikkiartistit, tykätyt sekä estetyt kappaleet ja artistit."""
    profiili = _profiili(profiili_id)
    return {
        "id": profiili.id,
        "nimi": profiili.nimi,
        "suosikkiartistit": [{"avain": r["artistiavain"], "nimi": r["artisti"]}
                             for r in tila.tk.suosikkiartistit(profiili.id)],
        "tykkaykset": [{"avain": r["avain"], "kappale": r["kappale"], "artisti": r["artisti"]}
                       for r in tila.tk.tykkaykset(profiili.id)],
        "estetyt_kappaleet": [{"avain": r["avain"], "kappale": r["kappale"], "artisti": r["artisti"]}
                              for r in tila.tk.estetyt_kappaleet(profiili.id)],
        "estetyt_artistit": [{"avain": r["artistiavain"], "nimi": r["artisti"]}
                             for r in tila.tk.estetyt_artistit(profiili.id)],
    }


class Aanenvoimakkuus(BaseModel):
    taso: int = Field(ge=0, le=100)


@app.post("/api/aanenvoimakkuus")
async def aanenvoimakkuus(pyynto: Aanenvoimakkuus):
    try:
        await tila.dj.aseta_aanenvoimakkuus(pyynto.taso)
    except MAVirhe as e:
        raise _virhe(e)
    return {"ok": True}


@app.get("/api/kansikuva")
async def kansikuva(path: str = "", provider: str = "", url: str = ""):
    try:
        if url:
            # Vain Music Assistantin oma kuvaproxy kelpaa (ei avointa välityspalvelinta).
            if not url.startswith(tila.ma.url + "/imageproxy"):
                raise HTTPException(400, "Vain Music Assistantin kuvat kelpaavat.")
            data, tyyppi = await tila.ma.hae_kuva_osoitteesta(url)
        else:
            data, tyyppi = await tila.ma.hae_kuva(path, provider)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(404, f"Kuvaa ei saatu: {e}")
    return Response(content=data, media_type=tyyppi, headers={"Cache-Control": "max-age=86400"})


# ---------- asetussivu ja ohjattu aloitus (versio 3.1.0) ----------

NIMEN_PITUUS = 40


def _nimi(arvo: str, mika: str) -> str:
    kohde = "profile" if mika == "Profiili" else "startpoint"
    nimi = " ".join((arvo or "").split())
    if not nimi:
        raise virhe(400, f"{kohde}_name_missing", f"{mika}: nimi puuttuu.")
    if len(nimi) > NIMEN_PITUUS:
        raise virhe(400, f"{kohde}_name_too_long", f"{mika}: nimi on liian pitkä (enintään {NIMEN_PITUUS} merkkiä).",
                    max=NIMEN_PITUUS)
    return nimi


def _paivita_profiilit() -> None:
    tila.profiilit = tila.tk.profiilit()


def _profiilin_hallintatiedot(p: profiilit_mod.Profiili) -> dict:
    return {
        "id": p.id, "nimi": p.nimi, "kuvaus": p.kuvaus,
        "allow_provider_favorites": p.allow_provider_favorites,
        "discovery": p.discovery,
        "discovery_source_playlist": p.discovery_source_playlist or "",
        "lahtopisteet": [
            {"id": l.id, "nimi": l.nimi, "satunnainen": l.satunnainen,
             "siemenet": [{"tyyppi": s.tyyppi, "nimi": s.nimi, "uri": s.uri} for s in l.siemenet]}
            for l in p.lahtopisteet
        ],
    }


@app.get("/api/asetukset")
async def asetussivu():
    tiedossa, portti = tila.suora_portti
    return {
        "soitin": tila.dj.soittimen_nimi,
        "home_assistant": tila.asetukset.lahde == "home-assistant",
        "suora_portti": {"tiedossa": tiedossa, "portti": portti},
        "profiilit": [_profiilin_hallintatiedot(p) for p in tila.profiilit],
        # 3.2.0: asetussivun Musiikki-ryhmä (vain luku: muutetaan Home Assistantin asetuksista)
        "estosanat": {"holiday_music": tila.asetukset.block_holiday_music,
                      "omat": list(tila.asetukset.blocked_words),
                      "holiday_music_sanat": list(profiilit_mod.HOLIDAY_MUSIC)},
        "versio": tila.versio,
        "esiasetuksia": sum(len(_lahtopisteiden_nimet(p)) for p in tila.profiilit),
    }


@app.get("/api/soittimet")
async def soittimet():
    try:
        return {"soittimet": await tila.dj.soittimet(), "valittu": tila.dj.soittimen_nimi}
    except MAVirhe as e:
        raise _virhe(e)


class Soitinvalinta(BaseModel):
    nimi: str = Field(min_length=1)


@app.post("/api/asetukset/soitin")
async def valitse_soitin(pyynto: Soitinvalinta):
    try:
        nimet = await tila.dj.soittimet()
    except MAVirhe as e:
        raise _virhe(e)
    if pyynto.nimi not in nimet:
        raise virhe(400, "player_not_found", f"Soitinta '{pyynto.nimi}' ei ole Music Assistantissa.", nimi=pyynto.nimi)
    tila.tk.aseta_tila("soitin", pyynto.nimi)
    tila.dj.vaihda_soitin(pyynto.nimi)
    return {"soitin": pyynto.nimi}


@app.get("/api/haku/soittolistat")
async def haku_soittolistat(q: str):
    q = q.strip()
    if not q:
        return {"soittolistat": []}
    try:
        return {"soittolistat": await tila.dj.hae_soittolistat(q)}
    except MAVirhe as e:
        raise _virhe(e)


@app.get("/api/haku/siemenartistit")
async def haku_siemenartistit(q: str):
    """Artistihaku lähtöpisteen siemeniksi (ei sidottu profiiliin, toimii myös ohjatussa aloituksessa)."""
    q = q.strip()
    if not q:
        return {"artistit": []}
    try:
        return {"artistit": await tila.dj.hae_artistit(q)}
    except MAVirhe as e:
        raise _virhe(e)


class UusiProfiili(BaseModel):
    nimi: str
    kuvaus: str = ""


class ProfiilinAsetukset(BaseModel):
    nimi: str
    kuvaus: str = ""
    allow_provider_favorites: bool = False
    discovery: bool = True
    discovery_source_playlist: str = ""


@app.post("/api/hallinta/profiilit")
async def luo_profiili(pyynto: UusiProfiili):
    nimi = _nimi(pyynto.nimi, "Profiili")
    if any(p.nimi.casefold() == nimi.casefold() for p in tila.profiilit):
        raise virhe(409, "profile_exists", f"Profiili '{nimi}' on jo olemassa.", nimi=nimi)
    # Tunniste näkyy esiasetusosoitteissa, eikä se muutu, vaikka profiili nimettäisiin uudelleen.
    pohja = osoiteavain(nimi) or "profiili"
    kaytetyt = {p.id for p in tila.profiilit}
    id_ = next(t for t in [pohja] + [f"{pohja}-{i}" for i in range(2, 1000)] if t not in kaytetyt)
    tila.tk.luo_profiili(id_, nimi, " ".join(pyynto.kuvaus.split()))
    _paivita_profiilit()
    log.info("Profiili luotu: %s (%s)", nimi, id_)
    return _profiilin_hallintatiedot(next(p for p in tila.profiilit if p.id == id_))


@app.put("/api/hallinta/profiilit/{profiili_id}")
async def muokkaa_profiilia(profiili_id: str, pyynto: ProfiilinAsetukset):
    _profiili(profiili_id)
    nimi = _nimi(pyynto.nimi, "Profiili")
    if any(p.nimi.casefold() == nimi.casefold() and p.id != profiili_id for p in tila.profiilit):
        raise virhe(409, "profile_exists", f"Profiili '{nimi}' on jo olemassa.", nimi=nimi)
    tila.tk.paivita_profiili(profiili_id, nimi, " ".join(pyynto.kuvaus.split()),
                             pyynto.allow_provider_favorites, pyynto.discovery,
                             pyynto.discovery_source_playlist.strip() or None)
    _paivita_profiilit()
    log.info("Profiilin asetukset tallennettu: %s", profiili_id)
    return _profiilin_hallintatiedot(_profiili(profiili_id))


@app.delete("/api/hallinta/profiilit/{profiili_id}")
async def poista_profiili(profiili_id: str):
    profiili = _profiili(profiili_id)
    tila.tk.poista_profiili(profiili_id)
    _paivita_profiilit()
    log.info("Profiili poistettu kaikkine tietoineen: %s (%s)", profiili.nimi, profiili_id)
    return {"poistettu": profiili_id}


class SiemenPyynto(BaseModel):
    tyyppi: str = Field(pattern="^(artisti|soittolista)$")
    nimi: str = Field(min_length=1)
    uri: str = Field(min_length=1)


class LahtopistePyynto(BaseModel):
    nimi: str
    siemenet: list[SiemenPyynto] = Field(default_factory=list, max_length=20)


def _tarkista_lahtopiste(profiili: profiilit_mod.Profiili, pyynto: LahtopistePyynto,
                         lahtopiste_id: int | None) -> tuple[str, list[profiilit_mod.Siemen]]:
    nimi = _nimi(pyynto.nimi, "Lähtöpiste")
    if nimi.casefold() in VARATUT_NIMET or osoiteavain(nimi) in VARATUT_AVAIMET:
        raise virhe(400, "startpoint_reserved", f"'{nimi}' on automaattinen lähtöpiste. Valitse toinen nimi.", nimi=nimi)
    if any(l.nimi.casefold() == nimi.casefold() and l.id != lahtopiste_id for l in profiili.lahtopisteet):
        raise virhe(409, "startpoint_exists", f"Lähtöpiste '{nimi}' on jo olemassa.", nimi=nimi)
    siemenet = list(dict.fromkeys(profiilit_mod.Siemen(s.tyyppi, s.nimi.strip(), s.uri.strip())
                                  for s in pyynto.siemenet))
    return nimi, siemenet


@app.post("/api/hallinta/profiilit/{profiili_id}/lahtopisteet")
async def lisaa_lahtopiste(profiili_id: str, pyynto: LahtopistePyynto):
    profiili = _profiili(profiili_id)
    nimi, siemenet = _tarkista_lahtopiste(profiili, pyynto, None)
    lid = tila.tk.tallenna_lahtopiste(profiili_id, nimi, siemenet)
    _paivita_profiilit()
    log.info("[%s] lähtöpiste lisätty: %s (%d siementä)", profiili_id, nimi, len(siemenet))
    return {"id": lid, "nimi": nimi}


@app.put("/api/hallinta/profiilit/{profiili_id}/lahtopisteet/{lahtopiste_id}")
async def muokkaa_lahtopistetta(profiili_id: str, lahtopiste_id: int, pyynto: LahtopistePyynto):
    profiili = _profiili(profiili_id)
    nimi, siemenet = _tarkista_lahtopiste(profiili, pyynto, lahtopiste_id)
    try:
        tila.tk.tallenna_lahtopiste(profiili_id, nimi, siemenet, lahtopiste_id)
    except LookupError:
        raise virhe(404, "unknown_startpoint", "Tuntematon lähtöpiste.", nimi="")
    _paivita_profiilit()
    log.info("[%s] lähtöpiste tallennettu: %s (%d siementä)", profiili_id, nimi, len(siemenet))
    return {"id": lahtopiste_id, "nimi": nimi}


@app.delete("/api/hallinta/profiilit/{profiili_id}/lahtopisteet/{lahtopiste_id}")
async def poista_lahtopiste(profiili_id: str, lahtopiste_id: int):
    _profiili(profiili_id)
    if not tila.tk.poista_lahtopiste(profiili_id, lahtopiste_id):
        raise virhe(404, "unknown_startpoint", "Tuntematon lähtöpiste.", nimi="")
    _paivita_profiilit()
    log.info("[%s] lähtöpiste poistettu: %s", profiili_id, lahtopiste_id)
    return {"poistettu": lahtopiste_id}


@app.get("/api/esiasetukset")
async def esiasetuspolut():
    """Esiasetusosoitteiden polut asetussivulle. Selain lisää eteen Home Assistantin osoitteen ja
    suoran portin (sivupalkin kautta avattuna pyynnön oma osoite ei kelpaa WiiMille)."""
    return {
        "suora_portti": tila.suora_portti[1],
        # polku: /esiasetus/... (ennallaan), polku_en: /preset/... (3.3.1). nimi: lähtöpisteen nimi
        # tunnisteena; käyttöliittymä kääntää automaattiset nimet.
        "esiasetukset": [{"polku": f"{p.id}/{osoiteavain(n)}", "polku_en": f"{p.id}/{_englanniksi(n)[0]}",
                          "kuvaus": f"{p.nimi} · {n}", "profiili": p.nimi, "nimi": n}
                         for p in tila.profiilit for n in _lahtopisteiden_nimet(p)],
    }
