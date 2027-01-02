"use strict";
/* Car Radar frontend.
   Deliberately dumb: it only fetches the pre-collected data/releases.json
   (built server-side by backend/crawler.py) and renders it.
   No AI, no crawling, no user-triggered data collection. */

const I18N = {
  en: {tagline:"Upcoming car releases worldwide",demoData:"Demo data",country:"Country",manufacturer:"Manufacturer",
    clear:"Clear",allCountries:"All countries",allManufacturers:"All manufacturers",timeline:"Timeline",
    calendar:"Calendar",charts:"Charts",chartsTitle:"🏁 Charts",chartsSub:"The next 12 months at a glance · {n} releases",chartOems:"Top 5 manufacturers",chartGroups:"Top 5 groups",chartCountries:"Top 5 maker countries",chartDrive:"Drivetrain mix",driveInfoBtn:"What do the drivetrain types mean?",driveInfoTitle:"Drivetrain types explained",driveInfoIntro:"The short codes in the chart stand for how a car is powered:",chartTypes:"Vehicle types",chartCountdown:"Next world premiere",chartShow:"Next motor show",chartShowNone:"No upcoming motor show known yet.",chartShowRunning:"Happening now!",chartShowExpected:"date expected",chartUnknown:"{n} of {total} not known yet",chartDriveNote:"Models with several drivetrains count for each. {n} of {total} not known yet.",chartDays:"Days",chartHours:"Hrs",chartMins:"Min",chartSecs:"Sec",chartToday:"Today!",chartNone:"No world premiere with a known date yet.",archive:"Archive",news:"News",newsTitle:"News of the last 7 days",newsAnnouncements:"New announcements",newsUpdates:"Updates",newsDelays:"Delays",newsDeliveries:"Deliveries",newsApp:"App news",newsEmpty:"Nothing in the last 7 days.",settings:"Settings",back:"Back",today:"Today",currency:"Currency",currencyHint:"Prices show the source currency first, with your currency converted in parentheses.",ratesAsOf:"Exchange rates as of",archiveIntro:"Last 12 months",archiveEmpty:"No past releases in the archive yet. Releases move here once their release month is over.",justAdded:"Just added",updated:"Update",delayed:"Delay",releasesTab:"Releases",favouritesTab:"Favourites",favAdd:"Add to favourites",favDone:"Favourited",favEmpty:"No favourites yet. Open a release and tap \u201c☆ Add to favourites\u201d or follow its brand in the detail view.",followAdd:"Follow {brand}",followDone:"Following {brand}",followingTag:"Following",followedBrands:"Followed brands",followedBrandsHint:"Releases from followed brands appear in the Favourites tab. Follow a brand in any release\u2019s detail view.",followedNone:"No brands followed yet.",unfollow:"Unfollow {brand}",language:"Language",languageHint:"UI language. Descriptions are translated server-side into English and German.",
    appearance:"Appearance",dark:"Dark",light:"Light",themeAuto:"Auto",themeDay:"Day",themeNight:"Night",themeAutoHint:"Auto follows your device\u2019s day/night setting.",region:"Home market / region",worldwide:"Worldwide",europe:"Europe",china:"China",northAmerica:"North America",asiaOther:"Asia (other)",
    regionHint:"Placeholder for now — later this can prioritise launches in your market and local pricing.",
    notifications:"Release notifications",notificationsHint:"Coming later: reminders for favourite brands/models (needs the native app or web push).",
    about:"About & data sources",feedback:"Feedback",feedbackHint:"Spotted a wrong date, a missing model or a bug? Tell us — every hint helps make Car Radar better.",feedbackSubject:"Car Radar feedback",aboutText:"Car Radar collects upcoming release dates server-side from official OEM press portals and automotive news sources worldwide. This app only displays the collected data — no searching or AI runs on your device. Every real entry links back to its source.",
    calHint:"Tap a highlighted day to jump to its release in the Timeline. Releases without an exact day are listed under the calendar for their period.",
    kindNew:"NEW",kindShow:"Concept car",kindWorld:"World premiere",kindMarket:"Market premiere",kindShowcar:"Concept car — not buyable directly",periodReleases:"Period releases",dateTba:"Date TBA",announcedTba:"Announced · date TBA",
    phasePremiere:"Premiere",phaseLaunch:"Launch",phaseDeliveries:"Deliveries",eventPremiere:"Premiere",
    filters:"Filters",filterAll:"All types",filterWorld:"World",filterMarket:"Market",filterShow:"Concept cars",filterDeliveries:"Delivery",
    confConfirmed:"Confirmed",confLikely:"Likely",confRumour:"Rumour",sources:"Sources",
    variantDerivative:"↳ Derivative",variantNewModel:"New model",derivativeOf:"Derivative",
    brandOfficialSub:"Official sub-brand of {parent}",brandPerformanceSub:"Performance sub-brand of {parent}",
    brandTuner:"Independent tuner — not part of {parent}",brandTunerNoParent:"Independent tuner — not part of an OEM",
    brandTunerShort:"Independent tuner",brandAlliance:"part of the {alliance} alliance",
    deriv_police:"Police version",deriv_long_wheelbase:"Long-wheelbase version",deriv_performance:"Performance version",deriv_special_edition:"Special edition",deriv_facelift:"Facelift",deriv_body_variant:"Body variant",deriv_special_vehicle:"Special vehicle",
    week:"Week",releases:"releases",release:"release",noResults:"No releases match these filters.",
    loadError:"Could not load release data. Please check your connection and reload.",
    noInfo:"No further information known yet.",source:"Source",announcedAs:"Announced as",originalAnnouncement:"Original announcement",
    vehicleType:"Vehicle type",drivetrain:"Drivetrain",seats:"Seats",power:"Power",range:"Range",
    dimensions:"Dimensions",price:"Price",highlights:"Highlights",seatUnit:"seats",imageCredit:"Photo",photoPlaceholderPrev:"Placeholder image (previous generation)",photoPlaceholderConcept:"Placeholder image (concept car)",photoPlaceholderShort:"Placeholder",demoNote:"Demo entry — illustrative only, not a verified announcement.",
    dataUpdated:"Data generated",entries:"entries"},
  de: {tagline:"Kommende Auto-Releases weltweit",demoData:"Demo-Daten",country:"Land",manufacturer:"Hersteller",
    clear:"Zurücksetzen",allCountries:"Alle Länder",allManufacturers:"Alle Hersteller",timeline:"Timeline",
    calendar:"Kalender",charts:"Charts",chartsTitle:"🏁 Charts",chartsSub:"Die nächsten 12 Monate auf einen Blick · {n} Releases",chartOems:"Top 5 Hersteller",chartGroups:"Top 5 Konzerne",chartCountries:"Top 5 Herstellerländer",chartDrive:"Antriebsmix",driveInfoBtn:"Was bedeuten die Antriebsarten?",driveInfoTitle:"Antriebsarten erklärt",driveInfoIntro:"Die Kürzel in der Grafik stehen dafür, wie ein Auto angetrieben wird:",chartTypes:"Fahrzeugtypen",chartCountdown:"Nächste Weltpremiere",chartShow:"Nächste Auto-Messe",chartShowNone:"Noch keine kommende Auto-Messe bekannt.",chartShowRunning:"Läuft gerade!",chartShowExpected:"Termin erwartet",chartUnknown:"{n} von {total} noch unbekannt",chartDriveNote:"Modelle mit mehreren Antrieben zählen für jeden. {n} von {total} noch unbekannt.",chartDays:"Tage",chartHours:"Std.",chartMins:"Min.",chartSecs:"Sek.",chartToday:"Heute!",chartNone:"Noch keine Weltpremiere mit bekanntem Termin.",archive:"Archiv",news:"News",newsTitle:"News der letzten 7 Tage",newsAnnouncements:"Neue Ankündigungen",newsUpdates:"Updates",newsDelays:"Verschiebungen",newsDeliveries:"Auslieferungen",newsApp:"Neu in der App",newsEmpty:"Nichts in den letzten 7 Tagen.",settings:"Einstellungen",back:"Zurück",today:"Heute",currency:"Währung",currencyHint:"Preise zeigen zuerst die Quellwährung, in Klammern deine Währung umgerechnet.",ratesAsOf:"Wechselkurse vom",archiveIntro:"Letzte 12 Monate",archiveEmpty:"Noch keine vergangenen Releases im Archiv. Releases wechseln hierher, sobald ihr Release-Monat vorbei ist.",justAdded:"Neu hinzugefügt",updated:"Update",delayed:"Verschoben",releasesTab:"Releases",favouritesTab:"Favoriten",favAdd:"Zu Favoriten hinzufügen",favDone:"Favorit",favEmpty:"Noch keine Favoriten. Öffne ein Release und tippe in der Detailansicht auf \u201e☆ Zu Favoriten hinzufügen\u201c oder folge seiner Marke.",followAdd:"{brand} folgen",followDone:"{brand} wird gefolgt",followingTag:"Gefolgt",followedBrands:"Gefolgte Marken",followedBrandsHint:"Releases gefolgter Marken erscheinen im Favoriten-Tab. Einer Marke folgst du in der Detailansicht eines Releases.",followedNone:"Noch keiner Marke gefolgt.",unfollow:"{brand} nicht mehr folgen",language:"Sprache",languageHint:"Sprache der Oberfläche. Beschreibungen werden serverseitig auf Englisch und Deutsch übersetzt.",
    appearance:"Erscheinungsbild",dark:"Dunkel",light:"Hell",themeAuto:"Auto",themeDay:"Tag",themeNight:"Nacht",themeAutoHint:"Auto folgt der Tag-/Nacht-Einstellung deines Geräts.",region:"Heimatmarkt / Region",worldwide:"Weltweit",europe:"Europa",china:"China",northAmerica:"Nordamerika",asiaOther:"Asien (sonstige)",
    regionHint:"Noch ein Platzhalter — später können damit Launches in deinem Markt und lokale Preise priorisiert werden.",
    notifications:"Release-Benachrichtigungen",notificationsHint:"Kommt später: Erinnerungen für Lieblingsmarken/-modelle (braucht die native App oder Web-Push).",
    about:"Über & Datenquellen",feedback:"Feedback",feedbackHint:"Falsches Datum, fehlendes Modell oder ein Fehler entdeckt? Schreib uns – jeder Hinweis macht Car Radar besser.",feedbackSubject:"Car Radar Feedback",aboutText:"Car Radar sammelt kommende Release-Termine serverseitig aus offiziellen OEM-Presseportalen und Auto-News-Quellen weltweit. Diese App zeigt nur die gesammelten Daten an — auf deinem Gerät läuft keine Suche und keine KI. Jeder echte Eintrag verlinkt auf seine Quelle.",
    calHint:"Tippe auf einen hervorgehobenen Tag, um zum Release in der Timeline zu springen. Releases ohne exakten Tag stehen unter dem Kalender für ihren Zeitraum.",
    kindNew:"NEU",kindShow:"Konzeptauto",kindWorld:"Weltpremiere",kindMarket:"Marktpremiere",kindShowcar:"Konzeptauto — nicht direkt käuflich",periodReleases:"Zeitraum-Releases",dateTba:"Termin offen",announcedTba:"Angekündigt · Termin offen",
    phasePremiere:"Premiere",phaseLaunch:"Marktstart",phaseDeliveries:"Auslieferung",eventPremiere:"Premiere",
    filters:"Filter",filterAll:"Alle Typen",filterWorld:"Welt",filterMarket:"Markt",filterShow:"Konzeptautos",filterDeliveries:"Lieferung",
    confConfirmed:"Bestätigt",confLikely:"Wahrscheinlich",confRumour:"Gerücht",sources:"Quellen",
    variantDerivative:"↳ Derivat",variantNewModel:"Neues Modell",derivativeOf:"Derivat",
    brandOfficialSub:"Offizielle Untermarke von {parent}",brandPerformanceSub:"Performance-Untermarke von {parent}",
    brandTuner:"Unabhängiger Tuner — gehört nicht zu {parent}",brandTunerNoParent:"Unabhängiger Tuner — gehört zu keinem OEM",
    brandTunerShort:"Unabhängiger Tuner",brandAlliance:"Teil der {alliance}-Allianz",
    deriv_police:"Polizeiversion",deriv_long_wheelbase:"Langversion",deriv_performance:"Performance-Version",deriv_special_edition:"Sondermodell",deriv_facelift:"Facelift",deriv_body_variant:"Karosserievariante",deriv_special_vehicle:"Sonderfahrzeug",
    week:"KW",releases:"Releases",release:"Release",noResults:"Keine Releases für diese Filter.",
    loadError:"Release-Daten konnten nicht geladen werden. Bitte Verbindung prüfen und neu laden.",
    noInfo:"Noch keine weiteren Informationen bekannt.",source:"Quelle",announcedAs:"Angekündigt als",originalAnnouncement:"Originalmeldung",
    vehicleType:"Fahrzeugtyp",drivetrain:"Antrieb",seats:"Sitze",power:"Leistung",range:"Reichweite",
    dimensions:"Maße",price:"Preis",highlights:"Highlights",seatUnit:"Sitze",imageCredit:"Foto",photoPlaceholderPrev:"Platzhalterbild (Vorgängermodell)",photoPlaceholderConcept:"Platzhalterbild (Konzeptauto)",photoPlaceholderShort:"Platzhalter",demoNote:"Demo-Eintrag — nur zur Veranschaulichung, keine verifizierte Ankündigung.",
    dataUpdated:"Daten erstellt",entries:"Einträge"}
};

const state = {
  releases: [], meta: null, brands: {}, shows: [],
  country: "", brand: "", kindPhase: "", // "" | world | market | show | deliveries
  lang: localStorage.getItem("cwr-lang") || "en",
  theme: ["auto","dark","light"].includes(localStorage.getItem("cwr-theme")) ? localStorage.getItem("cwr-theme") : "auto", // Auto default; explicit Day/Night choice preserved
  calCursor: null, // Date at first of displayed month
  filtersOpen: false, // collapsed by default; remembered while switching tabs
  currency: localStorage.getItem("cwr-currency") || "EUR",
  rates: {base:"EUR", date:"2026-12-27", source:"fallback",
          rates:{EUR:1, USD:1.08, CNY:7.8, JPY:170, GBP:0.85}},
  currentTab: "news", settingsOpen: false, // News is the start tab (Timo, 2026-12-29)
  newsCollapsed: loadNewsCollapsed(), // Set of news section keys, expanded by default
  listTab: "releases", // timeline segmented tabs: releases | favourites
  favourites: loadFavourites(), // Set of release ids, on-device only
  followedBrands: loadFollowedBrands(), // Set of brand names, on-device only
  detailId: null,
};
/* News sections (2026-12-29): rubrics collapsible via heading tap,
   initially expanded (App News collapsed); collapsed keys remembered on-device. */
function loadNewsCollapsed() {
  try {
    const keys = JSON.parse(localStorage.getItem("cwr-news-collapsed") || "[]");
    const set = new Set(Array.isArray(keys) ? keys.filter((x) => typeof x === "string") : []);
    /* App News starts collapsed (Timo, 2026-12-30); once the user
       toggles it, their stored choice wins. */
    if (!localStorage.getItem("cwr-news-defaults-v2")) {
      set.add("newsApp");
      localStorage.setItem("cwr-news-defaults-v2", "1");
      localStorage.setItem("cwr-news-collapsed", JSON.stringify([...set]));
    }
    return set;
  } catch { return new Set(["newsApp"]); }
}
function toggleNewsSection(key) {
  if (state.newsCollapsed.has(key)) state.newsCollapsed.delete(key);
  else state.newsCollapsed.add(key);
  try { localStorage.setItem("cwr-news-collapsed", JSON.stringify([...state.newsCollapsed])); } catch {}
  renderNews();
}
/* Favourites: ids starred in the detail view only (list cards stay
   calm, no star). Persisted on-device; frontend stays dumb. */
function loadFavourites() {
  try {
    const ids = JSON.parse(localStorage.getItem("cwr-favourites") || "[]");
    return new Set(Array.isArray(ids) ? ids.filter((x) => typeof x === "string") : []);
  } catch { return new Set(); }
}
function isFavourite(r) { return state.favourites.has(r.id); }
function toggleFavourite(id) {
  if (state.favourites.has(id)) state.favourites.delete(id);
  else state.favourites.add(id);
  try { localStorage.setItem("cwr-favourites", JSON.stringify([...state.favourites])); } catch {}
}
/* Brand-follow (2026-12-29): discreet — toggle only in the detail
   view next to the favourite button, removable chips in the
   Favourites tab + Settings. Followed-brand releases join the
   Favourites tab with a subtle tag; cards otherwise stay calm. */
function loadFollowedBrands() {
  try {
    const names = JSON.parse(localStorage.getItem("cwr-followed-brands") || "[]");
    // Brand renames keep existing follows (GAC/Trumpchi -> GAC Trumpchi,
    // 2026-12-30 company-structure fix).
    const renamed = {"GAC": "GAC Trumpchi", "Trumpchi": "GAC Trumpchi"};
    return new Set(Array.isArray(names)
      ? names.filter((x) => typeof x === "string" && x).map((x) => renamed[x] || x)
      : []);
  } catch { return new Set(); }
}
function isFollowedBrand(r) { return state.followedBrands.has(r.brand); }
function inFavourites(r) { return isFavourite(r) || isFollowedBrand(r); }
function toggleFollowBrand(brand) {
  if (state.followedBrands.has(brand)) state.followedBrands.delete(brand);
  else state.followedBrands.add(brand);
  try { localStorage.setItem("cwr-followed-brands", JSON.stringify([...state.followedBrands])); } catch {}
}
const t = (k) => (I18N[state.lang] && I18N[state.lang][k]) || I18N.en[k] || "";
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

/* Country -> flag emoji for the compact card header (name stays as
   title/aria-label). Covers every country in the registry/data. */
const FLAGS = {"Germany":"🇩🇪","China":"🇨🇳","CN":"🇨🇳","United States":"🇺🇸","USA":"🇺🇸",
  "Japan":"🇯🇵","South Korea":"🇰🇷","Korea":"🇰🇷","France":"🇫🇷","FR":"🇫🇷","Italy":"🇮🇹",
  "United Kingdom":"🇬🇧","UK":"🇬🇧","Sweden":"🇸🇪","Spain":"🇪🇸","Czechia":"🇨🇿",
  "Czech Republic":"🇨🇿","Romania":"🇷🇴","India":"🇮🇳","Vietnam":"🇻🇳","Turkey":"🇹🇷",
  "Türkiye":"🇹🇷","Malaysia":"🇲🇾","Thailand":"🇹🇭","Indonesia":"🇮🇩","Brazil":"🇧🇷",
  "Russia":"🇷🇺","Netherlands":"🇳🇱","NL":"🇳🇱","Poland":"🇵🇱","Austria":"🇦🇹",
  "Belarus":"🇧🇾","Australia":"🇦🇺","Argentina":"🇦🇷","Colombia":"🇨🇴","Croatia":"🇭🇷",
  "Denmark":"🇩🇰","Greece":"🇬🇷","GR":"🇬🇷","Iran":"🇮🇷","Taiwan":"🇹🇼",
  "United Arab Emirates":"🇦🇪","UAE":"🇦🇪","Canada":"🇨🇦","Mexico":"🇲🇽","Ukraine":"🇺🇦",
  "Switzerland":"🇨🇭","Belgium":"🇧🇪","Finland":"🇫🇮","Norway":"🇳🇴","Portugal":"🇵🇹",
  "Hungary":"🇭🇺","Slovakia":"🇸🇰","Slovenia":"🇸🇮","Serbia":"🇷🇸","Bulgaria":"🇧🇬",
  "Lithuania":"🇱🇹","Latvia":"🇱🇻","Estonia":"🇪🇪","Ireland":"🇮🇪","Iceland":"🇮🇸",
  "Philippines":"🇵🇭","Singapore":"🇸🇬","Pakistan":"🇵🇰","Bangladesh":"🇧🇩",
  "Sri Lanka":"🇱🇰","Nepal":"🇳🇵","Egypt":"🇪🇬","Morocco":"🇲🇦","Algeria":"🇩🇿",
  "Tunisia":"🇹🇳","Nigeria":"🇳🇬","Kenya":"🇰🇪","South Africa":"🇿🇦","Chile":"🇨🇱",
  "Peru":"🇵🇪","Uruguay":"🇺🇾","Paraguay":"🇵🇾","Ecuador":"🇪🇨","Venezuela":"🇻🇪",
  "Kazakhstan":"🇰🇿","Uzbekistan":"🇺🇿","Azerbaijan":"🇦🇿","Georgia":"🇬🇪",
  "Armenia":"🇦🇲","Israel":"🇮🇱","Saudi Arabia":"🇸🇦","Qatar":"🇶🇦","Kuwait":"🇰🇼",
  "Oman":"🇴🇲","Jordan":"🇯🇴","Lebanon":"🇱🇧","Iraq":"🇮🇶","Mongolia":"🇲🇳",
  "Myanmar":"🇲🇲","Cambodia":"🇰🇭","Laos":"🇱🇦","Brunei":"🇧🇳","New Zealand":"🇳🇿",
  "Luxembourg":"🇱🇺","Malta":"🇲🇹","Cyprus":"🇨🇾","Montenegro":"🇲🇪",
  "North Macedonia":"🇲🇰","Bosnia and Herzegovina":"🇧🇦","Albania":"🇦🇱",
  "Moldova":"🇲🇩","International":"🌐"};
const flagFor = (country) => FLAGS[country] || "🌐";
/* German display names for countries/regions appearing in data/registry.
   Filter values stay the original English names; only display translates. */
const COUNTRY_DE = {"Germany":"Deutschland","China":"China","CN":"China",
  "United States":"Vereinigte Staaten","USA":"USA","Japan":"Japan",
  "South Korea":"Südkorea","Korea":"Südkorea","France":"Frankreich","FR":"Frankreich",
  "Italy":"Italien","United Kingdom":"Vereinigtes Königreich","UK":"Vereinigtes Königreich",
  "Sweden":"Schweden","Spain":"Spanien","Czechia":"Tschechien","Czech Republic":"Tschechien",
  "Romania":"Rumänien","India":"Indien","Vietnam":"Vietnam","Turkey":"Türkei","Türkiye":"Türkei",
  "Malaysia":"Malaysia","Thailand":"Thailand","Indonesia":"Indonesien","Brazil":"Brasilien",
  "Russia":"Russland","Netherlands":"Niederlande","NL":"Niederlande","Poland":"Polen",
  "Austria":"Österreich","Belarus":"Belarus","Australia":"Australien","Argentina":"Argentinien",
  "Colombia":"Kolumbien","Croatia":"Kroatien","Denmark":"Dänemark","Greece":"Griechenland",
  "GR":"Griechenland","Iran":"Iran","Taiwan":"Taiwan","United Arab Emirates":"Vereinigte Arabische Emirate",
  "UAE":"Vereinigte Arabische Emirate","Canada":"Kanada","Mexico":"Mexiko","Ukraine":"Ukraine",
  "Switzerland":"Schweiz","Belgium":"Belgien","Finland":"Finnland","Norway":"Norwegen",
  "Portugal":"Portugal","Hungary":"Ungarn","Slovakia":"Slowakei","Slovenia":"Slowenien",
  "Serbia":"Serbien","Bulgaria":"Bulgarien","Lithuania":"Litauen","Latvia":"Lettland",
  "Estonia":"Estland","Ireland":"Irland","Iceland":"Island","Philippines":"Philippinen",
  "Singapore":"Singapur","Pakistan":"Pakistan","Bangladesh":"Bangladesch",
  "Sri Lanka":"Sri Lanka","Nepal":"Nepal","Egypt":"Ägypten","Morocco":"Marokko",
  "Algeria":"Algerien","Tunisia":"Tunesien","Nigeria":"Nigeria","Kenya":"Kenia",
  "South Africa":"Südafrika","Chile":"Chile","Peru":"Peru","Uruguay":"Uruguay",
  "Paraguay":"Paraguay","Ecuador":"Ecuador","Venezuela":"Venezuela",
  "Kazakhstan":"Kasachstan","Uzbekistan":"Usbekistan","Azerbaijan":"Aserbaidschan",
  "Georgia":"Georgien","Armenia":"Armenien","Israel":"Israel","Saudi Arabia":"Saudi-Arabien",
  "Qatar":"Katar","Kuwait":"Kuwait","Oman":"Oman","Jordan":"Jordanien","Lebanon":"Libanon",
  "Iraq":"Irak","Mongolia":"Mongolei","Myanmar":"Myanmar","Cambodia":"Kambodscha",
  "Laos":"Laos","Brunei":"Brunei","New Zealand":"Neuseeland","Luxembourg":"Luxemburg",
  "Malta":"Malta","Cyprus":"Zypern","Montenegro":"Montenegro",
  "North Macedonia":"Nordmazedonien","Bosnia and Herzegovina":"Bosnien und Herzegowina",
  "Albania":"Albanien","Moldova":"Moldau","International":"International",
  "Europe":"Europa","Asia":"Asien","North America":"Nordamerika",
  "South America":"Südamerika","Africa":"Afrika","Oceania":"Ozeanien",
  "Middle East":"Naher Osten"};
const REGION_DE = {EU:"Europa",AS:"Asien",NA:"Nordamerika",SA:"Südamerika",
  AF:"Afrika",OC:"Ozeanien",ME:"Naher Osten"};
const REGION_EN = {EU:"Europe",AS:"Asia",NA:"North America",SA:"South America",
  AF:"Africa",OC:"Oceania",ME:"Middle East"};
function countryLabel(name) {
  if (!name) return "";
  return state.lang === "de" ? (COUNTRY_DE[name] || name) : name;
}
function marketLabel(market) {
  if (!market) return "";
  const code = market.code || "";
  if (REGION_EN[code]) return state.lang === "de" ? REGION_DE[code] : (market.label || REGION_EN[code]);
  if (market.label) return countryLabel(market.label);
  if (code.length === 2) {
    try { return new Intl.DisplayNames([state.lang === "de" ? "de" : "en"], {type:"region"}).of(code.toUpperCase()) || code; }
    catch { return code; }
  }
  return code;
}
/* Date period labels are stored in English ("Early 2027", "11 January 2027");
   translate for display in German UI. H1/H2/Q1.. and bare years stay. */
const MONTH_DE = {January:"Januar",February:"Februar",March:"März",April:"April",
  May:"Mai",June:"Juni",July:"Juli",August:"August",September:"September",
  October:"Oktober",November:"November",December:"Dezember"};
const PERIOD_DE = {Early:"Anfang",Mid:"Mitte",Late:"Ende",Spring:"Frühjahr",
  Summer:"Sommer",Autumn:"Herbst",Fall:"Herbst",Winter:"Winter"};
function dateLabel(label) {
  if (label === "Date TBA") return t("dateTba");
  if (!label || state.lang !== "de") return label || "";
  const exact = label.match(/^(\d{1,2}) (January|February|March|April|May|June|July|August|September|October|November|December) (\d{4})$/);
  if (exact) return `${exact[1]}. ${MONTH_DE[exact[2]]} ${exact[3]}`;
  return label.replace(/\b(January|February|March|April|May|June|July|August|September|October|November|December)\b/g,
      (m) => MONTH_DE[m])
    .replace(/^(Early|Mid|Late|Spring|Summer|Autumn|Fall|Winter)\b/,
      (m) => PERIOD_DE[m]);
}
/* Card header row: brand name left-aligned with the small country flag
   right after the name (Timo 2026-12-27: flag no taller than the brand
   text, not beside the logo) and the parent marker under it; the small
   brand logo sits at the right end (swapped 2026-12-28). The large
   logo stage placeholder for missing photos is unaffected. */
/* Brand classification (assets/brands.json): manufacturer vs official
   (performance) sub-brand vs independent tuner (Timo 2026-12-27, after
   Alpina became BMW Alpina). Cards stay clean: a tiny "↳ Parent" /
   "Tuner" marker under the brand name; the detail view spells it out. */
function brandClass(r) {
  const reg = state.brands[r.brand] || {};
  return {type: reg.brandType || "manufacturer", parent: reg.parentBrand || null,
          alliance: reg.alliance || null, note: reg.note || null};
}
function brandClassLabel(r) {
  const {type, parent, alliance} = brandClass(r);
  const ally = alliance ? ", " + t("brandAlliance").replace("{alliance}", alliance) : "";
  if (type === "official_subbrand" && parent)
    return t("brandOfficialSub").replace("{parent}", parent) + ally;
  if (type === "performance_subbrand" && parent)
    return t("brandPerformanceSub").replace("{parent}", parent);
  if (type === "independent_tuner")
    return parent ? t("brandTuner").replace("{parent}", parent)
                  : t("brandTunerNoParent");
  return "";
}
function brandMarker(r) {
  const {type, parent, alliance} = brandClass(r);
  const label = brandClassLabel(r);
  if (!label) return "";
  const short = type === "independent_tuner" ? t("brandTunerShort")
    : `↳ ${parent}${alliance ? " · " + alliance : ""}`;
  return `<span class="brand-marker brand-marker-${esc(type)}" title="${esc(label)}">${esc(short)}</span>`;
}
function brandRow(r) {
  return `<span class="card-brand">` +
    `<span class="brand-name-wrap"><span class="brand-name-row">` +
    `<span class="brand-name">${esc(r.brand)}</span>` +
    `<span class="flag" title="${esc(countryLabel(r.brandCountry))}" aria-label="${esc(countryLabel(r.brandCountry))}">${flagFor(r.brandCountry)}</span>` +
    `</span>${brandMarker(r)}</span>${logoBadge(r)}</span>`;
}

/* Release-kind badge: world premiere (globe+NEW), market premiere
   (NEW+flag, or NEW+region code like EU), showcar (Concept car). No badge when
   the kind is unknown — never forced. */
/* White monochrome globe (currentColor) for the world-premiere badge
   and filter chip — the blue 🌐 emoji clashed with the purple chip. */
const GLOBE_SVG = `<svg class="globe-icon" viewBox="0 0 24 24" width="13" height="13" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.7 2.6 4 5.7 4 9s-1.3 6.4-4 9c-2.7-2.6-4-5.7-4-9s1.3-6.4 4-9z"/></svg>`;
const REGION_CODES = new Set(["EU","AS","NA","SA","AF","OC","ME"]);
function flagForCode(code) {
  if (!code || REGION_CODES.has(code) || code.length !== 2) return null;
  return String.fromCodePoint(...[...code.toUpperCase()].map((c) => 0x1F1E6 + c.charCodeAt(0) - 65));
}
function kindBadge(r) {
  if (r.releaseKind === "world_premiere")
    return `<span class="pill kind kind-world" title="${esc(t("kindWorld"))}">${GLOBE_SVG} ${esc(t("kindNew"))}</span>`;
  if (r.releaseKind === "market_premiere") {
    const code = r.market && r.market.code;
    const flag = flagForCode(code);
    const ml = marketLabel(r.market);
    const label = ml ? `${t("kindMarket")}: ${ml}` : t("kindMarket");
    return `<span class="pill kind kind-market" title="${esc(label)}">${esc(t("kindNew"))} ${flag || esc(code || "")}</span>`;
  }
  if (r.releaseKind === "showcar")
    return `<span class="pill kind kind-show" title="${esc(t("kindShowcar"))}">${esc(t("kindShow"))}</span>`;
  return "";
}
function kindLabel(r) {
  if (r.releaseKind === "world_premiere") return t("kindWorld");
  if (r.releaseKind === "market_premiere") {
    const ml = marketLabel(r.market);
    return ml ? `${t("kindMarket")}: ${ml}` : t("kindMarket");
  }
  if (r.releaseKind === "showcar") return t("kindShowcar");
  return "";
}
/* Event phase (set server-side): which milestone the date refers to.
   The phase badge shows ONLY when there is no release-kind badge (no
   double badges), and only for launch/deliveries — a plain premiere
   without a kind gets no pill, the detail view still names the phase. */
function phaseLabel(r) {
  if (r.eventPhase === "premiere") return t("phasePremiere");
  if (r.eventPhase === "launch") return t("phaseLaunch");
  if (r.eventPhase === "deliveries") return t("phaseDeliveries");
  return "";
}
function phaseBadge(r) {
  if (r.releaseKind) return "";
  if (r.eventPhase === "deliveries")
    return `<span class="pill phase phase-deliveries" title="${esc(t("phaseDeliveries"))}">🚚 ${esc(t("phaseDeliveries"))}</span>`;
  if (r.eventPhase === "launch")
    return `<span class="pill phase phase-launch" title="${esc(t("phaseLaunch"))}">${esc(t("phaseLaunch"))}</span>`;
  return "";
}
/* Confidence badge (set server-side): confirmed = OEM/official channel,
   likely = news with a concrete date, rumour = rumour language. Subtle
   for confirmed/likely, yellow for rumour; none for demo/unknown. */
function confidenceLabel(r) {
  if (r.confidence === "confirmed") return t("confConfirmed");
  if (r.confidence === "likely") return t("confLikely");
  if (r.confidence === "rumour") return t("confRumour");
  return "";
}
function confidenceBadge(r) {
  const label = confidenceLabel(r);
  if (!label) return "";
  return `<span class="pill conf conf-${esc(r.confidence)}">${esc(label)}</span>`;
}
/* Variant badge (set server-side): derivative of an existing model
   (police / L / performance / facelift / ...) vs explicitly new model.
   Distinct dashed-outline pill so it never reads as a premiere badge;
   the detail view names the derivative type. */
function derivativeTypeLabel(r) {
  return r.derivativeType ? t("deriv_" + r.derivativeType) : "";
}
function variantBadge(r) {
  if (r.variantKind === "derivative") {
    const type = derivativeTypeLabel(r);
    const title = type ? `${t("derivativeOf")}: ${type}` : t("variantDerivative");
    return `<span class="pill variant variant-derivative" title="${esc(title)}">${esc(t("variantDerivative"))}</span>`;
  }
  if (r.variantKind === "new_model")
    return `<span class="pill variant variant-new" title="${esc(t("variantNewModel"))}">${esc(t("variantNewModel"))}</span>`;
  return "";
}
function variantLabel(r) {
  if (r.variantKind === "derivative") {
    const type = derivativeTypeLabel(r);
    return type ? `${t("derivativeOf")}: ${type}` : t("variantDerivative");
  }
  if (r.variantKind === "new_model") return t("variantNewModel");
  return "";
}

/* Spec labels: details store canonical EN vehicle types and drivetrain
   codes ("BEV", "BEV + PHEV"); display localises them. Demo strings
   ("Electric (BEV)", "Estate / Wagon") map too, anything unknown passes
   through unchanged. */
const VEHICLE_DE = {Sedan:"Limousine",Hatchback:"Kompaktwagen",Wagon:"Kombi",
  "Estate / Wagon":"Kombi",Coupe:"Coupé","Coupé":"Coupé",Convertible:"Cabrio",
  Supercar:"Supersportwagen","Sports car":"Sportwagen"};
function vehicleTypeLabel(v) {
  if (!v) return "";
  return state.lang === "de" ? (VEHICLE_DE[v] || v) : v;
}
const DRIVE_LABEL = {
  BEV:{en:"Electric (BEV)",de:"Elektroantrieb (BEV)"},
  PHEV:{en:"Plug-in hybrid (PHEV)",de:"Plug-in-Hybrid (PHEV)"},
  HEV:{en:"Hybrid (HEV)",de:"Hybridantrieb (HEV)"},
  REEV:{en:"Range-extended EV (REEV)",de:"Range-Extender-EV (REEV)"},
  ICE:{en:"Combustion (ICE)",de:"Verbrenner (ICE)"},
  CNG:{en:"Natural gas (CNG)",de:"Erdgas (CNG)"},
  FCEV:{en:"Fuel cell (FCEV)",de:"Brennstoffzelle (FCEV)"},
  "Electric (BEV)":{en:"Electric (BEV)",de:"Elektroantrieb (BEV)"},
  "Petrol (ICE)":{en:"Petrol (ICE)",de:"Benziner (ICE)"},
  "Range-extended EV (REEV)":{en:"Range-extended EV (REEV)",de:"Range-Extender-EV (REEV)"}};
function drivetrainLabel(v, short) {
  if (!v) return "";
  return v.split("+").map((part) => {
    const code = part.trim();
    if (short && DRIVE_LABEL[code] && /^[A-Z]+$/.test(code)) return code;
    const label = DRIVE_LABEL[code];
    return label ? label[state.lang] || label.en : code;
  }).join(" + ");
}
const fmtNum = (n) => Number(n).toLocaleString(state.lang === "de" ? "de-DE" : "en-GB");
function formatMoney(amount, currency) {
  try {
    return new Intl.NumberFormat(state.lang === "de" ? "de-DE" : "en-GB",
      {style:"currency",currency,maximumFractionDigits:0}).format(amount);
  } catch { return `${fmtNum(Math.round(amount))} ${currency}`; }
}
function convertMoney(amount, from, to) {
  const rates = (state.rates && state.rates.rates) || {};
  if (!rates[from] || !rates[to]) return null;
  return amount / rates[from] * rates[to];
}
function priceLabel(price) {
  if (!price) return "";
  if (typeof price === "string") return price; // demo entries
  if (typeof price.amount !== "number" || !price.currency) return "";
  const approx = price.approx ? "~" : "";
  const source = price.amountMax
    ? `${approx}${formatMoney(price.amount, price.currency)}–${formatMoney(price.amountMax, price.currency)}`
    : `${approx}${formatMoney(price.amount, price.currency)}`;
  if (price.currency === state.currency) return source;
  const lo = convertMoney(price.amount, price.currency, state.currency);
  if (lo === null) return source;
  const round = (v) => state.currency === "JPY" || state.currency === "CNY"
    ? Math.round(v / 100) * 100 : Math.round(v / 10) * 10;
  const converted = price.amountMax
    ? `~${formatMoney(round(lo), state.currency)}–${formatMoney(round(convertMoney(price.amountMax, price.currency, state.currency)), state.currency)}`
    : `~${formatMoney(round(lo), state.currency)}`;
  return `${source} (${converted})`;
}
/* Highlights are stored as canonical EN strings; localise the known
   shapes, pass anything else (incl. demo text) through. */
function highlightLabel(h) {
  if (state.lang !== "de") return h;
  return h.replace(/^Level ([23]\+?) autonomy$/, "Level $1 Autonomie")
    .replace(/^(\d+) screens$/, "$1 Bildschirme")
    .replace(/^Limited to ([\d,]+) units$/, "Limitiert auf $1 Stück")
    .replace(/^800V architecture$/, "800-V-Architektur")
    .replace(/^Battery swap$/, "Batteriewechsel")
    .replace(/^All-wheel drive$/, "Allradantrieb");
}
function initials(brand) {
  return brand.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?";
}
/* Brand logo registry (assets/brands.json): real OEM logos, used as the
   placeholder until a press/spy photo exists. r.logoUrl in the data wins
   over the registry; unknown brands degrade to initials. */
function brandInfo(r) {
  const reg = state.brands[r.brand] || {};
  return {
    logo: r.logoUrl || reg.logo || null,
    accent: reg.accent || "#b79cff",
    mono: r.logoUrl ? false : !!reg.mono, // mono logos are dark artwork -> shown white
    plate: r.logoUrl ? false : !!reg.plate, // dark colour logos get a light plate
  };
}
function logoImg(r, info) {
  return `<img src="${esc(info.logo)}" alt="${esc(r.brand)} logo" loading="lazy"
    onerror="this.onerror=null;this.replaceWith(Object.assign(document.createElement('span'),{className:'logo-fallback',textContent:'${esc(initials(r.brand))}'}))">`;
}
function logoBadge(r) {
  const info = brandInfo(r);
  if (!info.logo) return `<span class="logo-badge initials" aria-hidden="true">${esc(initials(r.brand))}</span>`;
  const cls = `logo-badge has-logo${info.mono ? " mono" : ""}${info.plate ? " plate" : ""}`;
  return `<span class="${cls}" style="--brand-accent:${esc(info.accent)}">${logoImg(r, info)}</span>`;
}
/* Logo stage: the real brand logo, large and centred on a light plate over a
   dark radar stage. No model text in the thumb (card body has it; it clipped);
   the large detail hero keeps the label. Placeholder until a photo exists. */
function logoStage(r, large) {
  const info = brandInfo(r);
  const centre = info.logo
    ? `<span class="stage-logo${info.mono ? " mono" : ""}${info.plate ? " plate" : ""}">${logoImg(r, info)}</span>`
    : `<span class="stage-initials" aria-hidden="true">${esc(initials(r.brand))}</span>`;
  const label = large ? `<span class="stage-model">${esc(r.brand)} ${esc(r.model)}</span>` : "";
  return `<div class="logo-stage${large ? " large" : ""}" style="--brand-accent:${esc(info.accent)}">
    ${centre}${label}</div>`;
}
/* Photo display chain (2026-12-28 root fix): localised file first,
   then the remote official/CC original, then the logo stage. Entries
   whose local file is not in the repo yet (404) or that only carry
   imageOriginalUrl must never show the logo while a photo exists. */
function photoSrc(r) { return r.imageUrl || r.imageOriginalUrl || ""; }
function imageFallback(img, id) {
  const r = state.releases.find((x) => x.id === id);
  if (r && r.imageOriginalUrl && img.dataset.stage !== "orig"
      && !img.src.endsWith(r.imageOriginalUrl)) {
    img.dataset.stage = "orig";
    img.src = r.imageOriginalUrl;
    return;
  }
  const host = img.closest(".thumb, .detail-hero");
  if (r && host) host.innerHTML = logoStage(r, host.classList.contains("detail-hero"));
}
/* Placeholder photo (Timo, 2026-12-31): the kept photo is known to
   show the previous generation (or the concept car) and no better
   photo exists yet — say so instead of passing it off as the new
   car. Small badge on the card thumb, full caption in the detail
   hero next to the credit. */
function photoPlaceholderLabel(r) {
  if (!r.photoIsPlaceholder || !photoSrc(r)) return "";
  return t(r.photoNote === "concept"
    ? "photoPlaceholderConcept" : "photoPlaceholderPrev");
}
function thumbHtml(r) {
  if (photoSrc(r)) {
    const label = photoPlaceholderLabel(r);
    return `<div class="thumb"><img src="${esc(photoSrc(r))}" alt="${esc(r.brand)} ${esc(r.model)}" loading="lazy"
      onerror="imageFallback(this,'${esc(r.id)}')">${label
      ? `<span class="photo-placeholder-badge" title="${esc(label)}">${esc(t("photoPlaceholderShort"))}</span>` : ""}</div>`;
  }
  return `<div class="thumb">${logoStage(r, false)}</div>`;
}
function parseDate(iso) { const [y, m, d] = iso.split("-").map(Number); return new Date(y, m - 1, d); }
function isoWeek(date) {
  const d = new Date(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()));
  const day = d.getUTCDay() || 7; d.setUTCDate(d.getUTCDate() + 4 - day);
  const yearStart = new Date(Date.UTC(d.getUTCFullYear(), 0, 1));
  return Math.ceil((((d - yearStart) / 86400000) + 1) / 7);
}
/* Month range for vague period headers ("Jan–Mar" for Q1/Spring/Early,
   "Jan–Jun" for H1). Empty when it would just repeat the label: single
   month, bare year, or a range inside one month. */
function periodRange(r) {
  const p = r.releaseDate.precision;
  if (p === "month" || p === "year" || p === "day" || p === "tba") return "";
  if (/–/.test(r.releaseDate.label || "")) return ""; // label already a range
  const s = parseDate(r.releaseDate.start), e = parseDate(r.releaseDate.end || r.releaseDate.start);
  if (s.getFullYear() === e.getFullYear() && s.getMonth() === e.getMonth()) return "";
  const loc = state.lang === "de" ? "de-DE" : "en-GB";
  const mon = (d) => d.toLocaleDateString(loc, {month: "short"}).replace(".", "");
  return `${mon(s)}–${mon(e)}`;
}
/* Kind/phase filter chips: world/market/show match releaseKind,
   deliveries matches eventPhase (its entries have no kind badge). */
function matchesKindPhase(r) {
  switch (state.kindPhase) {
    case "world": return r.releaseKind === "world_premiere";
    case "market": return r.releaseKind === "market_premiere";
    case "show": return r.releaseKind === "showcar";
    case "deliveries": return r.eventPhase === "deliveries";
    default: return true;
  }
}
function monthStart(date) { return new Date(date.getFullYear(), date.getMonth(), 1); }
function archiveState(r, now = new Date()) {
  if (!r.releaseDate || r.releaseDate.precision === "tba") return "current";
  const end = parseDate(r.releaseDate.end || r.releaseDate.start);
  const current = monthStart(now);
  if (end >= current) return "current";
  const cutoff = new Date(current.getFullYear(), current.getMonth() - 12, 1);
  return end >= cutoff ? "archive" : "older";
}
function isArchived(r) { return archiveState(r) === "archive"; }
function isJustAdded(r, now = new Date()) {
  if (r.isDemo || !r.createdAt) return false;
  const day = 86400000;
  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  const added = Date.parse(r.createdAt);
  return !Number.isNaN(added) && added >= today - 6 * day && added <= today;
}
/* Update/Delay (2026-12-28): crawler-only updatedAt/updateKind, 7-day
   expiry like just-added; just-added wins (already new). */
function updateKind(r, now = new Date()) {
  if (r.isDemo || !r.updatedAt || isJustAdded(r, now)) return null;
  if (r.updateKind !== "update" && r.updateKind !== "delay") return null;
  const day = 86400000;
  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  const at = Date.parse(r.updatedAt);
  return !Number.isNaN(at) && at >= today - 6 * day && at <= today
    ? r.updateKind : null;
}
/* Card corner marker (Timo, 2026-12-31): one marker top-left, never
   two. Just-added (last 7 days) = pulsing purple dot only, no label.
   Otherwise an update/delay within the last 7 days (same window as
   the News tab) = filled corner badge in the News colour (blue /
   orange). Just-added wins over update/delay, matching News. */
function cardMarker(r) {
  if (isJustAdded(r))
    return `<span class="just-added-dot" role="img" aria-label="${esc(t("justAdded"))}" title="${esc(t("justAdded"))}"></span>`;
  const kind = updateKind(r);
  if (!kind) return "";
  const label = kind === "delay" ? t("delayed") : t("updated");
  return `<span class="corner-badge ${kind === "delay" ? "delayed" : "updated"}" title="${esc(label)}">${kind === "delay" ? "◷" : "↻"} ${esc(label)}</span>`;
}
function filtered(scope = "current") {
  return state.releases.filter((r) => {
    const where = archiveState(r);
    // Favourites scope: current + archive (archived favourites stay
    // visible, 2026-12-29); explicit favourites even beyond 12 months.
    if (scope === "archive" ? where !== "archive"
        : scope === "favourites" ? !(where !== "older" || isFavourite(r))
        : where !== "current") return false;
    return (!state.country || r.brandCountry === state.country) &&
      (!state.brand || r.brand === state.brand) && matchesKindPhase(r);
  });
}


/* Mini calendar-page tile for timeline group headers (V2): exact days
   show month strip + day number; vague periods show year strip + the
   period code (Q1, H1, JAN, 2027...); TBA shows a question mark. */
function calTile(r, d, isTba, vague) {
  const loc = state.lang === "de" ? "de-DE" : "en-GB";
  if (isTba) return `<span class="cal-tile period" aria-hidden="true"><span class="cal-tile-top">TBA</span><span class="cal-tile-num">?</span></span>`;
  if (!vague) {
    const mon = d.toLocaleDateString(loc, {month: "short"}).replace(".", "");
    return `<span class="cal-tile" aria-hidden="true"><span class="cal-tile-top">${esc(mon)}</span><span class="cal-tile-num">${d.getDate()}</span></span>`;
  }
  const p = r.releaseDate.precision;
  let code;
  if (p === "month") code = d.toLocaleDateString(loc, {month: "short"}).replace(".", "").toUpperCase();
  else if (p === "quarter") code = "Q" + (Math.floor(d.getMonth() / 3) + 1);
  else if (p === "half") code = "H" + (d.getMonth() < 6 ? 1 : 2);
  else if (p === "year") return `<span class="cal-tile period" aria-hidden="true"><span class="cal-tile-top">${state.lang === "de" ? "Jahr" : "Year"}</span><span class="cal-tile-num">${d.getFullYear()}</span></span>`;
  else code = d.toLocaleDateString(loc, {month: "short"}).replace(".", "").toUpperCase();
  return `<span class="cal-tile period" aria-hidden="true"><span class="cal-tile-top">${d.getFullYear()}</span><span class="cal-tile-num">${esc(code)}</span></span>`;
}

/* ---------- Timeline ---------- */
function followingTag(r) {
  // Subtle marker only where it explains presence: followed-brand
  // entries in the Favourites tab that are not starred themselves.
  return state.listTab === "favourites" && isFollowedBrand(r) && !isFavourite(r)
    ? `<span class="pill following-tag">${esc(t("followingTag"))}</span>` : "";
}
function cardHtml(r) {
  const det = r.details || {};
  return `<button type="button" class="release-card${isJustAdded(r) ? " is-just-added" : ""}" id="release-${esc(r.id)}" data-release-id="${esc(r.id)}">${cardMarker(r)}
      ${thumbHtml(r)}
      <span class="card-body">
        ${brandRow(r)}
        <span class="card-model">${esc(r.model)}</span>
        <span class="card-meta">${followingTag(r)}${kindBadge(r)}${phaseBadge(r)}${variantBadge(r)}${confidenceBadge(r)}${det.vehicleType ? `<span class="pill">${esc(vehicleTypeLabel(det.vehicleType))}</span>` : ""}${det.drivetrain ? `<span class="pill">${esc(drivetrainLabel(det.drivetrain, true))}</span>` : ""}${det.seats ? `<span class="pill">${esc(det.seats)} ${esc(t("seatUnit"))}</span>` : ""}${det.powerPs ? `<span class="pill">${esc(fmtNum(det.powerPs))} PS</span>` : ""}${r.isDemo ? `<span class="pill">${esc(t("demoData"))}</span>` : ""}</span>
      </span></button>`;
}
const byReleaseAsc = (a, b) =>
  (a.releaseDate.precision === "tba") - (b.releaseDate.precision === "tba") ||
  a.releaseDate.start.localeCompare(b.releaseDate.start) ||
  String(a.releaseDate.end || "").localeCompare(String(b.releaseDate.end || "")) ||
  String(a.releaseDate.label || "").localeCompare(String(b.releaseDate.label || "")) ||
  a.brand.localeCompare(b.brand);
/* Current entries grouped like the Timeline (period identity, not
   start alone: Q1 / H1 / January all start 1 Jan, different groups). */
function groupedCurrentHtml(items) {
  let html = "", lastKey = null;
  for (const r of items) {
    const isTba = r.releaseDate.precision === "tba";
    const key = isTba ? "tba"
      : [r.releaseDate.start, r.releaseDate.precision, r.releaseDate.label].join("|");
    if (key !== lastKey) {
      if (lastKey !== null) html += "</div>";
      const d = parseDate(r.releaseDate.start);
      const vague = r.releaseDate.precision !== "day";
      const title = isTba ? t("announcedTba")
        : vague ? dateLabel(r.releaseDate.label) : String(d.getFullYear());
      const right = isTba ? "" : vague ? periodRange(r)
        : `${t("week")} ${isoWeek(d)}`;
      html += `<div class="day-group"><div class="day-header">${calTile(r, d, isTba, vague)}<h2>${esc(title)}</h2>` +
        (right ? `<span class="cw">${esc(right)}</span>` : "") + `</div>`;
      lastKey = key;
    }
    html += cardHtml(r);
  }
  return html ? html + "</div>" : "";
}
/* Past entries grouped by month, newest first (Archive order). */
function groupedArchiveHtml(items) {
  const sorted = items.slice().sort((a, b) =>
    String(b.releaseDate.end || b.releaseDate.start).localeCompare(String(a.releaseDate.end || a.releaseDate.start)) ||
    b.releaseDate.start.localeCompare(a.releaseDate.start) || a.brand.localeCompare(b.brand));
  let html = "", lastKey = null;
  for (const r of sorted) {
    const end = parseDate(r.releaseDate.end || r.releaseDate.start);
    const key = `${end.getFullYear()}-${end.getMonth()}`;
    if (key !== lastKey) {
      if (lastKey !== null) html += "</div>";
      const title = end.toLocaleDateString(state.lang === "de" ? "de-DE" : "en-GB", {month:"long", year:"numeric"});
      html += `<div class="day-group"><div class="day-header">${calTile(r, end, false, true)}<h2>${esc(title)}</h2></div>`;
      lastKey = key;
    }
    html += cardHtml(r);
  }
  return html ? html + "</div>" : "";
}
/* Removable chips for followed brands (Favourites tab + Settings). */
function followedChipsHtml() {
  return [...state.followedBrands].sort().map((brand) =>
    `<button type="button" class="chip followed-chip" data-unfollow="${esc(brand)}" aria-label="${esc(t("unfollow").replace("{brand}", brand))}">${esc(brand)} <span aria-hidden="true">✕</span></button>`).join("");
}
function bindUnfollowChips(host) {
  host.querySelectorAll("[data-unfollow]").forEach((el) =>
    el.addEventListener("click", () => {
      toggleFollowBrand(el.dataset.unfollow);
      renderTimeline(); renderFollowedBrands();
    }));
}
function renderFollowedBrands() {
  const host = $("followedBrandsList");
  if (!host) return;
  host.innerHTML = state.followedBrands.size
    ? `<div class="chip-row followed-row">${followedChipsHtml()}</div>`
    : `<p class="hint">${esc(t("followedNone"))}</p>`;
  bindUnfollowChips(host);
}

/* Timeline auto-scroll (Timo, 2026-12-30): opening the Timeline jumps
   to the release nearest today, so the current month does not have to
   be scrolled through from the 1st. Rules for vague dates:
   1. Latest exact-day release up to today within the current month
      wins (e.g. today 30 Dec -> the 29 Dec release).
   2. Otherwise a vague period containing today ("December", "Q1",
      "H1 2027"...) scrolls to its period heading, narrowest first —
      it may still happen, so it is nearer than any past exact day.
   3. Otherwise the latest exact-day release before today.
   4. Otherwise the first upcoming entry, positioned by period start
      (exact day preferred on ties).
   Only on switching to the Timeline tab, never on filter changes.
   Instant jump: smooth-scrolling through weeks of cards is worse. */
function timelineScrollTarget(items, now = new Date()) {
  const pad = (n) => String(n).padStart(2, "0");
  const today = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
  const monthStart = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-01`;
  const dated = items.filter((r) => r.releaseDate && r.releaseDate.precision !== "tba");
  if (!dated.length) return null;
  const exactPast = dated.filter((r) => r.releaseDate.precision === "day" && r.releaseDate.start <= today);
  const latestExact = (list) => list.slice().sort((a, b) =>
    b.releaseDate.start.localeCompare(a.releaseDate.start) || byReleaseAsc(a, b))[0];
  const inMonth = exactPast.filter((r) => r.releaseDate.start >= monthStart);
  if (inMonth.length) return {id: latestExact(inMonth).id, heading: false};
  const containing = dated.filter((r) => r.releaseDate.precision !== "day" &&
    r.releaseDate.start <= today && (r.releaseDate.end || r.releaseDate.start) >= today);
  if (containing.length) {
    const narrowest = containing.slice().sort((a, b) =>
      String(a.releaseDate.end || a.releaseDate.start).localeCompare(String(b.releaseDate.end || b.releaseDate.start)) ||
      b.releaseDate.start.localeCompare(a.releaseDate.start) || byReleaseAsc(a, b))[0];
    return {id: narrowest.id, heading: true};
  }
  if (exactPast.length) return {id: latestExact(exactPast).id, heading: false};
  const upcoming = dated.slice().sort((a, b) =>
    a.releaseDate.start.localeCompare(b.releaseDate.start) ||
    (a.releaseDate.precision !== "day") - (b.releaseDate.precision !== "day") ||
    byReleaseAsc(a, b))[0];
  return {id: upcoming.id, heading: upcoming.releaseDate.precision !== "day"};
}
function scrollTimelineToToday() {
  const items = state.listTab === "favourites"
    ? filtered("favourites").filter(inFavourites).filter((r) => archiveState(r) === "current")
    : filtered();
  const target = timelineScrollTarget(items.slice().sort(byReleaseAsc));
  if (!target) return;
  requestAnimationFrame(() => {
    const card = document.getElementById(`release-${target.id}`);
    if (!card) return;
    const el = target.heading
      ? (card.closest(".day-group")?.querySelector(".day-header") || card) : card;
    el.scrollIntoView({behavior: "auto", block: "start"});
  });
}

function renderTimeline() {
  const list = $("timelineList");
  const base = filtered();
  const favBase = filtered("favourites").filter(inFavourites);
  // Counts follow the active filters so tabs never promise more
  // than the list below them shows.
  $("releasesTabCount").textContent = fmtNum(base.length);
  $("favouritesTabCount").textContent = fmtNum(favBase.length);
  for (const [id, key] of [["listTabReleases", "releases"], ["listTabFavourites", "favourites"]]) {
    const btn = $(id), active = state.listTab === key;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", String(active));
  }
  $("timelineStatus").textContent = "";
  if (state.listTab === "favourites") {
    // Current first (Timeline order), then archived favourites /
    // followed-brand releases under an Archive divider (2026-12-29:
    // archived favourites stay visible; tags show released vs not).
    const current = favBase.filter((r) => archiveState(r) === "current").sort(byReleaseAsc);
    const past = favBase.filter((r) => archiveState(r) !== "current");
    const chips = state.followedBrands.size
      ? `<div class="chip-row followed-row">${followedChipsHtml()}</div>` : "";
    if (!current.length && !past.length) {
      const empty = !state.releases.some(inFavourites) ? t("favEmpty") : t("noResults");
      list.innerHTML = chips + `<p class="empty">${esc(empty)}</p>`;
    } else {
      list.innerHTML = chips + groupedCurrentHtml(current) +
        (past.length ? `<h3 class="fav-archive-title">${esc(t("archive"))}</h3>` + groupedArchiveHtml(past) : "");
    }
    bindUnfollowChips(list);
  } else {
    const items = base.slice().sort(byReleaseAsc);
    if (!items.length) { list.innerHTML = `<p class="empty">${esc(t("noResults"))}</p>`; return; }
    list.innerHTML = groupedCurrentHtml(items);
  }
  list.querySelectorAll("[data-release-id]").forEach((el) =>
    el.addEventListener("click", () => openDetail(el.dataset.releaseId)));
}

/* ---------- News (last 7 days) ---------- */
/* Window: today and the 6 days before it (same as just-added badge).
   Announcements: createdAt in window. Updates/Delays: crawler-only
   updatedAt/updateKind in window, excluding just-added entries (they
   already appear under announcements). Deliveries: eventPhase
   "deliveries" whose day/month-precision delivery period overlaps the
   window (start <= today, end >= window start) — vague season/quarter
   periods are excluded so a whole season does not count as delivered
   this week. Rows reuse the calendar period-release row style. */
function inLast7Days(iso, now = new Date()) {
  if (!iso) return false;
  const day = 86400000;
  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  const at = Date.parse(iso);
  return !Number.isNaN(at) && at >= today - 6 * day && at <= today;
}
function newsSections(now = new Date()) {
  const day = 86400000;
  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  const windowStart = new Date(today - 6 * day).toISOString().slice(0, 10);
  const todayIso = new Date(today).toISOString().slice(0, 10);
  const byStampDesc = (field) => (a, b) =>
    String(b[field] || "").localeCompare(String(a[field] || "")) || a.brand.localeCompare(b.brand);
  const announcements = state.releases.filter((r) => !r.isDemo && inLast7Days(r.createdAt, now))
    .sort(byStampDesc("createdAt"));
  const changed = (kind) => state.releases.filter((r) => !r.isDemo && r.updateKind === kind &&
      inLast7Days(r.updatedAt, now) && !isJustAdded(r, now)).sort(byStampDesc("updatedAt"));
  const deliveries = state.releases.filter((r) => !r.isDemo && r.eventPhase === "deliveries" &&
      r.releaseDate && (r.releaseDate.precision === "day" || r.releaseDate.precision === "month") &&
      r.releaseDate.start <= todayIso && (r.releaseDate.end || r.releaseDate.start) >= windowStart)
    .sort((a, b) => b.releaseDate.start.localeCompare(a.releaseDate.start) || a.brand.localeCompare(b.brand));
  return [["newsAnnouncements", announcements], ["newsUpdates", changed("update")],
          ["newsDelays", changed("delay")], ["newsDeliveries", deliveries]];
}

/* App news (2026-12-30): what's new in the app itself, in plain
   words for normal users. Newest first; add new entries at the top.
   Only the most recent day that actually had feature changes is
   shown (Timo, 2026-12-31), not the whole history. The section
   badge shows that day's date, not a count. */
const APP_NEWS = [
  {date: "2027-01-02",
   en: {title: "Gillet and Micro logos fixed", text: "The Gillet and Micro logos no longer show as plain ovals — both now appear properly, along with a few other brand logos that had the same problem."},
   de: {title: "Gillet- und Micro-Logo repariert", text: "Die Logos von Gillet und Micro erscheinen nicht mehr als bloße Ovale – beide werden jetzt richtig angezeigt, zusammen mit ein paar weiteren Markenlogos, die dasselbe Problem hatten."}},
  {date: "2027-01-01",
   en: {title: "Countdown to the next motor show", text: "The Charts page now also counts down to the next big motor show, with its place and date. And the settings button up top is now a sliders icon."},
   de: {title: "Countdown zur nächsten Auto-Messe", text: "Auf der Charts-Seite zählt jetzt auch ein Countdown zur nächsten großen Auto-Messe herunter, mit Ort und Datum. Und der Einstellungs-Knopf oben ist jetzt ein Regler-Symbol."}},
  {date: "2027-01-01",
   en: {title: "Clearer icons, drivetrains explained", text: "The Denza logo and several other brand logos now show properly and bigger, the icons at the bottom and the settings gear look tidier, and on the Charts page a small i button on the drivetrain card explains what BEV, PHEV and friends actually mean."},
   de: {title: "Klarere Icons, Antriebe erklärt", text: "Das Denza-Logo und mehrere andere Markenlogos erscheinen jetzt richtig und größer, die Icons unten und das Einstellungs-Zahnrad wirken aufgeräumter, und auf der Charts-Seite erklärt ein kleiner i-Knopf an der Antriebs-Kachel, was BEV, PHEV und Co. eigentlich bedeuten."}},
  {date: "2026-12-31",
   en: {title: "Calmer list, clearer markers", text: "New cars in the list now only carry a small purple dot in the corner instead of a label. If a car was updated or its launch was delayed, a blue or orange badge sits in that corner for a week. And this App news list now only shows the latest day with changes, instead of everything ever."},
   de: {title: "Ruhigere Liste, klarere Markierungen", text: "Neue Autos in der Liste haben jetzt nur noch einen kleinen lila Punkt in der Ecke statt eines Labels. Wurde ein Auto aktualisiert oder sein Start verschoben, sitzt dort eine Woche lang ein blaues oder oranges Abzeichen. Und diese App-News zeigen jetzt nur noch den letzten Tag mit Änderungen statt allem, was je war."}},
  {date: "2026-12-31",
   en: {title: "Tell us what is wrong", text: "Found a wrong date, a missing car or something that looks broken? There is now a feedback address in Settings — just tap it and write us a short email. Sharing Car Radar also looks nicer now when you send the link to friends."},
   de: {title: "Sag uns, was nicht stimmt", text: "Falsches Datum, fehlendes Auto oder etwas sieht kaputt aus? In den Einstellungen gibt es jetzt eine Feedback-Adresse – einfach antippen und uns eine kurze E-Mail schreiben. Und wenn du den Car-Radar-Link an Freunde schickst, sieht die Vorschau jetzt auch schöner aus."}},
  {date: "2026-12-31",
   en: {title: "Anonymous visitor statistics", text: "Car Radar now counts anonymously how many people visit, so we can see whether the app is used and make it better. No cookies, no profiles, and your favourites and settings still never leave your phone. Details are in the privacy notice in Settings."},
   de: {title: "Anonyme Besucherstatistik", text: "Car Radar zählt jetzt anonym mit, wie viele Menschen die App besuchen, damit wir sehen, ob sie genutzt wird, und sie besser machen können. Keine Cookies, keine Profile – und deine Favoriten und Einstellungen verlassen dein Handy weiterhin nie. Details stehen in der Datenschutzerklärung in den Einstellungen."}},
  {date: "2026-12-31",
   en: {title: "Honest placeholder photos", text: "Sometimes only a photo of the previous model or the concept car exists so far. Those pictures are now labelled as placeholder images, so you can see at a glance that the real car may look different."},
   de: {title: "Ehrliche Platzhalterbilder", text: "Manchmal gibt es bisher nur ein Foto vom Vorgängermodell oder vom Konzeptauto. Solche Bilder sind jetzt als Platzhalterbild gekennzeichnet, damit du auf einen Blick siehst, dass das echte Auto anders aussehen kann."}},
  {date: "2026-12-30",
   en: {title: "This list, and a smarter Timeline", text: "You are reading it: below the car news you now also find what is new in the app. And when you open the Timeline, it jumps straight to the releases closest to today instead of always starting at the top of the month."},
   de: {title: "Diese Liste und eine schlauere Timeline", text: "Du liest sie gerade: Unter den Auto-News steht jetzt auch, was in der App neu ist. Und wenn du die Timeline öffnest, springt sie direkt zu den Releases, die zeitlich am nächsten an heute liegen, statt immer oben im Monat zu starten."}},
  {date: "2026-12-29",
   en: {title: "New Charts tab", text: "Playful hit lists for the next 12 months: the busiest manufacturers and groups, the leading maker countries, drivetrain mix, vehicle types and a countdown to the next world premiere."},
   de: {title: "Neuer Charts-Tab", text: "Spielerische Hitlisten für die nächsten 12 Monate: die aktivsten Hersteller und Konzerne, die führenden Herstellerländer, Antriebsmix, Fahrzeugtypen und ein Countdown zur nächsten Weltpremiere."}},
  {date: "2026-12-29",
   en: {title: "Follow your favourite brands", text: "Open any car and tap \u201cFollow\u201d to keep an eye on the whole brand. Its releases then show up in your Favourites, and favourites that have already launched stay visible there too."},
   de: {title: "Lieblingsmarken folgen", text: "Öffne ein Auto und tippe auf \u201eFolgen\u201c, um die ganze Marke im Blick zu behalten. Ihre Releases erscheinen dann bei deinen Favoriten, und Favoriten, die schon erschienen sind, bleiben dort auch sichtbar."}},
  {date: "2026-12-29",
   en: {title: "Starts with News, follows your phone", text: "The app now opens on the News tab, its sections can be folded away, and the appearance automatically follows your phone's day/night setting (you can still pick Day or Night yourself in Settings)."},
   de: {title: "Startet mit News, folgt deinem Handy", text: "Die App öffnet jetzt im News-Tab, dessen Bereiche sich zuklappen lassen, und das Erscheinungsbild folgt automatisch der Tag-/Nacht-Einstellung deines Handys (in den Einstellungen kannst du weiterhin selbst Tag oder Nacht wählen)."}},
  {date: "2026-12-29",
   en: {title: "Imprint & privacy", text: "Who is behind Car Radar and what happens with your data is now written down plainly at the bottom of Settings. Short version: your favourites and settings never leave your phone."},
   de: {title: "Impressum & Datenschutz", text: "Wer hinter Car Radar steckt und was mit deinen Daten passiert, steht jetzt verständlich unten in den Einstellungen. Kurzfassung: Deine Favoriten und Einstellungen verlassen dein Handy nie."}},
  {date: "2026-12-28",
   en: {title: "News tab and favourites", text: "See at a glance what was announced, updated, delayed or delivered in the last 7 days. And star the cars you care about in their detail view to collect them under Favourites."},
   de: {title: "News-Tab und Favoriten", text: "Sieh auf einen Blick, was in den letzten 7 Tagen angekündigt, aktualisiert, verschoben oder ausgeliefert wurde. Und markiere die Autos, die dich interessieren, in ihrer Detailansicht mit einem Stern, um sie unter Favoriten zu sammeln."}},
];
function appNewsHtml() {
  const key = "newsApp";
  const collapsed = state.newsCollapsed.has(key);
  const latestDay = APP_NEWS.reduce((max, n) => n.date > max ? n.date : max, "");
  const latest = latestDay ? parseDate(latestDay) : null;
  const badge = latest ? latest.toLocaleDateString(state.lang === "de" ? "de-DE" : "en-GB",
    {day: "numeric", month: "short", year: "numeric"}) : "";
  const items = APP_NEWS.filter((n) => n.date === latestDay).map((n) => {
    const loc = n[state.lang] || n.en;
    const when = parseDate(n.date).toLocaleDateString(state.lang === "de" ? "de-DE" : "en-GB",
      {day: "numeric", month: "long", year: "numeric"});
    return `<article class="app-news-item"><p class="app-news-date">${esc(when)}</p>` +
      `<h4>${esc(loc.title)}</h4><p>${esc(loc.text)}</p></article>`;
  }).join("");
  return `<hr class="news-separator">` +
    `<section class="news-section news-app${collapsed ? " collapsed" : ""}">` +
    `<h3 class="news-section-title"><button type="button" class="news-section-toggle" data-news-toggle="${key}" aria-expanded="${!collapsed}">` +
    `<span class="news-section-name">${esc(t(key))}</span> <span class="news-count news-date-badge">${esc(badge)}</span>` +
    `<span class="news-chevron" aria-hidden="true">▾</span></button></h3>` +
    `<div class="news-section-body"${collapsed ? " hidden" : ""}>${items}</div></section>`;
}

function renderNews() {
  const host = $("newsList");
  if (!host) return;
  host.innerHTML = newsSections().map(([key, items]) => {
    const collapsed = state.newsCollapsed.has(key);
    return `<section class="news-section news-${key.replace("news","").toLowerCase()}${collapsed ? " collapsed" : ""}">` +
    `<h3 class="news-section-title"><button type="button" class="news-section-toggle" data-news-toggle="${esc(key)}" aria-expanded="${!collapsed}">` +
    `<span class="news-section-name">${esc(t(key))}</span> <span class="news-count">${fmtNum(items.length)}</span>` +
    `<span class="news-chevron" aria-hidden="true">▾</span></button></h3>` +
    `<div class="news-section-body"${collapsed ? " hidden" : ""}>` +
    (items.length ? items.map((r) => `<button type="button" class="cal-period-row" data-release-id="${esc(r.id)}">
        ${logoBadge(r)}<span class="cal-period-name">${esc(r.brand)} ${esc(r.model)}</span>
        <span class="cal-period-label">${esc(dateLabel(r.releaseDate.label))}</span></button>`).join("")
      : `<p class="news-empty">${esc(t("newsEmpty"))}</p>`) + `</div></section>`;
  }).join("") + appNewsHtml();
  host.querySelectorAll("[data-news-toggle]").forEach((el) =>
    el.addEventListener("click", () => toggleNewsSection(el.dataset.newsToggle)));
  host.querySelectorAll("[data-release-id]").forEach((el) =>
    el.addEventListener("click", () => openDetail(el.dataset.releaseId)));
}

/* ---------- Charts (2026-12-29) ----------
   Playful hit-list cards over the next 12 months, computed client-side
   from the same releases.json (no extra data, no backend). Unknown
   drivetrain/vehicle type is shown honestly as a footnote, never
   silently dropped. Countdown targets the nearest world premiere with
   an exact day (vague periods would fake a precise countdown). */
let countdownTimer = null;
function chartWindow() {
  const now = new Date();
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  const endDate = new Date(now.getFullYear() + 1, now.getMonth(), now.getDate());
  const end = `${endDate.getFullYear()}-${String(endDate.getMonth() + 1).padStart(2, "0")}-${String(endDate.getDate()).padStart(2, "0")}`;
  return state.releases.filter((r) => !r.isDemo && r.releaseDate &&
    r.releaseDate.precision !== "tba" &&
    (r.releaseDate.end || r.releaseDate.start) >= today &&
    r.releaseDate.start <= end);
}
function topCounts(items, keyFn, limit) {
  const counts = new Map();
  for (const r of items) {
    const k = keyFn(r);
    if (!k) continue;
    if (!counts.has(k)) counts.set(k, {name: k, count: 0, sample: r});
    counts.get(k).count++;
  }
  return [...counts.values()]
    .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name))
    .slice(0, limit || 5);
}
const CHART_COLORS = ["#b79cff", "#60a5fa", "#4ade80", "#fb923c", "#f472b6"];
function chartCard(icon, titleKey, body, extraCls, info) {
  return `<section class="chart-card${extraCls ? " " + extraCls : ""}">` +
    (info ? `<button type="button" class="chart-info-btn" data-drive-info aria-label="${esc(t("driveInfoBtn"))}" title="${esc(t("driveInfoBtn"))}"><svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false"><circle cx="12" cy="6.5" r="1.9" fill="currentColor"/><rect x="10.6" y="10" width="2.8" height="8" rx="1.4" fill="currentColor"/></svg></button>` : "") +
    `<h3 class="chart-card-title"><span class="chart-icon" aria-hidden="true">${icon}</span>${esc(t(titleKey))}</h3>${body}</section>`;
}
const DRIVE_INFO = [
  ["BEV", {en:["Electric car","Runs purely on electricity from a rechargeable battery. No fuel tank, no exhaust."],
           de:["Elektroauto","Fährt rein elektrisch mit einer wiederaufladbaren Batterie. Kein Tank, kein Auspuff."]}],
  ["ICE", {en:["Combustion engine","Classic petrol or diesel engine that burns fuel."],
           de:["Verbrenner","Klassischer Benzin- oder Dieselmotor, der Kraftstoff verbrennt."]}],
  ["HEV", {en:["Hybrid","Combustion engine plus a small electric motor. The battery charges while driving — you never plug it in."],
           de:["Hybrid","Verbrennungsmotor plus kleiner Elektromotor. Die Batterie lädt während der Fahrt – eingesteckt wird nie."]}],
  ["PHEV", {en:["Plug-in hybrid","Like a hybrid, but with a bigger battery you can charge at a socket, so short trips can be purely electric."],
            de:["Plug-in-Hybrid","Wie ein Hybrid, aber mit größerer Batterie, die an der Steckdose geladen wird – kurze Strecken gehen rein elektrisch."]}],
  ["REEV", {en:["Range-extended EV","Drives electrically; a small combustion engine only generates electricity when the battery runs low."],
            de:["Range-Extender-EV","Fährt elektrisch; ein kleiner Verbrennungsmotor erzeugt nur Strom, wenn die Batterie leer wird."]}],
  ["FCEV", {en:["Fuel cell","Hydrogen and oxygen make electricity on board; the only emission is water."],
            de:["Brennstoffzelle","Wasserstoff und Sauerstoff erzeugen Strom an Bord; als Emission entsteht nur Wasser."]}],
  ["CNG", {en:["Natural gas","Combustion engine running on compressed natural gas instead of petrol."],
           de:["Erdgas","Verbrennungsmotor, der mit komprimiertem Erdgas statt Benzin läuft."]}],
];
function openDriveInfo() {
  const items = DRIVE_INFO.map(([code, loc]) => {
    const [name, text] = loc[state.lang] || loc.en;
    return `<li><span class="drive-info-code">${esc(code)}</span><p><strong>${esc(name)}.</strong> ${esc(text)}</p></li>`;
  }).join("");
  $("driveInfoContent").innerHTML =
    `<h3 id="driveInfoTitle">${esc(t("driveInfoTitle"))}</h3>` +
    `<p class="drive-info-intro">${esc(t("driveInfoIntro"))}</p>` +
    `<ul class="drive-info-list">${items}</ul>`;
  $("driveInfoOverlay").hidden = false;
}
function closeDriveInfo() { $("driveInfoOverlay").hidden = true; }
function chartBars(rows, decorate) {
  const max = rows.length ? rows[0].count : 1;
  const medals = ["🥇", "🥈", "🥉"];
  return `<ol class="chart-bars">` + rows.map((row, i) =>
    `<li class="chart-bar-row"><span class="chart-rank" aria-hidden="true">${medals[i] || (i + 1)}</span>` +
    decorate(row) +
    `<span class="chart-bar-name">${esc(row.label || row.name)}</span>` +
    `<span class="chart-bar-track"><span class="chart-bar-fill" style="width:${Math.max(8, Math.round(row.count / max * 100))}%;background:${CHART_COLORS[i % CHART_COLORS.length]}"></span></span>` +
    `<strong class="chart-bar-count">${fmtNum(row.count)}</strong></li>`).join("") + `</ol>`;
}

/* Konzern-Zuordnung für die Charts (2026-12-29): Marke -> Konzern.
   Basis ist parentBrand aus assets/brands.json (Kette bis zur Wurzel),
   ergänzt um Konzernmarken ohne parentBrand (Audi/Porsche/Skoda/SEAT
   gehören zum VW-Konzern, Kia zu Hyundai-Kia, Daihatsu zu Toyota ...).
   Unabhängige Tuner zählen als eigener "Konzern", Allianzen ohne
   Mehrheitsbesitz (Renault-Nissan, Leapmotor/Stellantis-Anteil) bleiben
   getrennt. HIMA ist eine Allianz, kein Konzern (Timo 2026-12-30):
   AITO zählt zur Seres Group, Luxeed zu Chery, Stelato zu BAIC,
   Maextro zu JAC, Shangjie zu SAIC; HIMA bleibt nur Allianz-Tag. */
const GROUP_DEFS = {
  vw: {en: "VW Group", de: "VW-Konzern", logo: "Volkswagen",
    brands: ["Volkswagen", "Audi", "Porsche", "Skoda", "Škoda", "SEAT", "Cupra", "Bentley", "Lamborghini", "Scout"]},
  byd: {en: "BYD", de: "BYD", logo: "BYD", brands: ["BYD"]},
  geely: {en: "Geely", de: "Geely", logo: "Geely",
    brands: ["Geely", "Volvo", "Lotus", "Livan"]},
  stellantis: {en: "Stellantis", de: "Stellantis", logo: "Stellantis",
    brands: ["Stellantis", "Citroen"]},
  bmw: {en: "BMW Group", de: "BMW Group", logo: "BMW", brands: ["BMW"]},
  mercedes: {en: "Mercedes-Benz Group", de: "Mercedes-Benz Group", logo: "Mercedes-Benz",
    brands: ["Mercedes-Benz", "Mercedes"]},
  toyota: {en: "Toyota Group", de: "Toyota-Konzern", logo: "Toyota",
    brands: ["Toyota", "Daihatsu"]},
  hyundaikia: {en: "Hyundai-Kia", de: "Hyundai-Kia", logo: "Hyundai",
    brands: ["Hyundai", "Kia"]},
  gm: {en: "General Motors", de: "General Motors", logo: "General Motors",
    brands: ["General Motors", "GM"]},
  ford: {en: "Ford", de: "Ford", logo: "Ford", brands: ["Ford"]},
  saic: {en: "SAIC", de: "SAIC", logo: "SAIC", brands: ["SAIC", "Shangjie"]},
  chery: {en: "Chery", de: "Chery", logo: "Chery", brands: ["Chery", "Soueast", "Luxeed"]},
  gwm: {en: "Great Wall (GWM)", de: "Great Wall (GWM)", logo: "Great Wall",
    brands: ["Great Wall", "GWM"]},
  renault: {en: "Renault Group", de: "Renault Group", logo: "Renault",
    brands: ["Renault", "Dacia"]},
  nissan: {en: "Nissan", de: "Nissan", logo: "Nissan", brands: ["Nissan"]},
  honda: {en: "Honda", de: "Honda", logo: "Honda", brands: ["Honda"]},
  dongfeng: {en: "Dongfeng", de: "Dongfeng", logo: "Dongfeng", brands: ["Dongfeng"]},
  changan: {en: "Changan", de: "Changan", logo: "Changan", brands: ["Changan"]},
  baic: {en: "BAIC", de: "BAIC", logo: "BAIC", brands: ["BAIC", "Stelato"]},
  gac: {en: "GAC Group", de: "GAC Group", logo: "GAC Trumpchi",
    brands: ["GAC Group", "GAC", "GAC Trumpchi", "Trumpchi", "Aion", "Hyptec"]},
  faw: {en: "FAW", de: "FAW", logo: "Hongqi", brands: ["FAW", "Hongqi"]},
  jlr: {en: "Jaguar Land Rover", de: "Jaguar Land Rover", logo: "Land Rover",
    brands: ["Jaguar", "Land Rover"]},
  tata: {en: "Tata Motors", de: "Tata Motors", logo: "Tata Motors", brands: ["Tata Motors"]},
  rimac: {en: "Rimac Group", de: "Rimac Group", logo: "Rimac", brands: ["Rimac"]},
  nio: {en: "NIO", de: "NIO", logo: "NIO", brands: ["NIO"]},
  suzuki: {en: "Suzuki", de: "Suzuki", logo: "Suzuki", brands: ["Suzuki"]},
  seres: {en: "Seres Group", de: "Seres Group", logo: "Seres",
    brands: ["Seres Group", "Seres", "AITO", "AIVA"]},
  jac: {en: "JAC Group", de: "JAC Group", logo: "JAC",
    brands: ["JAC", "Maextro"]},
};
const GROUP_OF_BRAND = {};
for (const [key, def] of Object.entries(GROUP_DEFS))
  for (const b of def.brands) GROUP_OF_BRAND[b] = key;
function groupOf(brand) {
  // Walk the parentBrand chain (Cupra -> SEAT -> VW, Abarth -> Fiat ->
  // Stellantis); independent tuners stay their own group.
  let cur = brand;
  for (let i = 0; i < 5 && cur; i++) {
    if (GROUP_OF_BRAND[cur]) return GROUP_OF_BRAND[cur];
    const reg = state.brands[cur] || {};
    if (reg.brandType === "independent_tuner") return brand;
    cur = reg.parentBrand;
  }
  return brand;
}
function groupLabel(key) {
  const def = GROUP_DEFS[key];
  return def ? (state.lang === "de" ? def.de : def.en) : key;
}

function renderCharts() {
  const host = $("chartsList");
  if (!host) return;
  const items = chartWindow();
  const sub = document.querySelector("#view-charts .charts-sub");
  if (sub) sub.textContent = t("chartsSub").replace("{n}", fmtNum(items.length));

  const oems = topCounts(items, (r) => r.brand);
  const groups = topCounts(items, (r) => groupOf(r.brand))
    .map((row) => ({...row, label: groupLabel(row.name),
      logoBrand: (GROUP_DEFS[row.name] || {}).logo || row.name}));
  const countries = topCounts(items, (r) => r.brandCountry)
    .map((row) => ({...row, label: countryLabel(row.name)}));

  // Drivetrain donut: each code of a combo ("BEV + PHEV") counts once,
  // percentages over all mentions; unknown stays a footnote.
  const driveCounts = new Map();
  let driveUnknown = 0;
  for (const r of items) {
    const d = r.details && r.details.drivetrain;
    if (!d) { driveUnknown++; continue; }
    for (const part of d.split("+")) {
      const code = part.trim();
      if (code) driveCounts.set(code, (driveCounts.get(code) || 0) + 1);
    }
  }
  const driveRows = [...driveCounts.entries()]
    .map(([name, count]) => ({name, count}))
    .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name)).slice(0, 5);
  const driveTotal = driveRows.reduce((s, r) => s + r.count, 0) || 1;
  const R = 34, CIRC = 2 * Math.PI * R;
  let offset = 0;
  const donutSegs = driveRows.map((row, i) => {
    const frac = row.count / driveTotal;
    const seg = `<circle cx="45" cy="45" r="${R}" fill="none" stroke="${CHART_COLORS[i % CHART_COLORS.length]}" stroke-width="15" stroke-dasharray="${Math.max(0, frac * CIRC - 2)} ${CIRC}" stroke-dashoffset="${-offset * CIRC}" transform="rotate(-90 45 45)"/>`;
    offset += frac;
    return seg;
  }).join("");
  const driveLegend = driveRows.map((row, i) =>
    `<li><span class="chart-dot" style="background:${CHART_COLORS[i % CHART_COLORS.length]}"></span>` +
    `<span class="chart-legend-name">${esc(drivetrainLabel(row.name, true))}</span>` +
    `<strong>${Math.round(row.count / driveTotal * 100)}%</strong><span class="chart-legend-count">${fmtNum(row.count)}</span></li>`).join("");
  const driveBody = `<div class="chart-donut-wrap"><svg class="chart-donut" viewBox="0 0 90 90" role="img" aria-label="${esc(t("chartDrive"))}">${donutSegs}` +
    `<text x="45" y="43" text-anchor="middle" class="chart-donut-num">${fmtNum(items.length - driveUnknown)}</text>` +
    `<text x="45" y="56" text-anchor="middle" class="chart-donut-label">${esc(t("releases"))}</text></svg>` +
    `<ul class="chart-legend">${driveLegend}</ul></div>` +
    `<p class="chart-note">${esc(t("chartDriveNote").replace("{n}", fmtNum(driveUnknown)).replace("{total}", fmtNum(items.length)))}</p>`;

  const typeRows = topCounts(items, (r) => r.details && r.details.vehicleType);
  const typeUnknown = items.filter((r) => !(r.details && r.details.vehicleType)).length;
  const typeIcons = {SUV: "🚙", Sedan: "🚗", Hatchback: "🚗", Wagon: "🚗", Coupe: "🏎️",
    "Coupé": "🏎️", Convertible: "☀️", Pickup: "🛻", MPV: "🚐", Minivan: "🚐",
    Supercar: "🏎️", "Sports car": "🏎️", Crossover: "🚙"};
  const typesBody = chartBars(
      typeRows.map((row) => ({...row, label: vehicleTypeLabel(row.name)})),
      (row) => `<span class="chart-type-icon" aria-hidden="true">${typeIcons[row.name] || "🚗"}</span>`) +
    `<p class="chart-note">${esc(t("chartUnknown").replace("{n}", fmtNum(typeUnknown)).replace("{total}", fmtNum(items.length)))}</p>`;

  // Countdown: nearest world premiere with an exact future day.
  const todayIso = new Date().toISOString().slice(0, 10);
  const next = state.releases
    .filter((r) => !r.isDemo && r.releaseKind === "world_premiere" &&
      r.releaseDate && r.releaseDate.precision === "day" && r.releaseDate.start >= todayIso)
    .sort((a, b) => a.releaseDate.start.localeCompare(b.releaseDate.start) ||
      a.brand.localeCompare(b.brand))[0];
  const countdownBody = next
    ? `<button type="button" class="chart-countdown" data-release-id="${esc(next.id)}">` +
      `<span class="chart-countdown-model">${logoBadge(next)}<span>${esc(next.brand)} ${esc(next.model)}</span></span>` +
      `<span class="chart-countdown-date">🌐 ${esc(dateLabel(next.releaseDate.label))}</span>` +
      `<span class="chart-countdown-clock" id="chartCountdownClock" data-target="${esc(next.releaseDate.start)}"></span></button>`
    : `<p class="chart-note">${esc(t("chartNone"))}</p>`;


  // Next motor show countdown (backend/shows.json, single source).
  const show = (state.shows || [])
    .filter((s) => s.start && (s.end || s.start) >= todayIso)
    .sort((x, y) => x.start.localeCompare(y.start))[0];
  const fmtShowDate = (iso) => parseDate(iso).toLocaleDateString(
    state.lang === "de" ? "de-DE" : "en-GB", {day: "numeric", month: "long", year: "numeric"});
  const showBody = show
    ? `<div class="chart-countdown">` +
      `<span class="chart-countdown-model"><span>🎪 ${esc(show.name)}</span></span>` +
      `<span class="chart-countdown-date">📍 ${esc(show.city)}, ${esc(countryLabel(show.country))} · ${esc(fmtShowDate(show.start))}` +
      (show.end && show.end !== show.start ? ` – ${esc(fmtShowDate(show.end))}` : "") +
      (show.dateStatus && show.dateStatus !== "confirmed" ? ` (${esc(t("chartShowExpected"))})` : "") + `</span>` +
      `<span class="chart-countdown-clock" id="chartShowClock" data-target="${esc(show.start)}" data-end="${esc(show.end || show.start)}"></span></div>`
    : `<p class="chart-note">${esc(t("chartShowNone"))}</p>`;
  host.innerHTML =
    chartCard("⏳", "chartCountdown", countdownBody, "chart-card-countdown") +
    chartCard("🎪", "chartShow", showBody, "chart-card-countdown") +
    chartCard("🏆", "chartOems", chartBars(oems, (row) => logoBadge(row.sample))) +
    chartCard("🏢", "chartGroups", chartBars(groups, (row) => logoBadge({brand: row.logoBrand}))) +
    chartCard("🌍", "chartCountries", chartBars(countries,
      (row) => `<span class="chart-flag" aria-hidden="true">${flagFor(row.name)}</span>`)) +
    chartCard("⚡", "chartDrive", driveBody, "", true) +
    chartCard("🚙", "chartTypes", typesBody);

  host.querySelectorAll("[data-release-id]").forEach((el) =>
    el.addEventListener("click", () => openDetail(el.dataset.releaseId)));
  const infoBtn = host.querySelector("[data-drive-info]");
  if (infoBtn) infoBtn.addEventListener("click", openDriveInfo);
  startCountdown();
}
function startCountdown() {
  if (countdownTimer) { clearInterval(countdownTimer); countdownTimer = null; }
  if (!$("chartCountdownClock") && !$("chartShowClock")) return;
  const tickOne = (el) => {
    if (!el) return;
    const target = parseDate(el.dataset.target);
    const diff = target - new Date();
    if (diff <= 0) {
      const running = el.dataset.end && new Date() < new Date(parseDate(el.dataset.end).getTime() + 86400000);
      el.innerHTML = `<span class="chart-countdown-today">🎉 ${esc(t(running ? "chartShowRunning" : "chartToday"))}</span>`; return; }
    const s = Math.floor(diff / 1000);
    const units = [[Math.floor(s / 86400), t("chartDays")],
      [Math.floor(s % 86400 / 3600), t("chartHours")],
      [Math.floor(s % 3600 / 60), t("chartMins")],
      [s % 60, t("chartSecs")]];
    el.innerHTML = units.map(([v, label]) =>
      `<span class="chart-countdown-unit"><strong>${v}</strong><small>${esc(label)}</small></span>`).join("");
  };
  const tick = () => { tickOne($("chartCountdownClock")); tickOne($("chartShowClock")); };
  tick();
  countdownTimer = setInterval(tick, 1000);
}

/* ---------- Archive ---------- */
function renderArchive() {
  const list = $("archiveList");
  if (!list) return;
  const items = filtered("archive").slice().sort((a, b) =>
    String(b.releaseDate.end || b.releaseDate.start).localeCompare(String(a.releaseDate.end || a.releaseDate.start)) ||
    b.releaseDate.start.localeCompare(a.releaseDate.start) || a.brand.localeCompare(b.brand));
  $("archiveStatus").textContent = items.length
    ? `${items.length} ${items.length === 1 ? t("release") : t("releases")}` : "";
  if (!items.length) { list.innerHTML = `<p class="empty">${esc(t("archiveEmpty"))}</p>`; return; }
  let html = "", lastKey = null;
  for (const r of items) {
    const end = parseDate(r.releaseDate.end || r.releaseDate.start);
    const key = `${end.getFullYear()}-${end.getMonth()}`;
    if (key !== lastKey) {
      if (lastKey !== null) html += "</div>";
      const title = end.toLocaleDateString(state.lang === "de" ? "de-DE" : "en-GB", {month:"long", year:"numeric"});
      html += `<div class="day-group"><div class="day-header">${calTile(r, end, false, true)}<h2>${esc(title)}</h2></div>`;
      lastKey = key;
    }
    const det = r.details || {};
    html += `<button type="button" class="release-card${isJustAdded(r) ? " is-just-added" : ""}" id="release-${esc(r.id)}" data-release-id="${esc(r.id)}">${cardMarker(r)}
      ${thumbHtml(r)}
      <span class="card-body">
        ${brandRow(r)}
        <span class="card-model">${esc(r.model)}</span>
        <span class="card-meta">${kindBadge(r)}${phaseBadge(r)}${variantBadge(r)}${confidenceBadge(r)}${det.vehicleType ? `<span class="pill">${esc(vehicleTypeLabel(det.vehicleType))}</span>` : ""}${det.drivetrain ? `<span class="pill">${esc(drivetrainLabel(det.drivetrain, true))}</span>` : ""}${det.seats ? `<span class="pill">${esc(det.seats)} ${esc(t("seatUnit"))}</span>` : ""}${det.powerPs ? `<span class="pill">${esc(fmtNum(det.powerPs))} PS</span>` : ""}</span>
      </span></button>`;
  }
  list.innerHTML = html + "</div>";
  list.querySelectorAll("[data-release-id]").forEach((el) =>
    el.addEventListener("click", () => openDetail(el.dataset.releaseId)));
}

/* ---------- Calendar ---------- */
function renderCalendar() {
  const cursor = state.calCursor;
  const year = cursor.getFullYear(), month = cursor.getMonth();
  const currentMonth = monthStart(new Date());
  $("calPrev").disabled = cursor <= currentMonth;
  $("calTitle").textContent = cursor.toLocaleDateString(state.lang === "de" ? "de-DE" : "en-GB", {month: "long", year: "numeric"});
  const weekdays = state.lang === "de" ? ["Mo","Di","Mi","Do","Fr","Sa","So"] : ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"];
  $("calWeekdays").innerHTML = weekdays.map((d) => `<div>${d}</div>`).join("");
  // Only day-precision entries sit in calendar cells. Vague periods
  // (month/quarter/half/season...) would fake-pile onto the 1st, so they
  // are listed under the calendar for every month they overlap.
  const byDay = new Map();
  const period = [];
  const monthStartIso = `${year}-${String(month + 1).padStart(2, "0")}-01`;
  const monthEndDate = new Date(year, month + 1, 0);
  const monthEnd = `${year}-${String(month + 1).padStart(2, "0")}-${String(monthEndDate.getDate()).padStart(2, "0")}`;
  for (const r of filtered()) {
    if (r.releaseDate.precision === "day") {
      const key = r.releaseDate.start;
      if (!byDay.has(key)) byDay.set(key, []);
      byDay.get(key).push(r);
    } else if (r.releaseDate.precision !== "tba" &&
               r.releaseDate.start <= monthEnd && r.releaseDate.end >= monthStartIso) {
      period.push(r);
    }
  }
  period.sort((a, b) => a.releaseDate.start.localeCompare(b.releaseDate.start) || a.brand.localeCompare(b.brand));
  const first = new Date(year, month, 1);
  const lead = (first.getDay() + 6) % 7; // Monday-first
  const start = new Date(year, month, 1 - lead);
  const todayIso = new Date().toISOString().slice(0, 10);
  let html = "";
  for (let i = 0; i < 42; i++) {
    const d = new Date(start.getFullYear(), start.getMonth(), start.getDate() + i);
    const iso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    const dayReleases = byDay.get(iso) || [];
    const cls = ["cal-day", d.getMonth() !== month ? "other-month" : "", iso === todayIso ? "today" : "",
      dayReleases.length ? "has-release" : ""].join(" ");
    const logos = dayReleases.slice(0, 3).map((r) => logoBadge(r)).join("") +
      (dayReleases.length > 3 ? `<span class="cal-more">+${dayReleases.length - 3}</span>` : "");
    const label = dayReleases.map((r) => `${r.brand} ${r.model}`).join(", ");
    html += `<div class="${cls}" ${dayReleases.length ? `role="button" tabindex="0" data-jump="${esc(dayReleases[0].id)}" aria-label="${esc(label)}" title="${esc(label)}"` : ""}>
      <span class="day-num">${d.getDate()}</span><div class="cal-logos">${logos}</div></div>`;
  }
  $("calGrid").innerHTML = html;
  const periodHost = $("calPeriod");
  if (period.length) {
    const monthName = cursor.toLocaleDateString(state.lang === "de" ? "de-DE" : "en-GB", {month: "long", year: "numeric"});
    periodHost.innerHTML = `<h3 class="cal-period-title">${esc(t("periodReleases"))} · ${esc(monthName)}</h3>` +
      period.map((r) => `<button type="button" class="cal-period-row" data-jump="${esc(r.id)}">
        ${logoBadge(r)}<span class="cal-period-name">${esc(r.brand)} ${esc(r.model)}</span>
        <span class="cal-period-label">${esc(dateLabel(r.releaseDate.label))}</span></button>`).join("");
    periodHost.hidden = false;
  } else {
    periodHost.innerHTML = "";
    periodHost.hidden = true;
  }
  document.querySelectorAll("#calGrid [data-jump], #calPeriod [data-jump]").forEach((el) => {
    const jump = () => jumpToRelease(el.dataset.jump);
    el.addEventListener("click", jump);
    el.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); jump(); } });
  });
}
function jumpToRelease(id) {
  switchTab("timeline", {scrollToToday: false});
  requestAnimationFrame(() => {
    const el = document.getElementById(`release-${id}`);
    if (!el) return;
    el.scrollIntoView({behavior: "smooth", block: "center"});
    el.classList.add("highlight");
    setTimeout(() => el.classList.remove("highlight"), 2400);
  });
}

/* ---------- Detail sheet ---------- */
function openDetail(id) {
  const r = state.releases.find((x) => x.id === id);
  if (!r) return;
  state.detailId = id;
  const d = r.details;
  const specs = [];
  if (d) {
    const power = [d.powerPs ? `${fmtNum(d.powerPs)} PS` : null, d.powerKw ? `${fmtNum(d.powerKw)} kW` : null].filter(Boolean).join(" / ");
    const rows = [[t("vehicleType"), vehicleTypeLabel(d.vehicleType)],
      [t("drivetrain"), drivetrainLabel(d.drivetrain)],
      [t("seats"), d.seats], [t("power"), power || null],
      [t("range"), d.rangeKm ? `${fmtNum(d.rangeKm)} km` : null],
      [t("dimensions"), d.dimensions], [t("price"), priceLabel(d.price)]];
    for (const [k, v] of rows) if (v !== null && v !== undefined && v !== "")
      specs.push(`<div class="spec"><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`);
  }
  const highlights = d && Array.isArray(d.highlights) && d.highlights.length
    ? `<h3>${esc(t("highlights"))}</h3><ul>${d.highlights.map((h) => `<li>${esc(highlightLabel(h))}</li>`).join("")}</ul>` : "";
  // Merged duplicates collect every reporting outlet in sources[];
  // list them all, otherwise the single primary source as before.
  const allSources = Array.isArray(r.sources) && r.sources.length > 1
    ? r.sources : null;
  const sourceLink = (s) => s && s.url
    ? `<a class="source-link" href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.name || s.url)}</a>`
    : esc((s && s.name) || "");
  const source = allSources
    ? `<p class="hint">${esc(t("sources"))}: ${allSources.map(sourceLink).join(" · ")}</p>`
    : (r.source && r.source.url
      ? `<p class="hint">${esc(t("source"))}: ${sourceLink(r.source)}</p>`
      : (r.source && r.source.name ? `<p class="hint">${esc(t("source"))}: ${esc(r.source.name)}</p>` : ""));
  // Description in the selected UI language (translated server-side by
  // the crawler; the original announcement stays available collapsed).
  const desc = r.description || {};
  const descText = desc[state.lang] || desc.en || desc.de || "";
  const original = desc.original || "";
  const originalToggle = original.length > 80
    ? `<details class="original"><summary>${esc(t("originalAnnouncement"))}${desc.sourceLang ? ` (${esc(desc.sourceLang.toUpperCase())})` : ""}</summary><p>${esc(original)}</p></details>` : "";
  // "Announced as" only for a short date phrase, never the full excerpt.
  // Phase is always named in the detail view when known: as its badge
  // (launch/deliveries without a kind), otherwise as plain phase text
  // next to the kind label — never both, never twice.
  const pBadge = phaseBadge(r), pLabel = phaseLabel(r);
  const announced = r.releaseDate.originalText
    && r.releaseDate.originalText !== r.releaseDate.label
    && r.releaseDate.originalText.length <= 40
    ? ` <span class="hint">(${esc(t("announcedAs"))}: “${esc(r.releaseDate.originalText)}”)</span>` : "";
  $("detailContent").innerHTML = `
    <div class="detail-hero">${photoSrc(r)
      ? `<img src="${esc(photoSrc(r))}" alt="${esc(r.brand)} ${esc(r.model)}" onerror="imageFallback(this,'${esc(r.id)}')">` +
        ((r.imageSource || photoPlaceholderLabel(r))
          ? `<p class="image-credit">${photoPlaceholderLabel(r)
              ? `<span class="photo-placeholder-note">${esc(photoPlaceholderLabel(r))}</span>${r.imageSource ? " · " : ""}` : ""}${r.imageSource
              ? `${esc(t("imageCredit"))}: ${r.imageCreditUrl
                ? `<a href="${esc(r.imageCreditUrl)}" target="_blank" rel="noopener">${esc(r.imageSource)}</a>`
                : esc(r.imageSource)}` : ""}</p>` : "")
      : logoStage(r, true)}</div>
    ${brandRow(r)}
    ${brandClassLabel(r) ? `<p class="brand-class brand-class-${esc(brandClass(r).type)}">${esc(brandClassLabel(r))}${brandClass(r).note && brandClass(r).note[state.lang] && brandClass(r).note[state.lang] !== brandClassLabel(r) ? ` <span class="hint">${esc(brandClass(r).note[state.lang])}</span>` : ""}</p>` : ""}
    <h2 id="detailTitle">${esc(r.model)}</h2>
    <p><strong>${esc(dateLabel(r.releaseDate.label))}</strong>${announced}</p>
    <p class="detail-fav-row"><button type="button" class="fav-btn${isFavourite(r) ? " active" : ""}" id="detailFavBtn" aria-pressed="${isFavourite(r)}"><span aria-hidden="true">${isFavourite(r) ? "★" : "☆"}</span> ${esc(t(isFavourite(r) ? "favDone" : "favAdd"))}</button><button type="button" class="fav-btn follow-btn${isFollowedBrand(r) ? " active" : ""}" id="detailFollowBtn" aria-pressed="${isFollowedBrand(r)}"><span aria-hidden="true">${isFollowedBrand(r) ? "✓" : "+"}</span> ${esc(t(isFollowedBrand(r) ? "followDone" : "followAdd").replace("{brand}", r.brand))}</button></p>
    ${r.eventName ? `<p class="detail-event">🎪 ${esc(t("eventPremiere"))}: ${esc(r.eventName)}${r.eventCity ? ` (${esc(r.eventCity)})` : ""}</p>` : ""}
    ${(r.releaseKind || r.confidence || pLabel || r.variantKind) ? `<p class="detail-kind">${kindBadge(r)}${pBadge}${r.releaseKind ? `<span>${esc(kindLabel(r))}</span>` : ""}${pLabel && !pBadge ? `<span class="detail-phase">${esc(pLabel)}</span>` : ""}${variantBadge(r)}${r.variantKind ? `<span>${esc(variantLabel(r))}</span>` : ""}${confidenceBadge(r)}</p>` : ""}
    ${r.isDemo ? `<p class="hint">⚠ ${esc(t("demoNote"))}</p>` : ""}
    ${descText ? `<p class="detail-desc">${esc(descText)}</p>` : ""}
    ${specs.length ? `<dl class="spec-grid">${specs.join("")}</dl>` : ((descText || highlights) ? "" : `<p>${esc(t("noInfo"))}</p>`)}
    ${highlights}${originalToggle}${source}`;
  $("detailFavBtn").addEventListener("click", () => {
    toggleFavourite(r.id);
    const btn = $("detailFavBtn"), active = isFavourite(r);
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", String(active));
    btn.innerHTML = `<span aria-hidden="true">${active ? "★" : "☆"}</span> ${esc(t(active ? "favDone" : "favAdd"))}`;
    renderTimeline(); // tab counts / favourites list behind the sheet
  });
  $("detailFollowBtn").addEventListener("click", () => {
    toggleFollowBrand(r.brand);
    const btn = $("detailFollowBtn"), active = isFollowedBrand(r);
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", String(active));
    btn.innerHTML = `<span aria-hidden="true">${active ? "✓" : "+"}</span> ${esc(t(active ? "followDone" : "followAdd").replace("{brand}", r.brand))}`;
    renderTimeline(); renderFollowedBrands();
  });
  $("detailOverlay").hidden = false;
  $("detailClose").focus();
}
function closeDetail() { $("detailOverlay").hidden = true; state.detailId = null; }

/* ---------- Filters / tabs / settings ---------- */
function chipRow(id, type, values, current, allLabel, withFlags) {
  const active = state.country || state.brand || state.kindPhase;
  const clear = (type === "country" && active)
    ? `<button type="button" class="chip chip-clear" data-filter-clear="1">✕ ${esc(t("clear"))}</button>` : "";
  $(id).innerHTML = clear +
    `<button type="button" class="chip${current ? "" : " active"}" data-filter-type="${type}" data-filter-value="" aria-pressed="${!current}">${esc(allLabel)}</button>` +
    values.map((v) => `<button type="button" class="chip${v === current ? " active" : ""}" data-filter-type="${type}" data-filter-value="${esc(v)}" aria-pressed="${v === current}">${withFlags ? flagFor(v) + " " : ""}${esc(withFlags ? countryLabel(v) : v)}</button>`).join("");
}
/* Third compact chip row: release kind / event phase, shared state
   between Timeline and Calendar (rendered into both views). */
function kindChipRow(id) {
  const options = [["", t("filterAll")], ["world", t("filterWorld")],
    ["market", t("filterMarket")], ["show", t("filterShow")],
    ["deliveries", t("filterDeliveries")]];
  $(id).innerHTML = options.map(([value, label]) =>
    `<button type="button" class="chip${value === state.kindPhase ? " active" : ""}" data-filter-type="kind" data-filter-value="${value}" aria-pressed="${value === state.kindPhase}">${value === "world" ? GLOBE_SVG + " " : ""}${esc(label)}</button>`).join("");
}
/* Filters hidden behind a toggle button (rarely used, list gets the
   space). One shared open state for Timeline + Calendar; the badge on
   the button counts active (non-"All") selections so a hidden filter
   is never a surprise. */
function updateFilterToggle() {
  const count = [state.country, state.brand, state.kindPhase].filter(Boolean).length;
  for (const view of ["Timeline", "Calendar", "Archive"]) {
    const btn = $(`filterToggle${view}`), panel = $(`filters${view}`), badge = $(`filterBadge${view}`);
    if (!btn || !panel) continue;
    btn.setAttribute("aria-expanded", String(state.filtersOpen));
    btn.classList.toggle("has-active", count > 0);
    panel.classList.toggle("open", state.filtersOpen);
    panel.setAttribute("aria-hidden", String(!state.filtersOpen));
    panel.inert = !state.filtersOpen;
    if (badge) { badge.textContent = String(count); badge.hidden = count === 0; }
  }
}
function fillFilters() {
  const countries = [...new Set(state.releases.map((r) => r.brandCountry))].sort();
  const brands = [...new Set(state.releases
    .filter((r) => !state.country || r.brandCountry === state.country)
    .map((r) => r.brand))].sort();
  if (state.brand && !brands.includes(state.brand)) state.brand = "";
  for (const view of ["Timeline", "Calendar", "Archive"]) {
    chipRow(`filterCountry${view}`, "country", countries, state.country, t("allCountries"), true);
    chipRow(`filterBrand${view}`, "brand", brands, state.brand, t("allManufacturers"), false);
    kindChipRow(`filterKind${view}`);
  }
}
function applyFilters() { fillFilters(); updateFilterToggle(); renderNews(); renderTimeline(); renderCalendar(); renderCharts(); renderArchive(); renderFollowedBrands(); }
function switchTab(name, opts = {}) {
  state.currentTab = name;
  state.settingsOpen = false;
  updateHeader();
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  for (const view of ["news", "timeline", "calendar", "charts", "archive", "settings"])
    $(`view-${view}`).hidden = view !== name;
  window.scrollTo({top: 0});
  if (name === "timeline" && opts.scrollToToday !== false) scrollTimelineToToday();
}
function openSettings() {
  state.settingsOpen = true;
  updateHeader();
  for (const view of ["news", "timeline", "calendar", "charts", "archive", "settings"])
    $(`view-${view}`).hidden = view !== "settings";
  window.scrollTo({top: 0});
}
function closeSettings() { switchTab(state.currentTab || "news", {scrollToToday: false}); }
function updateHeader() {
  const open = state.settingsOpen;
  $("appLogo").hidden = open;
  $("settingsBack").hidden = !open;
  $("settingsOpen").hidden = open;
  $("demoBadge").hidden = open || !state.releases.some((r) => r.isDemo);
  $("headerTitle").textContent = open ? t("settings") : "Car Radar";
  $("headerSubtitle").hidden = open;
  $("settingsOpen").setAttribute("aria-label", t("settings"));
  $("settingsBack").setAttribute("aria-label", t("back"));
}
function applyI18n() {
  document.documentElement.lang = state.lang;
  document.querySelectorAll("[data-i18n]").forEach((el) => { const v = t(el.dataset.i18n); if (v) el.textContent = v; });
  document.querySelectorAll("[data-legal-lang]").forEach((el) => { el.hidden = el.dataset.legalLang !== state.lang; });
  const fb = $("feedbackLink"); if (fb) fb.href = "mailto:carradar@mail.de?subject=" + encodeURIComponent(t("feedbackSubject"));
  $("settingLanguage").value = state.lang;
  $("settingCurrency").value = state.currency;
  updateRatesMeta();
  updateHeader();
}
function updateRatesMeta() {
  const el = $("ratesMeta");
  if (el && state.rates && state.rates.date)
    el.textContent = `${t("ratesAsOf")} ${state.rates.date}${state.rates.source ? ` · ${state.rates.source}` : ""}`;
}
/* Theme choice: "auto" (default) follows the device via
   prefers-color-scheme and reacts live to changes; "light"/"dark"
   are explicit Day/Night choices that stay until changed. */
const themeMedia = window.matchMedia("(prefers-color-scheme: dark)");
function effectiveTheme() {
  return state.theme === "auto" ? (themeMedia.matches ? "dark" : "light") : state.theme;
}
function applyTheme() {
  const eff = effectiveTheme();
  document.documentElement.dataset.theme = eff;
  document.querySelector('meta[name="theme-color"]').content = eff === "dark" ? "#17171c" : "#e9e9ee";
  document.querySelectorAll("[data-theme-choice]").forEach((b) => {
    const active = b.dataset.themeChoice === state.theme;
    b.classList.toggle("active", active);
    b.setAttribute("aria-pressed", String(active));
  });
}
if (themeMedia.addEventListener) themeMedia.addEventListener("change", () => { if (state.theme === "auto") applyTheme(); });
else if (themeMedia.addListener) themeMedia.addListener(() => { if (state.theme === "auto") applyTheme(); });

async function init() {
  applyTheme(); applyI18n();
  const now = new Date(); state.calCursor = new Date(now.getFullYear(), now.getMonth(), 1);
  document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
  for (const [id, key] of [["listTabReleases", "releases"], ["listTabFavourites", "favourites"]])
    $(id).addEventListener("click", () => { state.listTab = key; renderTimeline(); });
  for (const view of ["Timeline", "Calendar", "Archive"])
    $(`filterToggle${view}`).addEventListener("click", () => {
      state.filtersOpen = !state.filtersOpen; updateFilterToggle();
    });
  updateFilterToggle();
  for (const id of ["filterCountryTimeline", "filterBrandTimeline", "filterKindTimeline",
                    "filterCountryCalendar", "filterBrandCalendar", "filterKindCalendar",
                    "filterCountryArchive", "filterBrandArchive", "filterKindArchive"])
    $(id).addEventListener("click", (e) => {
      const chip = e.target.closest(".chip");
      if (!chip) return;
      if (chip.dataset.filterClear) { state.country = ""; state.brand = ""; state.kindPhase = ""; }
      else if (chip.dataset.filterType === "country") state.country = chip.dataset.filterValue;
      else if (chip.dataset.filterType === "kind") state.kindPhase = chip.dataset.filterValue;
      else state.brand = chip.dataset.filterValue;
      applyFilters();
    });
  $("calPrev").addEventListener("click", () => { const prev = new Date(state.calCursor.getFullYear(), state.calCursor.getMonth() - 1, 1); if (prev >= monthStart(new Date())) { state.calCursor = prev; renderCalendar(); } });
  $("calNext").addEventListener("click", () => { state.calCursor = new Date(state.calCursor.getFullYear(), state.calCursor.getMonth() + 1, 1); renderCalendar(); });
  $("calToday").addEventListener("click", () => { const n = new Date(); state.calCursor = new Date(n.getFullYear(), n.getMonth(), 1); renderCalendar(); });
  $("detailClose").addEventListener("click", closeDetail);
  $("driveInfoClose").addEventListener("click", closeDriveInfo);
  $("driveInfoOverlay").addEventListener("click", (e) => { if (e.target === e.currentTarget) closeDriveInfo(); });
  $("detailOverlay").addEventListener("click", (e) => { if (e.target === e.currentTarget) closeDetail(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeDetail(); closeDriveInfo(); } });
  $("settingsOpen").addEventListener("click", openSettings);
  $("settingsBack").addEventListener("click", closeSettings);
  $("settingLanguage").addEventListener("change", (e) => {
    state.lang = e.target.value; localStorage.setItem("cwr-lang", state.lang);
    applyI18n(); applyFilters();
  });
  $("settingTheme").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-theme-choice]");
    if (!btn) return;
    state.theme = btn.dataset.themeChoice;
    localStorage.setItem("cwr-theme", state.theme);
    applyTheme();
  });
  try {
    const [res, brandsRes, ratesRes, showsRes] = await Promise.all([
      fetch("data/releases.json", {cache: "no-cache"}),
      fetch("assets/brands.json", {cache: "no-cache"}).catch(() => null),
      fetch("data/rates.json", {cache: "no-cache"}).catch(() => null),
      fetch("backend/shows.json", {cache: "no-cache"}).catch(() => null),
    ]);
    if (ratesRes && ratesRes.ok) {
      const ratesData = await ratesRes.json().catch(() => null);
      if (ratesData && ratesData.rates) { state.rates = ratesData; updateRatesMeta(); }
    }
    if (showsRes && showsRes.ok) {
      const showsData = await showsRes.json().catch(() => null);
      if (showsData && Array.isArray(showsData.shows)) state.shows = showsData.shows;
    }
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    if (brandsRes && brandsRes.ok) {
      const brandsData = await brandsRes.json().catch(() => null);
      if (brandsData && brandsData.brands) state.brands = brandsData.brands;
    }
    const data = await res.json();
    state.meta = data; state.releases = Array.isArray(data.releases) ? data.releases : [];
    $("demoBadge").hidden = !state.releases.some((r) => r.isDemo);
    // Timeline/Calendar always start at the current real month;
    // earlier months live in the Archive tab.
    state.calCursor = monthStart(now);
    $("dataMeta").textContent = data.generatedAt
      ? `${t("dataUpdated")}: ${data.generatedAt.slice(0, 10)} · ${state.releases.length} ${t("entries")}` : "";
    applyFilters();
  } catch (err) {
    $("timelineStatus").textContent = t("loadError");
    console.error(err);
  }
  if ("serviceWorker" in navigator && location.protocol.startsWith("http")) {
    navigator.serviceWorker.register("sw.js").catch(() => {});
  }
}
document.addEventListener("DOMContentLoaded", init);
