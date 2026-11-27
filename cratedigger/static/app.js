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

// ---- i18n alku (3.3.0) ----
// Käännökset: static/i18n/<kieli>.json. Englanti on ensisijainen ja varakieli.
// Paikkamerkit: {nimi}; suomessa {nimi:n} / {nimi:lta} / {nimi:lle} taivuttaa nimen (taivuta()).
// Monikko: arvona {"one": "...", "other": "..."} ja t(avain, {count}).
const KIELET = ["en", "fi"];
const KIELIASETUS = "cratedigger.kieli"; // localStorage: "auto" | "en" | "fi" (laitekohtainen)
let kieli = "en";
let kaannokset = {};
let varakaannokset = {};
let palvelunNimi = null; // 3.3.1: musiikkipalvelun nimi Music Assistantista ({service})

// Suomen taivutus profiilin nimelle: "Annalta", "Samilta", "Yhdessä-profiililta"
function taivuta(nimi, paate) {
  if (!nimi) return "";
  if (nimi === "Yhdessä") return `Yhdessä-profiili${paate}`;
  return /[aeiouyäö]$/i.test(nimi) ? `${nimi}${paate}` : `${nimi}i${paate}`;
}

function t(avain, arvot = {}) {
  const yleinen = kaannokset["service.generic"] ?? varakaannokset["service.generic"] ?? "";
  arvot = { service: palvelunNimi || yleinen, ...arvot };
  let s = kaannokset[avain] ?? varakaannokset[avain];
  if (s && typeof s === "object") s = arvot.count === 1 ? s.one : s.other;
  if (typeof s !== "string") return avain;
  return s.replace(/\{(\w+)(?::(\w+))?\}/g, (_, k, paate) => {
    const v = arvot[k];
    if (v === undefined || v === null) return "";
    return paate ? taivuta(String(v), paate) : String(v);
  });
}

function kieliasetus() {
  try {
    return localStorage.getItem(KIELIASETUS) || "auto";
  } catch (_) {
    return "auto";
  }
}

// Automaattinen: selaimen kieli (fi* → suomi, muuten englanti).
function selaimenKieli() {
  const l = (navigator.languages && navigator.languages[0]) || navigator.language || "";
  return l.toLowerCase().startsWith("fi") ? "fi" : "en";
}

function valittuKieli() {
  const a = kieliasetus();
  return KIELET.includes(a) ? a : selaimenKieli();
}

async function haeKaannokset(k) {
  const v = document.documentElement.dataset.versio || "";
  const r = await fetch(`static/i18n/${k}.json?v=${encodeURIComponent(v)}`);
  if (!r.ok) throw new Error(`i18n ${k}: ${r.status}`);
  return r.json();
}

async function lataaKieli() {
  kieli = valittuKieli();
  try {
    varakaannokset = await haeKaannokset("en");
    kaannokset = kieli === "en" ? varakaannokset : await haeKaannokset(kieli);
  } catch (e) {
    console.error(e); // HTML:n englanninkieliset oletustekstit jäävät näkyviin
  }
  document.documentElement.lang = kieli;
  kaannaSivu();
}

// Kiinteät tekstit: data-i18n (teksti), data-i18n-aria (aria-label), data-i18n-placeholder.
function kaannaSivu(juuri = document) {
  juuri.querySelectorAll("[data-i18n]").forEach((e) => (e.textContent = t(e.dataset.i18n)));
  juuri.querySelectorAll("[data-i18n-aria]").forEach((e) => e.setAttribute("aria-label", t(e.dataset.i18nAria)));
  juuri.querySelectorAll("[data-i18n-placeholder]").forEach((e) => (e.placeholder = t(e.dataset.i18nPlaceholder)));
}

// FastAPI:n virhe luettavaksi: detail on tekstiä, {koodi, viesti, arvot} (3.3.0) tai (422) lista {loc, msg}.
function virheteksti(d) {
  if (typeof d === "string") return d;
  if (Array.isArray(d)) {
    const osat = d.map((v) => {
      if (typeof v === "string") return v;
      const kentta = Array.isArray(v?.loc) ? v.loc.filter((o) => o !== "body").join(".") : "";
      const msg = v?.msg || JSON.stringify(v);
      return kentta ? `${kentta}: ${msg}` : msg;
    });
    return osat.length ? t("error.invalidRequest", { details: osat.join("; ") }) : "";
  }
  if (d && typeof d === "object") {
    const avain = d.koodi ? `error.${d.koodi}` : "";
    if (avain && (avain in kaannokset || avain in varakaannokset)) return t(avain, d.arvot || {});
    return d.viesti || d.msg || JSON.stringify(d);
  }
  return "";
}
// ---- i18n loppu ----


async function api(polku, valinnat = {}) {
  const vastaus = await fetch(polku, { headers: { "Content-Type": "application/json" }, ...valinnat });
  if (!vastaus.ok) {
    let viesti = t("error.status", { status: vastaus.status });
    try {
      viesti = virheteksti((await vastaus.json()).detail) || viesti;
    } catch (_) {}
    throw new Error(viesti);
  }
  return vastaus.json();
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

// Poisto vahvistetaan: ensimmäinen painallus näyttää kysymyksen ja Poista/Peru-napit.
function poistolinkki(kehys, teksti, kysymys, toiminto) {
  kehys.replaceChildren(nappi(teksti, "poistolinkki", () => {
    const vahvista = nappi(t("action.delete"), "poistonappi", async () => {
      vahvista.disabled = true;
      try {
        await toiminto();
      } catch (e) {
        ilmoita(e.message, true);
        poistolinkki(kehys, teksti, kysymys, toiminto);
      }
    });
    const peru = nappi(t("action.cancel"), "perunappi", () => poistolinkki(kehys, teksti, kysymys, toiminto));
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
    const tekstit = el("span", "rivi-tekstit");
    tekstit.append(el("span", "rivi-nimi", nimi), el("span", "rivi-lisa", lisa));
    r.append(tekstit);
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

// Automaattisten lähtöpisteiden nimet ovat taustapalvelun tunnisteita (esiasetusosoitteet,
// tietokanta), joten ne pysyvät suomeksi; käyttöliittymä näyttää ne käännettyinä.
const YLLATA_NIMI = "Yllätä minut";
const TYKATYT_NIMI = "Tykätyt";
const TOIVE_ETULIITE = "Toive: ";

function lahtopisteNimi(nimi) {
  if (nimi === YLLATA_NIMI) return t("startpoint.surprise");
  if (nimi === TYKATYT_NIMI) return t("startpoint.liked");
  if (typeof nimi === "string" && nimi.startsWith(TOIVE_ETULIITE)) {
    return t("startpoint.wish", { song: nimi.slice(TOIVE_ETULIITE.length) });
  }
  return nimi;
}

// ---------- näkymät ----------

const NAKYMAT = ["aloitus", "nyt", "toive", "suosikki", "asetukset", "hallinta", "esiasetukset",
                 "estosanat", "profiilimuokkaus", "lahtopistemuokkaus", "opas", "kunto"];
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
    const tekstit = el("span", "profiili-tekstit");
    tekstit.append(el("span", "profiili-nimi", p.nimi));
    if (p.kuvaus) tekstit.append(el("span", "profiili-kuvaus", p.kuvaus));
    kehys.append(nappi([pallo(p), tekstit, ikoni("eteen", 20)], "profiili", () => valitseProfiili(p)));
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
    const lisa = l.yllatys ? t(l.kaytettavissa ? "tile.surpriseHint"
                               : l.syy === "not_supported" ? "tile.surpriseNotSupported" : "tile.surpriseNoTaste")
      : l.tykatyt ? t(l.kaytettavissa ? "tile.likedHint" : "tile.likedEmpty")
      : l.satunnainen ? t("tile.randomHint")
      : l.siemenet || t("tile.noSeeds");
    const nimi = l.yllatys ? t("startpoint.surprise") : l.tykatyt ? t("startpoint.liked") : l.nimi;
    tekstit.append(el("span", "tiili-nimi", nimi), el("span", "tiili-lisa", lisa));
    const sisalto = [];
    if (l.yllatys) sisalto.push(ikoni("kipina", 22));
    if (l.tykatyt) sisalto.push(ikoni("sydan", 22));
    sisalto.push(tekstit);
    const tiili = nappi(sisalto, `tiili ${luokka}`);
    tiili.disabled = !l.kaytettavissa || kaynnistysKesken;
    if (!l.kaytettavissa) tiili.title = lisa; // koko syy myös vihjeenä
    tiili.addEventListener("click", () => kaynnista(l.nimi, tiili));
    kehys.append(tiili);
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
  // Kokoamisilmoitus vasta, jos vastaus viipyy (nopea virhe ei näytä ensin "kootaan…").
  let kokoamisajastin = yllatys ? setTimeout(() => ilmoita(t("start.surpriseWait"), false, 120000), 1500) : null;
  try {
    const tulos = await post("api/kaynnista", { profiili: profiili.id, lahtopiste });
    clearTimeout(kokoamisajastin);
    if (yllatys) $("ilmoitus").hidden = true;
    $("nyt-lahde").textContent = `${tulos.profiili} · ${lahtopisteNimi(tulos.lahtopiste)}`;
    nayta("nyt");
    if (tulos.puuttuvat.length) {
      ilmoita(t("start.notFound", { list: tulos.puuttuvat.map((s) => s.split(": ")[1]).join(", ") }), false, 7000);
    }
  } catch (e) {
    clearTimeout(kokoamisajastin);
    ilmoita(t("start.failed", { error: e.message }), true, 7000);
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

function piirraMini(tila) {
  viimeisinTila = tila;
  const mini = $("minisoitin");
  const dj = tila.kaytto === "dj" && tila.kappale;
  const muu = tila.kaytto === "muu";
  mini.hidden = !(dj || muu);
  if (mini.hidden) return;
  mini.classList.toggle("muussa-kaytossa", muu);
  $("minisoitin-otsake").textContent = muu ? t("mini.otherUse")
    : tila.profiili ? t("mini.nowPlayingBy", { profile: tila.profiili }) : t("mini.nowPlaying");
  $("minisoitin-kappale").textContent =
    tila.kappale ? `${tila.kappale}${tila.artisti ? " – " + tila.artisti : ""}` : (tila.lahde_nimi || "");
  const kansi = $("minisoitin-kansi");
  if (tila.kansikuva) {
    if (kansi.getAttribute("src") !== tila.kansikuva) kansi.src = tila.kansikuva;
    kansi.hidden = false;
  } else {
    kansi.hidden = true;
  }
  const n = $("minisoitin-nappi");
  n.hidden = !dj;
  const soi = tila.tila === "playing";
  n.setAttribute("aria-label", t(soi ? "control.pause" : "control.resume"));
  n.replaceChildren(ikoni(soi ? "tauko" : "soita", 22));
}

// ---------- Nyt soi ----------

function asetaAanipalkki(taso) {
  $("aani").value = taso;
  $("aani-arvo").textContent = String(taso);
}

// Soittimen käyttötila taustapalvelulta (api/nyt, kenttä "kaytto"):
// "dj" = DJ:n jono soi, "muu" = soitin muussa käytössä, "ei_toistoa", "ei_saatavilla"
function piirraNyt(tila) {
  viimeisinTila = tila;
  const dj = tila.kaytto === "dj";
  const muu = tila.kaytto === "muu";
  const soi = tila.tila === "playing";

  $("muu-kaytto").hidden = !muu;
  if (muu) {
    $("muu-kaytto-lahde").textContent = tila.lahde_nimi
      ? t("now.source", { source: tila.lahde_nimi })
      : t("now.otherUseHint");
  }
  // Ohjaimet, 👍 ja 💩 vain DJ:n omalle jonolle, ettei toisen kuuntelua katkaista.
  document.querySelector("#nyt .ohjaimet").hidden = !dj;
  document.querySelector("#nyt .edistyminen").hidden = !dj;
  if (!arvioLahetys) {
    $("tykkaa").classList.toggle("valittu", !!tila.tykatty);
    $("tykkaa").setAttribute("aria-pressed", String(!!tila.tykatty));
  }
  // Palvelun suosikkilappu vain profiileille, joilla allow_provider_favorites ja joiden palvelu tukee
  // suosikkeja (3.3.1, tidal_suosikit taustapalvelulta), ja vain ennen tykkäystä.
  const lupa = profiilit.find((p) => p.id === tila.profiili_id)?.tidal_suosikit;
  const chip = $("tidal-valinta");
  chip.hidden = !(dj && lupa && !tila.tykatty);
  if (chip.hidden) chip.setAttribute("aria-pressed", "false");

  const tyhjaTeksti = t({ muu: "now.unknownTrack", ei_saatavilla: "now.playerNotResponding" }[tila.kaytto]
                      || "now.nothingPlaying");
  $("kappale").textContent = tila.kappale || tyhjaTeksti;
  $("artisti").textContent = [tila.artisti, tila.albumi].filter(Boolean).join(" · ");
  $("nyt-lahde").textContent = dj && tila.profiili && tila.lahtopiste
    ? `${tila.profiili} · ${lahtopisteNimi(tila.lahtopiste)}` : "";

  const kansi = $("kansi");
  if (tila.kansikuva) {
    if (kansi.getAttribute("src") !== tila.kansikuva) kansi.src = tila.kansikuva;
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
  $("tauko-jatka").setAttribute("aria-label", t(soi ? "control.pause" : "control.resume"));

  const osuus = tila.kesto ? Math.min(100, (100 * (tila.kulunut || 0)) / tila.kesto) : 0;
  $("edistyminen-palkki").style.width = `${osuus}%`;
  $("aika-kulunut").textContent = aika(tila.kulunut);
  $("aika-kesto").textContent = aika(tila.kesto);

  if (!aaniSaadetaan && typeof tila.aanenvoimakkuus === "number") asetaAanipalkki(tila.aanenvoimakkuus);
}

async function paivitaNyt() {
  try {
    piirraNyt(await api("api/nyt"));
  } catch (e) {
    $("kappale").textContent = t("now.connectionLost");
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

// Kenen tykkäys: profiili, jonka alla nykyinen musiikki käynnistettiin.
function arvioProfiili() {
  return viimeisinTila?.profiili_id ?? valittuProfiili?.id ?? null;
}

async function tykkaa() {
  const profiili = arvioProfiili();
  if (!profiili) {
    ilmoita(t("like.startFirst"), true);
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
    if (tulos.tykatty && tulos.palvelu_virhe) {
      ilmoita(t("like.likedServiceFailed", { song: tulos.kappale }), true, 8000);
    } else if (tulos.tykatty) {
      ilmoita(t(tulos.tidal ? "like.likedTidal" : "like.liked", { song: tulos.kappale }), false, 3000);
    } else if (tulos.tidal_pysyy) {
      ilmoita(t("like.tidalStays"), false, 8000);
    } else {
      ilmoita(t("like.undone", { song: tulos.kappale }), false, 2500);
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
    ilmoita(t("dislike.startFirst"), true);
    return;
  }
  const b = $("en-tykkaa");
  b.disabled = true;
  try {
    const tulos = await post("api/en-tykkaa", { profiili, uri: viimeisinTila?.uri });
    if (tulos.estetty_artisti) {
      ilmoita(t("dislike.artistBlocked", { artist: tulos.estetty_artisti, name: tulos.profiili_nimi }), false, 10000, {
        teksti: t("action.cancel"),
        toiminto: () => peruArtistiesto(profiili, tulos.artistiavain, tulos.estetty_artisti),
      });
    } else {
      ilmoita(t("dislike.skipped", { song: tulos.kappale, name: tulos.profiili_nimi }), false, 3500);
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
    ilmoita(t("dislike.artistUnblocked", { artist: nimi }), false, 3000);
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
  const tekstit = el("span", "tulos-tekstit");
  tekstit.append(el("span", "tulos-nimi", nimi));
  if (lisa) tekstit.append(el("span", "tulos-lisa", lisa));
  const b = nappi(t(lisatty ? "action.added" : "action.add"), "lisaysnappi");
  b.disabled = !!lisatty;
  b.setAttribute("aria-label", `${t(lisatty ? "action.added" : "action.add")}: ${nimi}`);
  b.addEventListener("click", async () => {
    b.disabled = true;
    try {
      await toiminto();
      b.textContent = t("action.added");
    } catch (e) {
      b.disabled = false;
      ilmoita(e.message, true);
    }
  });
  r.append(kansikuva(kuva), tekstit, b);
  li.append(r);
  return li;
}

// ---------- Lisää suosikkiartisti ----------

let suosikkiHakuajastin = null;
let suosikkiHakulaskuri = 0;

function avaaSuosikki() {
  if (!valittuProfiili) return;
  $("suosikki-profiili").textContent = t("fav.intro", { name: valittuProfiili.nimi });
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
  suosikkiTila(t("search.searching"));
  try {
    const { artistit } = await api(`api/haku/artistit?q=${enc(haku)}&profiili=${enc(valittuProfiili.id)}`);
    if (tunnus !== suosikkiHakulaskuri) return;
    const lista = $("suosikki-tulokset");
    lista.replaceChildren(...artistit.map((a) => lisaystulos({
      kuva: a.kansikuva, nimi: a.nimi, lisatty: a.suosikki,
      toiminto: () => lisaaSuosikki(a),
    })));
    suosikkiTila(artistit.length ? "" : t("search.noResults"));
  } catch (e) {
    if (tunnus !== suosikkiHakulaskuri) return;
    suosikkiTila(t("search.failed", { error: e.message }));
  }
}

async function lisaaSuosikki(a) {
  const chip = $("suosikki-tidal");
  const tidal = !chip.hidden && chip.getAttribute("aria-pressed") === "true";
  const tulos = await post("api/suosikkiartistit", { profiili: valittuProfiili.id, nimi: a.nimi, uri: a.uri, tidal });
  chip.setAttribute("aria-pressed", "false");
  const arvot = { artist: a.nimi, name: valittuProfiili.nimi };
  if (tulos.palvelu_virhe) {
    ilmoita(t(tulos.lisatty ? "fav.addedServiceFailed" : "fav.alreadyServiceFailed", arvot), true, 8000);
    return;
  }
  ilmoita(tulos.lisatty
    ? t(tulos.tidal ? "fav.addedTidal" : "fav.added", arvot)
    : t(tulos.tidal ? "fav.alreadyTidal" : "fav.already", arvot), false, 3500);
}

// ---------- Tykkäykset ja estot (profiilin tiedot) ----------

let tiedotProfiili = null; // {id, nimi}
let tiedotPaluu = "profiilimuokkaus";

async function avaaAsetukset(profiili, paluu) {
  tiedotProfiili = profiili;
  tiedotPaluu = paluu;
  $("asetukset-otsikko").textContent = t("data.titleFor", { name: profiili.nimi });
  $("asetukset-paluu").textContent = paluu === "profiilimuokkaus" ? profiili.nimi : t("nav.back");
  $("asetukset-sisalto").replaceChildren();
  nayta("asetukset");
  await piirraAsetukset();
}

async function piirraAsetukset() {
  const profiili = tiedotProfiili.id;
  let tiedot;
  try {
    tiedot = await api(`api/profiili/${enc(profiili)}`);
  } catch (e) {
    ilmoita(t("data.loadFailed", { error: e.message }), true);
    return;
  }
  const osiot = [
    { otsikko: t("data.favArtists"), tyhja: t("data.favArtistsEmpty"),
      rivit: tiedot.suosikkiartistit.map((r) => ({ teksti: r.nimi, avain: r.avain })),
      nappi: t("action.delete"), polku: "api/suosikkiartistit/poista" },
    { otsikko: t("data.likedTracks"), tyhja: t("data.likedEmpty"),
      rivit: tiedot.tykkaykset.map((r) => ({ teksti: r.kappale, lisa: r.artisti, avain: r.avain })),
      nappi: t("action.delete"), polku: "api/tykkaykset/poista" },
    { otsikko: t("data.blockedArtists"), tyhja: t("data.blockedArtistsEmpty"),
      rivit: tiedot.estetyt_artistit.map((r) => ({ teksti: r.nimi, avain: r.avain })),
      nappi: t("data.unblock"), polku: "api/estot/artisti/peru", kentta: "artistiavain" },
    { otsikko: t("data.blockedTracks"), tyhja: t("data.blockedTracksEmpty"),
      rivit: tiedot.estetyt_kappaleet.map((r) => ({ teksti: r.kappale, lisa: r.artisti, avain: r.avain })),
      nappi: t("data.unblock"), polku: "api/estot/kappale/peru" },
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
            ilmoita(t(o.polku.includes("suosikkiartistit") ? "data.favTidalStays" : "like.tidalStays"), false, 8000);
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
  naytaToiveTila(toiveProfiili ? "" : t("wish.chooseWhose"));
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
    naytaToiveTila(t("wish.chooseWhose"));
    return;
  }
  naytaToiveTila(t("search.searching"));
  try {
    const { kappaleet } = await api(`api/haku?q=${enc(haku)}&profiili=${enc(toiveProfiili)}`);
    if (tunnus !== hakulaskuri) return;
    piirraTulokset(kappaleet);
    naytaToiveTila(kappaleet.length ? "" : t("search.noResults"));
  } catch (e) {
    if (tunnus !== hakulaskuri) return;
    $("toive-tulokset").replaceChildren();
    naytaToiveTila(t("search.failed", { error: e.message }));
  }
}

function piirraTulokset(kappaleet) {
  const lista = $("toive-tulokset");
  lista.replaceChildren();
  for (const k of kappaleet) {
    const li = el("li", "tulos");
    const tekstit = el("span", "tulos-tekstit");
    tekstit.append(el("span", "tulos-nimi", k.versio ? `${k.kappale} (${k.versio})` : k.kappale),
             el("span", "tulos-lisa", [k.artisti, k.albumi].filter(Boolean).join(" · ")));
    const r = nappi([kansikuva(k.kansikuva), tekstit], "tulos-rivi");
    r.setAttribute("aria-expanded", "false");

    const valinnat = el("div", "toivevalinnat");
    valinnat.hidden = true;
    const eiSoi = viimeisinTila && viimeisinTila.kaytto !== "dj";
    valinnat.append(
      el("span", "toivevalinnat-ohje", t(eiSoi ? "wish.hintNotPlaying" : "wish.hintPlaying")),
      nappi([ikoni("kipina", 20), t("wish.similar")], "toivenappi toivenappi-ensisijainen",
            () => toivo(k, "samankaltainen", valinnat)),
      nappi([ikoni("paluu", 20), t("wish.channel")], "toivenappi",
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
      // Syy tulee koodina (3.3.0): muu, ei_toistoa, ei_saatavilla tai ei_dj.
      const syy = ["muu", "ei_toistoa", "ei_saatavilla"].includes(tulos.syy) ? tulos.syy : "ei_dj";
      ilmoita(t(`wish.startedNow.${syy}`), false, 7000);
    } else {
      ilmoita(t(tulos.tapa === "samankaltainen" ? "wish.nextSimilar" : "wish.nextChannel", { song: k.kappale }),
              false, 5000);
    }
  } catch (e) {
    ilmoita(t("wish.failed", { error: e.message }), true, 7000);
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
    ilmoita(t("settings.loadFailed", { error: e.message }), true);
    return;
  }
  $("soitin-nimi").textContent = hallinta.soitin || t("settings.noPlayer");
  $("soitinlista").hidden = true;
  $("soitin-rivi").setAttribute("aria-expanded", "false");

  const ryhma = $("hallinta-profiilit");
  ryhma.replaceChildren();
  for (const p of hallinta.profiilit) {
    const n = p.lahtopisteet.length;
    ryhma.append(rivi({ alku: pallo(p, "pallo-pieni"), nimi: p.nimi,
                        arvo: t("settings.startpointCount", { count: n }),
                        toiminto: () => avaaProfiilimuokkaus(p.id, "hallinta") }));
  }
  ryhma.append(lisaysrivi(t("settings.newProfile"), uusiProfiiliRivi));

  const e = hallinta.estosanat;
  const omat = e.omat.length;
  $("estosanat-arvo").textContent = e.holiday_music
    ? t("blocked.summaryHoliday") + (omat ? ` · ${t("blocked.summaryOwn", { count: omat })}` : "")
    : omat ? t("blocked.words", { count: omat }) : t("state.off");
  $("esiasetukset-maara").textContent = hallinta.suora_portti.portti ? String(hallinta.esiasetuksia)
    : t("settings.presetsOff");
  piirraKielivalinta();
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
  kentta.placeholder = t("settings.newProfileName");
  kentta.maxLength = 40;
  kentta.setAttribute("aria-label", t("settings.newProfileName"));
  const luo = async () => {
    try {
      const p = await luoProfiili(kentta.value);
      avaaProfiilimuokkaus(p.id, "hallinta");
    } catch (e) {
      ilmoita(e.message, true);
    }
  };
  kentta.addEventListener("keydown", (e) => e.key === "Enter" && luo());
  r.append(kentta, nappi(t("action.create"), "rivi-toiminto", luo));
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
  lista.replaceChildren(el("p", "ryhma-tyhja", t("player.loading")));
  if (tilaEl) tilaEl.hidden = true;
  let soittimet, valittu;
  try {
    ({ soittimet, valittu } = await api("api/soittimet"));
  } catch (e) {
    lista.replaceChildren(el("p", "ryhma-tyhja", t("player.listFailed")));
    if (tilaEl) {
      tilaEl.textContent = t("player.maNotResponding", { error: e.message });
      tilaEl.hidden = false;
    }
    return null;
  }
  if (!soittimet.length) {
    lista.replaceChildren(el("p", "ryhma-tyhja", t("player.none")));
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
    ilmoita(t("player.choose"), true);
    return false;
  }
  try {
    await post("api/asetukset/soitin", { nimi });
    ilmoita(t("player.saved", { name: nimi }), false, 2500);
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
    kehys.append(el("p", "ohje", t(tiedossa ? "presets.portOff" : "presets.portUnknown")));
    return;
  }
  let esiasetukset = [];
  try {
    ({ esiasetukset } = await api("api/esiasetukset"));
  } catch (e) {
    kehys.append(el("p", "ohje", t("presets.loadFailed", { error: e.message })));
    return;
  }
  const pohja = `http://${location.hostname}:${portti}`;
  kehys.append(el("p", "ohje", t("presets.howto")));
  if (!/^(\d{1,3}\.){3}\d{1,3}$|\.local$/.test(location.hostname)) {
    kehys.append(el("p", "ohje", t("presets.hostNote", { host: location.hostname })));
  }
  // Ryhmittely profiileittain. Suomeksi /esiasetus/... (ennallaan), englanniksi /preset/... (3.3.1).
  const ryhmat = new Map();
  for (const e of esiasetukset) {
    const profiili = e.profiili ?? e.kuvaus.split(" · ")[0];
    const lahtopiste = e.nimi ?? e.kuvaus.split(" · ")[1];
    const osoite = kieli === "fi" ? `${pohja}/esiasetus/${e.polku}` : `${pohja}/preset/${e.polku_en ?? e.polku}`;
    if (!ryhmat.has(profiili)) ryhmat.set(profiili, []);
    ryhmat.get(profiili).push({ ...e, osoite, lahtopiste: lahtopisteNimi(lahtopiste) });
  }
  for (const [profiili, rivit] of ryhmat) {
    kehys.append(el("h2", "ryhmaotsikko", profiili));
    const ryhma = el("div", "ryhma");
    ryhma.style.marginTop = "6px";
    for (const e of rivit) {
      const r = el("div", "esiasetus");
      const kentta = el("span", "osoite", e.osoite);
      kentta.tabIndex = 0;
      kentta.setAttribute("aria-label", `${profiili} · ${e.lahtopiste}`);
      kentta.addEventListener("focus", () => valitseTeksti(kentta));
      const rivi2 = el("div", "esiasetus-rivi");
      rivi2.append(kentta, nappi(t("action.copy"), "rivi-toiminto", () => kopioi(kentta)));
      r.append(el("span", "rivi-nimi", e.lahtopiste), rivi2);
      ryhma.append(r);
    }
    kehys.append(ryhma);
  }
}

function valitseTeksti(e) {
  const alue = document.createRange();
  alue.selectNodeContents(e);
  const valinta = window.getSelection();
  valinta.removeAllRanges();
  valinta.addRange(alue);
}

async function kopioi(kentta) {
  valitseTeksti(kentta);
  try {
    await navigator.clipboard.writeText(kentta.textContent);
    ilmoita(t("copy.done"), false, 2000);
  } catch (_) {
    // Sivupalkin kehyksessä leikepöytä voi olla estetty: vanha tapa valitulle tekstille.
    const ok = document.execCommand && document.execCommand("copy");
    ilmoita(t(ok ? "copy.done" : "copy.manual"), !ok, 3500);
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
  kehys.append(el("p", "ohje", t("blocked.intro")));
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
    osio(t("blocked.holidayTitle"), t(e.holiday_music ? "state.on" : "state.off"),
         e.holiday_music ? e.holiday_music_sanat : [], t("blocked.holidayHint")),
    osio(t("blocked.ownTitle"), e.omat.length ? t("blocked.words", { count: e.omat.length }) : t("blocked.noOwn"),
         e.omat, t("blocked.noOwnHint")),
    el("p", "ohje", t(hallinta.home_assistant ? "blocked.changeHa" : "blocked.changeEnv")),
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
  return p.discovery_source_playlist ? t("pm.discoveryPlaylist", { playlist: p.discovery_source_playlist })
    : t("pm.discoveryLikes");
}

async function piirraProfiilimuokkaus() {
  try {
    await haeHallinta();
  } catch (e) {
    ilmoita(t("pm.loadFailed", { error: e.message }), true);
    return;
  }
  const p = nykyinenMuokattava();
  if (!p) {
    palaaProfiilista();
    return;
  }
  $("pm-paluu").textContent = profiiliPaluu === "mista" ? p.nimi : t("settings.title");
  $("pm-nimi").value = p.nimi;
  $("pm-kuvaus").value = p.kuvaus;
  $("pm-discovery").checked = p.discovery;
  $("pm-discovery-lisa").textContent = discoveryLisa(p);
  $("pm-lahdelista").value = p.discovery_source_playlist;
  $("pm-lahdelista-rivi").hidden = !p.discovery;
  $("pm-suosikit").checked = p.allow_provider_favorites;
  $("pm-suosikit-rivi").hidden = !palvelu.suosikit;
  naytaTallennustila(t("pm.autosave"));
  piirraProfiilinLahtopisteet(p);

  poistolinkki($("pm-poisto"), t("pm.delete"), t("pm.deleteConfirm", { name: p.nimi }),
    async () => {
      await poista(`api/hallinta/profiilit/${enc(p.id)}`);
      ilmoita(t("pm.deleted", { name: p.nimi }), false, 3000);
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
    const lisa = l.satunnainen ? t("tile.randomHint")
      : l.siemenet.length ? l.siemenet.map((s) => s.nimi).join(", ") : t("pm.noSeeds");
    ryhma.append(rivi({ nimi: lahtopisteNimi(l.nimi), lisa, toiminto: () => avaaLahtopiste(p.id, l, "profiilimuokkaus") }));
  }
  ryhma.append(lisaysrivi(t("pm.addStartpoint"), () => avaaLahtopiste(p.id, null, "profiilimuokkaus")));
}

function naytaTallennustila(teksti, palaa = false) {
  $("pm-tallennus").textContent = teksti;
  clearTimeout(tilaAjastin);
  if (palaa) tilaAjastin = setTimeout(() => ($("pm-tallennus").textContent = t("pm.autosave")), 2500);
}

function ajastaProfiilinTallennus(viive = 700) {
  clearTimeout(tallennusajastin);
  naytaTallennustila(t("pm.changes"));
  tallennusajastin = setTimeout(tallennaProfiili, viive);
}

async function tallennaProfiili() {
  clearTimeout(tallennusajastin);
  const p = nykyinenMuokattava();
  if (!p) return;
  const nimi = $("pm-nimi").value.trim();
  if (!nimi) {
    naytaTallennustila(t("pm.nameMissing"));
    return;
  }
  const data = {
    nimi,
    kuvaus: $("pm-kuvaus").value,
    discovery: $("pm-discovery").checked,
    discovery_source_playlist: $("pm-lahdelista").value,
    allow_provider_favorites: $("pm-suosikit").checked,
  };
  naytaTallennustila(t("pm.saving"));
  try {
    const uusi = await put(`api/hallinta/profiilit/${enc(p.id)}`, data);
    Object.assign(p, uusi);
    $("pm-discovery-lisa").textContent = discoveryLisa(uusi);
    if (profiiliPaluu === "mista") $("pm-paluu").textContent = uusi.nimi;
    naytaTallennustila(t("pm.saved"), true);
    await paivitaKaikki();
  } catch (e) {
    naytaTallennustila(t("pm.notSaved"));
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
  $("lm-paluu").textContent = paluu === "opas" ? t("nav.back") : profiili?.nimi || t("nav.back");
  $("lm-nimi").value = l?.nimi ?? "";
  $("lm-haku").value = "";
  $("lm-tulokset").replaceChildren();
  lmTila("");
  asetaSiementyyppi("artisti");
  piirraSiemenet();
  if (l) {
    poistolinkki($("lm-poisto"), t("lm.delete"), t("lm.deleteConfirm", { name: l.nimi }),
      async () => {
        await poista(`api/hallinta/profiilit/${enc(profiiliId)}/lahtopisteet/${l.id}`);
        ilmoita(t("lm.deleted", { name: l.nimi }), false, 2500);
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
    li.title = t(s.tyyppi === "artisti" ? "lm.artist" : "lm.playlist");
    const nimi = el("span", "siemen-nimi");
    if (s.tyyppi === "soittolista") nimi.append(el("span", "siemen-tyyppi", "≡"));
    nimi.append(s.nimi);
    const x = nappi(ikoni("x", 16), "siemen-poista", () => {
      lm.siemenet.splice(i, 1);
      piirraSiemenet();
      if ($("lm-haku").value.trim()) haeSiemenet();
    });
    x.setAttribute("aria-label", t("lm.remove", { name: s.nimi }));
    li.append(nimi, x);
    lista.append(li);
  });
  if (!lm.siemenet.length) {
    lista.append(el("li", "siemenet-tyhja", t(lm.satunnainen ? "lm.randomEmpty" : "lm.empty")));
  }
}

function asetaSiementyyppi(tyyppi) {
  lm.tyyppi = tyyppi;
  $("lm-tyyppi-artisti").setAttribute("aria-checked", String(tyyppi === "artisti"));
  $("lm-tyyppi-soittolista").setAttribute("aria-checked", String(tyyppi === "soittolista"));
  $("lm-haku").placeholder = t(tyyppi === "artisti" ? "lm.searchArtist" : "lm.searchPlaylist");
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
  lmTila(t("search.searching"));
  try {
    const v = await api(tyyppi === "artisti" ? `api/haku/siemenartistit?q=${enc(haku)}`
                                             : `api/haku/soittolistat?q=${enc(haku)}`);
    if (tunnus !== lmHakulaskuri) return;
    const kohteet = tyyppi === "artisti" ? v.artistit : v.soittolistat;
    tulokset.replaceChildren(...kohteet.map((k) => lisaystulos({
      kuva: k.kansikuva, nimi: k.nimi,
      lisa: tyyppi === "soittolista" ? k.omistaja || t("lm.playlist") : "",
      lisatty: lm.siemenet.some((s) => s.uri === k.uri),
      toiminto: async () => {
        lm.siemenet.push({ tyyppi, nimi: k.nimi, uri: k.uri });
        piirraSiemenet();
      },
    })));
    lmTila(kohteet.length ? "" : t("search.noResults"));
  } catch (e) {
    if (tunnus !== lmHakulaskuri) return;
    lmTila(t("search.failed", { error: e.message }));
  }
}

async function tallennaLahtopiste() {
  const nimi = $("lm-nimi").value.trim();
  if (!nimi) {
    ilmoita(t("lm.nameMissing"), true);
    $("lm-nimi").focus();
    return;
  }
  if (!lm.siemenet.length && !lm.satunnainen) {
    ilmoita(t("lm.seedMissing"), true);
    $("lm-haku").focus();
    return;
  }
  const polku = `api/hallinta/profiilit/${enc(lm.profiili)}/lahtopisteet`;
  const data = { nimi, siemenet: lm.siemenet };
  $("lm-tallenna").disabled = true;
  try {
    if (lm.id) await put(`${polku}/${lm.id}`, data);
    else await post(polku, data);
    ilmoita(t("lm.saved", { name: nimi }), false, 2500);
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
    ilmoita(t("guide.nameMissing"), true);
    return;
  }
  const b = $("opas-1-seuraava");
  b.disabled = true;
  try {
    opasProfiili = (await luoProfiili(nimi)).id;
    $("ilmoitus").hidden = true;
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
    ilmoita(t("guide.noPlayer"), true, 6000);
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
    ryhma.append(rivi({ nimi: l.nimi, lisa: l.siemenet.map((s) => s.nimi).join(", ") || t("pm.noSeeds"),
                        toiminto: () => avaaLahtopiste(opasProfiili, l, "opas") }));
  }
  if (lahtopisteet.length < OPAS_LAHTOPISTEITA) {
    ryhma.append(lisaysrivi(t("pm.addStartpoint"), () => avaaLahtopiste(opasProfiili, null, "opas")));
  }
  $("opas-valmis").disabled = !lahtopisteet.length;
}

async function opasValmis() {
  await paivitaKaikki();
  nayta("aloitus");
  const p = profiilit.find((x) => x.id === opasProfiili);
  if (p) valitseProfiili(p);
}

// ---------- kieli (3.3.0) ----------

function piirraKielivalinta() {
  const lista = $("kielilista");
  const valittu = kieliasetus();
  const vaihtoehdot = [
    { arvo: "auto", nimi: t("lang.auto"), lisa: t("lang.autoHint", { language: t(`lang.${selaimenKieli()}`) }) },
    { arvo: "en", nimi: t("lang.en") },
    { arvo: "fi", nimi: t("lang.fi") },
  ];
  lista.replaceChildren(...vaihtoehdot.map((v) => {
    const tekstit = el("span", "rivi-tekstit");
    tekstit.append(el("span", "rivi-nimi", v.nimi));
    if (v.lisa) tekstit.append(el("span", "rivi-lisa", v.lisa));
    const b = nappi([tekstit, ikoni("valittu", 22)], "soitinvaihtoehto", () => vaihdaKieli(v.arvo));
    b.setAttribute("role", "radio");
    b.setAttribute("aria-checked", String(v.arvo === (KIELET.includes(valittu) ? valittu : "auto")));
    if (v.arvo !== "auto") b.lang = v.arvo;
    return b;
  }));
}

// Valinta tallennetaan selaimeen: jokainen laite voi käyttää omaa kieltään.
async function vaihdaKieli(arvo) {
  try {
    localStorage.setItem(KIELIASETUS, arvo);
  } catch (_) {}
  await lataaKieli();
  piirraProfiilit();
  if (valittuProfiili) piirraLahtopisteet(valittuProfiili);
  if (viimeisinTila) piirraMini(viimeisinTila);
  if (hallinta) await piirraHallinta();
  else piirraKielivalinta();
}

// ---------- kunto ja musiikkipalvelu (3.3.1) ----------

let palvelu = { nimi: null, suosikit: false, samankaltaiset: null };

async function haePalvelu() {
  try {
    palvelu = await api("api/palvelu");
  } catch (_) {}
  palvelunNimi = palvelu.nimi;
  kaannaSivu(); // {service} kiinteisiin teksteihin
}

// Puuttuva tai väärä token tai Music Assistant ei vastaa: ohjesivu molemmilla kielillä.
async function tarkistaKunto() {
  let kunto;
  try {
    kunto = await api("api/kunto");
  } catch (_) {
    return true; // tarkistus itse ei onnistunut: jatketaan, virheet näkyvät tavalliseen tapaan
  }
  if (!kunto.ongelma) return true;
  const ha = kunto.home_assistant;
  $("kunto-otsikko").textContent = t(`health.${kunto.ongelma}.title`);
  $("kunto-teksti").textContent = t(`health.${kunto.ongelma}.text`, { url: kunto.ma_url });
  const askeleet = kunto.ongelma === "ma_unreachable"
    ? [t("health.step.maRunning"), t(ha ? "health.step.maUrlHa" : "health.step.maUrlEnv")]
    : [t("health.step.create"), t("health.step.copy"), t(ha ? "health.step.pasteHa" : "health.step.pasteEnv"),
       t("health.step.restart")];
  $("kunto-ohjeet").replaceChildren(...askeleet.map((a) => el("li", "", a)));
  $("kunto-uudelleen").onclick = () => location.reload();
  nayta("kunto");
  return false;
}

// ---------- käynnistys ----------

async function alusta() {
  await lataaKieli();
  if (!(await tarkistaKunto())) return;
  await haePalvelu();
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
    ilmoita(t("profiles.loadFailed", { error: e.message }), true, 10000);
  }
  aloitaMini();
}

alusta();
