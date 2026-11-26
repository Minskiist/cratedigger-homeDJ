#!/bin/sh
# Cratediggerin (Koti-DJ) käynnistys Home Assistant -sovelluksena.
# Asetukset luetaan tiedostosta /data/options.json (app/asetukset.py).
# Portit: 8099 sivupalkki (ingress), 8000 suora portti (app/palvelin.py).
set -e
cd /opt/cratedigger
exec python3 -m app.palvelin
