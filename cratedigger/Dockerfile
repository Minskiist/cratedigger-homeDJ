# Cratedigger (Koti-DJ) Home Assistant -sovellus.
# Kiinteä FROM-rivi: Supervisor ei enää välitä BUILD_FROM-arvoa (2026.04.0 alkaen).
# Pohjakuva on monialustainen (amd64 ja arm64), joten sama rivi toimii molemmilla.
FROM ghcr.io/home-assistant/base-python:3.14-alpine3.24

WORKDIR /opt/cratedigger

# --only-binary: ei koskaan käännetä mitään vanhalla läppärillä.
# Jos jollekin riippuvuudelle ei ole valmista pakettia, rakennus epäonnistuu heti
# eikä jää kääntämään tunneiksi.
COPY requirements.txt .
RUN python3 -m pip install --no-cache-dir --disable-pip-version-check \
        --only-binary=:all: -r requirements.txt

COPY app ./app
COPY static ./static
# Mallitiedosto profiileille (keksityt nimet). Profiilit asuvat tietokannassa.
COPY profiilit.example.yaml ./profiilit.example.yaml

COPY run.sh /run.sh
RUN chmod a+x /run.sh

CMD ["/run.sh"]
