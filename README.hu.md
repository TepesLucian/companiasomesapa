<p align="center">
  <img src="https://raw.githubusercontent.com/TepesLucian/companiasomesapa/main/custom_components/casomes/brand/icon@2x.png" alt="Compania de Apă Someș (myCAS) icon" width="160">
</p>

<h1 align="center">Compania de Apă Someș (myCAS) Home Assistanthoz</h1>

<p align="center">
  <a href="README.md">English</a> | <a href="README.ro.md">Română</a> | <b>Magyar</b>
</p>

<p align="center">
  Megjeleníti a Home Assistantban a vízszámláit a <a href="https://mycas.casomes.ro/">myCAS</a> portálról, a Compania de Apă Someș (Kolozs és Szilágy megye) ügyfélportáljáról: mennyit kell fizetnie, mikor esedékes, a vízmérő állását és annak előzményeit, mikor van nyitva az önleolvasási időszak, valamint <b>a címét érintő vízkimaradásokat</b>, mindezt egy naptárban is.
</p>

<p align="center">
  Nincs myCAS-fiókja? Az integráció egy címet is figyelhet, csak a vízkimaradások miatt.
</p>

<p align="center">
  <a href="https://github.com/hacs/integration"><img src="https://img.shields.io/badge/HACS-Custom-41BDF5.svg" alt="HACS Custom"></a>
  <a href="https://github.com/TepesLucian/companiasomesapa/actions/workflows/validate.yml"><img src="https://github.com/TepesLucian/companiasomesapa/actions/workflows/validate.yml/badge.svg" alt="Validate"></a>
  <a href="https://github.com/TepesLucian/companiasomesapa/releases"><img src="https://img.shields.io/github/v/release/TepesLucian/companiasomesapa" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/TepesLucian/companiasomesapa" alt="License: MIT"></a>
</p>

> [!IMPORTANT]
> **Közösségi fejlesztés.** Ez az integráció nem áll kapcsolatban a Compania de Apă Someș
> S.A. vállalattal, és a vállalat nem hagyta jóvá, nem szponzorálja és nem támogatja. Az
> integrációval kapcsolatos problémák esetén [nyisson hibajegyet][issues] itt; ne a
> Compania de Apă Someș vállalatot keresse meg. A számlák, a fizetések és a mérőállások
> tekintetében a [myCAS portál](https://mycas.casomes.ro/) és a Compania de Apă Someș a
> mérvadó: ha egy érték itt eltér a portálon látottól, a portálnak van igaza.

> 🤖 **MI-vel készült.** Ezt a projektet a [Claude](https://claude.ai) (Anthropic) segítségével
> írták, emberi irányítás mellett. Automatizált tesztekkel, valamint a valódi
> mycas.casomes.ro portálon és notificari.casomes.ro oldalon tesztelték. Ha nem szeretne
> mesterséges intelligencia segítségével készült szoftvert használni, ez az integráció nem
> Önnek való.

> [!NOTE]
> **Csak olvasás.** Az integráció soha nem fizet, nem küld be mérőállást, és semmit nem
> módosít a fiókjában. A myCAS e-mail-címe és jelszava az Ön Home Assistantjában marad, és
> az integráció csak a portál saját bejelentkezési űrlapjának küldi el:
> `https://mycas.casomes.ro/login`. Lásd: [Adatvédelem](#adatvédelem) és
> [Hogyan működik](#hogyan-működik).

> [!TIP]
> A számlák, a közlemények és a portál román nyelvűek. A településeket és az utcákat
> **románul** adja meg, ahogy a számlán szerepelnek (pl. *Cluj-Napoca*, nem *Kolozsvár*).

## Tartalom

- [Funkciók](#funkciók)
- [Telepítés](#telepítés)
- [Beállítás](#beállítás)
- [Opciók](#opciók)
- [Mérőállás-grafikon](#mérőállás-grafikon)
- [Vízkimaradások](#vízkimaradások)
- [Hogyan működik](#hogyan-működik)
- [Adatvédelem](#adatvédelem)
- [Automatizálási példák](#automatizálási-példák)
- [Hibaelhárítás](#hibaelhárítás)
- [Eltávolítás](#eltávolítás)
- [Fejlesztés](#fejlesztés)
- [Licenc](#licenc)

## Funkciók

A fiók minden fogyasztási helyéhez (*cont contract*) egy eszköz, a következőkkel:

| Entitás | Példa | Megjegyzés |
|---|---|---|
| Fizetendő összeg | `0.00 RON` | A kifizetetlen és a részben kifizetett számlák összege. Az `unpaid_invoices` attribútum felsorolja őket; a `pay_url` a fizetés helye. |
| Kifizetetlen számlák száma | `0` | |
| Következő fizetési határidő | `2026-12-01` | A kifizetetlen számlák legkorábbi határideje; ismeretlen, ha minden ki van fizetve. |
| Legutóbbi számla | `186.96 RON` | Attribútumok: szám, kelte és határideje, kifizetett összeg, állapot. |
| Legutóbbi számla kelte / fizetési határideje | `2026-11-16` / `2026-12-01` | |
| Kifizetetlen számlák | be / ki | Bekapcsolt, amíg tartozása van. `pay_url` attribútum. |
| Lejárt határidejű számlák | be / ki | Bekapcsolt, ha egy kifizetetlen számla határideje lejárt. Éjfélkor frissül. `pay_url` attribútum. |
| Mérőállás | `41 m³` | A legújabb számla PDF-jéből. Attribútumok: előző mérőállás, leolvasás dátuma, időszak, leolvasás típusa (*Citit*, …), a mérő gyári száma. |
| Legutóbbi számla fogyasztása | `10 m³` | |
| Önleolvasási időszak kezdete / vége | `2026-11-30` / `2026-12-09` | Az *Autocitire* oldalról. |
| Önleolvasási időszak nyitva | be / ki | Éjfélkor frissül. |
| Vízkimaradás | be / ki | Bekapcsolt, amíg egy közlemény szerint nincs víz ezen a címen. Lásd: [Vízkimaradások](#vízkimaradások). |
| Naptár | | Vízkimaradások, számlák fizetési határideje és az önleolvasási időszak. |

A mérő érzékelőihez a fiókban be kell kapcsolni az elektronikus számlát (*factura
electronică*): enélkül a portál nem kínál PDF-eket.

Egy figyelt cím ([Csak vízkimaradások](#beállítás)) saját eszközt kap, csak *Vízkimaradás*
és *Naptár* entitással.

**Fizetés.** A `pay_url` a portál számlaoldala, `https://mycas.casomes.ro/cont/facturi`:
nyissa meg, jelentkezzen be, ha kéri, jelölje be a számlákat, és ott fizessen. Egy
kifizetetlen számla naptáreseménye ugyanezt a linket tartalmazza. Ez csak egy link Önnek:
a portálon nincs számlánkénti fizetési link (a fizetés egy űrlap azon az oldalon), és az
integráció soha nem küldi be.

## Telepítés

### HACS (ajánlott)

Kattintson a gombra, hogy megnyissa ezt a tárolót a HACS-ban a saját Home Assistantjában:

[![Nyissa meg a Home Assistant-példányát és ezt a tárolót a Home Assistant Community Store-ban.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=TepesLucian&repository=companiasomesapa&category=integration)

Ezután kattintson a **Letöltés** (*Download*) gombra, és **indítsa újra a Home
Assistantot**.

<details>
<summary>Gomb nélkül</summary>

1. A HACS-ban nyissa meg a ⋮ → **Egyéni tárolók** (*Custom repositories*) menüt, és adja
   hozzá a `https://github.com/TepesLucian/companiasomesapa` tárolót **Integráció**
   (*Integration*) típussal.
2. Töltse le a **Compania de Apă Someș (myCAS)** integrációt, és indítsa újra a Home
   Assistantot.

</details>

### Kézi telepítés

Másolja a `custom_components/casomes` mappát a Home Assistant
`config/custom_components/` mappájába, és indítsa újra a Home Assistantot.

### Követelmények

- Home Assistant 2026.2 vagy újabb.
- Fiókhoz: a myCAS **e-mail-címe és jelszava**. Ha Google-fiókkal jelentkezik be a
  myCAS-ra, előbb állítson be jelszót a portálon (*Recuperare parolă*).
- A `pypdf` Python-csomagot (a számlák PDF-jeinek olvasásához) a Home Assistant
  automatikusan telepíti.

## Beállítás

A telepítés és az újraindítás után kattintson ide:

[![Nyissa meg a Home Assistant-példányát, és kezdje el egy új integráció beállítását.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=casomes)

vagy lépjen a **Beállítások → Eszközök és szolgáltatások → Integráció hozzáadása →
Compania de Apă Someș** menüpontra. Ezután válasszon:

- **myCAS-fiók**: a myCAS e-mail-címe és jelszava. Az integráció egyszer bejelentkezik,
  hogy ellenőrizze őket, majd megjeleníti a számlákat, a mérőt és a vízkimaradásokat a
  fiók minden fogyasztási helyére.
- **Csak vízkimaradások (fiók nélkül)**: egy település és opcionálisan egy utca, románul,
  pl. `Cluj-Napoca` és `Strada Observatorului`. A myCAS felé semmit nem küld.
  További címekhez (szülők, iroda, …) adja hozzá újra. Hagyja üresen az utcát, ha a
  település bármely vízkimaradásáról értesülni szeretne.

## Opciók

Egy fióknál a **Konfigurálás** gombbal:

- **A portál beolvasásának gyakorisága** (alapértelmezés 12 óra, 1–48). A számlák havonta
  egyszer érkeznek, ezért a gyakori beolvasás nem segít.
- **Vízkimaradások** (alapértelmezés szerint bekapcsolva): a fiók címeit keresi a
  vízkimaradási közleményekben. Kikapcsolva: a `notificari.casomes.ro` oldalról semmit nem
  olvas be.

## Mérőállás-grafikon

Minden számla mérőállása bekerül a Home Assistant hosszú távú statisztikáiba **a mérő
leolvasásának dátumával**, az integráció telepítése előtti számlákkal együtt (a portál
nagyjából egy évet mutat). A statisztika azonosítója `casomes:water_<cont contract>`, a
neve *Apă … contor*; a *Mérőállás* érzékelő a `statistic_id` attribútumban mutatja az
azonosítót.

A mérőállás időbeli alakulása és a havi m³ **Statisztikai grafikon** kártyákkal:

```yaml
type: statistics-graph
title: Vízmérő állása
entities:
  - casomes:water_230000000001
stat_types: [state]
chart_type: line
period: month
days_to_show: 400
```

```yaml
type: statistics-graph
title: Havi vízfogyasztás
entities:
  - casomes:water_230000000001
stat_types: [change]
chart_type: bar
period: month
days_to_show: 400
```

A **Beállítások → Irányítópultok → Energia → Vízhasználat** alatt is kiválasztható. A
fogyasztás ekkor a leolvasás dátumánál jelenik meg, ezért az Energia irányítópult havi és
éves nézete a hasznos.

Egy leolvasást csak akkor használ fel, ha *új mérőállás − előző mérőállás* megegyezik a
számlázott m³-rel, így egy hibásan olvasott PDF nem kerülhet be rossz
értékkel az előzményekbe. A mérőcserét is kezeli: a mérőállás az új mérő állására esik
vissza, a m³-összeg pedig folytatódik.

## Vízkimaradások

A Compania de Apă Someș a vízkimaradási közleményeket a
[notificari.casomes.ro/blogs](https://notificari.casomes.ro/blogs) oldalon teszi közzé (a
casomes.ro → *Anunțuri* lista). Az integráció ezekben keresi az Ön címét úgy, ahogy a
számláin szerepel (település és utca):

- **Üzemzavar (avarie)**: a közlemény megadja a napot, az utcákat és a szolgáltatás
  helyreállításának becsült idejét. A *Vízkimaradás* a közlemény megjelenésétől eddig az
  időpontig bekapcsolt. A vállalat szerint ezeket gyakran *azután* teszik közzé, hogy a
  vizet már elzárták, ezért inkább „nincs víz, 22:00-ra visszajön” jellegű értesítésre
  számítson, mint előzetes figyelmeztetésre.
- **Tervezett munkálatok**: a megadott kezdési időponttól a befejezésig bekapcsolt.
- **Egyéb közlemények** (vízhiány a forrásnál, ütemezett vízszolgáltatás): nincs
  befejezési időpont; a teljes településre bekapcsolt, amíg a közlemény a listán van.
- Ha egy közlemény lekerül a listáról, a vízkimaradás véget ér.
- Ha egy utca *(partial)* jelöléssel szerepel, vagy a közlemény az Ön településére
  vonatkozik, miközben utca nélkül figyeli a települést, akkor `partial: true`: lehet,
  hogy nem érinti Önt.

A *Vízkimaradás* attribútumai felsorolják a jelenlegi (`outages`) és a közelgő
(`upcoming`) vízkimaradásokat, mindegyiknél a következőkkel: `title`, `kind` (`failure` =
üzemzavar, `planned` = tervezett munkálatok, `notice` = közlemény), `start`, `end`
(becsült), `localities`, `streets`, `partial` és `url` (a közlemény PDF-je).

Az egyeztetés szöveg alapján történik: a `Str. Ion Rațiu`, az `ION RATIU` és a `Strada Ion
Ratiu` egyezik, de a `Calea Florești` és a `Strada Florești` nem (két különböző utca). A
magyar helységneveket (pl. *Kolozsvár*, *Gyalu*) nem ismeri fel: a közlemények románul
készülnek. Ha egy az Ön utcáját érintő közlemény kimaradt, kérjük,
[nyisson hibajegyet][issues] a közlemény linkjével.

## Hogyan működik

A portálnak nincs API-ja: az oldalakat a szerver állítja elő, ahogyan egy böngésző látja
őket. Az integráció úgy jelentkezik be, mint egy böngésző, beolvassa az oldalakat, és
kinyeri az adatokat a HTML-ből és a PDF-ekből. A vízkimaradási közlemények nyilvános
oldalon vannak, bejelentkezés nélkül olvashatók.

### A lekért oldalak

Ez az összes kérés, amelyet az integráció küldhet. Más nincs.

| | Kérés | Mikor | Mire |
|---|---|---|---|
| 1 | `GET https://mycas.casomes.ro/` | Bejelentkezés előtt | A bejelentkezési űrlap biztonsági kódja (`_token`) és egy munkamenet-süti. |
| 2 | `POST https://mycas.casomes.ro/login` a `_token`, `email`, `password` mezőkkel | Ha még nincs munkamenet, vagy lejárt: az alapértelmezett 12 órás gyakorisággal minden ellenőrzéskor | Bejelentkezés. Az egyetlen űrlap, amelyet valaha elküld. |
| 3 | `GET https://mycas.casomes.ro/cont/facturi` | Minden ellenőrzéskor (alapértelmezés szerint 12 óránként) | Számlák, összegek, határidők, fogyasztási helyek és címeik, a számlák PDF-jeinek linkjei. |
| 4 | `GET https://mycas.casomes.ro/cont/autocitire` | Minden ellenőrzéskor | Az önleolvasási időszak. |
| 5 | `GET https://mycas.casomes.ro/cont/facturi/…/download` | Számlánként egyszer | A számla PDF-je, a rajta lévő mérőállásért. Csak az éppen beolvasott számlaoldal linkjei; első alkalommal fogyasztási helyenként legfeljebb 24. |
| 6 | `GET https://notificari.casomes.ro/blogs` | 30 percenként, egyszer az összes bejegyzésre | A vízkimaradási közlemények. Bejelentkezés és sütik nélkül. |
| 7 | `GET https://notificari.casomes.ro/storage/website/….pdf` | Közleményenként egyszer | A közlemény részletei: nap, települések, utcák, a helyreállítás ideje. Csak az éppen beolvasott lista linkjei. |

Az 1–5. kérés csak myCAS-fióknál történik; a 6–7. csak bekapcsolt vízkimaradás-figyelésnél.
Mindegyik HTTPS-en megy, `Mozilla/5.0 (compatible; HomeAssistant-casomes)` user agenttel.
Az átirányításokat nem követi: a bejelentkezési oldalon kívül bármely más helyre történő
átirányítás hibának számít.

### Egy ellenőrzés lépésről lépésre

1. **Munkamenet.** A portál munkamenet-sütijeit (`casomes-session`, `XSRF-TOKEN`) a
   memóriában tárolja és újrahasznosítja. A portál **2 óra** tétlenség után lezárja a
   munkamenetet (a sütik `Max-Age=7200` értéke), és a bejelentkezési űrlapon nincs
   „emlékezz rám” opció. Így az alapértelmezett 12 órás gyakorisággal minden ellenőrzés
   bejelentkezéssel kezdődik (1, 2, majd 3, 4); csak a 2 óránál sűrűbb ellenőrzések (1
   órás gyakoriság) használják újra a munkamenetet. Az integráció nyilvántartja, mikor jár
   le a munkamenet, ezért egyből bejelentkezik, ahelyett hogy előbb lekérne egy oldalt. Ha
   a portál korábban zárja le a munkamenetet, és a bejelentkezési oldalra irányítja,
   újra bejelentkezik, és még egyszer megpróbálja.
2. **Számlák.** A számlatáblázatot az oszlopnevek alapján olvassa, nem a pozíciójuk
   szerint: egy átrendezett táblázatot is helyesen olvas, egy átnevezett oszlopot pedig
   jelez, ahelyett hogy félreolvasná.
3. **Mérő.** Minden új számla PDF-jét letölti (5), és kiolvassa a mérő sorát: gyári szám,
   előző és új mérőállás, m³, időszak. Az eredményt elmenti, így minden PDF-et csak
   egyszer tölt le, majd hozzáadja a [mérőállás-grafikonhoz](#mérőállás-grafikon).
4. **Vízkimaradások.** Ettől függetlenül 30 percenként beolvassa a közlemények listáját
   (6) és minden új közlemény PDF-jét (7). Az Ön címével való egyeztetés a Home
   Assistantban történik: a közlemények oldala soha nem tudja meg a címét.
5. **Két ellenőrzés között.** A *Lejárt határidejű számlák* és az *Önleolvasási időszak
   nyitva* közvetlenül éjfél után újraszámolódik, a *Vízkimaradás* pedig a közleményben
   megadott időpontokban kapcsol be és ki, kérés nélkül.

Ha valami nem működik:

- **A portál nem érhető el**: a legutóbb ismert számlák megmaradnak, és 30 perc múlva
  újra megpróbálja. A közleményeknél ugyanígy.
- **A jelszót elutasítják**: a lekérdezés azonnal leáll, hogy az ismételt próbálkozások ne
  zárolhassák a fiókot, és a Home Assistant újbóli bejelentkezést kér.
- **Egy PDF nem olvasható**: a számla továbbra is megjelenik; az okot megjegyzi, és azt a
  PDF-et nem tölti le újra. Egy közleménynél a címét használja (nap és település).

### Amit soha nem kér le

A portál azon oldalait, amelyek módosítanak valamit, vagy amelyekre az integrációnak nincs
szüksége, soha nem kéri le: számlafizetés, mérőállás beküldése (*Autocitire → Trimite*),
elérhetőségek, e-számla-beállítások, fiókszerkesztés, panaszok (*Sesizări*), kijelentkezés
és a többi fül (*Notificări*, *Istoric plăți*, *Somații*, *Contracte*, *Avize*,
*Locații*, *Informări clienți*). Ezeket a portálon intézze.

## Adatvédelem

### A myCAS-bejelentkezési adatok: hol tárolódnak és mire használja őket

- **Tárolás**: a fiók Home Assistant-konfigurációs bejegyzésében, a
  `config/.storage/core.config_entries` fájlban, mint bármely más integráció
  bejelentkezési adatai. A Home Assistant ezt a fájlt titkosítatlanul tárolja, és része a
  Home Assistant biztonsági mentéseinek: aki olvashatja a konfigurációt vagy a
  mentéseket, a jelszót is elolvashatja. Olyan jelszót használjon, amelyet máshol nem.
- **Felhasználás**: csak a portálra való bejelentkezéshez: az e-mail-címet és a jelszót a
  bejelentkezési űrlapban (2. kérés), HTTPS-en keresztül küldi el a
  `https://mycas.casomes.ro/login` címre, ugyanarra az űrlapra, amelyet a böngészője is
  használ. Soha nem kerülnek máshová, soha nem szerepelnek URL-ben vagy fejlécben, és
  soha nem kapja meg őket a közlemények oldala.
- **Mikor**: a fiók hozzáadásakor (ellenőrzésként), majd minden alkalommal, amikor a
  portál munkamenete lejárt, vagyis 2 óra tétlenség után. Az alapértelmezett 12 órás
  gyakorisággal ez ellenőrzésenként egyszer, naponta kétszer történik.
- **Naplózás**: a jelszó soha nem jelenik meg a naplóban vagy a diagnosztikai adatokban.
  Az e-mail-cím a fiók neve a Home Assistantban, ezért megjelenik az integrációk oldalán
  és a naplóüzenetekben; a diagnosztikai adatok nem tartalmazzák.
- **Módosítás**: miután a portálon megváltoztatta a jelszót, a Home Assistant akkor kéri
  az újat, amikor a portál legközelebb bejelentkezést kér az integrációtól. Az integráció
  eltávolítása mindkettőt törli.

Egy *Csak vízkimaradások* bejegyzésnek nincsenek bejelentkezési adatai: csak a megadott
települést és utcát tárolja.

### Mit küld és hová

- **A `mycas.casomes.ro` felé**: a [lekért oldalak](#a-lekért-oldalak) táblázatában
  szereplő kéréseket, a portál saját munkamenet-sütijeivel. A bejelentkezési adatokat csak
  a bejelentkezési űrlapban.
- **A `notificari.casomes.ro` felé**: nyilvános oldalak egyszerű GET-kéréseit, sütik és
  Önre vonatkozó adatok nélkül. A címével való egyeztetés a Home Assistantban történik.
- **Máshová sehova.** Nincs analitika, nincs telemetria, nincs a projekt szerzőjének
  szervere.

Mint bármely weboldalnál, mindkét szerver látja a nyilvános IP-címét és a user agentet.

### Mit tárol és hol

Minden az Ön saját Home Assistantjában marad:

| Mit | Hol | Mikor törlődik |
|---|---|---|
| E-mail-cím és jelszó (fiók), vagy település és utca (figyelt cím) | `.storage/core.config_entries` | A bejegyzés törlésekor |
| A számlák PDF-jeiből kiolvasott mérőállások (mérőállás, dátumok, m³, gyári szám, leolvasás típusa) | `.storage/casomes.<entry id>.bills` | A fiók törlésekor |
| Vízkimaradási közlemények (nyilvános: cím, link, nap, települések, utcák) | `.storage/casomes.outages` | 60 nappal a közlemény vége után; mind, amikor az utolsó bejegyzést törli |
| A mérőállás előzményei | A Home Assistant adatbázisa, `casomes:water_<cont contract>` statisztika | Eltávolítás után megmarad; a **Fejlesztői eszközök → Statisztikák** alatt törölhető |
| Munkamenet-sütik, a letöltött oldalak és PDF-ek | Csak a memóriában | Újraindításkor |

Az utca neve megjelenik az eszközök és entitások nevében (pl.
`binary_sensor.apa_strada_exemplu_nr_1_water_outage`), mint bármely helyi Home
Assistant-adat. A **Diagnosztikai adatok letöltése** nem tartalmazza az e-mail-címet, a
jelszót, a nevet, a címet, a figyelt utcát, a fiókszámokat, a mérő gyári számát és a PDF-ek
linkjeit, így nyugodtan csatolható egy hibajegyhez.

### Tesztekkel ellenőrizve

Ezt a részt a [`tests/test_privacy.py`](tests/test_privacy.py) támasztja alá. Ellenőrzi,
hogy:

- a kód csak a táblázatban szereplő kéréseket tartalmazza, és csak az `api.py` küld
  kéréseket;
- a fiók hozzáadása, az opciók módosítása, a lekérdezés, az újbóli bejelentkezés és az
  újratöltés során küldött minden kérés ezek egyike, és az egyetlen POST a bejelentkezési
  űrlap, pontosan a `_token`, `email` és `password` mezőkkel;
- csak a portál saját sütijeit küldi el, és csak a portálnak; a közlemények
  oldala egyet sem kap;
- a jelszó soha nem szerepel URL-ben vagy fejlécben;
- egy *Csak vízkimaradások* bejegyzés soha nem lép kapcsolatba a myCAS-szal, és egy
  kikapcsolt vízkimaradás-figyelésű fiók soha nem lép kapcsolatba a közlemények oldalával;
- a portál módosító oldalaira a kód sehol nem hivatkozik, és más hálózati könyvtárat nem
  használ;
- a diagnosztikai adatok nem tartalmaznak személyes adatokat.

## Automatizálási példák

Értesítés, amikor elzárják a vizet:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.apa_strada_exemplu_nr_1_water_outage
    to: "on"
actions:
  - action: notify.mobile_app_phone
    data:
      title: Vízkimaradás
      message: >
        {% set o = state_attr(trigger.entity_id, 'outages')[0] %}
        {{ o.title }}. Becsült visszaállás: {{ as_datetime(o.end).strftime('%H:%M') if o.end else '?' }}.
      data:
        url: "{{ state_attr(trigger.entity_id, 'outages')[0].url }}"
```

Emlékeztető a mérőállás beküldésére a portálon:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.apa_strada_exemplu_nr_1_meter_reading_window_open
    to: "on"
actions:
  - action: notify.mobile_app_phone
    data:
      title: Víz
      message: >
        A mérőállást eddig küldheti be:
        {{ states('sensor.apa_strada_exemplu_nr_1_meter_reading_window_end') }}.
      data:
        url: https://mycas.casomes.ro/cont/autocitire
```

Számla, amely 3 nap múlva esedékes:

```yaml
triggers:
  - trigger: time
    at: "09:00:00"
conditions:
  - condition: template
    value_template: >
      {% set due = states('sensor.apa_strada_exemplu_nr_1_next_due_date') %}
      {{ due not in ['unknown', 'unavailable']
         and (as_datetime(due).date() - now().date()).days == 3 }}
actions:
  - action: notify.mobile_app_phone
    data:
      message: >
        A vízszámla ({{ states('sensor.apa_strada_exemplu_nr_1_amount_due') }} lej)
        3 nap múlva esedékes.
      data:
        # Az értesítésre koppintva megnyílik a portál számlaoldala, a fizetéshez.
        url: "{{ state_attr('sensor.apa_strada_exemplu_nr_1_amount_due', 'pay_url') }}"
```

A példákban szereplő entitásazonosítók angol nyelvű Home Assistanttal jöttek létre; magyar
nyelvű Home Assistantban az entitásnevek, így az azonosítók is eltérnek. A sajátjait az
eszköz oldalán találja.

## Hibaelhárítás

### Mit lát, ha valami nem működik

| Helyzet | Mit lát | Mit tegyen |
|---|---|---|
| Hibás e-mail-cím vagy jelszó a fiók hozzáadásakor | Az űrlap ezt írja: *„A portál nem fogadta el ezt az e-mail-címet és jelszót”*. | Ellenőrizze, hogy működnek-e a <https://mycas.casomes.ro/> oldalon. |
| A jelszó megváltozott, vagy már nem fogadják el | Egy értesítés újbóli bejelentkezést kér; a naplóban ERROR: *„The portal did not accept the email and password…”*. A portál beolvasása leáll, így a fiók nem zárolódhat. | Adja meg az új jelszót az értesítésben (vagy a Beállítások → Eszközök és szolgáltatások alatt). |
| A portál nem érhető el, vagy nincs internet | Egy ERROR a naplóban, pl. *„…/cont/facturi answered HTTP 503. Showing the last known bills; next try in 30 minutes”*. Az értékek megmaradnak. Amikor helyreáll, egy INFO: *„the portal answers again”*. | Semmit; magától helyreáll. |
| Túl sok bejelentkezés (HTTP 429) | *„the portal refuses logins for a while after too many attempts”*. | Várjon; magától újra megpróbálja. |
| **A portál egyik oldala megváltozott** (az integráció nem tudja olvasni) | Egy **Javítások** bejegyzés (Beállítások → Rendszer → Javítások): *„myCAS: a portál egyik oldala nem olvasható”* az okkal, pl. *„the bills table has no 'data scadenta' column (columns: …)”*, és egy WARNING a naplóban. A legutóbb ismert számlák megmaradnak. | [Nyisson hibajegyet][issues] a diagnosztikai adatokkal. A javítási bejegyzés magától eltűnik, amint az oldal ismét olvasható. |
| Probléma a Home Assistant indításakor | Az integráció kártyáján látszik, hogy a beállítás sikertelen volt, és újra megpróbálja, az okkal és a *„Next try at HH:MM”* szöveggel; egy megváltozott oldal a Javítások közé is bekerül. Ha a sikertelen próbálkozás bejelentkezéssel járt, 30 percig nem keresi a portált (a Home Assistant magától 80 másodpercenként próbálkozna); ha a portál egyáltalán nem volt elérhető (pl. még nem állt fel a hálózat), másodperceken belül újra megpróbálja. | Mint fent, az októl függően. Az újratöltés nem rövidíti le a várakozást; a Home Assistant újraindítása igen. |
| Egy számla PDF-je nem olvasható | WARNING: *„could not read the meter readings on bill …”*. A számla továbbra is megjelenik; a mérő az előző számla állását mutatja; a diagnosztikai adatok az `unreadable_bills` alatt mutatják az okot. | Ha az újabb számlák sem olvashatók, [nyisson hibajegyet][issues]. |
| Az *Autocitire* oldal nem olvasható | WARNING: *„Could not read the meter reading page, skipping it”*. Az önleolvasási időszak érzékelői ismeretlent mutatnak; a számlákat ez nem érinti. | Jelezze, ha tartósan fennáll. |
| **A vízkimaradási közlemények oldala megváltozott** | Javítások bejegyzés: *„A vízkimaradási közlemények nem olvashatók”* és egy WARNING. A legutóbb ismert közlemények megmaradnak. | [Nyisson hibajegyet][issues]. |
| A közlemények oldala nem érhető el | Egy ERROR: *„Error fetching … outage notices data”*. A legutóbb ismert közlemények megmaradnak. | Semmit. |
| Egy közlemény PDF-je nem olvasható | WARNING: *„Could not read the outage notice …: Its title is used instead”*. A nap és a település a címből derül ki. | Semmit. |
| A *Vízkimaradás* kikapcsolva marad egy Ön által ismert vízkimaradás alatt | | Nézze meg a közleményt a <https://notificari.casomes.ro/blogs> oldalon. Ha az utcája szerepel benne, [nyisson hibajegyet][issues] a linkjével; a diagnosztikai adatok mutatják a beolvasott közleményeket és azt, hogy hány egyezik. |

A naplóüzenetek angolul jelennek meg, a `custom_components.casomes` alatt. A napló az
e-mail-címet a fiók neveként mutatja; a diagnosztikai adatok nem.

### Diagnosztika

Beállítások → Eszközök és szolgáltatások → Compania de Apă Someș → ⋮ → **Diagnosztikai
adatok letöltése**. Tartalmazza a legutóbbi ellenőrzés állapotát és hibáját, a számlákat
(összegek, dátumok, állapot), a mérőállásokat, az olvashatatlan számlákat, az
önleolvasási időszakot és a vízkimaradási közleményeket azzal együtt, hogy hány egyezik
az Ön címével. Nem tartalmazza az e-mail-címet, a jelszót, a nevet, a címet, a figyelt
utcát, a fiókszámokat, a mérő gyári számát és a PDF-ek linkjeit.

### Részletes naplózás (debug)

```yaml
logger:
  logs:
    custom_components.casomes: debug
```

## Eltávolítás

Beállítások → Eszközök és szolgáltatások → Compania de Apă Someș → ⋮ minden bejegyzésnél →
**Törlés**. Ez törli a bejelentkezési adatokat, valamint az elmentett mérőállásokat és
közleményeket (lásd: [Mit tárol](#mit-tárol-és-hol)). A mérőállás előzményei az
adatbázisban maradnak, amíg a **Fejlesztői eszközök → Statisztikák** alatt nem törli őket.
Végül távolítsa el a tárolót a HACS-ból.

## Fejlesztés

```sh
pip install -r requirements_test.txt
pytest
```

A `tests/fixtures/` tesztoldalai valódi portáloldalak anonimizált másolatai; a
`factura.txt` egy valódi számla PDF-jének szövege, amelyből a tesztek PDF-eket készítenek.
A `notices.html` és a `notice_*.txt` szövegek valódi (nyilvános) vízkimaradási
közlemények. Ellenőrzés a valódi oldalakon (csak olvasás):

```sh
CASOMES_EMAIL=... CASOMES_PASSWORD=... pytest tests/test_live.py -v
CASOMES_LIVE=1 pytest tests/test_live.py -v -k notices   # csak a közlemények, fiók nélkül
```

## Licenc

[MIT](LICENSE). A „Compania de Apă Someș”, a „CAS Someș” és a „myCAS” a Compania de Apă
Someș S.A. nevei, itt csak annak megjelölésére szolgálnak, hogy az integráció melyik
szolgáltatást olvassa; semmilyen kapcsolatra nem utalnak.

[issues]: https://github.com/TepesLucian/companiasomesapa/issues
