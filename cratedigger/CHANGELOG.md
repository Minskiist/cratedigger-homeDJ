# Muutokset

## 3.3.1 – Uuden käyttäjän korjaukset

- Puuttuva tai väärä Music Assistant -token ei enää kaada sovellusta. Cratedigger avaa ohjesivun
  (englanniksi ja suomeksi), joka kertoo, miten token luodaan ja mihin se liitetään. Sama sivu
  näytetään, jos Music Assistant ei vastaa. Tokenin hylkäys (401) näkyy muodossa "tarkista token".
- 👍 ja suosikkiartisti tallentuvat aina. Jos lisäys musiikkipalvelun suosikkeihin epäonnistuu,
  siitä tulee erillinen ilmoitus.
- Musiikkipalvelun nimi ja ominaisuudet luetaan Music Assistantista (uusi lukukomento `providers`).
  Palvelun suosikkilappu ja profiiliasetus näkyvät vain, jos palvelu tukee suosikkeja.
- Yllätä minut on harmaana ja syy kerrotaan, kun sitä ei voi käyttää (ei vielä tykkäyksiä tai
  suosikkiartisteja, tai palvelu ei tarjoa samankaltaisia artisteja). Käyttäjän tilanteet eivät ole
  lokissa virheitä (HTTP 409). Kokoamisilmoitus näytetään vasta, kun kokoaminen oikeasti kestää.
- Ennen soittimen valintaa lokiin tulee yksi tietorivi toistuvien varoitusten sijaan. Selainsoittimet
  eivät vaikuta automaattiseen soitinvalintaan eivätkä näy soitinluettelossa.
- Esiasetukset: englanninkieliset rinnakkaisosoitteet `surprise-me` ja `liked`, ja nimet "Surprise
  me" ja "Liked" on varattu. Nykyiset osoitteet eivät muutu. Asetussivu näyttää kielen mukaisen
  osoitteen kokonaan ja käännetyn nimen.
- Siirtokansio `migrate/` hyväksyy myös toisen asennuksen `cratedigger.sqlite3`-tiedoston.
- Ohjeet: tokenin luonti, suoran portin asetus, linkki mallitiedostoon, sekoituksen rajoitus ja
  testien ajo. Ohjatun aloituksen vanha virheilmoitus ei jää näkyviin seuraavaan vaiheeseen.

## 3.3.0 – Käyttöliittymän kielet

- Käyttöliittymä englanniksi ja suomeksi. Kaikki tekstit ovat käännöstiedostoissa
  `static/i18n/en.json` ja `fi.json`. Englanti on ensisijainen ja varakieli.
- Uusi asetusryhmä "Kieli / Language": Automaattinen (oletus, seuraa selaimen kieltä: fi* → suomi,
  muuten englanti), English tai Suomi. Valinta tallennetaan selaimeen, joten jokainen laite voi
  käyttää omaa kieltään.
- Taustapalvelun virheet palautetaan koodeina (`koodi`, `viesti`, `arvot`), ja käyttöliittymä kääntää
  ne. Toiveen `syy` on koodi (`muu`, `ei_toistoa`, `ei_saatavilla`, `ei_dj`). Lokit ovat edelleen
  suomeksi.
- Esiasetusosoitteet, tietokanta sekä automaattisten lähtöpisteiden tunnisteet ("Yllätä minut",
  "Tykätyt") ennallaan. Ne näytetään käännettyinä. Profiilien ja lähtöpisteiden nimiä ei käännetä.

## 3.2.1

- Korjaus: sivu ja sen tiedostot eivät jää selaimen välimuistiin päivityksen jälkeen. Sivu
  tarkistetaan aina (no-cache), ja app.js ja style.css ladataan versionumerolla. Aiemmin puhelin
  saattoi näyttää vanhaa toivesivua, ja toive epäonnistui ("[object Object]").
- Virheilmoitukset näkyvät luettavana tekstinä myös silloin, kun pyyntö on virheellinen (422).
- Vanhan sivun toivetavat toimivat: "seuraava" käsitellään tapana "kanava" ja "radio" tapana
  "samankaltainen". Muunnos kirjataan lokiin.
- Korjaus: sekoitusta ei yritetä muuttaa, kun jono on dynaaminen (radio). Music Assistant ei salli
  sitä ja vastasi virheellä 500. Lokiin kirjataan nyt tietorivi varoituksen sijaan. Toistotila
  asetetaan edelleen pois.
- Ohjeissa sovelluksen asetuskansio on `/app_configs/<repo>_cratedigger/` (vanhemmissa Home
  Assistant -versioissa `/addon_configs/`).

## 3.2.0 – Uusi ulkoasu ja toivekorjaus

- Uusi ulkoasu: Cratedigger-logo, Outfit-fontti (SIL Open Font License 1.1, mukana paketissa,
  ei ulkoisia pyyntöjä), profiilirivit, lähtöpisteet ruudukkona siemenineen, mini-soitin
  alareunassa, Nyt soi -näkymässä kansikuva pyörivän levyn keskellä (pysähtyy tauolla ja kun
  liikettä on vähennetty), ryhmitellyt asetukset, kytkimet ja automaattinen tallennus profiilissa.
- Esiasetusosoitteet ja estosanat omille sivuilleen asetuksissa. Versionumero asetusten alalaidassa.
- Soitinlista teeman mukaisena listana, ilman Music Assistantin selainsoittimia.
- Uudet kuvakkeet (sovellus, aloitusnäyttö ja Home Assistant).
- Toivetavat: "…samankaltaista tästä eteenpäin" (toive seuraavaksi, sitten radio toiveesta) ja
  "…takaisin nykyiseen kanavaan" (toive seuraavaksi, sitten nykyinen jono). "Soita nyt" poistui.
- Korjaus: jos mikään ei soi DJ:n kautta, toive alkaa heti ja siitä kerrotaan. Aiemmin
  "Soita seuraavaksi" vaihtui hiljaa ja korvasi jonon yhdellä kappaleella.
- Toiveradion jono tarkistetaan: jos toiveen jälkeen ei ole muita kappaleita, jono täydennetään
  profiilin Tykätyt- tai ensimmäisellä lähtöpisteellä.
- DJ asettaa oman jononsa toiston ja sekoituksen pois, kun se käynnistää lähtöpisteen tai toiveen.
  Jonovahti kirjaa lokiin, jos ne muuttuvat muualta.

## 3.1.1

- Korjaus: suoran portin tila luetaan Supervisorilta myös silloin, kun s6-overlay ei välitä
  tunnistetta ympäristömuuttujana.

## 3.1.0 – Helppo käyttöönotto

- Sivupalkki (ingress): Cratedigger aukeaa Home Assistantin sivupalkista ja käyttää Home
  Assistantin kirjautumista. Näkyy kaikille Home Assistantin käyttäjille, ei vain ylläpitäjille.
- Suora portti 8000 (ilman kirjautumista) on uusissa asennuksissa oletuksena pois päältä. Sen voi
  avata sovelluksen Verkko-asetuksista. Aiemmin avattu portti pysyy päällä.
- Asetussivu (⚙ etusivulla): soittimen valinta Music Assistantin soitinlistasta, profiilien luonti,
  muokkaus ja poisto (vahvistetaan), profiiliasetukset, lähtöpisteiden lisäys, muokkaus ja poisto
  sekä siementen haku (artistit ja soittolistat). Esiasetusosoitteet kopioitavina, kun suora
  portti on päällä.
- Ohjattu aloitus, kun profiileja ei ole: profiili, soitin ja 1–3 lähtöpistettä.
- Sovellus lukee Supervisorilta vain omat tietonsa (suoran portin tila).

## 3.0.0 – Cratedigger

- Uusi nimi Cratedigger (alaotsikko Koti-DJ), uusi slug `cratedigger`. Vanhan Koti-DJ:n tiedot
  siirretään asetushakemiston `migrate/`-kansion kautta.
- Profiilit, lähtöpisteet ja siemenet tietokantaan. `profiilit.yaml` tuodaan kerran, jos
  tietokannassa ei ole profiileja.
- Profiilikohtaiset asetukset: `allow_provider_favorites` (oletus pois), `discovery` (oletus
  päällä) ja `discovery_source_playlist`. Korvaavat kovakoodatut profiilitarkistukset.
- Joululaulueston tilalle yleinen estosanaominaisuus (Blocked words): omat sanat (`blocked_words`)
  ja valmis Holiday music -lista (`block_holiday_music`, englanti ja suomi), oletuksena pois.
- Music Assistantin osoite valinnainen: haetaan automaattisesti Home Assistantin sisäverkosta.
- Soitin valinnainen, jos Music Assistantissa on vain yksi.
- Esiasetuksille englanninkieliset rinnakkaisosoitteet `/preset/...`. `/esiasetus/...` toimii edelleen.

## 2.5.0

- Esiasetukset: lähtöpisteen voi käynnistää osoitteesta, esim.
  `http://<kone>:8000/esiasetus/<profiili>/<lähtöpiste>`. Osoitteen voi tallentaa WiiM Homen
  Open Network Streamiin ja sieltä kaukosäätimen esiasetukseen.
- Kaikki osoitteet listattuna: `/esiasetus`.
- WiiM toistaa pyynnön monta kertaa: vain ensimmäinen 10 sekunnin sisällä käynnistää, ja
  lähtöpiste käynnistyy vasta, kun WiiM on lopettanut yritykset (3 s hiljaisuus).

## 2.4.2

- Yllätä minut: ilmoitus "Kootaan yllätystä, tämä kestää noin puoli minuuttia…" odotuksen ajaksi.
- Lähtöpisteitä ei voi painaa uudelleen käynnistyksen aikana, ei edes profiilivalinnan kautta.
  Taustapalvelu hylkää myös päällekkäisen Yllätä minut -kokoamisen (esim. toiselta puhelimelta).

## 2.4.1

- Toiston käynnistykselle 120 s aikaa (aiemmin 30 s): Yllätä minut -radion kokoaminen
  7 artistista kesti läppärillä yli 30 s, jolloin DJ ilmoitti virheen, vaikka musiikki alkoi.

## 2.4.0

- Uusi lähtöpiste ✨ Yllätä minut (yhdelle profiilille): uutta musiikkia lähellä profiilin makua.
  Kolme satunnaista suosikkiartistia (suosikkisoittolista, DJ:n tykätyt, suosikkiartistit), niiden
  samankaltaiset ja niiden samankaltaiset. Suosikit pois, 5–8 artistia siemeniksi.
- Istunnon ajan jonosta poistetaan jo soineet kappaleet ja suosikkiartistien kappaleet.
- Lokiin jokainen hyppy, esim. "Anouar Brahem → Le Trio Joubran → Orange Blossom".

## 2.3.0

- Yhden profiilin valintaruutu "Lisää myös Tidal-suosikkeihin" 👍-napin ja Lisää
  suosikkiartisti -toiminnon yhteydessä (oletuksena pois päältä).
- Vain lisäys: tykkäyksen tai suosikkiartistin poisto DJ:ssä ei poista Tidal-suosikkia.
- Muiden profiilien toiminnot eivät voi kirjoittaa Tidaliin: tarkistus sekä
  taustapalvelussa että Music Assistant -asiakkaassa.
- Joululauluesto: "santa" vaihdettu muotoon "santa claus", "holiday" poistettu.

## 2.2.0

- Lisää suosikkiartisti -nappi profiilin valinnan jälkeen: artistihaku, ja valittu artisti
  tallentuu profiilin omaan listaan (ei Tidaliin).
- Uusi lähtöpiste jokaiseen profiiliin: 👍 Tykätyt. Siemeninä profiilin tykätyt kappaleet ja
  suosikkiartistit, enintään 10 satunnaisesti. Harmaana, kunnes on vähintään yksi tykkäys tai
  suosikkiartisti.
- Profiilin asetussivu (⚙ profiilin nimen vieressä): suosikkiartistit, tykätyt kappaleet sekä
  estetyt artistit ja kappaleet. Poisto ja eston peruminen.

## 2.1.0

- Joululauluesto kaikissa profiileissa ympäri vuoden: jonovahti poistaa kappaleet, joiden nimessä
  tai albumin nimessä on jokin estosanoista. Jokainen poisto näkyy lokissa.
- Estosanat `profiilit.yaml`-tiedoston `estosanat`-listassa. Jos lista puuttuu, käytetään
  oletuslistaa.
- Itse toivottu kappale (Toivo DJ:ltä) saa soida, vaikka siinä olisi estosana.

## 2.0.1

- Lokista pois Music Assistant -pyyntöjen rutiinirivit (jonovahti kyselee 4 s välein), jotta
  poistot, estot ja virheet erottuvat.

## 2.0.0

- Nyt soi -näkymään 👍 (tykkään) ja 💩 (en tykkää). Tiedot tallentuvat profiileittain
  tietokantaan, joka säilyy päivitysten yli.
- 💩 ohittaa kappaleen heti, eikä kappale soi kyseiselle profiilille enää. Kolmas 💩 samalle
  artistille estää artistin profiililta (ilmoituksessa Peru-nappi).
- Jonovahti poistaa jonosta profiilin estämät kappaleet ennen kuin ne soivat.
- Kuunteluhistoria profiileittain: kappale, artisti, aika ja kuunneltiinko loppuun.
- Muussa käytössä 👍 ja 💩 piilotetaan, eikä jonovahti koske jonoon.

## 1.2.2

- Logo ja aloitusnäytön kuvake: selaimen välilehden kuvake, Apple-kuvake ja
  `manifest.webmanifest`, jolla DJ:n voi lisätä puhelimen tai tabletin aloitusnäytölle.

## 1.2.1

- Nyt soi näytetään vain, kun DJ:n (Music Assistantin) jono oikeasti soi.
- Kun WiiM soittaa muuta lähdettä (esim. Tidal-sovelluksesta lähetettyä musiikkia, Spotifyä,
  AirPlayta tai linjatuloa), näytetään "Soitin on muussa käytössä", lähteen nimi ja kappale,
  jos Music Assistant tietää ne.
- Muussa käytössä tauko- ja seuraava-napit piilotetaan, eikä taustapalvelu lähetä niitä,
  jotta toisen kuuntelu ei katkea. "Soita seuraavaksi" -toive käynnistyy silloin radiona.

## 1.2.0

- Ensimmäinen Home Assistant -sovellusversio. Toiminnot samat kuin versiossa 1.1:
  lähtöpisteet, Nyt soi ja Toivo DJ:ltä.
- Asetukset sovelluksen asetussivulta, `profiilit.yaml` sovelluksen asetushakemistossa.
