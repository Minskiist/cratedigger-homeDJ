"""Asetukset kahdesta lähteestä.

1. Home Assistant -sovelluksena: Supervisor kirjoittaa asetussivun arvot tiedostoon
   /data/options.json (ma_url, ma_token, ma_player, block_holiday_music, blocked_words). Sovelluksen oma
   asetushakemisto /config (app_config) näkyy isännällä, SSH:ssa ja Studio Code Serverissä
   polussa /app_configs/<repo>_cratedigger/ (vanhemmissa Home Assistant -versioissa
   /addon_configs/). Sieltä luetaan profiilit.yaml tuontia varten ja migrate/-kansio
   vanhan Koti-DJ:n tietokannan siirtoa varten.

2. Kehityksessä: omat tiedot kansiossa oma/ (ei julkaista): oma/.env, oma/profiilit.yaml ja
   tietokanta oma/data/. Ympäristömuuttujat menevät .env-tiedoston edelle. Kansion voi vaihtaa
   muuttujalla KOTIDJ_DEV_DIR.

Polut voi ohittaa ympäristömuuttujilla KOTIDJ_OPTIONS, KOTIDJ_CONFIG_DIR ja KOTIDJ_DATA_DIR
(käytetään testauksessa).

Music Assistantin osoite on valinnainen Home Assistantissa: ilman sitä etsi_music_assistant()
kokeilee Home Assistantin sisäverkon osoitteita ja tunnistaa Music Assistantin sen
/info-vastauksesta (server_id). Tunniste (token) on aina pakollinen.
"""

import json
import logging
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import httpx

log = logging.getLogger("koti-dj.asetukset")

JUURI = Path(__file__).resolve().parent.parent
OMA = Path(os.environ.get("KOTIDJ_DEV_DIR", JUURI / "oma"))  # kehityksen omat tiedot (ei julkaista)
TIETOKANTA = "cratedigger.sqlite3"
VANHA_TIETOKANTA = "koti-dj.sqlite3"  # Koti-DJ 2.x

# Music Assistant -sovellus Home Assistantin sisäverkossa. Supervisor rekisteröi jokaisen
# sovelluksen nimellä <repo>-<slug> (virallinen Music Assistant -repo = d5369777). Music Assistant
# käyttää isännän verkkoa, joten myös isännän sisäverkon osoite 172.30.32.1 kelpaa.
MA_EHDOKKAAT = (
    "http://d5369777-music-assistant:8095",
    "http://d5369777-music-assistant-beta:8095",
    "http://172.30.32.1:8095",
)


def _lue_env(polku: Path) -> dict[str, str]:
    arvot: dict[str, str] = {}
    if polku.exists():
        for rivi in polku.read_text(encoding="utf-8").splitlines():
            rivi = rivi.strip()
            if rivi and not rivi.startswith("#") and "=" in rivi:
                k, v = rivi.split("=", 1)
                arvot[k.strip()] = v.strip().strip('"').strip("'")
    return arvot


def _totuus(arvo) -> bool:
    return arvo is True or str(arvo).strip().lower() in ("1", "true", "yes", "on", "kylla", "kyllä")


def _sanat(arvo) -> tuple[str, ...]:
    """Estosanat listasta tai pilkuilla erotetusta tekstistä: pienet kirjaimet, tyhjät pois."""
    osat = arvo if isinstance(arvo, list) else str(arvo or "").split(",")
    return tuple(dict.fromkeys(str(s).casefold().strip() for s in osat if str(s).strip()))


@dataclass(frozen=True)
class Asetukset:
    ma_url: str          # tyhjä = etsitään automaattisesti (vain Home Assistantissa)
    ma_token: str
    ma_player: str       # tyhjä = ainoa soitin, jos Music Assistantissa on vain yksi
    block_holiday_music: bool    # Blocked words: valmis Holiday music -lista (oletus pois)
    blocked_words: tuple[str, ...]  # Blocked words: omat sanat (oletus tyhjä)
    profiilitiedosto: Path  # tuontimuoto: luetaan, jos tietokannassa ei ole profiileja
    lahde: str  # "home-assistant" tai ".env", lokia varten
    tietokanta: Path
    siirtokansio: Path | None = None  # vanhan Koti-DJ:n tietokanta siirtoa varten


def _tietokanta(hakemisto: Path) -> Path:
    """Tietokannan polku. Vanha Koti-DJ-niminen tiedosto samassa kansiossa nimetään uudelleen."""
    uusi, vanha = hakemisto / TIETOKANTA, hakemisto / VANHA_TIETOKANTA
    if not uusi.exists() and vanha.exists():
        for paate in ("", "-wal", "-shm"):
            if Path(f"{vanha}{paate}").exists():
                os.replace(f"{vanha}{paate}", f"{uusi}{paate}")
        log.info("Tietokanta nimettiin uudelleen: %s -> %s", vanha.name, uusi.name)
    return uusi


def siirra_vanha_tietokanta(asetukset: Asetukset) -> bool:
    """Koti-DJ -> Cratedigger: jos tietokantaa ei vielä ole ja siirtokansiossa on vanha
    koti-dj.sqlite3 tai (3.3.1) toisen Cratedigger-asennuksen cratedigger.sqlite3, se kopioidaan
    (SQLite backup, mukaan myös -wal-tiedoston muutokset). Lähde nimetään tämän jälkeen
    .siirretty-päätteiseksi, jotta siirto tehdään vain kerran."""
    kansio = asetukset.siirtokansio
    lahde = next((kansio / n for n in (TIETOKANTA, VANHA_TIETOKANTA) if (kansio / n).is_file()),
                 None) if kansio else None
    if not lahde or asetukset.tietokanta.exists():
        return False
    asetukset.tietokanta.parent.mkdir(parents=True, exist_ok=True)
    vanha, uusi = sqlite3.connect(lahde), sqlite3.connect(asetukset.tietokanta)
    try:
        vanha.backup(uusi)
    finally:  # yhteydet kiinni ennen uudelleennimeämistä (Windows lukitsee avoimet tiedostot)
        vanha.close()
        uusi.close()
    for paate in ("", "-wal", "-shm"):
        if Path(f"{lahde}{paate}").exists():
            os.replace(f"{lahde}{paate}", f"{lahde}{paate}.siirretty")
    log.info("Tietokanta siirretty: %s -> %s", lahde, asetukset.tietokanta)
    return True


def _home_assistantista(options: Path) -> Asetukset:
    data = json.loads(options.read_text(encoding="utf-8"))
    # 3.3.1: puuttuva tunniste ei kaada sovellusta: käyttöliittymä näyttää ohjesivun (api/kunto).
    token = (data.get("ma_token") or "").strip()
    if not token:
        log.warning("Music Assistant token is missing (ma_token). / Music Assistantin tunniste puuttuu: "
                    "Cratedigger näyttää ohjeen sivullaan.")
    hakemisto = Path(os.environ.get("KOTIDJ_CONFIG_DIR", "/config"))
    return Asetukset(
        ma_url=(data.get("ma_url") or "").strip().rstrip("/"),
        ma_token=token,
        ma_player=(data.get("ma_player") or "").strip(),
        block_holiday_music=_totuus(data.get("block_holiday_music", False)),
        blocked_words=_sanat(data.get("blocked_words") or []),
        profiilitiedosto=hakemisto / "profiilit.yaml",
        lahde="home-assistant",
        # /data säilyy sovelluksen päivitysten yli ja kuuluu varmuuskopioihin.
        tietokanta=_tietokanta(Path(os.environ.get("KOTIDJ_DATA_DIR", "/data"))),
        siirtokansio=hakemisto / "migrate",
    )


def _env_tiedostosta() -> Asetukset:
    env = {**_lue_env(OMA / ".env" if (OMA / ".env").exists() else JUURI / ".env"), **os.environ}
    token = env.get("MA_TOKEN", "").strip()
    if not token:
        log.warning("MA_TOKEN puuttuu .env-tiedostosta: Cratedigger näyttää ohjeen sivullaan.")
    url = env.get("MA_URL", "").strip().rstrip("/")
    if not url:
        raise RuntimeError("MA_URL puuttuu .env-tiedostosta (esim. http://<palvelin>:8095).")
    return Asetukset(
        ma_url=url,
        ma_token=token,
        ma_player=env.get("MA_PLAYER", "").strip(),
        block_holiday_music=_totuus(env.get("BLOCK_HOLIDAY_MUSIC", "false")),
        blocked_words=_sanat(env.get("BLOCKED_WORDS", "")),
        profiilitiedosto=OMA / "profiilit.yaml",
        lahde=".env",
        tietokanta=_tietokanta(Path(env.get("KOTIDJ_DATA_DIR", OMA / "data"))),
    )


def lataa() -> Asetukset:
    options = Path(os.environ.get("KOTIDJ_OPTIONS", "/data/options.json"))
    asetukset = _home_assistantista(options) if options.is_file() else _env_tiedostosta()
    # Tunnistetta ei koskaan kirjoiteta lokiin.
    log.info("Asetukset: lähde=%s, MA=%s, soitin=%s, Holiday music -esto=%s, omia estosanoja=%d, tietokanta=%s",
             asetukset.lahde, asetukset.ma_url or "(haetaan automaattisesti)",
             asetukset.ma_player or "(ainoa soitin)", "päällä" if asetukset.block_holiday_music else "pois",
             len(asetukset.blocked_words), asetukset.tietokanta)
    return asetukset


# Versio 3.1.0: kaksi kuunneltavaa porttia konttiin.
# - INGRESS_PORTTI: Home Assistantin sivupalkki (ingress). Home Assistant hoitaa kirjautumisen,
#   ja Supervisor välittää pyynnöt aina osoitteesta INGRESS_IP. Muut lähteet hylätään.
# - SUORA_PORTTI: suora pääsy ilman kirjautumista (puhelimen pikakuvake, WiiM-esiasetukset).
#   Näkyy kotiverkkoon vain, jos käyttäjä on avannut sen sovelluksen Verkko-asetuksista
#   (config.yaml: ports 8000/tcp: null = oletuksena pois).
INGRESS_PORTTI = 8099
INGRESS_IP = "172.30.32.2"
SUORA_PORTTI = 8000


S6_YMPARISTO = Path("/run/s6/container_environment")


def _supervisor_token() -> str | None:
    """Supervisorin tunniste. s6-overlay ei välitä kontin ympäristömuuttujia CMD-skriptille,
    joten ne luetaan tarvittaessa s6:n ympäristökansiosta (todettu 3.1.0:ssa)."""
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        try:
            token = (S6_YMPARISTO / "SUPERVISOR_TOKEN").read_text(encoding="utf-8").strip()
        except OSError:
            return None
    return token or None


@dataclass(frozen=True)
class Sovellustiedot:
    """Sovelluksen omat tiedot Supervisorilta (3.1.0, versio 3.2.0)."""
    tiedossa: bool              # saatiinko tiedot
    suora_portti: int | None    # isännän portti, johon suora portti on avattu (None = pois päältä)
    versio: str | None          # asennettu versio (asetussivun alalaita)


async def sovelluksen_tiedot(asetukset: Asetukset) -> Sovellustiedot:
    """Home Assistantissa luetaan Supervisorin rajapinnasta (GET /addons/self/info, rooli default,
    vain luku). Kehityksessä suora portti on aina käytössä, ja versio luetaan paketin pohjasta."""
    if asetukset.lahde != "home-assistant":
        return Sovellustiedot(True, SUORA_PORTTI, _kehitysversio())
    token = _supervisor_token()
    if not token:
        log.warning("Supervisorin tunnistetta ei löytynyt, joten suoran portin tilaa ei tiedetä.")
        return Sovellustiedot(False, None, None)
    try:
        async with httpx.AsyncClient(timeout=5) as http:
            vastaus = await http.get("http://supervisor/addons/self/info",
                                     headers={"Authorization": f"Bearer {token}"})
            vastaus.raise_for_status()
            data = vastaus.json().get("data") or {}
    except (httpx.HTTPError, ValueError) as e:
        log.warning("Sovelluksen tietoja ei saatu Supervisorilta: %s", e)
        return Sovellustiedot(False, None, None)
    portti = (data.get("network") or {}).get(f"{SUORA_PORTTI}/tcp")
    return Sovellustiedot(True, int(portti) if portti else None, data.get("version"))


def _kehitysversio() -> str | None:
    try:
        import yaml
        return str(yaml.safe_load((JUURI / "ha-sovellus" / "pohja" / "config.yaml")
                                  .read_text(encoding="utf-8"))["version"]) + "-kehitys"
    except Exception:
        return None


async def etsi_music_assistant(ehdokkaat: tuple[str, ...] = MA_EHDOKKAAT) -> str | None:
    """Kokeilee ehdokasosoitteet. Music Assistant tunnistetaan /info-vastauksen server_id:stä
    (vastaa ilman tunnistetta). Palauttaa ensimmäisen toimivan osoitteen tai None."""
    async with httpx.AsyncClient(timeout=3) as http:
        for url in ehdokkaat:
            try:
                vastaus = await http.get(f"{url}/info")
                if vastaus.status_code == 200 and vastaus.json().get("server_id"):
                    log.info("Music Assistant löytyi automaattisesti: %s (versio %s)",
                             url, vastaus.json().get("server_version"))
                    return url
            except (httpx.HTTPError, ValueError):
                pass
            log.info("Music Assistant ei vastannut osoitteessa %s", url)
    return None
