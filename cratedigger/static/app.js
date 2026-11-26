// Cratedigger (Koti-DJ) – käyttöliittymän logiikka (ei kehyksiä). Ulkoasu 3.2.0.
"use strict";

const $ = (id) => document.getElementById(id);
const PAIVITYSVALI_MS = 3000;     // Nyt soi
const MINI_PAIVITYSVALI_MS = 5000; // mini-soitin aloitusnäkymässä
const HAKUVIIVE_MS = 450;
const PALLOVARIT = ["#FF8A3D", "#A98BFF", "#F6F0E8"];

let profiilit = [];
let valittuProfiili = null;
let viimeisinTila = null;
let paivitysajastin = null;
let miniajastin = null;
let aaniLahetysajastin = null;
let aaniSaadetaan = false;

// ---------- apurit ----------

async function api(polku, valinnat = {}) {
  const vastaus = await fetch(polku, { headers: { "Content-Type": "application/json" }, ...valinnat });
  if (!vastaus.ok) {
    let viesti = `Virhe ${vastaus.status}`;
    try {
      viesti = virheteksti((await vastaus.json()).detail) || viesti;
    } catch (_) {}
    throw new Error(viesti);
  }
  return vastaus.json();
}

// FastAPI:n virhe luettavaksi: detail on tekstiä tai (422) lista {loc, msg} -olioita.
function virheteksti(d) {
  if (typeof d === "string") return d;
  if (Array.isArray(d)) {
    const osat = d.map((v) => {
      if (typeof v === "string") return v;
      const kentta = Array.isArray(v?.loc) ? v.loc.filter((o) => o !== "body").join(".") : "";
      const msg = v?.msg || JSON.stringify(v);
      return kentta ? `${kentta}: ${msg}` : msg;
    });
    return osat.length ? `Virheellinen pyyntö (${osat.join("; ")})` : "";
  }
  if (d && typeof d === "object") return d.msg || JSON.stringify(d);
  return "";
}
const post = (polku, data) => api(polku, { method: "POST", body: JSON.stringify(data ?? {}) });
const put = (polku, data) => api(polku, { method: "PUT", body: JSON.stringify(data ?? {}) });
const poista = (polku) => api(polku, { method: "DELETE" });
const enc = encodeURIComponent;

function el(tagi, luokka, teksti) {
  const e = document.createElement(tagi);
  if (luokka) e.className = luokka;
  if (teksti !== undefined && teksti !== null) e.textContent = teksti;
  return e;
}

function ikoni(nimi, koko = 18, luokka = "") {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("width", koko);
  svg.setAttribute("height", koko);
  svg.setAttribute("aria-hidden", "true");
  if (luokka) svg.setAttribute("class", luokka);
  const use = document.createElementNS(ns, "use");
  use.setAttribute("href", `#i-${nimi}`);
  svg.append(use);
  return svg;
}

function nappi(sisalto, luokka, toiminto) {
  const b = el("button", luokka);
  b.type = "button";
  b.append(...(Array.isArray(sisalto) ? sisalto : [sisalto]));
  if (toiminto) b.addEventListener("click", toiminto);
  return b;
}

function pallo(p, luokka = "") {
  const i = Math.max(0, profiilit.findIndex((x) => x.id === p.id));
  const s = el("span", `pallo ${luokka}`, (p.nimi || "?").charAt(0).toUpperCase());
  s.style.background = PALLOVARIT[i % PALLOVARIT.length];
  return s;
}

function aika(s) {
  if (typeof s !== "number" || !isFinite(s) || s < 0) return "";
  s = Math.floor(s);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

let ilmoitusajastin = null;
function ilmoita(teksti, virhe = false, kesto = 4500, toimintonappi = null) {
  const ruutu = $("ilmoitus");
  $("ilmoitus-teksti").textContent = teksti;
  const n = $("ilmoitus-nappi");
  n.hidden = !toimintonappi;
  n.onclick = null;
  if (toimintonappi) {
    n.textContent = toimintonappi.teksti;
    n.onclick = () => {
      ruutu.hidden = true;
      toimintonappi.toiminto();
    };
  }
  ruutu.classList.toggle("virhe", virhe);
  ruutu.hidden = false;
  clearTimeout(ilmoitusajastin);
  ilmoitusajastin = setTimeout(() => (ruutu.hidden = true), kesto);
}

// Suomen taivutus profiilin nimelle: "Annalta", "Samilta", "Yhdessä-profiililta"
function taivuta(nimi, paate) {
  if (!nimi) return "";
  if (nimi === "Yhdessä") return `Yhdessä-profiili${paate}`;
  return /[aeiouyäö]$/i.test(nimi) ? `${nimi}${paate}` : `${nimi}i${paate}`;
}

// Poisto vahvistetaan: ensimmäinen painallus näyttää kysymyksen ja Poista/Peru-napit.
function poistolinkki(kehys, teksti, kysymys, toiminto) {
  kehys.replaceChildren(nappi(teksti, "poistolinkki", () => {
    const vahvista = nappi("Poista", "poistonappi", async () => {
      vahvista.disabled = true;
      try {
        await toiminto();
      } catch (e) {
        ilmoita(e.message, true);
        poistolinkki(kehys, teksti, kysymys, toiminto);
      }
    });
    const peru = nappi("Peru", "perunappi", () => poistolinkki(kehys, teksti, kysymys, toiminto));
    const napit = el("div", "poistonapit");
    napit.append(vahvista, peru);
    kehys.replaceChildren(el("p", "poistokysymys", kysymys), napit);
  }));
}

// Ryhmän rivi: nimi, lisäteksti ja oikealle arvo + nuoli.
function rivi({ nimi, lisa, arvo, alku, toiminto, nuoli = true, luokka = "" }) {
  const r = nappi([], `rivi ${luokka}`, toiminto);
  if (alku) r.append(alku);
  if (lisa) {
    const t = el("span", "rivi-tekstit");
    t.append(el("span", "rivi-nimi", nimi), el("span", "rivi-lisa", lisa));
    r.append(t);
  } else {
    r.append(el("span", "rivi-nimi", nimi));
  }
  if (arvo !== undefined || nuoli) {
    const a = el("span", "rivi-arvo", arvo ?? "");
    if (nuoli) a.append(ikoni("eteen"));
    r.append(a);
  }
  return r;
}

function lisaysrivi(teksti, toiminto) {
  const r = nappi([ikoni("plus", 22), el("span", "rivi-nimi", teksti)], "rivi rivi-lisays", toiminto);
  return r;
}

// ---------- näkymät ----------

const NAKYMAT = ["aloitus", "nyt", "toive", "suosikki", "asetukset", "hallinta", "esiasetukset",
                 "estosanat", "profiilimuokkaus", "lahtopistemuokkaus", "opas"];
let nykyinenNakyma = "aloitus";

function nayta(nakyma) {
  nykyinenNakyma = nakyma;
  for (const n of NAKYMAT) $(n).hidden = n !== nakyma;
  window.scrollTo(0, 0);
  lopetaPaivitys();
  if (nakyma === "nyt") aloitaPaivitys();
  if (nakyma === "aloitus") aloitaMini();
}

// ---------- Kuka kuuntelee ----------

function piirraProfiilit() {
  const kehys = $("profiilit");
  kehys.replaceChildren();
  for (const p of profiilit) {
    const t = el("span", "profiili-tekstit");
    t.append(el("span", "profiili-nimi", p.nimi));
    if (p.kuvaus) t.append(el("span", "profiili-kuvaus", p.kuvaus));
    kehys.append(nappi([pallo(p), t, ikoni("eteen", 20)], "profiili", () => valitseProfiili(p)));
  }
}

function valitseProfiili(p) {
  valittuProfiili = p;
  $("valittu-profiili").textContent = p.nimi;
  $("valittu-pallo").replaceWith(Object.assign(pallo(p, "pallo-iso"), { id: "valittu-pallo" }));
  piirraLahtopisteet(p);
  $("vaihe-kuka").hidden = true;
  $("vaihe-mista").hidden = false;
  window.scrollTo(0, 0);
  paivitaProfiilit(); // Tykätyt voi olla muuttunut (👍 tai suosikkiartisti)
}

function takaisinProfiileihin() {
  valittuProfiili = null;
  $("vaihe-mista").hidden = true;
  $("vaihe-kuka").hidden = false;
}

// ---------- Mistä lähdetään ----------

let kaynnistysKesken = false; // lähtöpisteitä ei voi painaa uudelleen ennen kuin edellinen on valmis

function piirraLahtopisteet(p) {
  const kehys = $("lahtopisteet");
  kehys.replaceChildren();
  // Yllätä minut ja Tykätyt ensin (mallin mukaan), sitten omat lähtöpisteet.
  const jarjestys = [...p.lahtopisteet.filter((l) => l.yllatys), ...p.lahtopisteet.filter((l) => l.tykatyt),
                     ...p.lahtopisteet.filter((l) => !l.yllatys && !l.tykatyt)];
  for (const l of jarjestys) {
    const luokka = l.yllatys ? "yllatys" : l.tykatyt ? "tykatyt" : "";
    const tekstit = el("span", "tiili-tekstit");
    const lisa = l.yllatys ? "Uutta lähellä makuasi"
      : l.tykatyt ? (l.kaytettavissa ? "Tykkäämäsi kappaleet" : "Tykkää ensin kappaleista")
      : l.satunnainen ? "Jokin muista lähtöpisteistä"
      : l.siemenet || "Ei vielä siemeniä";
    tekstit.append(el("span", "tiili-nimi", l.nimi), el("span", "tiili-lisa", lisa));
    const sisalto = [];
    if (l.yllatys) sisalto.push(ikoni("kipina", 22));
    if (l.tykatyt) sisalto.push(ikoni("sydan", 22));
    sisalto.push(tekstit);
    const t = nappi(sisalto, `tiili ${luokka}`);
    t.disabled = !l.kaytettavissa || kaynnistysKesken;
    t.addEventListener("click", () => kaynnista(l.nimi, t));
    kehys.append(t);
  }
}

async function paivitaProfiilit() {
  try {
    profiilit = await api("api/profiilit");
    if (valittuProfiili) {
      const p = profiilit.find((x) => x.id === valittuProfiili.id);
      if (p) {
        valittuProfiili = p;
        piirraLahtopisteet(p);
      }
    }
  } catch (_) {}
}

// Profiilit uudelleen kaikkialle muutosten jälkeen (asetussivu).
async function paivitaKaikki() {
  profiilit = await api("api/profiilit");
  piirraProfiilit();
  if (valittuProfiili) {
    const p = profiilit.find((x) => x.id === valittuProfiili.id);
    if (p) {
      valittuProfiili = p;
      $("valittu-profiili").textContent = p.nimi;
      piirraLahtopisteet(p);
    } else {
      takaisinProfiileihin();
    }
  }
}

async function kaynnista(lahtopiste, tiili) {
  if (kaynnistysKesken) return;
  kaynnistysKesken = true;
  const profiili = valittuProfiili;
  const yllatys = profiili.lahtopisteet.find((l) => l.nimi === lahtopiste)?.yllatys;
  document.querySelectorAll(".tiili").forEach((b) => (b.disabled = true));
  tiili.classList.add("kaynnistyy");
  if (yllatys) ilmoita("Kootaan yllätystä, tämä kestää noin puoli minuuttia…", false, 120000);
  try {
    const tulos = await post("api/kaynnista", { profiili: profiili.id, lahtopiste });
    if (yllatys) $("ilmoitus").hidden = true;
    $("nyt-lahde").textContent = `${tulos.profiili} · ${tulos.lahtopiste}`;
    nayta("nyt");
    if (tulos.puuttuvat.length) {
      ilmoita(`Ei löytynyt: ${tulos.puuttuvat.map((s) => s.split(": ")[1]).join(", ")}`, false, 7000);
    }
  } catch (e) {
    ilmoita(`Käynnistys epäonnistui: ${e.message}`, true, 7000);
  } finally {
    kaynnistysKesken = false;
    tiili.classList.remove("kaynnistyy");
    if (valittuProfiili) piirraLahtopisteet(valittuProfiili);
  }
}

// ---------- mini-soitin ----------

function aloitaMini() {
  clearInterval(miniajastin);
  tarkistaSoiko();
  miniajastin = setInterval(tarkistaSoiko, MINI_PAIVITYSVALI_MS);
}

async function tarkistaSoiko() {
  try {
    piirraMini(await api("api/nyt"));
  } catch (_) {
    $("minisoitin").hidden = true;
  }
}

function piirraMini(t) {
  viimeisinTila = t;
  const mini = $("minisoitin");
  const dj = t.kaytto === "dj" && t.kappale;
  const muu = t.kaytto === "muu";
  mini.hidden = !(dj || muu);
  if (mini.hidden) return;
  mini.classList.toggle("muussa-kaytossa", muu);
  $("minisoitin-otsake").textContent = muu ? "Soitin muussa käytössä"
    : t.profiili ? `Nyt soi · ${t.profiili}` : "Nyt soi";
  $("minisoitin-kappale").textContent =
    t.kappale ? `${t.kappale}${t.artisti ? " – " + t.artisti : ""}` : (t.lahde_nimi || "");
  const kansi = $("minisoitin-kansi");
  if (t.kansikuva) {
    if (kansi.getAttribute("src") !== t.kansikuva) kansi.src = t.kansikuva;
    kansi.hidden = false;
  } else {
    kansi.hidden = true;
  }
  const n = $("minisoitin-nappi");
  n.hidden = !dj;
  const soi = t.tila === "playing";
  n.setAttribute("aria-label", soi ? "Tauko" : "Jatka");
  n.replaceChildren(ikoni(soi ? "tauko" : "soita", 22));
}

// ---------- Nyt soi ----------

function asetaAanipalkki(taso) {
  $("aani").value = taso;
  $("aani-arvo").textContent = String(taso);
}

// Soittimen käyttötila taustapalvelulta (api/nyt, kenttä "kaytto"):
// "dj" = DJ:n jono soi, "muu" = soitin muussa käytössä, "ei_toistoa", "ei_saatavilla"
function piirraNyt(t) {
  viimeisinTila = t;
  const dj = t.kaytto === "dj";
  const muu = t.kaytto === "muu";
  const soi = t.tila === "playing";

  $("muu-kaytto").hidden = !muu;
  if (muu) {
    $("muu-kaytto-lahde").textContent = t.lahde_nimi
      ? `Lähde: ${t.lahde_nimi}`
      : "Esimerkiksi Tidal-sovelluksesta lähetetty musiikki. DJ ei ohjaa sitä.";
  }
  // Ohjaimet, 👍 ja 💩 vain DJ:n omalle jonolle, ettei toisen kuuntelua katkaista.
  document.querySelector("#nyt .ohjaimet").hidden = !dj;
  document.querySelector("#nyt .edistyminen").hidden = !dj;
  if (!arvioLahetys) {
    $("tykkaa").classList.toggle("valittu", !!t.tykatty);
    $("tykkaa").setAttribute("aria-pressed", String(!!t.tykatty));
  }
  // "Tidal-suosikkeihin" vain profiileille, joilla allow_provider_favorites, ja vain ennen tykkäystä.
  const lupa = profiilit.find((p) => p.id === t.profiili_id)?.tidal_suosikit;
  const chip = $("tidal-valinta");
  chip.hidden = !(dj && lupa && !t.tykatty);
  if (chip.hidden) chip.setAttribute("aria-pressed", "false");

  const tyhjaTeksti = { muu: "Kappaletta ei tiedetä", ei_saatavilla: "Soitin ei vastaa" }[t.kaytto] || "Ei toistoa";
  $("kappale").textContent = t.kappale || tyhjaTeksti;
  $("artisti").textContent = [t.artisti, t.albumi].filter(Boolean).join(" · ");
  $("nyt-lahde").textContent = dj && t.profiili && t.lahtopiste ? `${t.profiili} · ${t.lahtopiste}` : "";

  const kansi = $("kansi");
  if (t.kansikuva) {
    if (kansi.getAttribute("src") !== t.kansikuva) kansi.src = t.kansikuva;
    kansi.hidden = false;
    $("kansi-tyhja").hidden = true;
  } else {
    kansi.hidden = true;
    $("kansi-tyhja").hidden = false;
  }
  // Levy pyörii vain, kun DJ:n musiikki soi (tauolla ja muussa käytössä paikallaan).
  $("levy-alue").classList.toggle("paikallaan", !(dj && soi));

  $("ikoni-tauko").hidden = !soi;
  $("ikoni-soita").hidden = soi;
  $("tauko-jatka").setAttribute("aria-label", soi ? "Tauko" : "Jatka");

  const osuus = t.kesto ? Math.min(100, (100 * (t.kulunut || 0)) / t.kesto) : 0;
  $("edistyminen-palkki").style.width = `${osuus}%`;
  $("aika-kulunut").textContent = aika(t.kulunut);
  $("aika-kesto").textContent = aika(t.kesto);

  if (!aaniSaadetaan && typeof t.aanenvoimakkuus === "number") asetaAanipalkki(t.aanenvoimakkuus);
}

async function paivitaNyt() {
  try {
    piirraNyt(await api("api/nyt"));
  } catch (e) {
    $("kappale").textContent = "Yhteys katkesi";
    $("artisti").textContent = e.message;
  }
}

function aloitaPaivitys() {
  paivitaNyt();
  paivitysajastin = setInterval(paivitaNyt, PAIVITYSVALI_MS);
}

function lopetaPaivitys() {
  clearInterval(paivitysajastin);
  clearInterval(miniajastin);
  paivitysajastin = miniajastin = null;
}

async function ohjaa(toiminto, jalkeen = paivitaNyt) {
  try {
    await post(`api/ohjaus/${toiminto}`);
    setTimeout(jalkeen, 600);
  } catch (e) {
    ilmoita(e.message, true);
  }
}

function lahetaAani(taso, viive = 250) {
  asetaAanipalkki(taso);
  aaniSaadetaan = true;
  clearTimeout(aaniLahetysajastin);
  aaniLahetysajastin = setTimeout(async () => {
    try {
      await post("api/aanenvoimakkuus", { taso });
    } catch (e) {
      ilmoita(e.message, true);
    } finally {
      aaniSaadetaan = false;
    }
  }, viive);
}

// ---------- 👍 ja 💩 ----------

let arvioLahetys = false;
const TIDAL_PYSYY = "Poistettu DJ:n tykätyistä. Tidal-suosikki pysyy, poista se tarvittaessa Tidal-sovelluksesta.";

// Kenen tykkäys: profiili, jonka alla nykyinen musiikki käynnistettiin.
function arvioProfiili() {
  return viimeisinTila?.profiili_id ?? valittuProfiili?.id ?? null;
}

async function tykkaa() {
  const profiili = arvioProfiili();
  if (!profiili) {
    ilmoita("Käynnistä musiikki ensin jostain profiilista, niin tiedän, kenen tykkäys on.", true);
    return;
  }
  const b = $("tykkaa");
  const uusi = !b.classList.contains("valittu");
  arvioLahetys = true;
  b.classList.toggle("valittu", uusi);
  b.disabled = true;
  const chip = $("tidal-valinta");
  const tidal = !chip.hidden && chip.getAttribute("aria-pressed") === "true" && uusi;
  try {
    const tulos = await post("api/tykkaa", { profiili, uri: viimeisinTila?.uri, tidal });
    b.classList.toggle("valittu", tulos.tykatty);
    b.setAttribute("aria-pressed", String(tulos.tykatty));
    chip.setAttribute("aria-pressed", "false");
    if (tulos.tykatty) {
      ilmoita(tulos.tidal ? `👍 Tykätty ja lisätty Tidal-suosikkeihin: ${tulos.kappale}`
                          : `👍 Tykätty: ${tulos.kappale}`, false, 3000);
    } else if (tulos.tidal_pysyy) {
      ilmoita(TIDAL_PYSYY, false, 8000);
    } else {
      ilmoita(`Tykkäys peruttu: ${tulos.kappale}`, false, 2500);
    }
  } catch (e) {
    b.classList.toggle("valittu", !uusi);
    ilmoita(e.message, true);
  } finally {
    arvioLahetys = false;
    b.disabled = false;
  }
}

async function enTykkaa() {
  const profiili = arvioProfiili();
  if (!profiili) {
    ilmoita("Käynnistä musiikki ensin jostain profiilista, niin tiedän, kenen esto on.", true);
    return;
  }
  const b = $("en-tykkaa");
  b.disabled = true;
  try {
    const tulos = await post("api/en-tykkaa", { profiili, uri: viimeisinTila?.uri });
    if (tulos.estetty_artisti) {
      ilmoita(`Artisti ${tulos.estetty_artisti} estetty ${taivuta(tulos.profiili_nimi, "lta")}.`, false, 10000, {
        teksti: "Peru",
        toiminto: () => peruArtistiesto(profiili, tulos.artistiavain, tulos.estetty_artisti),
      });
    } else {
      ilmoita(`💩 Ohitettu. ${tulos.kappale} ei soi enää ${taivuta(tulos.profiili_nimi, "lle")}.`, false, 3500);
    }
    setTimeout(paivitaNyt, 800);
  } catch (e) {
    ilmoita(e.message, true);
  } finally {
    b.disabled = false;
  }
}

async function peruArtistiesto(profiili, artistiavain, nimi) {
  try {
    await post("api/estot/artisti/peru", { profiili, artistiavain });
    ilmoita(`Artistin ${nimi} esto peruttu.`, false, 3000);
  } catch (e) {
    ilmoita(e.message, true);
  }
}

function vaihdaLappu(b) {
  b.setAttribute("aria-pressed", String(b.getAttribute("aria-pressed") !== "true"));
}

// ---------- hakutulosten rivit ----------

function kansikuva(url, luokka = "tulos-kansi") {
  if (!url) return el("span", `kuvio ${luokka}`);
  const k = el("img", luokka);
  k.alt = "";
  k.loading = "lazy";
  k.src = url;
  return k;
}

// Tulosrivi "Lisää"-napilla (suosikkiartisti, lähtöpisteen siemenet).
function lisaystulos({ kuva, nimi, lisa, lisatty, toiminto }) {
  const li = el("li", "tulos");
  const r = el("div", "tulos-rivi");
  const t = el("span", "tulos-tekstit");
  t.append(el("span", "tulos-nimi", nimi));
  if (lisa) t.append(el("span", "tulos-lisa", lisa));
  const b = nappi(lisatty ? "Lisätty" : "Lisää", "lisaysnappi");
  b.disabled = !!lisatty;
  b.setAttribute("aria-label", `${lisatty ? "Lisätty" : "Lisää"}: ${nimi}`);
  b.addEventListener("click", async () => {
    b.disabled = true;
    try {
      await toiminto();
      b.textContent = "Lisätty";
    } catch (e) {
      b.disabled = false;
      ilmoita(e.message, true);
    }
  });
  r.append(kansikuva(kuva), t, b);
  li.append(r);
  return li;
}

// ---------- Lisää suosikkiartisti ----------

let suosikkiHakuajastin = null;
let suosikkiHakulaskuri = 0;

function avaaSuosikki() {
  if (!valittuProfiili) return;
  $("suosikki-profiili").textContent = `${taivuta(valittuProfiili.nimi, "n")} suosikkiartistit: DJ soittaa niitä Tykätyissä.`;
  $("suosikki-haku").value = "";
  $("suosikki-tidal").hidden = !valittuProfiili.tidal_suosikit; // allow_provider_favorites
  $("suosikki-tidal").setAttribute("aria-pressed", "false");
  $("suosikki-tulokset").replaceChildren();
  suosikkiTila("");
  nayta("suosikki");
  $("suosikki-haku").focus();
}

function suosikkiTila(teksti) {
  $("suosikki-tila").textContent = teksti;
  $("suosikki-tila").hidden = !teksti;
}

async function haeArtistit() {
  clearTimeout(suosikkiHakuajastin);
  const haku = $("suosikki-haku").value.trim();
  const tunnus = ++suosikkiHakulaskuri;
  if (!haku) {
    $("suosikki-tulokset").replaceChildren();
    suosikkiTila("");
    return;
  }
  suosikkiTila("Haetaan…");
  try {
    const { artistit } = await api(`api/haku/artistit?q=${enc(haku)}&profiili=${enc(valittuProfiili.id)}`);
    if (tunnus !== suosikkiHakulaskuri) return;
    const lista = $("suosikki-tulokset");
    lista.replaceChildren(...artistit.map((a) => lisaystulos({
      kuva: a.kansikuva, nimi: a.nimi, lisatty: a.suosikki,
      toiminto: () => lisaaSuosikki(a),
    })));
    suosikkiTila(artistit.length ? "" : "Ei löytynyt. Kokeile toista kirjoitusasua.");
  } catch (e) {
    if (tunnus !== suosikkiHakulaskuri) return;
    suosikkiTila(`Haku epäonnistui: ${e.message}`);
  }
}

async function lisaaSuosikki(a) {
  const chip = $("suosikki-tidal");
  const tidal = !chip.hidden && chip.getAttribute("aria-pressed") === "true";
  const tulos = await post("api/suosikkiartistit", { profiili: valittuProfiili.id, nimi: a.nimi, uri: a.uri, tidal });
  chip.setAttribute("aria-pressed", "false");
  const tidalTeksti = tulos.tidal ? " ja Tidal-suosikkeihin" : "";
  ilmoita(tulos.lisatty
    ? `${a.nimi} lisätty ${taivuta(valittuProfiili.nimi, "n")} suosikkiartisteihin${tidalTeksti}.`
    : `${a.nimi} on jo suosikeissa${tulos.tidal ? " (lisätty nyt myös Tidal-suosikkeihin)" : ""}.`, false, 3500);
}

// ---------- Tykkäykset ja estot (profiilin tiedot) ----------

let tiedotProfiili = null; // {id, nimi}
let tiedotPaluu = "profiilimuokkaus";

async function avaaAsetukset(profiili, paluu) {
  tiedotProfiili = profiili;
  tiedotPaluu = paluu;
  $("asetukset-otsikko").textContent = `${taivuta(profiili.nimi, "n")} tykkäykset ja estot`;
  $("asetukset-paluu").textContent = paluu === "profiilimuokkaus" ? profiili.nimi : "Takaisin";
  $("asetukset-sisalto").replaceChildren();
  nayta("asetukset");
  await piirraAsetukset();
}

async function piirraAsetukset() {
  const profiili = tiedotProfiili.id;
  let t;
  try {
    t = await api(`api/profiili/${enc(profiili)}`);
  } catch (e) {
    ilmoita(`Tietoja ei saatu: ${e.message}`, true);
    return;
  }
  const osiot = [
    { otsikko: "Suosikkiartistit", tyhja: "Ei vielä suosikkiartisteja. Lisää niitä napilla Suosikkiartisti.",
      rivit: t.suosikkiartistit.map((r) => ({ teksti: r.nimi, avain: r.avain })),
      nappi: "Poista", polku: "api/suosikkiartistit/poista" },
    { otsikko: "Tykätyt kappaleet", tyhja: "Ei vielä tykkäyksiä. Paina 👍 Nyt soi -näkymässä.",
      rivit: t.tykkaykset.map((r) => ({ teksti: r.kappale, lisa: r.artisti, avain: r.avain })),
      nappi: "Poista", polku: "api/tykkaykset/poista" },
    { otsikko: "Estetyt artistit", tyhja: "Ei estettyjä artisteja.",
      rivit: t.estetyt_artistit.map((r) => ({ teksti: r.nimi, avain: r.avain })),
      nappi: "Peru esto", polku: "api/estot/artisti/peru", kentta: "artistiavain" },
    { otsikko: "Estetyt kappaleet", tyhja: "Ei estettyjä kappaleita.",
      rivit: t.estetyt_kappaleet.map((r) => ({ teksti: r.kappale, lisa: r.artisti, avain: r.avain })),
      nappi: "Peru esto", polku: "api/estot/kappale/peru" },
  ];
  const sisalto = $("asetukset-sisalto");
  sisalto.replaceChildren();
  for (const o of osiot) {
    const osio = el("div");
    osio.append(el("h2", "ryhmaotsikko", `${o.otsikko} (${o.rivit.length})`));
    const ryhma = el("div", "ryhma");
    ryhma.style.marginTop = "14px";
    if (!o.rivit.length) ryhma.append(el("p", "ryhma-tyhja", o.tyhja));
    for (const r of o.rivit) {
      const b = nappi(o.nappi, "rivi-toiminto", async () => {
        b.disabled = true;
        try {
          const tulos = await post(o.polku, { profiili, [o.kentta || "avain"]: r.avain });
          if (tulos.tidal_pysyy) {
            ilmoita(o.polku.includes("suosikkiartistit")
              ? "Poistettu DJ:n suosikkiartisteista. Tidal-suosikki pysyy, poista se tarvittaessa Tidal-sovelluksesta."
              : TIDAL_PYSYY, false, 8000);
          }
          await piirraAsetukset();
        } catch (e) {
          b.disabled = false;
          ilmoita(e.message, true);
        }
      });
      const rr = el("div", "rivi");
      const tekstit = el("span", "rivi-tekstit");
      tekstit.append(el("span", "rivi-nimi", r.teksti));
      if (r.lisa) tekstit.append(el("span", "rivi-lisa", r.lisa));
      rr.append(tekstit, b);
      ryhma.append(rr);
    }
    osio.append(ryhma);
    sisalto.append(osio);
  }
}

// ---------- Toivo DJ:ltä ----------

let toiveProfiili = null;      // profiilin id, jonka alla toive tehdään
let toivePaluu = "aloitus";    // näkymä, johon Takaisin palaa
let hakuajastin = null;
let hakulaskuri = 0;           // vanhentuneiden hakuvastausten ohitus

async function avaaToive(mista) {
  toivePaluu = mista;
  // Profiili: aloitusnäkymässä valittu, muuten se, jonka alla nykyinen musiikki käynnistettiin.
  toiveProfiili = valittuProfiili?.id ?? viimeisinTila?.profiili_id ?? toiveProfiili;
  piirraToiveProfiilit();
  $("toive-haku").value = "";
  $("toive-tulokset").replaceChildren();
  naytaToiveTila(toiveProfiili ? "" : "Valitse ensin, kenen toive.");
  nayta("toive");
  $("toive-haku").focus();
  try {
    viimeisinTila = await api("api/nyt"); // soiko DJ: vaikuttaa toivevalintojen ohjeeseen
  } catch (_) {}
}

function piirraToiveProfiilit() {
  const kehys = $("toive-profiilit");
  kehys.replaceChildren();
  for (const p of profiilit) {
    const b = nappi(p.nimi, "valintalappu", () => {
      toiveProfiili = p.id;
      piirraToiveProfiilit();
      naytaToiveTila("");
      if ($("toive-haku").value.trim()) hae();
    });
    b.setAttribute("role", "radio");
    b.setAttribute("aria-checked", String(p.id === toiveProfiili));
    kehys.append(b);
  }
}

function naytaToiveTila(teksti) {
  $("toive-tila").textContent = teksti;
  $("toive-tila").hidden = !teksti;
}

function ajastaHaku() {
  clearTimeout(hakuajastin);
  hakuajastin = setTimeout(hae, HAKUVIIVE_MS);
}

async function hae() {
  clearTimeout(hakuajastin);
  const haku = $("toive-haku").value.trim();
  const tunnus = ++hakulaskuri;
  if (!haku) {
    $("toive-tulokset").replaceChildren();
    naytaToiveTila("");
    return;
  }
  if (!toiveProfiili) {
    naytaToiveTila("Valitse ensin, kenen toive.");
    return;
  }
  naytaToiveTila("Haetaan…");
  try {
    const { kappaleet } = await api(`api/haku?q=${enc(haku)}&profiili=${enc(toiveProfiili)}`);
    if (tunnus !== hakulaskuri) return;
    piirraTulokset(kappaleet);
    naytaToiveTila(kappaleet.length ? "" : "Ei löytynyt. Kokeile toista kirjoitusasua.");
  } catch (e) {
    if (tunnus !== hakulaskuri) return;
    $("toive-tulokset").replaceChildren();
    naytaToiveTila(`Haku epäonnistui: ${e.message}`);
  }
}

function piirraTulokset(kappaleet) {
  const lista = $("toive-tulokset");
  lista.replaceChildren();
  for (const k of kappaleet) {
    const li = el("li", "tulos");
    const t = el("span", "tulos-tekstit");
    t.append(el("span", "tulos-nimi", k.versio ? `${k.kappale} (${k.versio})` : k.kappale),
             el("span", "tulos-lisa", [k.artisti, k.albumi].filter(Boolean).join(" · ")));
    const r = nappi([kansikuva(k.kansikuva), t], "tulos-rivi");
    r.setAttribute("aria-expanded", "false");

    const valinnat = el("div", "toivevalinnat");
    valinnat.hidden = true;
    const eiSoi = viimeisinTila && viimeisinTila.kaytto !== "dj";
    valinnat.append(
      el("span", "toivevalinnat-ohje", eiSoi
        ? "Mikään ei soi DJ:n kautta, joten toive alkaa heti, ja sitten…"
        : "Soi nykyisen kappaleen jälkeen, ja sitten…"),
      nappi([ikoni("kipina", 20), "…samankaltaista tästä eteenpäin"], "toivenappi toivenappi-ensisijainen",
            () => toivo(k, "samankaltainen", valinnat)),
      nappi([ikoni("paluu", 20), "…takaisin nykyiseen kanavaan"], "toivenappi",
            () => toivo(k, "kanava", valinnat)),
    );
    if (eiSoi) valinnat.lastChild.hidden = true; // ei kanavaa, johon palata

    r.addEventListener("click", () => {
      const auki = !valinnat.hidden;
      lista.querySelectorAll(".tulos").forEach((e) => e.classList.remove("auki"));
      lista.querySelectorAll(".toivevalinnat").forEach((e) => (e.hidden = true));
      lista.querySelectorAll(".tulos-rivi").forEach((e) => e.setAttribute("aria-expanded", "false"));
      if (!auki) {
        valinnat.hidden = false;
        li.classList.add("auki");
        r.setAttribute("aria-expanded", "true");
        li.scrollIntoView({ block: "nearest", behavior: "smooth" });
      }
    });
    li.append(r, valinnat);
    lista.append(li);
  }
}

async function toivo(k, tapa, valinnat) {
  valinnat.querySelectorAll("button").forEach((b) => (b.disabled = true));
  try {
    const tulos = await post("api/toive", { profiili: toiveProfiili, uri: k.uri, kappale: k.kappale, tapa });
    nayta("nyt");
    if (tulos.tapa === "heti") {
      // Ei hiljaisia vaihtoja: kerrotaan aina, jos toive alkoi heti (bugi 21.11.).
      ilmoita("Mikään ei soinut DJ:n kautta, joten toive alkoi heti.", false, 7000);
    } else if (tulos.tapa === "samankaltainen") {
      ilmoita(`Toive soi seuraavaksi: ${k.kappale}. Sen jälkeen samankaltaista.`, false, 5000);
    } else {
      ilmoita(`Toive soi seuraavaksi: ${k.kappale}. Sen jälkeen jatketaan nykyistä kanavaa.`, false, 5000);
    }
  } catch (e) {
    ilmoita(`Toive epäonnistui: ${e.message}`, true, 7000);
    valinnat.querySelectorAll("button").forEach((b) => (b.disabled = false));
  }
}

// ---------- Asetukset ----------

let hallinta = null; // api/asetukset

async function haeHallinta() {
  hallinta = await api("api/asetukset");
  return hallinta;
}

async function avaaHallinta() {
  nayta("hallinta");
  await piirraHallinta();
}

async function piirraHallinta() {
  try {
    await haeHallinta();
  } catch (e) {
    ilmoita(`Asetuksia ei saatu: ${e.message}`, true);
    return;
  }
  $("soitin-nimi").textContent = hallinta.soitin || "Ei valittu";
  $("soitinlista").hidden = true;
  $("soitin-rivi").setAttribute("aria-expanded", "false");

  const ryhma = $("hallinta-profiilit");
  ryhma.replaceChildren();
  for (const p of hallinta.profiilit) {
    const n = p.lahtopisteet.length;
    ryhma.append(rivi({ alku: pallo(p, "pallo-pieni"), nimi: p.nimi,
                        arvo: `${n} lähtöpiste${n === 1 ? "" : "ttä"}`,
                        toiminto: () => avaaProfiilimuokkaus(p.id, "hallinta") }));
  }
  ryhma.append(lisaysrivi("Uusi profiili", uusiProfiiliRivi));

  const e = hallinta.estosanat;
  const omat = e.omat.length;
  $("estosanat-arvo").textContent = e.holiday_music
    ? `Joululaulut päällä${omat ? ` · ${omat} omaa` : ""}`
    : omat ? `${omat} sana${omat === 1 ? "" : "a"}` : "Pois päältä";
  $("esiasetukset-maara").textContent = hallinta.suora_portti.portti ? String(hallinta.esiasetuksia) : "Pois";
  $("versio").textContent = hallinta.versio ? `Cratedigger ${hallinta.versio}` : "Cratedigger";
}

function uusiProfiiliRivi() {
  const ryhma = $("hallinta-profiilit");
  const vanha = ryhma.querySelector(".uusi-profiili");
  if (vanha) {
    vanha.querySelector("input").focus();
    return;
  }
  const r = el("div", "rivi uusi-profiili");
  const kentta = el("input", "kentta");
  kentta.placeholder = "Uuden profiilin nimi";
  kentta.maxLength = 40;
  kentta.setAttribute("aria-label", "Uuden profiilin nimi");
  const luo = async () => {
    try {
      const p = await luoProfiili(kentta.value);
      avaaProfiilimuokkaus(p.id, "hallinta");
    } catch (e) {
      ilmoita(e.message, true);
    }
  };
  kentta.addEventListener("keydown", (e) => e.key === "Enter" && luo());
  r.append(kentta, nappi("Luo", "rivi-toiminto", luo));
  ryhma.insertBefore(r, ryhma.lastChild);
  kentta.focus();
}

async function luoProfiili(nimi) {
  const p = await post("api/hallinta/profiilit", { nimi });
  await paivitaKaikki();
  return p;
}

// Soitinlista teeman mukaisena listana (ei selaimen alasvetovalikkoa). Selainsoittimet suodatettu.
async function taytaSoittimet(lista, { tallennaHeti, tilaEl } = {}) {
  lista.replaceChildren(el("p", "ryhma-tyhja", "Haetaan soittimia…"));
  if (tilaEl) tilaEl.hidden = true;
  let soittimet, valittu;
  try {
    ({ soittimet, valittu } = await api("api/soittimet"));
  } catch (e) {
    lista.replaceChildren(el("p", "ryhma-tyhja", "Soitinlistaa ei saatu."));
    if (tilaEl) {
      tilaEl.textContent = `Music Assistant ei vastannut: ${e.message}`;
      tilaEl.hidden = false;
    }
    return null;
  }
  if (!soittimet.length) {
    lista.replaceChildren(el("p", "ryhma-tyhja", "Music Assistantissa ei ole soittimia."));
    return null;
  }
  if (!soittimet.includes(valittu)) valittu = soittimet.length === 1 ? soittimet[0] : null;
  lista.dataset.valittu = valittu || "";
  const piirra = () => {
    lista.replaceChildren(...soittimet.map((nimi) => {
      const b = nappi([el("span", "", nimi), ikoni("valittu", 22)], "soitinvaihtoehto", async () => {
        lista.dataset.valittu = nimi;
        piirra();
        if (tallennaHeti && (await tallennaSoitin(nimi))) {
          $("soitin-nimi").textContent = nimi;
          lista.hidden = true;
          $("soitin-rivi").setAttribute("aria-expanded", "false");
        }
      });
      b.setAttribute("role", "radio");
      b.setAttribute("aria-checked", String(nimi === lista.dataset.valittu));
      return b;
    }));
  };
  piirra();
  return valittu;
}

async function tallennaSoitin(nimi) {
  if (!nimi) {
    ilmoita("Valitse soitin listasta.", true);
    return false;
  }
  try {
    await post("api/asetukset/soitin", { nimi });
    ilmoita(`Soitin: ${nimi}`, false, 2500);
    return true;
  } catch (e) {
    ilmoita(e.message, true);
    return false;
  }
}

function avaaSoitinlista() {
  const lista = $("soitinlista");
  const auki = lista.hidden;
  lista.hidden = !auki;
  $("soitin-rivi").setAttribute("aria-expanded", String(auki));
  if (auki) taytaSoittimet(lista, { tallennaHeti: true });
}

// ---- esiasetusosoitteet (oma sivu) ----

async function avaaEsiasetukset() {
  nayta("esiasetukset");
  const kehys = $("esiasetukset-sisalto");
  kehys.replaceChildren();
  if (!hallinta) await haeHallinta();
  const { tiedossa, portti } = hallinta.suora_portti;
  if (!portti) {
    kehys.append(el("p", "ohje", tiedossa
      ? "Suora portti on pois päältä. Esiasetukset (esim. WiiM) ja puhelimen aloitusnäytön pikakuvake " +
        "tarvitsevat sen. Sen voi avata Home Assistantissa: Asetukset → Sovellukset → Cratedigger → " +
        "Verkko. Suorassa portissa ei ole kirjautumista: kuka tahansa kotiverkossa voi silloin ohjata musiikkia."
      : "Suoran portin tilaa ei saatu selville Home Assistantilta."));
    return;
  }
  let esiasetukset = [];
  try {
    ({ esiasetukset } = await api("api/esiasetukset"));
  } catch (e) {
    kehys.append(el("p", "ohje", `Osoitteita ei saatu: ${e.message}`));
    return;
  }
  const pohja = `http://${location.hostname}:${portti}`;
  kehys.append(el("p", "ohje",
    "Osoitteen avaaminen käynnistää lähtöpisteen. WiiM Home -sovelluksessa: Open Network Stream → " +
    "Add Stream → Stream URL, ja tallenna stream esiasetukseen."));
  if (!/^(\d{1,3}\.){3}\d{1,3}$|\.local$/.test(location.hostname)) {
    kehys.append(el("p", "ohje",
      `Huom: jos ${location.hostname} ei ole Home Assistantin osoite kotiverkossa (esim. etäyhteys), ` +
      "vaihda sen tilalle koneen IP-osoite."));
  }
  // Ryhmittely profiileittain (kuvaus "Profiili · Lähtöpiste").
  const ryhmat = new Map();
  for (const e of esiasetukset) {
    const [profiili, lahtopiste] = e.kuvaus.split(" · ");
    if (!ryhmat.has(profiili)) ryhmat.set(profiili, []);
    ryhmat.get(profiili).push({ ...e, lahtopiste });
  }
  for (const [profiili, rivit] of ryhmat) {
    kehys.append(el("h2", "ryhmaotsikko", profiili));
    const ryhma = el("div", "ryhma");
    ryhma.style.marginTop = "6px";
    for (const e of rivit) {
      const r = el("div", "esiasetus");
      const kentta = el("input", "osoite");
      kentta.readOnly = true;
      kentta.value = `${pohja}/esiasetus/${e.polku}`;
      kentta.setAttribute("aria-label", e.kuvaus);
      kentta.addEventListener("focus", () => kentta.select());
      const rivi2 = el("div", "esiasetus-rivi");
      rivi2.append(kentta, nappi("Kopioi", "rivi-toiminto", () => kopioi(kentta)));
      r.append(el("span", "rivi-nimi", e.lahtopiste), rivi2);
      ryhma.append(r);
    }
    kehys.append(ryhma);
  }
}

async function kopioi(kentta) {
  kentta.focus();
  kentta.select();
  try {
    await navigator.clipboard.writeText(kentta.value);
    ilmoita("Osoite kopioitu.", false, 2000);
  } catch (_) {
    // Sivupalkin kehyksessä leikepöytä voi olla estetty: vanha tapa valitulle tekstille.
    const ok = document.execCommand && document.execCommand("copy");
    ilmoita(ok ? "Osoite kopioitu." : "Osoite on valittuna: kopioi se näppäimillä tai pitkällä painalluksella.",
            !ok, 3500);
  }
}

// ---- estosanat (vain luku: asetukset ovat Home Assistantissa) ----

async function avaaEstosanat() {
  nayta("estosanat");
  if (!hallinta) await haeHallinta();
  const e = hallinta.estosanat;
  const kehys = $("estosanat-sisalto");
  kehys.replaceChildren();
  kehys.className = "ryhmat";
  kehys.append(el("p", "ohje",
    "Kappaleet, joiden nimessä tai albumissa on estosana, poistetaan jonosta kaikissa profiileissa. " +
    "Itse toivotut kappaleet saavat soida."));
  const osio = (otsikko, tila, sanat, tyhja) => {
    const d = el("div");
    d.append(el("h2", "ryhmaotsikko", otsikko));
    const r = el("div", "ryhma");
    r.style.marginTop = "14px";
    r.append(rivi({ nimi: tila, nuoli: false }));
    const s = el("div", "sanat");
    if (sanat.length) s.append(...sanat.map((w) => el("span", "sana", w)));
    else s.append(el("span", "ohje", tyhja));
    r.append(s);
    d.append(r);
    return d;
  };
  kehys.append(
    osio("Joululaulut (Holiday music)", e.holiday_music ? "Päällä" : "Pois päältä",
         e.holiday_music ? e.holiday_music_sanat : [], "Valmis lista suomen- ja englanninkielisistä joulusanoista."),
    osio("Omat sanat", e.omat.length ? `${e.omat.length} sana${e.omat.length === 1 ? "" : "a"}` : "Ei omia sanoja",
         e.omat, "Ei omia estosanoja."),
    el("p", "ohje", hallinta.home_assistant
      ? "Muutetaan Home Assistantissa: Asetukset → Sovellukset → Cratedigger → Asetukset."
      : "Muutetaan .env-tiedostossa (BLOCK_HOLIDAY_MUSIC, BLOCKED_WORDS)."),
  );
}

// ---------- Profiilin muokkaus (tallentuu automaattisesti) ----------

let muokattavaProfiili = null;  // profiilin id
let profiiliPaluu = "hallinta"; // "hallinta" | "mista" | "opas"
let tallennusajastin = null;
let tilaAjastin = null;

async function avaaProfiilimuokkaus(id, paluu) {
  muokattavaProfiili = id;
  profiiliPaluu = paluu;
  nayta("profiilimuokkaus");
  await piirraProfiilimuokkaus();
}

function nykyinenMuokattava() {
  return hallinta?.profiilit.find((x) => x.id === muokattavaProfiili);
}

function discoveryLisa(p) {
  return p.discovery_source_playlist ? `Lähtee soittolistasta ${p.discovery_source_playlist}`
    : "Lähtee tykkäyksistä ja suosikkiartisteista";
}

async function piirraProfiilimuokkaus() {
  try {
    await haeHallinta();
  } catch (e) {
    ilmoita(`Profiilia ei saatu: ${e.message}`, true);
    return;
  }
  const p = nykyinenMuokattava();
  if (!p) {
    palaaProfiilista();
    return;
  }
  $("pm-paluu").textContent = profiiliPaluu === "mista" ? p.nimi : "Asetukset";
  $("pm-nimi").value = p.nimi;
  $("pm-kuvaus").value = p.kuvaus;
  $("pm-discovery").checked = p.discovery;
  $("pm-discovery-lisa").textContent = discoveryLisa(p);
  $("pm-lahdelista").value = p.discovery_source_playlist;
  $("pm-lahdelista-rivi").hidden = !p.discovery;
  $("pm-suosikit").checked = p.allow_provider_favorites;
  naytaTallennustila("Tallentuu automaattisesti");
  piirraProfiilinLahtopisteet(p);

  poistolinkki($("pm-poisto"), "Poista profiili",
    `Poistetaanko profiili ${p.nimi}? Samalla poistuvat sen lähtöpisteet, tykkäykset, estot, ` +
    "suosikkiartistit ja kuunteluhistoria. Tätä ei voi perua.",
    async () => {
      await poista(`api/hallinta/profiilit/${enc(p.id)}`);
      ilmoita(`Profiili ${p.nimi} poistettu.`, false, 3000);
      await paivitaKaikki();
      if (!profiilit.length) {
        avaaOpas();
        return;
      }
      avaaHallinta();
    });
}

function piirraProfiilinLahtopisteet(p) {
  const ryhma = $("pm-lahtopisteet");
  ryhma.replaceChildren();
  for (const l of p.lahtopisteet) {
    const lisa = l.satunnainen ? "Jokin muista lähtöpisteistä"
      : l.siemenet.length ? l.siemenet.map((s) => s.nimi).join(", ") : "Ei siemeniä";
    ryhma.append(rivi({ nimi: l.nimi, lisa, toiminto: () => avaaLahtopiste(p.id, l, "profiilimuokkaus") }));
  }
  ryhma.append(lisaysrivi("Lisää lähtöpiste", () => avaaLahtopiste(p.id, null, "profiilimuokkaus")));
}

function naytaTallennustila(teksti, palaa = false) {
  $("pm-tallennus").textContent = teksti;
  clearTimeout(tilaAjastin);
  if (palaa) tilaAjastin = setTimeout(() => ($("pm-tallennus").textContent = "Tallentuu automaattisesti"), 2500);
}

function ajastaProfiilinTallennus(viive = 700) {
  clearTimeout(tallennusajastin);
  naytaTallennustila("Muutoksia…");
  tallennusajastin = setTimeout(tallennaProfiili, viive);
}

async function tallennaProfiili() {
  clearTimeout(tallennusajastin);
  const p = nykyinenMuokattava();
  if (!p) return;
  const nimi = $("pm-nimi").value.trim();
  if (!nimi) {
    naytaTallennustila("Nimi puuttuu, ei tallennettu");
    return;
  }
  const data = {
    nimi,
    kuvaus: $("pm-kuvaus").value,
    discovery: $("pm-discovery").checked,
    discovery_source_playlist: $("pm-lahdelista").value,
    allow_provider_favorites: $("pm-suosikit").checked,
  };
  naytaTallennustila("Tallennetaan…");
  try {
    const uusi = await put(`api/hallinta/profiilit/${enc(p.id)}`, data);
    Object.assign(p, uusi);
    $("pm-discovery-lisa").textContent = discoveryLisa(uusi);
    if (profiiliPaluu === "mista") $("pm-paluu").textContent = uusi.nimi;
    naytaTallennustila("Tallennettu ✓", true);
    await paivitaKaikki();
  } catch (e) {
    naytaTallennustila("Ei tallennettu");
    ilmoita(e.message, true);
  }
}

async function palaaProfiilista() {
  if (tallennusajastin) await tallennaProfiili(); // keskeneräinen muutos talteen ennen poistumista
  if (profiiliPaluu === "mista" && valittuProfiili) {
    nayta("aloitus");
  } else {
    avaaHallinta();
  }
}

// ---------- Lähtöpisteen muokkaus ----------

let lm = null; // {profiili, id, satunnainen, siemenet, paluu, tyyppi}

function avaaLahtopiste(profiiliId, l, paluu) {
  lm = {
    profiili: profiiliId, id: l?.id ?? null, satunnainen: !!l?.satunnainen,
    siemenet: (l?.siemenet || []).map((s) => ({ ...s })), paluu, tyyppi: "artisti",
  };
  const profiili = (hallinta?.profiilit || profiilit).find((x) => x.id === profiiliId);
  $("lm-paluu").textContent = paluu === "opas" ? "Takaisin" : profiili?.nimi || "Takaisin";
  $("lm-nimi").value = l?.nimi ?? "";
  $("lm-haku").value = "";
  $("lm-tulokset").replaceChildren();
  lmTila("");
  asetaSiementyyppi("artisti");
  piirraSiemenet();
  if (l) {
    poistolinkki($("lm-poisto"), "Poista lähtöpiste",
      `Poistetaanko lähtöpiste ${l.nimi}? Jos se on tallennettu esiasetukseksi, esiasetus lakkaa toimimasta.`,
      async () => {
        await poista(`api/hallinta/profiilit/${enc(profiiliId)}/lahtopisteet/${l.id}`);
        ilmoita(`Lähtöpiste ${l.nimi} poistettu.`, false, 2500);
        await paivitaKaikki();
        palaaLahtopisteesta();
      });
  } else {
    $("lm-poisto").replaceChildren();
  }
  nayta("lahtopistemuokkaus");
  if (!l) $("lm-nimi").focus();
}

function lmTila(teksti) {
  $("lm-tila").textContent = teksti;
  $("lm-tila").hidden = !teksti;
}

function piirraSiemenet() {
  const lista = $("lm-siemenet");
  lista.replaceChildren();
  lm.siemenet.forEach((s, i) => {
    const li = el("li", "siemen");
    li.title = s.tyyppi === "artisti" ? "Artisti" : "Soittolista";
    const nimi = el("span", "siemen-nimi");
    if (s.tyyppi === "soittolista") nimi.append(el("span", "siemen-tyyppi", "≡"));
    nimi.append(s.nimi);
    const x = nappi(ikoni("x", 16), "siemen-poista", () => {
      lm.siemenet.splice(i, 1);
      piirraSiemenet();
      if ($("lm-haku").value.trim()) haeSiemenet();
    });
    x.setAttribute("aria-label", `Poista ${s.nimi}`);
    li.append(nimi, x);
    lista.append(li);
  });
  if (!lm.siemenet.length) {
    lista.append(el("li", "siemenet-tyhja", lm.satunnainen
      ? "Satunnainen lähtöpiste: valitsee soitettaessa jonkin profiilin muista lähtöpisteistä."
      : "Ei vielä siemeniä. Hae alta artisti tai soittolista."));
  }
}

function asetaSiementyyppi(tyyppi) {
  lm.tyyppi = tyyppi;
  $("lm-tyyppi-artisti").setAttribute("aria-checked", String(tyyppi === "artisti"));
  $("lm-tyyppi-soittolista").setAttribute("aria-checked", String(tyyppi === "soittolista"));
  $("lm-haku").placeholder = tyyppi === "artisti" ? "Hae artistia" : "Hae soittolistaa";
  if ($("lm-haku").value.trim()) haeSiemenet();
}

let lmHakuajastin = null;
let lmHakulaskuri = 0;

async function haeSiemenet() {
  clearTimeout(lmHakuajastin);
  const haku = $("lm-haku").value.trim();
  const tunnus = ++lmHakulaskuri;
  const tulokset = $("lm-tulokset");
  if (!haku) {
    tulokset.replaceChildren();
    lmTila("");
    return;
  }
  const tyyppi = lm.tyyppi;
  lmTila("Haetaan…");
  try {
    const v = await api(tyyppi === "artisti" ? `api/haku/siemenartistit?q=${enc(haku)}`
                                             : `api/haku/soittolistat?q=${enc(haku)}`);
    if (tunnus !== lmHakulaskuri) return;
    const kohteet = tyyppi === "artisti" ? v.artistit : v.soittolistat;
    tulokset.replaceChildren(...kohteet.map((k) => lisaystulos({
      kuva: k.kansikuva, nimi: k.nimi,
      lisa: tyyppi === "soittolista" ? k.omistaja || "Soittolista" : "",
      lisatty: lm.siemenet.some((s) => s.uri === k.uri),
      toiminto: async () => {
        lm.siemenet.push({ tyyppi, nimi: k.nimi, uri: k.uri });
        piirraSiemenet();
      },
    })));
    lmTila(kohteet.length ? "" : "Ei löytynyt. Kokeile toista kirjoitusasua.");
  } catch (e) {
    if (tunnus !== lmHakulaskuri) return;
    lmTila(`Haku epäonnistui: ${e.message}`);
  }
}

async function tallennaLahtopiste() {
  const nimi = $("lm-nimi").value.trim();
  if (!nimi) {
    ilmoita("Anna lähtöpisteelle nimi.", true);
    $("lm-nimi").focus();
    return;
  }
  if (!lm.siemenet.length && !lm.satunnainen) {
    ilmoita("Lisää vähintään yksi siemen: hae artisti tai soittolista.", true);
    $("lm-haku").focus();
    return;
  }
  const polku = `api/hallinta/profiilit/${enc(lm.profiili)}/lahtopisteet`;
  const data = { nimi, siemenet: lm.siemenet };
  $("lm-tallenna").disabled = true;
  try {
    if (lm.id) await put(`${polku}/${lm.id}`, data);
    else await post(polku, data);
    ilmoita(`Tallennettu: ${nimi}`, false, 2500);
    await paivitaKaikki();
    palaaLahtopisteesta();
  } catch (e) {
    ilmoita(e.message, true);
  } finally {
    $("lm-tallenna").disabled = false;
  }
}

function palaaLahtopisteesta() {
  if (lm?.paluu === "opas") {
    nayta("opas");
    piirraOpas3();
  } else {
    avaaProfiilimuokkaus(lm?.profiili ?? muokattavaProfiili, profiiliPaluu);
  }
}

// ---------- Ohjattu aloitus (kun profiileja ei ole) ----------

const OPAS_LAHTOPISTEITA = 3;
let opasProfiili = null;

function avaaOpas() {
  opasProfiili = null;
  $("opas-nimi").value = "";
  naytaOpasvaihe(1);
  nayta("opas");
  $("opas-nimi").focus();
}

function naytaOpasvaihe(n) {
  for (const i of [1, 2, 3]) $(`opas-${i}`).hidden = i !== n;
  $("opas-vaihe").textContent = `${n}/3`;
}

async function opasVaihe1() {
  const nimi = $("opas-nimi").value.trim();
  if (!nimi) {
    ilmoita("Anna profiilille nimi.", true);
    return;
  }
  const b = $("opas-1-seuraava");
  b.disabled = true;
  try {
    opasProfiili = (await luoProfiili(nimi)).id;
    naytaOpasvaihe(2);
    taytaSoittimet($("opas-soittimet"), { tilaEl: $("opas-soitin-tila") });
  } catch (e) {
    ilmoita(e.message, true);
  } finally {
    b.disabled = false;
  }
}

async function opasVaihe2() {
  const valittu = $("opas-soittimet").dataset.valittu;
  if (valittu) {
    if (!(await tallennaSoitin(valittu))) return;
  } else {
    ilmoita("Soitinta ei valittu. Valitse se myöhemmin asetuksista.", true, 6000);
  }
  piirraOpas3();
}

async function piirraOpas3() {
  naytaOpasvaihe(3);
  try {
    await haeHallinta();
  } catch (e) {
    ilmoita(e.message, true);
    return;
  }
  const p = hallinta.profiilit.find((x) => x.id === opasProfiili);
  const lahtopisteet = p?.lahtopisteet ?? [];
  const ryhma = $("opas-lahtopisteet");
  ryhma.replaceChildren();
  for (const l of lahtopisteet) {
    ryhma.append(rivi({ nimi: l.nimi, lisa: l.siemenet.map((s) => s.nimi).join(", ") || "Ei siemeniä",
                        toiminto: () => avaaLahtopiste(opasProfiili, l, "opas") }));
  }
  if (lahtopisteet.length < OPAS_LAHTOPISTEITA) {
    ryhma.append(lisaysrivi("Lisää lähtöpiste", () => avaaLahtopiste(opasProfiili, null, "opas")));
  }
  $("opas-valmis").disabled = !lahtopisteet.length;
}

async function opasValmis() {
  await paivitaKaikki();
  nayta("aloitus");
  const p = profiilit.find((x) => x.id === opasProfiili);
  if (p) valitseProfiili(p);
}

// ---------- käynnistys ----------

async function alusta() {
  // Kuka kuuntelee / Mistä lähdetään
  $("takaisin-profiileihin").addEventListener("click", takaisinProfiileihin);
  $("hallinta-nappi").addEventListener("click", avaaHallinta);
  $("asetukset-nappi").addEventListener("click", () => avaaProfiilimuokkaus(valittuProfiili.id, "mista"));
  $("toivo-aloitus").addEventListener("click", () => avaaToive("aloitus"));
  $("lisaa-suosikki").addEventListener("click", avaaSuosikki);
  $("minisoitin-avaa").addEventListener("click", () => nayta("nyt"));
  $("minisoitin-nappi").addEventListener("click", () => {
    const soi = viimeisinTila?.tila === "playing";
    if (viimeisinTila) piirraMini({ ...viimeisinTila, tila: soi ? "paused" : "playing" });
    ohjaa(soi ? "tauko" : "jatka", tarkistaSoiko);
  });

  // Nyt soi
  $("alkuun").addEventListener("click", () => nayta("aloitus"));
  $("tauko-jatka").addEventListener("click", () => {
    const soi = viimeisinTila?.tila === "playing";
    if (viimeisinTila) piirraNyt({ ...viimeisinTila, tila: soi ? "paused" : "playing" });
    ohjaa(soi ? "tauko" : "jatka");
  });
  $("seuraava").addEventListener("click", () => ohjaa("seuraava"));
  $("tykkaa").addEventListener("click", tykkaa);
  $("en-tykkaa").addEventListener("click", enTykkaa);
  $("tidal-valinta").addEventListener("click", (e) => vaihdaLappu(e.currentTarget));
  $("aani").addEventListener("input", (e) => lahetaAani(Number(e.target.value)));
  $("toivo-nyt").addEventListener("click", () => avaaToive("nyt"));

  // Toive
  $("toive-takaisin").addEventListener("click", () => nayta(toivePaluu));
  $("toive-haku").addEventListener("input", ajastaHaku);
  $("toive-lomake").addEventListener("submit", (e) => {
    e.preventDefault();
    $("toive-haku").blur(); // piilottaa puhelimen näppäimistön
    hae();
  });

  // Suosikkiartisti
  $("suosikki-takaisin").addEventListener("click", () => {
    nayta("aloitus");
    paivitaProfiilit();
  });
  $("suosikki-tidal").addEventListener("click", (e) => vaihdaLappu(e.currentTarget));
  $("suosikki-haku").addEventListener("input", () => {
    clearTimeout(suosikkiHakuajastin);
    suosikkiHakuajastin = setTimeout(haeArtistit, HAKUVIIVE_MS);
  });
  $("suosikki-lomake").addEventListener("submit", (e) => {
    e.preventDefault();
    $("suosikki-haku").blur();
    haeArtistit();
  });

  // Tykkäykset ja estot
  $("asetukset-takaisin").addEventListener("click", () => {
    if (tiedotPaluu === "profiilimuokkaus") avaaProfiilimuokkaus(tiedotProfiili.id, profiiliPaluu);
    else nayta("aloitus");
    paivitaProfiilit();
  });

  // Asetukset
  $("hallinta-takaisin").addEventListener("click", () => {
    nayta("aloitus");
    paivitaKaikki().catch(() => {});
  });
  $("soitin-rivi").addEventListener("click", avaaSoitinlista);
  $("estosanat-rivi").addEventListener("click", avaaEstosanat);
  $("esiasetukset-rivi").addEventListener("click", avaaEsiasetukset);
  $("esiasetukset-takaisin").addEventListener("click", avaaHallinta);
  $("estosanat-takaisin").addEventListener("click", avaaHallinta);

  // Profiilin muokkaus: tekstikentät tallentuvat pienen tauon jälkeen, kytkimet heti.
  $("profiilimuokkaus-takaisin").addEventListener("click", palaaProfiilista);
  for (const id of ["pm-nimi", "pm-kuvaus", "pm-lahdelista"]) {
    $(id).addEventListener("input", () => ajastaProfiilinTallennus());
    $(id).addEventListener("change", () => tallennusajastin && tallennaProfiili());
  }
  $("pm-discovery").addEventListener("change", (e) => {
    $("pm-lahdelista-rivi").hidden = !e.target.checked;
    tallennaProfiili();
  });
  $("pm-suosikit").addEventListener("change", tallennaProfiili);
  $("muokkaa-tietoja").addEventListener("click", () => {
    const p = nykyinenMuokattava();
    if (p) avaaAsetukset(p, "profiilimuokkaus");
  });

  // Lähtöpisteen muokkaus
  $("lm-takaisin").addEventListener("click", palaaLahtopisteesta);
  $("lm-tallenna").addEventListener("click", tallennaLahtopiste);
  $("lm-tyyppi-artisti").addEventListener("click", () => asetaSiementyyppi("artisti"));
  $("lm-tyyppi-soittolista").addEventListener("click", () => asetaSiementyyppi("soittolista"));
  $("lm-haku").addEventListener("input", () => {
    clearTimeout(lmHakuajastin);
    lmHakuajastin = setTimeout(haeSiemenet, HAKUVIIVE_MS);
  });
  $("lm-hakulomake").addEventListener("submit", (e) => {
    e.preventDefault();
    $("lm-haku").blur();
    haeSiemenet();
  });

  // Ohjattu aloitus
  $("opas-1-seuraava").addEventListener("click", opasVaihe1);
  $("opas-nimi").addEventListener("keydown", (e) => e.key === "Enter" && opasVaihe1());
  $("opas-2-seuraava").addEventListener("click", opasVaihe2);
  $("opas-valmis").addEventListener("click", opasValmis);

  try {
    profiilit = await api("api/profiilit");
    piirraProfiilit();
    if (!profiilit.length) {
      avaaOpas(); // ensimmäinen käynnistys: ohjattu aloitus (3.1.0)
      return;
    }
  } catch (e) {
    ilmoita(`Profiileja ei saatu: ${e.message}`, true, 10000);
  }
  aloitaMini();
}

alusta();
