# Cratedigger – Koti-DJ

Kotiverkon DJ, joka ohjaa Music Assistantia: valitse profiili ja lähtöpiste, ja Music Assistant
soittaa siitä loputonta radiota.

## Käyttöönotto

1. Luo token Music Assistantissa: **Settings → Profile → Long-lived access tokens → Create new
   token**. Anna tokenille nimi (esim. `cratedigger`) ja kopioi se heti talteen: se näytetään vain
   kerran. Liitä se sovelluksen asetuksiin (`ma_token`) ja käynnistä sovellus. Jos token puuttuu tai
   on väärä, Cratedigger avaa ohjesivun, joka kertoo, mitä tehdä.
2. Avaa **Cratedigger** Home Assistantin sivupalkista. Ensimmäisellä kerralla ohjattu aloitus
   pyytää profiilin nimen, soittimen ja 1–3 lähtöpistettä.
3. Profiileja, lähtöpisteitä ja soitinta voi muokata myöhemmin asetuksissa (⚙ etusivun
   yläkulmassa). Profiilin muutokset tallentuvat automaattisesti.

## Toivo DJ:ltä

Toivottu kappale soi nykyisen kappaleen jälkeen, ja sitten joko

- **…samankaltaista tästä eteenpäin**: jono jatkuu toiveesta lähtevänä radiona, tai
- **…takaisin nykyiseen kanavaan**: nykyinen jono jatkuu toiveen jälkeen.

Jos mikään ei soi DJ:n kautta (soitin on hiljaa tai muussa käytössä), toive alkaa heti radiona,
ja siitä kerrotaan. Cratedigger asettaa oman jononsa toiston pois päältä, kun se käynnistää
lähtöpisteen tai toiveen, jotta mikään kappale ei jää pyörimään. Myös sekoitus asetetaan pois, kun
Music Assistant sallii sen (radiojonon soidessa sekoitusta ei voi muuttaa).

## Kieli

Käyttöliittymä on englanniksi ja suomeksi. Oletuksena (**Automaattinen**) kieli seuraa selaimen
kieltä: suomenkielinen selain saa suomen, muut englannin. Kielen voi valita itse kohdasta
**Asetukset → Kieli / Language**: **English** tai **Suomi**. Valinta tallennetaan selaimeen, joten
jokainen puhelin tai tabletti voi käyttää omaa kieltään. Profiilien ja lähtöpisteiden nimet ovat
omiasi, eikä niitä käännetä.

[Kuvakaappaus: kieliasetus](https://github.com/Minskiist/cratedigger-homeDJ/blob/main/docs/screenshots/fi-settings.png)

## Suora portti (valinnainen)

Sivupalkki käyttää Home Assistantin kirjautumista. Puhelimen aloitusnäytön pikakuvake ja
esiasetukset (esim. WiiM) tarvitsevat lisäksi **suoran portin**: avaa sovelluksen sivulla **Verkko**,
kirjoita `8000` kohdan `8000/tcp` tyhjään kenttään, tallenna ja käynnistä sovellus uudelleen. Se on
oletuksena pois päältä, koska **suorassa portissa ei ole kirjautumista: kuka
tahansa kotiverkossa voi silloin ohjata musiikkia.** Kun portti on auki, Cratedigger aukeaa myös
osoitteesta `http://<home-assistant-kone>:8000`, ja asetussivu näyttää esiasetusosoitteet.

## Asetukset

- **Music Assistantin osoite** (`ma_url`): valinnainen. Tyhjänä Cratedigger etsii Music
  Assistant -sovelluksen Home Assistantin sisäverkosta. Jos haku ei onnistu, lokissa lukee siitä;
  anna silloin osoite, esim. `http://<palvelin>:8095`.
- **Music Assistantin tunniste** (`ma_token`): pakollinen. Long-lived token, luodaan Music
  Assistantissa kohdassa Settings → Profile → Long-lived access tokens → Create new token.
- **Soitin** (`ma_player`): soittimen nimi Music Assistantissa. Valinnainen: soittimen voi valita
  myös asetussivulla, ja se menee tämän asetuksen edelle. Ei tarvita, jos soittimia on vain yksi.
- **Estosanat / Blocked words**: kappaleet, joiden nimessä tai albumissa on estosana, poistetaan
  jonosta kaikissa profiileissa. Itse toivotut kappaleet saavat soida.
  - `block_holiday_music` (oletus pois): valmis joulumusiikkilista (suomi ja englanti).
  - `blocked_words`: omat sanat. Osittainen osuma riittää, kirjainkoolla ei väliä.

Asetusmuutos tulee voimaan, kun sovellus käynnistetään uudelleen. Estosanat näkyvät myös
Cratediggerin asetuksissa (Musiikki → Estosanat).

## Profiilit ja lähtöpisteet

Profiilit, lähtöpisteet ja siemenet ovat sovelluksen tietokannassa (`/data`, kuuluu
varmuuskopioihin), ja niitä muokataan asetussivulla. Siemenet (artistit ja soittolistat) haetaan
Music Assistantin haulla. Profiilin poisto poistaa myös sen tykkäykset, estot, suosikkiartistit ja
historian, joten se vahvistetaan erikseen.

Profiilit voi myös tuoda tiedostosta `profiilit.yaml` sovelluksen asetushakemistossa
(`/app_configs/<repo>_cratedigger/`, vanhemmissa Home Assistant -versioissa
`/addon_configs/<repo>_cratedigger/`): se tuodaan kerran, jos tietokannassa ei vielä ole
profiileja. Malli: [`profiilit.example.yaml`](https://github.com/Minskiist/cratedigger-homeDJ/blob/main/cratedigger/profiilit.example.yaml).

Profiilikohtaiset asetukset (asetussivulla tai tiedostossa):

- `allow_provider_favorites` (oletus pois): saako profiili lisätä kappaleita ja artisteja
  musiikkipalvelun suosikkeihin. Vain lisäys: poisto Cratediggerissä ei koskaan poista suosikkia
  palvelusta. Näkyy vain, jos musiikkipalvelu tukee suosikkeja. Tykkäys tai suosikkiartisti
  tallentuu Cratediggeriin aina, vaikka palvelu ei hyväksyisi sitä.
- `discovery` (oletus päällä): ✨ Yllätä minut – uutta musiikkia lähellä profiilin makua. Se tarvitsee
  muutaman tykkäyksen tai suosikkiartistin (tai lähdesoittolistan) ja musiikkipalvelun, joka tarjoaa
  samankaltaisia artisteja; muuten tiili on harmaa ja syy kerrotaan.
- `discovery_source_playlist` (valinnainen): soittolista, josta Yllätä minut hakee lähtöartistit.
  Ilman sitä käytetään profiilin tykkäyksiä ja suosikkiartisteja.

## Esiasetukset (esim. WiiM-kaukosäädin)

Jokaisen lähtöpisteen voi käynnistää osoitteesta `http://<kone>:8000/esiasetus/<profiili>/<lähtöpiste>`
tai englanninkielisestä rinnakkaisosoitteesta `/preset/<profiili>/<lähtöpiste>`. Automaattiset
lähtöpisteet ovat `yllata-minut` ja `tykatyt` (englanniksi `surprise-me` ja `liked`); nimet
"Surprise me" ja "Liked" on varattu. Kaikki osoitteet
näkyvät asetussivulla kopioitavina sekä sivuilla `/esiasetus` ja `/preset`. Osoitteet toimivat vain,
kun suora portti on päällä. Profiilin tunniste osoitteessa ei muutu, vaikka profiilin nimeäisi
uudelleen; lähtöpisteen uudelleennimeäminen sen sijaan muuttaa osoitteen. Lähtöpisteen nimestä tulee osoitteeseen pienet
kirjaimet ilman ääkkösiä, ja välilyönnit muuttuvat viivoiksi.

Tallennus WiiM Home -sovelluksessa: Open Network Stream → Add Stream → Stream URL, sitten stream
esiasetukseen. Painettaessa WiiM lopettaa nykyisen toiston ja yrittää muutaman sekunnin soittaa
osoitetta. Sen jälkeen Cratedigger käynnistää lähtöpisteen, eli musiikki alkaa noin 5–10 sekunnissa.


## Siirto toisesta asennuksesta (tai Koti-DJ:stä)

Jos tietokantaa ei vielä ole ja asetushakemiston kansiossa `migrate/` on `cratedigger.sqlite3`
(toisesta Cratedigger-asennuksesta, esim. paikallisesta) tai vanhan Koti-DJ:n `koti-dj.sqlite3`, se
siirretään ensimmäisessä käynnistyksessä: profiilit, lähtöpisteet, tykkäykset, estot,
suosikkiartistit, historia ja valittu soitin. Siirretty tiedosto nimetään `.siirretty`-päätteiseksi,
joten siirto tehdään vain kerran.

## Lisenssit

Fontti Outfit: SIL Open Font License 1.1 (`static/fonts/OFL.txt`), Copyright 2021 The Outfit
Project Authors.
