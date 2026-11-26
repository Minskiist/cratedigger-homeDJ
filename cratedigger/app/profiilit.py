"""Profiilit ja lähtöpisteet.

Versiosta 3.0.0 lähtien profiilit asuvat tietokannassa (tietokanta.py). profiilit.yaml on
tuontimuoto: jos tietokannassa ei ole profiileja ja tiedosto on olemassa, se tuodaan kerran.

Profiilikohtaiset asetukset (valinnaisia tiedostossa):
  allow_provider_favorites: false  # saako profiili lisätä suosikkeja musiikkipalveluun
  discovery: true                  # Yllätä minut -lähtöpiste (uutta musiikkia lähellä makua)
  discovery_source_playlist: ...   # soittolista, josta Yllätä minut hakee lähtöartistit
"""

import logging
from dataclasses import dataclass, field
from pathlib import Path

import yaml

log = logging.getLogger("koti-dj.profiilit")


@dataclass(frozen=True)
class Siemen:
    tyyppi: str  # "artisti" tai "soittolista"
    nimi: str
    uri: str | None = None  # jos annettu, hakua ei tehdä (samannimisten artistien varalle)


@dataclass
class Lahtopiste:
    nimi: str
    siemenet: list[Siemen] = field(default_factory=list)
    satunnainen: bool = False
    id: int | None = None  # tietokannan rivi (asetussivun muokkausta varten)

    @property
    def kaytettavissa(self) -> bool:
        return self.satunnainen or bool(self.siemenet)


@dataclass
class Profiili:
    id: str
    nimi: str
    kuvaus: str
    lahtopisteet: list[Lahtopiste]
    allow_provider_favorites: bool = False
    discovery: bool = True
    discovery_source_playlist: str | None = None

    def lahtopiste(self, nimi: str) -> Lahtopiste | None:
        return next((l for l in self.lahtopisteet if l.nimi == nimi), None)


SIEMENTYYPIT = ("artisti", "soittolista")


def _siemen(raaka) -> Siemen | None:
    if isinstance(raaka, dict):
        tyypit = [t for t in SIEMENTYYPIT if t in raaka]
        uri = raaka.get("uri")
        if len(tyypit) == 1 and set(raaka) <= {tyypit[0], "uri"}:
            nimi = raaka[tyypit[0]]
            if isinstance(nimi, str) and nimi.strip() and (uri is None or isinstance(uri, str)):
                return Siemen(tyypit[0], nimi.strip(), uri.strip() if uri else None)
    log.warning("Tuntematon siemen ohitettu: %r", raaka)
    return None


def lataa(polku: Path) -> list[Profiili]:
    data = yaml.safe_load(polku.read_text(encoding="utf-8")) or {}
    profiilit = []
    for p in data.get("profiilit", []):
        lahtopisteet = []
        for l in p.get("lahtopisteet", []):
            siemenet = [s for s in (_siemen(r) for r in (l.get("siemenet") or [])) if s]
            lahtopisteet.append(Lahtopiste(
                nimi=l["nimi"],
                siemenet=siemenet,
                satunnainen=bool(l.get("satunnainen", False)),
            ))
        lahdesoittolista = p.get("discovery_source_playlist")
        profiilit.append(Profiili(
            id=str(p["id"]), nimi=p["nimi"], kuvaus=p.get("kuvaus", "") or "", lahtopisteet=lahtopisteet,
            allow_provider_favorites=bool(p.get("allow_provider_favorites", False)),
            discovery=bool(p.get("discovery", True)),
            discovery_source_playlist=str(lahdesoittolista).strip() if lahdesoittolista else None,
        ))
    log.info("Ladattiin %d profiilia tiedostosta %s", len(profiilit), polku.name)
    return profiilit


# Blocked words: valmiit sanalistat, jotka voi kytkeä päälle asetuksista. Sana osuu kappaleen tai
# albumin nimeen osittain, kirjainkoolla ei väliä ("joulu" osuu myös "Joulupukki").
HOLIDAY_MUSIC = (
    # englanti ja muut yleiset
    "christmas", "xmas", "x-mas", "jingle", "santa claus", "noel", "navidad", "weihnacht",
    "sleigh", "mistletoe", "snowman", "reindeer", "rudolph", "silent night",
    # suomi
    "joulu", "tonttu", "kulkuset", "petteri punakuono", "hoosianna", "tiernap",
)


def estosanat(block_holiday_music: bool, omat: tuple[str, ...] | list[str]) -> list[str]:
    """Käytössä olevat estosanat: Holiday music -lista (jos päällä) ja omat sanat, ilman toistoja."""
    sanat = list(HOLIDAY_MUSIC) if block_holiday_music else []
    return list(dict.fromkeys(sanat + [s.casefold().strip() for s in omat if s.strip()]))


def lataa_estosanat(polku: Path) -> list[str] | None:
    """Vanhan (2.x) profiilit.yaml-tiedoston estosanat-lista, tai None. Ei käytetä estoon:
    versiosta 3.0.0 estosanat ovat sovelluksen asetuksissa. Tuonti kertoo ohituksesta lokissa."""
    data = yaml.safe_load(polku.read_text(encoding="utf-8")) or {}
    if "estosanat" not in data:
        return None
    return [str(s).casefold().strip() for s in (data.get("estosanat") or []) if str(s).strip()]
