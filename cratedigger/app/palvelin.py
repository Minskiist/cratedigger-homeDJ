"""Cratediggerin käynnistys: yksi sovellus, yksi tai kaksi kuunneltavaa porttia (versio 3.1.0).

Home Assistantissa (tiedosto /data/options.json olemassa):
  - 8099: sivupalkki (ingress). Pyynnöt hyväksytään vain Supervisorilta (main.py, ingress_vahti).
  - 8000: suora portti. Kontin sisällä se kuuntelee aina, mutta kotiverkkoon se näkyy vain, jos
    käyttäjä on avannut sen sovelluksen Verkko-asetuksista (oletuksena pois päältä).
Kehityksessä vain 8000.

Käyttö:  python -m app.palvelin
"""

import os
import socket
from pathlib import Path

import uvicorn

from .asetukset import INGRESS_PORTTI, SUORA_PORTTI


def _soketti(portti: int) -> socket.socket:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("0.0.0.0", portti))
    return s


def main() -> None:
    home_assistant = Path(os.environ.get("KOTIDJ_OPTIONS", "/data/options.json")).is_file()
    portit = [INGRESS_PORTTI, SUORA_PORTTI] if home_assistant else [SUORA_PORTTI]
    print(f"Cratedigger starting on ports {', '.join(map(str, portit))}", flush=True)
    # access_log pois: Nyt soi -näkymä kyselee tilaa 3 sekunnin välein.
    config = uvicorn.Config("app.main:app", access_log=False, proxy_headers=False)
    uvicorn.Server(config).run(sockets=[_soketti(p) for p in portit])


if __name__ == "__main__":
    main()
