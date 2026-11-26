"""Esiasetukset (versio 2.5.0): lähtöpisteen käynnistys osoitteesta.

Osoitteet: /esiasetus/<profiili>/<lähtöpiste> ja englanninkielinen rinnakkaisosoite
/preset/<profiili>/<lähtöpiste> (3.0.0), esim. http://<kone>:8000/preset/alex/jazz.

WiiM Homen Open Network Stream -esiasetus tekee painettaessa GET-pyynnön tallennettuun
osoitteeseen. WiiM yrittää soittaa
osoitteen streamina ja toistaa pyynnön useita kertoja (osa F: 15 pyyntöä 4–5 sekunnissa).

- Vain ensimmäinen pyyntö käynnistää; saman osoitteen toistot 10 s sisällä ohitetaan.
- Lähtöpiste käynnistetään vasta, kun pyyntöjä ei ole tullut hetkeen (WiiM on luovuttanut
  streamin). Muuten WiiM:n omat yritykset katkaisisivat juuri alkaneen DJ-musiikin.
"""

import asyncio
import io
import logging
import re
import time
import wave
from collections.abc import Awaitable, Callable

log = logging.getLogger("koti-dj")

TOISTORAJA = 10.0   # saman osoitteen pyynnöt tämän ajan sisällä ovat toistoja
HILJAISUUS = 3.0    # käynnistys, kun pyyntöjä ei ole tullut näin pitkään
ENIMMAISODOTUS = 20.0  # käynnistetään viimeistään näin kauan ensimmäisen pyynnön jälkeen

# Mitä WiiM:lle vastataan. Testiä varten vaihdettavissa tiedostolla esiasetus-vastaus.txt
# sovelluksen asetushakemistossa (teksti / 404 / aani).
VASTAUKSET = ("teksti", "404", "aani")
OLETUSVASTAUS = "teksti"

_KORVAUKSET = str.maketrans({"ä": "a", "ö": "o", "å": "a", "é": "e", "ü": "u"})


def osoiteavain(nimi: str) -> str:
    """Lähtöpisteen nimestä lyhyt osoitteen osa ilman ääkkösiä: 'Yllätä minut' → 'yllata-minut'."""
    return re.sub(r"[^a-z0-9]+", "-", nimi.casefold().translate(_KORVAUKSET)).strip("-")


def hiljainen_wav(sekunteja: float = 0.5) -> bytes:
    """Lyhyt hiljainen WAV (44,1 kHz, 16 bit, stereo), jonka WiiM voi soittaa onnistuneesti."""
    puskuri = io.BytesIO()
    with wave.open(puskuri, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(b"\x00\x00\x00\x00" * int(44100 * sekunteja))
    return puskuri.getvalue()


class Esiasetusvahti:
    """Suodattaa WiiM:n toistopyynnöt ja käynnistää lähtöpisteen viiveellä."""

    def __init__(self) -> None:
        self._avain: str | None = None
        self._ensimmainen = 0.0
        self._viimeisin = 0.0
        self._pyyntoja = 0
        self._tehtava: asyncio.Task | None = None

    def vastaanota(self, avain: str, kaynnista: Callable[[], Awaitable[None]], kuvaus: str) -> bool:
        """Kirjaa pyynnön. Palauttaa True, jos tämä pyyntö ajastaa käynnistyksen."""
        nyt = time.monotonic()
        kesken = self._tehtava is not None and not self._tehtava.done()
        if avain == self._avain and (kesken or nyt - self._ensimmainen < TOISTORAJA):
            self._viimeisin = nyt
            self._pyyntoja += 1
            return False
        if kesken:  # toinen esiasetus kesken odotuksen: uusin voittaa
            log.info("Esiasetus %s korvaa odottavan esiasetuksen %s", avain, self._avain)
            self._tehtava.cancel()
        self._avain, self._ensimmainen, self._viimeisin, self._pyyntoja = avain, nyt, nyt, 1
        log.info("Esiasetus %s (%s): käynnistetään, kun WiiM lopettaa yritykset", avain, kuvaus)
        self._tehtava = asyncio.create_task(self._odota_ja_kaynnista(avain, kaynnista, kuvaus))
        return True

    async def _odota_ja_kaynnista(self, avain: str, kaynnista: Callable[[], Awaitable[None]], kuvaus: str):
        while True:
            nyt = time.monotonic()
            if nyt - self._viimeisin >= HILJAISUUS or nyt - self._ensimmainen >= ENIMMAISODOTUS:
                break
            await asyncio.sleep(0.25)
        log.info("Esiasetus %s: %d pyyntöä %.1f s aikana, käynnistetään %s",
                 avain, self._pyyntoja, self._viimeisin - self._ensimmainen, kuvaus)
        try:
            await kaynnista()
        except asyncio.CancelledError:
            raise
        except Exception as e:  # käynnistysvirhe ei saa kaataa palvelua
            log.error("Esiasetus %s: käynnistys epäonnistui: %s", avain, getattr(e, "detail", e))
