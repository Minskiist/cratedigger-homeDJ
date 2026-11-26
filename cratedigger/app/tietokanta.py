"""Profiilikohtaiset tiedot SQLite-tietokannassa (versio 2).

Sijainti: Home Assistantissa /data/koti-dj.sqlite3 (säilyy päivitysten yli ja kuuluu
varmuuskopioihin), Windowsissa projektin data/-kansio.

Profiilit pysyvät erillään: jokaisella rivillä on profiilin id, ja jokainen kysely rajataan sillä.

Kappaleet tunnistetaan avaimella "artisti|kappale" (pienillä kirjaimilla), jotta saman kappaleen
eri tunnisteet (kirjasto, Tidal, eri julkaisut) osuvat samaan tykkäykseen tai estoon.
Myös uri tallennetaan, koska sitä käytetään myöhemmin siemenenä (osa C).
"""

import random
import sqlite3
import threading
import time
from pathlib import Path

from .profiilit import Lahtopiste, Profiili, Siemen

SKEEMA_VERSIO = 4  # 2 = suosikkiartistit (2.2.0), 3 = tidal-sarakkeet (2.3.0), 4 = profiilit (3.0.0)

SKEEMA = """
CREATE TABLE IF NOT EXISTS tykkaykset (
    profiili TEXT NOT NULL,
    avain    TEXT NOT NULL,
    uri      TEXT,
    kappale  TEXT,
    artisti  TEXT,
    aika     REAL NOT NULL,
    PRIMARY KEY (profiili, avain)
);
CREATE TABLE IF NOT EXISTS estetyt_kappaleet (
    profiili     TEXT NOT NULL,
    avain        TEXT NOT NULL,
    uri          TEXT,
    kappale      TEXT,
    artisti      TEXT,
    artistiavain TEXT,
    aika         REAL NOT NULL,
    PRIMARY KEY (profiili, avain)
);
CREATE INDEX IF NOT EXISTS estetyt_kappaleet_uri ON estetyt_kappaleet (profiili, uri);
CREATE TABLE IF NOT EXISTS estetyt_artistit (
    profiili     TEXT NOT NULL,
    artistiavain TEXT NOT NULL,
    artisti      TEXT,
    aika         REAL NOT NULL,
    peruttu      INTEGER NOT NULL DEFAULT 0,  -- 1 = esto peruttu
    laskuri_peruttaessa INTEGER NOT NULL DEFAULT 0,  -- 💩-määrä perumishetkellä
    PRIMARY KEY (profiili, artistiavain)
);
CREATE TABLE IF NOT EXISTS historia (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    profiili  TEXT NOT NULL,
    jonokohde TEXT,             -- MA:n queue_item_id
    avain     TEXT,
    uri       TEXT,
    kappale   TEXT,
    artisti   TEXT,
    alku      REAL NOT NULL,
    loppu     REAL,
    kesto     REAL,             -- kappaleen pituus (s)
    kuunneltu REAL,             -- kuinka pitkälle kuunneltiin (s)
    tulos     TEXT              -- loppuun | ohitettu | estetty | keskeytetty
);
CREATE INDEX IF NOT EXISTS historia_profiili ON historia (profiili, alku);
CREATE TABLE IF NOT EXISTS tila (
    avain TEXT PRIMARY KEY,
    arvo  TEXT
);
CREATE TABLE IF NOT EXISTS suosikkiartistit (
    profiili     TEXT NOT NULL,
    artistiavain TEXT NOT NULL,
    artisti      TEXT,
    uri          TEXT,
    aika         REAL NOT NULL,
    PRIMARY KEY (profiili, artistiavain)
);
-- Versio 3.0.0: profiilit, lähtöpisteet ja siemenet (aiemmin profiilit.yaml).
-- Sarake "tidal" tykkäyksissä ja suosikkiartisteissa = lisätty myös musiikkipalvelun suosikkeihin.
CREATE TABLE IF NOT EXISTS profiilit (
    id        TEXT PRIMARY KEY,
    nimi      TEXT NOT NULL,
    kuvaus    TEXT NOT NULL DEFAULT '',
    jarjestys INTEGER NOT NULL DEFAULT 0,
    allow_provider_favorites  INTEGER NOT NULL DEFAULT 0,
    discovery                 INTEGER NOT NULL DEFAULT 1,
    discovery_source_playlist TEXT
);
CREATE TABLE IF NOT EXISTS lahtopisteet (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    profiili    TEXT NOT NULL REFERENCES profiilit(id) ON DELETE CASCADE,
    nimi        TEXT NOT NULL,
    jarjestys   INTEGER NOT NULL DEFAULT 0,
    satunnainen INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS siemenet (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    lahtopiste  INTEGER NOT NULL REFERENCES lahtopisteet(id) ON DELETE CASCADE,
    jarjestys   INTEGER NOT NULL DEFAULT 0,
    tyyppi      TEXT NOT NULL,   -- artisti | soittolista
    nimi        TEXT NOT NULL,
    uri         TEXT
);
"""

TYKATYT_SIEMENIA = 10  # Tykätyt-lähtöpisteen siemenet: enintään näin monta, satunnaisesti

ESTO_RAJA = 3  # näin monta 💩:tä samalle artistille -> artisti estetään profiililta


def normalisoi(teksti: str | None) -> str:
    return " ".join((teksti or "").casefold().split())


def kappaleavain(artisti: str | None, kappale: str | None) -> str:
    return f"{normalisoi(artisti)}|{normalisoi(kappale)}"


class Tietokanta:
    def __init__(self, polku: Path):
        polku.parent.mkdir(parents=True, exist_ok=True)
        self.polku = polku
        self._lukko = threading.Lock()
        self._yhteys = sqlite3.connect(polku, check_same_thread=False, isolation_level=None)
        self._yhteys.row_factory = sqlite3.Row
        self._yhteys.execute("PRAGMA journal_mode=WAL")
        self._yhteys.execute("PRAGMA foreign_keys=ON")
        with self._lukko:
            self._yhteys.executescript(SKEEMA)
            self._paivita_skeema()
            self._yhteys.execute(f"PRAGMA user_version={SKEEMA_VERSIO}")

    def _paivita_skeema(self) -> None:
        """Lisää uudet sarakkeet olemassa olevaan tietokantaan (tiedot säilyvät)."""
        for taulu in ("tykkaykset", "suosikkiartistit"):
            sarakkeet = {r[1] for r in self._yhteys.execute(f"PRAGMA table_info({taulu})")}
            if "tidal" not in sarakkeet:
                # 1 = lisätty myös musiikkipalvelun suosikkeihin
                self._yhteys.execute(f"ALTER TABLE {taulu} ADD COLUMN tidal INTEGER NOT NULL DEFAULT 0")

    def sulje(self) -> None:
        with self._lukko:
            self._yhteys.close()

    def _suorita(self, sql: str, parametrit: tuple = ()) -> sqlite3.Cursor:
        with self._lukko:
            return self._yhteys.execute(sql, parametrit)

    def _hae(self, sql: str, parametrit: tuple = ()) -> list[dict]:
        with self._lukko:
            return [dict(r) for r in self._yhteys.execute(sql, parametrit).fetchall()]

    # ---- tila (aktiivinen profiili ym.) ----

    def aseta_tila(self, avain: str, arvo: str | None) -> None:
        self._suorita("INSERT INTO tila (avain, arvo) VALUES (?, ?) "
                      "ON CONFLICT(avain) DO UPDATE SET arvo = excluded.arvo", (avain, arvo))

    def tila(self, avain: str) -> str | None:
        rivit = self._hae("SELECT arvo FROM tila WHERE avain = ?", (avain,))
        return rivit[0]["arvo"] if rivit else None

    # ---- profiilit (versio 3.0.0) ----

    def on_profiileja(self) -> bool:
        return bool(self._hae("SELECT 1 FROM profiilit LIMIT 1"))

    def tallenna_profiilit(self, profiilit: list[Profiili]) -> None:
        """Korvaa kaikki profiilit, lähtöpisteet ja siemenet (yhdessä transaktiossa).
        Tykkäykset, estot, historia ja suosikkiartistit eivät muutu."""
        with self._lukko:
            y = self._yhteys
            y.execute("BEGIN")
            try:
                y.execute("DELETE FROM profiilit")  # lähtöpisteet ja siemenet poistuvat mukana
                for i, p in enumerate(profiilit):
                    y.execute("INSERT INTO profiilit (id, nimi, kuvaus, jarjestys, allow_provider_favorites, "
                              "discovery, discovery_source_playlist) VALUES (?, ?, ?, ?, ?, ?, ?)",
                              (p.id, p.nimi, p.kuvaus, i, int(p.allow_provider_favorites), int(p.discovery),
                               p.discovery_source_playlist))
                    for j, l in enumerate(p.lahtopisteet):
                        lid = y.execute("INSERT INTO lahtopisteet (profiili, nimi, jarjestys, satunnainen) "
                                        "VALUES (?, ?, ?, ?)", (p.id, l.nimi, j, int(l.satunnainen))).lastrowid
                        y.executemany("INSERT INTO siemenet (lahtopiste, jarjestys, tyyppi, nimi, uri) "
                                      "VALUES (?, ?, ?, ?, ?)",
                                      [(lid, k, s.tyyppi, s.nimi, s.uri) for k, s in enumerate(l.siemenet)])
                y.execute("COMMIT")
            except Exception:
                y.execute("ROLLBACK")
                raise

    def profiilit(self) -> list[Profiili]:
        siemenet: dict[int, list[Siemen]] = {}
        for r in self._hae("SELECT lahtopiste, tyyppi, nimi, uri FROM siemenet ORDER BY lahtopiste, jarjestys"):
            siemenet.setdefault(r["lahtopiste"], []).append(Siemen(r["tyyppi"], r["nimi"], r["uri"]))
        lahtopisteet: dict[str, list[Lahtopiste]] = {}
        for r in self._hae("SELECT id, profiili, nimi, satunnainen FROM lahtopisteet ORDER BY profiili, jarjestys"):
            lahtopisteet.setdefault(r["profiili"], []).append(
                Lahtopiste(r["nimi"], siemenet.get(r["id"], []), bool(r["satunnainen"]), r["id"]))
        return [
            Profiili(id=r["id"], nimi=r["nimi"], kuvaus=r["kuvaus"], lahtopisteet=lahtopisteet.get(r["id"], []),
                     allow_provider_favorites=bool(r["allow_provider_favorites"]),
                     discovery=bool(r["discovery"]), discovery_source_playlist=r["discovery_source_playlist"])
            for r in self._hae("SELECT * FROM profiilit ORDER BY jarjestys, id")
        ]

    def profiili(self, profiili_id: str | None) -> Profiili | None:
        return next((p for p in self.profiilit() if p.id == profiili_id), None) if profiili_id else None

    # ---- profiilien ja lähtöpisteiden muokkaus asetussivulta (versio 3.1.0) ----

    def luo_profiili(self, id_: str, nimi: str, kuvaus: str = "") -> None:
        self._suorita(
            "INSERT INTO profiilit (id, nimi, kuvaus, jarjestys) "
            "VALUES (?, ?, ?, (SELECT COALESCE(MAX(jarjestys), -1) + 1 FROM profiilit))", (id_, nimi, kuvaus))

    def paivita_profiili(self, id_: str, nimi: str, kuvaus: str, allow_provider_favorites: bool,
                         discovery: bool, discovery_source_playlist: str | None) -> bool:
        return self._suorita(
            "UPDATE profiilit SET nimi = ?, kuvaus = ?, allow_provider_favorites = ?, discovery = ?, "
            "discovery_source_playlist = ? WHERE id = ?",
            (nimi, kuvaus, int(allow_provider_favorites), int(discovery), discovery_source_playlist, id_)
        ).rowcount > 0

    PROFIILIN_TAULUT = ("tykkaykset", "estetyt_kappaleet", "estetyt_artistit", "historia", "suosikkiartistit")

    def poista_profiili(self, id_: str) -> bool:
        """Poistaa profiilin ja kaikki sen tiedot: lähtöpisteet, siemenet, tykkäykset, estot,
        suosikkiartistit ja historian (yhdessä transaktiossa)."""
        with self._lukko:
            y = self._yhteys
            y.execute("BEGIN")
            try:
                poistettu = y.execute("DELETE FROM profiilit WHERE id = ?", (id_,)).rowcount > 0
                for taulu in self.PROFIILIN_TAULUT:
                    y.execute(f"DELETE FROM {taulu} WHERE profiili = ?", (id_,))
                y.execute("COMMIT")
            except Exception:
                y.execute("ROLLBACK")
                raise
        return poistettu

    def tallenna_lahtopiste(self, profiili: str, nimi: str, siemenet: list[Siemen],
                            lahtopiste_id: int | None = None) -> int:
        """Lisää uuden lähtöpisteen (lahtopiste_id None) tai korvaa olemassa olevan nimen ja siemenet.
        Palauttaa lähtöpisteen id:n. Virhe (LookupError), jos lähtöpiste ei kuulu profiiliin."""
        with self._lukko:
            y = self._yhteys
            y.execute("BEGIN")
            try:
                if lahtopiste_id is None:
                    lahtopiste_id = y.execute(
                        "INSERT INTO lahtopisteet (profiili, nimi, jarjestys) VALUES (?, ?, "
                        "(SELECT COALESCE(MAX(jarjestys), -1) + 1 FROM lahtopisteet WHERE profiili = ?))",
                        (profiili, nimi, profiili)).lastrowid
                else:
                    if y.execute("UPDATE lahtopisteet SET nimi = ? WHERE id = ? AND profiili = ?",
                                 (nimi, lahtopiste_id, profiili)).rowcount == 0:
                        raise LookupError(lahtopiste_id)
                    y.execute("DELETE FROM siemenet WHERE lahtopiste = ?", (lahtopiste_id,))
                y.executemany("INSERT INTO siemenet (lahtopiste, jarjestys, tyyppi, nimi, uri) VALUES (?, ?, ?, ?, ?)",
                              [(lahtopiste_id, k, s.tyyppi, s.nimi, s.uri) for k, s in enumerate(siemenet)])
                y.execute("COMMIT")
            except Exception:
                y.execute("ROLLBACK")
                raise
        return lahtopiste_id

    def poista_lahtopiste(self, profiili: str, lahtopiste_id: int) -> bool:
        return self._suorita("DELETE FROM lahtopisteet WHERE id = ? AND profiili = ?",
                             (lahtopiste_id, profiili)).rowcount > 0

    def salliiko_suosikit(self, profiili_id: str | None) -> bool:
        """Saako profiili lisätä suosikkeja musiikkipalveluun (allow_provider_favorites)."""
        if not profiili_id:
            return False
        rivit = self._hae("SELECT allow_provider_favorites FROM profiilit WHERE id = ?", (profiili_id,))
        return bool(rivit and rivit[0]["allow_provider_favorites"])

    # ---- 👍 ----

    def on_tykatty(self, profiili: str, avain: str) -> bool:
        return bool(self._hae("SELECT 1 FROM tykkaykset WHERE profiili = ? AND avain = ?", (profiili, avain)))

    def tykkaa(self, profiili: str, kappale: dict, tidal: bool = False) -> None:
        self._suorita(
            "INSERT OR REPLACE INTO tykkaykset (profiili, avain, uri, kappale, artisti, aika, tidal) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (profiili, kappale["avain"], kappale.get("uri"), kappale.get("kappale"),
             kappale.get("artisti"), time.time(), int(tidal)))

    def tykkays_tidalissa(self, profiili: str, avain: str) -> bool:
        rivit = self._hae("SELECT tidal FROM tykkaykset WHERE profiili = ? AND avain = ?", (profiili, avain))
        return bool(rivit and rivit[0]["tidal"])

    def peru_tykkays(self, profiili: str, avain: str) -> None:
        self._suorita("DELETE FROM tykkaykset WHERE profiili = ? AND avain = ?", (profiili, avain))

    def tykkaykset(self, profiili: str) -> list[dict]:
        return self._hae("SELECT * FROM tykkaykset WHERE profiili = ? ORDER BY aika DESC", (profiili,))

    # ---- 💩 ----

    def esta_kappale(self, profiili: str, kappale: dict) -> str | None:
        """Estää kappaleen. Palauttaa artistin nimen, jos tämä 💩 esti samalla koko artistin."""
        self._suorita(
            "INSERT OR REPLACE INTO estetyt_kappaleet "
            "(profiili, avain, uri, kappale, artisti, artistiavain, aika) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (profiili, kappale["avain"], kappale.get("uri"), kappale.get("kappale"),
             kappale.get("artisti"), kappale.get("artistiavain"), time.time()))
        # Kappale, josta ei tykätä, ei voi samalla olla tykätty.
        self.peru_tykkays(profiili, kappale["avain"])

        artistiavain = kappale.get("artistiavain")
        if not artistiavain:
            return None
        maara = self._hae("SELECT COUNT(*) AS n FROM estetyt_kappaleet WHERE profiili = ? AND artistiavain = ?",
                          (profiili, artistiavain))[0]["n"]
        aiempi = self._hae("SELECT peruttu, laskuri_peruttaessa FROM estetyt_artistit "
                           "WHERE profiili = ? AND artistiavain = ?", (profiili, artistiavain))
        if aiempi and not aiempi[0]["peruttu"]:
            return None  # jo estetty
        raja = (aiempi[0]["laskuri_peruttaessa"] if aiempi else 0) + ESTO_RAJA
        if maara < raja:
            return None
        self._suorita(
            "INSERT INTO estetyt_artistit (profiili, artistiavain, artisti, aika, peruttu) VALUES (?, ?, ?, ?, 0) "
            "ON CONFLICT(profiili, artistiavain) DO UPDATE SET peruttu = 0, aika = excluded.aika, "
            "artisti = excluded.artisti",
            (profiili, artistiavain, kappale.get("ensisijainen_artisti") or kappale.get("artisti"), time.time()))
        return kappale.get("ensisijainen_artisti") or kappale.get("artisti")

    def peru_artistiesto(self, profiili: str, artistiavain: str) -> bool:
        maara = self._hae("SELECT COUNT(*) AS n FROM estetyt_kappaleet WHERE profiili = ? AND artistiavain = ?",
                          (profiili, artistiavain))[0]["n"]
        kursori = self._suorita(
            "UPDATE estetyt_artistit SET peruttu = 1, laskuri_peruttaessa = ? "
            "WHERE profiili = ? AND artistiavain = ? AND peruttu = 0", (maara, profiili, artistiavain))
        return kursori.rowcount > 0

    def peru_kappale_esto(self, profiili: str, avain: str) -> bool:
        return self._suorita("DELETE FROM estetyt_kappaleet WHERE profiili = ? AND avain = ?",
                             (profiili, avain)).rowcount > 0

    def estetyt_kappaleet(self, profiili: str) -> list[dict]:
        return self._hae("SELECT * FROM estetyt_kappaleet WHERE profiili = ? ORDER BY aika DESC", (profiili,))

    def estetyt_artistit(self, profiili: str) -> list[dict]:
        return self._hae("SELECT * FROM estetyt_artistit WHERE profiili = ? AND peruttu = 0 ORDER BY aika DESC",
                         (profiili,))

    def estosuodatin(self, profiili: str) -> "Estosuodatin":
        """Kaikki profiilin estot kerralla jonovahdin käyttöön."""
        kappaleet = self._hae("SELECT avain, uri FROM estetyt_kappaleet WHERE profiili = ?", (profiili,))
        artistit = self._hae("SELECT artistiavain FROM estetyt_artistit WHERE profiili = ? AND peruttu = 0",
                             (profiili,))
        return Estosuodatin(
            avaimet={r["avain"] for r in kappaleet},
            urit={r["uri"] for r in kappaleet if r["uri"]},
            artistit={r["artistiavain"] for r in artistit},
        )

    # ---- suosikkiartistit (2.2.0) ----

    def lisaa_suosikkiartisti(self, profiili: str, artisti: str, uri: str | None, tidal: bool = False) -> bool:
        """Palauttaa False, jos artisti oli jo suosikeissa."""
        kursori = self._suorita(
            "INSERT OR IGNORE INTO suosikkiartistit (profiili, artistiavain, artisti, uri, aika, tidal) "
            "VALUES (?, ?, ?, ?, ?, ?)", (profiili, normalisoi(artisti), artisti, uri, time.time(), int(tidal)))
        if kursori.rowcount == 0 and tidal:
            self._suorita("UPDATE suosikkiartistit SET tidal = 1 WHERE profiili = ? AND artistiavain = ?",
                          (profiili, normalisoi(artisti)))
        return kursori.rowcount > 0

    def suosikkiartisti_tidalissa(self, profiili: str, artistiavain: str) -> bool:
        rivit = self._hae("SELECT tidal FROM suosikkiartistit WHERE profiili = ? AND artistiavain = ?",
                          (profiili, artistiavain))
        return bool(rivit and rivit[0]["tidal"])

    def poista_suosikkiartisti(self, profiili: str, artistiavain: str) -> bool:
        return self._suorita("DELETE FROM suosikkiartistit WHERE profiili = ? AND artistiavain = ?",
                             (profiili, artistiavain)).rowcount > 0

    def suosikkiartistit(self, profiili: str) -> list[dict]:
        return self._hae("SELECT * FROM suosikkiartistit WHERE profiili = ? ORDER BY artisti COLLATE NOCASE",
                         (profiili,))

    # ---- Tykätyt-lähtöpiste (2.2.0) ----

    def on_tykattyja(self, profiili: str) -> bool:
        """Onko profiililla vähintään yksi tykkäys tai suosikkiartisti?"""
        return bool(self._hae(
            "SELECT 1 FROM tykkaykset WHERE profiili = ? AND uri IS NOT NULL "
            "UNION SELECT 1 FROM suosikkiartistit WHERE profiili = ? AND uri IS NOT NULL LIMIT 1",
            (profiili, profiili)))

    def tykatyt_siemenet(self, profiili: str, maara: int = TYKATYT_SIEMENIA) -> list[dict]:
        """Satunnainen otos profiilin 👍-kappaleista ja suosikkiartisteista, jotta jono vaihtelee."""
        kaikki = [
            {"tyyppi": "kappale", "nimi": f"{r['artisti']} – {r['kappale']}", "uri": r["uri"]}
            for r in self._hae("SELECT uri, kappale, artisti FROM tykkaykset WHERE profiili = ? AND uri IS NOT NULL",
                               (profiili,))
        ] + [
            {"tyyppi": "artisti", "nimi": r["artisti"], "uri": r["uri"]}
            for r in self._hae("SELECT uri, artisti FROM suosikkiartistit WHERE profiili = ? AND uri IS NOT NULL",
                               (profiili,))
        ]
        return random.sample(kaikki, min(maara, len(kaikki)))

    # ---- kuunteluhistoria ----

    def aloita_historia(self, profiili: str, jonokohde: str, kappale: dict) -> int:
        kursori = self._suorita(
            "INSERT INTO historia (profiili, jonokohde, avain, uri, kappale, artisti, alku, kesto) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (profiili, jonokohde, kappale.get("avain"), kappale.get("uri"), kappale.get("kappale"),
             kappale.get("artisti"), time.time(), kappale.get("kesto")))
        return kursori.lastrowid

    def paata_historia(self, rivi_id: int, kuunneltu: float | None, tulos: str) -> None:
        self._suorita("UPDATE historia SET loppu = ?, kuunneltu = ?, tulos = ? WHERE id = ? AND loppu IS NULL",
                      (time.time(), kuunneltu, tulos, rivi_id))

    def soineet_avaimet(self, profiili: str) -> set[str]:
        """Kaikki profiilissa joskus soineet kappaleet (Yllätä minut -suodatin)."""
        return {r["avain"] for r in self._hae("SELECT DISTINCT avain FROM historia WHERE profiili = ? AND avain IS NOT NULL",
                                              (profiili,))}

    def historia(self, profiili: str, raja: int = 50) -> list[dict]:
        return self._hae("SELECT * FROM historia WHERE profiili = ? ORDER BY alku DESC LIMIT ?", (profiili, raja))


class Estosuodatin:
    def __init__(self, avaimet: set[str], urit: set[str], artistit: set[str]):
        self.avaimet, self.urit, self.artistit = avaimet, urit, artistit

    def __bool__(self) -> bool:
        return bool(self.avaimet or self.urit or self.artistit)

    def syy(self, kappale: dict) -> str | None:
        """Palauttaa eston syyn, jos kappale on estetty, muuten None."""
        if kappale.get("uri") in self.urit or kappale.get("avain") in self.avaimet:
            return "kappale estetty"
        for a in kappale.get("artistiavaimet", []):
            if a in self.artistit:
                return f"artisti estetty ({a})"
        return None
