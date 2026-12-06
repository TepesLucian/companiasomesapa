<p align="center">
  <img src="https://raw.githubusercontent.com/TepesLucian/companiasomesapa/main/custom_components/casomes/brand/icon@2x.png" alt="Compania de Apă Someș (myCAS) icon" width="160">
</p>

<h1 align="center">Compania de Apă Someș (myCAS) pentru Home Assistant</h1>

<p align="center">
  <a href="README.md">English</a> | <b>Română</b> | <a href="README.hu.md">Magyar</a>
</p>

<p align="center">
  Afișează în Home Assistant facturile de apă din <a href="https://mycas.casomes.ro/">myCAS</a>, portalul clienților Compania de Apă Someș (Cluj, Sălaj): cât ai de plată, când e scadența, indexul contorului cu istoricul lui, când e deschisă perioada de autocitire și <b>întreruperile de apă la adresa ta</b>, toate într-un calendar.
</p>

<p align="center">
  Nu ai cont myCAS? Integrarea poate urmări și doar o adresă, pentru întreruperi de apă.
</p>

<p align="center">
  <a href="https://github.com/hacs/integration"><img src="https://img.shields.io/badge/HACS-Custom-41BDF5.svg" alt="HACS Custom"></a>
  <a href="https://github.com/TepesLucian/companiasomesapa/actions/workflows/validate.yml"><img src="https://github.com/TepesLucian/companiasomesapa/actions/workflows/validate.yml/badge.svg" alt="Validate"></a>
  <a href="https://github.com/TepesLucian/companiasomesapa/releases"><img src="https://img.shields.io/github/v/release/TepesLucian/companiasomesapa" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/TepesLucian/companiasomesapa" alt="License: MIT"></a>
</p>

> [!IMPORTANT]
> **Realizată de comunitate.** Această integrare nu este afiliată cu, aprobată,
> sponsorizată sau susținută de Compania de Apă Someș S.A. Pentru probleme cu integrarea,
> [deschide un issue][issues] aici; nu contacta Compania de Apă Someș în legătură cu ea.
> Pentru facturi, plăți și indexuri, [portalul myCAS](https://mycas.casomes.ro/) și
> Compania de Apă Someș sunt referința: dacă o valoare de aici diferă de cea din portal,
> portalul are dreptate.

> 🤖 **Construit cu AI.** Acest proiect a fost scris cu [Claude](https://claude.ai) (Anthropic),
> sub îndrumare umană. Este testat cu o suită de teste automate și pe portalul real
> mycas.casomes.ro și site-ul notificari.casomes.ro. Dacă preferi să nu folosești software
> realizat cu ajutorul AI, această integrare nu este pentru tine.

> [!NOTE]
> **Doar citire.** Integrarea nu plătește, nu trimite indexul și nu modifică nimic în
> contul tău. Emailul și parola myCAS rămân în Home Assistant-ul tău și sunt trimise doar
> în formularul de autentificare al portalului, `https://mycas.casomes.ro/login`. Vezi
> [Confidențialitate](#confidențialitate) și [Cum funcționează](#cum-funcționează).

## Cuprins

- [Ce primești](#ce-primești)
- [Instalare](#instalare)
- [Configurare](#configurare)
- [Opțiuni](#opțiuni)
- [Graficul indexului](#graficul-indexului)
- [Întreruperi de apă](#întreruperi-de-apă)
- [Cum funcționează](#cum-funcționează)
- [Confidențialitate](#confidențialitate)
- [Exemple de automatizări](#exemple-de-automatizări)
- [Depanare](#depanare)
- [Dezinstalare](#dezinstalare)
- [Dezvoltare](#dezvoltare)
- [Licență](#licență)

## Ce primești

Un dispozitiv pentru fiecare loc de consum (*cont contract*) din contul tău, cu:

| Entitate | Exemplu | Detalii |
|---|---|---|
| Sumă de plată | `0.00 RON` | Facturile neachitate și achitate parțial, adunate. Atributul `unpaid_invoices` le listează; `pay_url` este locul unde le plătești. |
| Număr facturi neachitate | `0` | |
| Următoarea scadență | `2026-12-01` | Cea mai apropiată scadență a unei facturi neachitate; necunoscut când totul e plătit. |
| Ultima factură | `186.96 RON` | Atribute: număr, dată emitere și scadență, achitat, stare. |
| Ultima factură emisă / scadentă | `2026-11-16` / `2026-12-01` | |
| Facturi neachitate | pornit / oprit | Pornit cât timp ai ceva de plată. Atributul `pay_url`. |
| Facturi restante | pornit / oprit | Pornit când o factură neachitată a trecut de scadență. Se actualizează la miezul nopții. Atributul `pay_url`. |
| Index contor | `41 m³` | Din PDF-ul celei mai noi facturi. Atribute: indexul anterior, data citirii, perioada, tipul citirii (*Citit*, …), seria contorului. |
| Consum ultima factură | `10 m³` | |
| Început / Sfârșit perioadă autocitire | `2026-11-30` / `2026-12-09` | Din *Autocitire*. |
| Perioadă autocitire deschisă | pornit / oprit | Se actualizează la miezul nopții. |
| Apă oprită | pornit / oprit | Pornit cât timp un anunț spune că apa e oprită la adresă. Vezi [Întreruperi de apă](#întreruperi-de-apă). |
| Calendar | | Întreruperi, scadențe și perioada de autocitire. |

Senzorii contorului au nevoie de factura electronică activată în cont: fără ea, portalul
nu oferă PDF-uri.

O adresă urmărită ([Doar întreruperi](#configurare)) primește un dispozitiv al ei, doar cu
*Apă oprită* și *Calendar*.

**Plata.** `pay_url` este pagina de facturi a portalului,
`https://mycas.casomes.ro/cont/facturi`: o deschizi, te autentifici dacă ți se cere, bifezi
facturile și plătești acolo. Evenimentul din calendar al unei facturi neachitate are același
link. Este doar un link pentru tine: portalul nu are un link de plată pentru fiecare
factură (plata este un formular pe acea pagină), iar integrarea nu îl trimite niciodată.

## Instalare

### HACS (recomandat)

Apasă butonul pentru a deschide acest proiect în HACS pe Home Assistant-ul tău:

[![Deschide instanța Home Assistant și acest depozit în Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=TepesLucian&repository=companiasomesapa&category=integration)

Apoi apasă **Download** și **repornește Home Assistant**.

<details>
<summary>Fără buton</summary>

1. În HACS: ⋮ → **Custom repositories**, adaugă
   `https://github.com/TepesLucian/companiasomesapa` ca **Integration**.
2. Descarcă **Compania de Apă Someș (myCAS)** și repornește Home Assistant.

</details>

### Manual

Copiază `custom_components/casomes` în folderul `config/custom_components/` al Home
Assistant și repornește Home Assistant.

### Cerințe

- Home Assistant 2026.2 sau mai nou.
- Pentru un cont: **emailul și parola** myCAS. Dacă intri pe myCAS cu Google, setează mai
  întâi o parolă pe portal (*Recuperare parolă*).
- Pachetul Python `pypdf` (pentru PDF-urile facturilor) este instalat automat de Home
  Assistant.

## Configurare

După instalare și repornire, apasă:

[![Deschide instanța Home Assistant și începe configurarea unei integrări noi.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=casomes)

sau mergi la **Setări → Dispozitive și servicii → Adaugă integrare → Compania de Apă
Someș**. Apoi alege:

- **Cont myCAS**: emailul și parola myCAS. Integrarea se autentifică o dată ca să le
  verifice, apoi afișează facturile, contorul și întreruperile pentru fiecare loc de
  consum din cont.
- **Doar întreruperi (fără cont)**: o localitate și, opțional, o stradă, de ex.
  `Cluj-Napoca` și `Strada Observatorului`. Nu se trimite nimic către myCAS. Adaug-o din
  nou pentru mai multe adrese (părinți, birou, …). Lasă strada goală pentru orice
  întrerupere din localitate.

## Opțiuni

La un cont, **Configurare**:

- **Citește portalul la fiecare** (implicit 12 ore, 1–48). Facturile vin o dată pe lună,
  deci citirea des nu ajută.
- **Întreruperi apă** (implicit pornit): caută adresele contului în anunțurile de
  întrerupere. Oprit: nu se citește nimic de pe `notificari.casomes.ro`.

## Graficul indexului

Indexul de pe fiecare factură este adăugat în statisticile pe termen lung ale Home
Assistant **la data citirii contorului**, inclusiv facturile de dinainte de instalare
(portalul afișează cam un an). Statistica este `casomes:water_<cont contract>`, cu numele
*Apă … contor*; senzorul *Index contor* îi arată id-ul în atributul `statistic_id`.

Indexul în timp și m³ pe lună, cu carduri **Statistics graph**:

```yaml
type: statistics-graph
title: Index contor apă
entities:
  - casomes:water_230000000001
stat_types: [state]
chart_type: line
period: month
days_to_show: 400
```

```yaml
type: statistics-graph
title: Consum apă pe lună
entities:
  - casomes:water_230000000001
stat_types: [change]
chart_type: bar
period: month
days_to_show: 400
```

Poate fi aleasă și la **Setări → Panouri → Energie → Consum de apă**. Consumul apare la
data citirii, așa că vederile pe lună și pe an ale panoului Energie sunt cele utile.

O citire este folosită doar dacă *index nou − index anterior* este egal cu m³ facturați,
deci un PDF citit greșit nu poate pune o valoare greșită în istoric. Un contor înlocuit
este tratat: indexul scade la cel al contorului nou, iar totalul de m³ continuă.

## Întreruperi de apă

Compania de Apă Someș publică anunțurile de întrerupere pe
[notificari.casomes.ro/blogs](https://notificari.casomes.ro/blogs) (lista de pe
casomes.ro → *Anunțuri*). Integrarea caută în ele adresa ta, așa cum e scrisă pe facturi
(localitate și stradă):

- **Avarie**: anunțul dă ziua, străzile și ora estimată de reluare. *Apă oprită* e pornit
  de când apare anunțul până la ora aceea. Compania precizează că avariile sunt anunțate
  adesea *după* ce apa a fost deja oprită, deci așteaptă-te mai degrabă la „e oprită,
  revine până la 22:00” decât la o avertizare din timp.
- **Lucrări programate**: pornit de la ora de început până la ora de sfârșit din anunț.
- **Alte anunțuri** (lipsa apei la sursă, apă după program) nu au un sfârșit: pornit
  pentru toată localitatea cât timp anunțul e afișat.
- Un anunț scos din listă încheie întreruperea.
- O stradă marcată *(partial)*, sau un anunț pentru localitate când urmărești o
  localitate fără stradă, setează `partial: true`: s-ar putea să nu te afecteze.

Atributele senzorului *Apă oprită* listează întreruperile de acum (`outages`) și cele care
urmează (`upcoming`), fiecare cu `title`, `kind` (`failure` = avarie, `planned` = lucrări,
`notice` = anunț), `start`, `end` (estimat), `localities`, `streets`, `partial` și `url`
(PDF-ul anunțului).

Potrivirea se face după text: `Str. Ion Rațiu`, `ION RATIU` și `Strada Ion Ratiu` se
potrivesc, dar `Calea Florești` și `Strada Florești` nu (sunt străzi diferite). Dacă un
anunț pentru strada ta a fost ratat, te rog [deschide un issue][issues] cu linkul
anunțului.

## Cum funcționează

Portalul nu are API: paginile sunt generate pe server, așa cum le vede un browser.
Integrarea se autentifică la fel ca un browser, citește paginile și scoate datele din HTML
și din PDF-uri. Anunțurile de întrerupere sunt o pagină publică, citită fără
autentificare.

### Paginile accesate

Acestea sunt toate cererile pe care integrarea le poate face. Nu există altele.

| | Cerere | Când | Pentru ce |
|---|---|---|---|
| 1 | `GET https://mycas.casomes.ro/` | Înainte de autentificare | Codul de securitate al formularului (`_token`) și un cookie de sesiune. |
| 2 | `POST https://mycas.casomes.ro/login` cu `_token`, `email`, `password` | Când nu există încă o sesiune sau a expirat: cu intervalul implicit de 12 ore, la fiecare verificare | Autentificarea. Singurul formular trimis vreodată. |
| 3 | `GET https://mycas.casomes.ro/cont/facturi` | La fiecare verificare (implicit la 12 ore) | Facturi, sume, scadențe, locurile de consum și adresele lor, linkurile spre PDF-urile facturilor. |
| 4 | `GET https://mycas.casomes.ro/cont/autocitire` | La fiecare verificare | Perioada de autocitire. |
| 5 | `GET https://mycas.casomes.ro/cont/facturi/…/download` | O dată pentru fiecare factură | PDF-ul facturii, pentru indexul de pe ea. Doar linkuri de pe pagina de facturi tocmai citită; prima dată, cel mult 24 pe loc de consum. |
| 6 | `GET https://notificari.casomes.ro/blogs` | La fiecare 30 de minute, o dată pentru toate intrările | Anunțurile de întrerupere. Fără autentificare, fără cookie-uri. |
| 7 | `GET https://notificari.casomes.ro/storage/website/….pdf` | O dată pentru fiecare anunț | Detaliile anunțului: ziua, localitățile, străzile, ora de reluare. Doar linkuri din lista tocmai citită. |

Cererile 1–5 se fac doar pentru un cont myCAS; 6–7 doar cât timp întreruperile sunt
pornite. Toate merg prin HTTPS, cu user agent-ul
`Mozilla/5.0 (compatible; HomeAssistant-casomes)`. Redirecționările nu sunt urmate: o
redirecționare oriunde altundeva decât înapoi la pagina de autentificare este o eroare.

### O verificare, pas cu pas

1. **Sesiunea.** Cookie-urile de sesiune ale portalului (`casomes-session`, `XSRF-TOKEN`)
   sunt păstrate în memorie și refolosite. Portalul încheie o sesiune după **2 ore** fără
   nicio cerere (`Max-Age=7200` la cookie-uri), iar formularul de autentificare nu are
   opțiunea „ține-mă minte”. Așa că, cu intervalul implicit de 12 ore, fiecare verificare
   începe cu autentificarea (1, 2, apoi 3, 4); doar verificările la mai puțin de 2 ore
   distanță (interval de 1 oră) refolosesc sesiunea. Integrarea știe când se încheie
   sesiunea, așa că se autentifică direct, fără să ceară mai întâi o pagină. Dacă
   portalul încheie o sesiune mai devreme și trimite integrarea la pagina de
   autentificare, aceasta se autentifică din nou și mai încearcă o dată.
2. **Facturile.** Tabelul de facturi este citit după numele coloanelor, nu după poziție:
   un tabel reordonat e citit corect, iar o coloană redenumită e semnalată în loc să fie
   citită greșit.
3. **Contorul.** Pentru fiecare factură nouă, PDF-ul ei este descărcat (5) și este citit
   rândul contorului: seria, indexul anterior și cel nou, m³, perioada. Rezultatul este
   salvat, deci fiecare PDF e descărcat o singură dată, apoi adăugat în
   [graficul indexului](#graficul-indexului).
4. **Întreruperile.** Separat, la fiecare 30 de minute, este citită lista de anunțuri (6)
   și PDF-ul fiecărui anunț nou (7). Adresa ta este căutată în Home Assistant: site-ul de
   anunțuri nu o află niciodată.
5. **Între verificări.** *Facturi restante* și *Perioadă autocitire deschisă* sunt
   recalculate imediat după miezul nopții, iar *Apă oprită* pornește și se oprește la
   orele din anunț, fără nicio cerere.

Când ceva nu merge:

- **Portalul nu răspunde**: ultimele facturi cunoscute rămân, iar portalul este încercat
  din nou după 30 de minute. La fel pentru anunțuri.
- **Parola nu mai e acceptată**: citirea se oprește imediat, ca încercările repetate să
  nu blocheze contul, iar Home Assistant îți cere să te autentifici din nou.
- **Un PDF care nu poate fi citit**: factura apare în continuare; motivul este păstrat și
  PDF-ul nu mai e descărcat. Un anunț folosește atunci titlul (ziua și localitatea).

### Ce nu accesează niciodată

Paginile portalului care modifică ceva, sau de care integrarea nu are nevoie, nu sunt
accesate niciodată: plata facturilor, trimiterea indexului (*Autocitire → Trimite*), datele
de contact, setările de factură electronică, editarea contului, sesizările, ieșirea din
cont și celelalte secțiuni (*Notificări*, *Istoric plăți*, *Somații*, *Contracte*,
*Avize*, *Locații*, *Informări clienți*). Pe acestea le faci pe portal.

## Confidențialitate

### Datele de autentificare myCAS: unde sunt păstrate și la ce sunt folosite

- **Păstrate** în intrarea de configurare a contului din Home Assistant, în
  `config/.storage/core.config_entries`, ca datele de autentificare ale oricărei alte
  integrări. Home Assistant păstrează acest fișier necriptat și el face parte din
  backup-urile Home Assistant: oricine poate citi configurația sau backup-urile poate
  citi parola. Folosește o parolă pe care nu o folosești în altă parte.
- **Folosite** doar pentru autentificarea pe portal: emailul și parola sunt trimise în
  formularul de autentificare (cererea 2), prin HTTPS, la
  `https://mycas.casomes.ro/login`, același formular pe care îl folosește browserul tău.
  Nu sunt trimise niciodată în altă parte, nu apar niciodată într-un URL sau header și nu
  sunt trimise niciodată site-ului de anunțuri.
- **Când**: la adăugarea contului (ca să fie verificate), apoi de fiecare dată când
  sesiunea portalului a expirat, adică după 2 ore fără nicio cerere. Cu intervalul
  implicit de 12 ore, asta înseamnă la fiecare verificare, de 2 ori pe zi.
- **Nu apar în jurnal.** Parola nu apare niciodată în jurnal sau în fișierul de
  diagnosticare. Emailul este numele contului în Home Assistant, așa că apare în pagina
  integrărilor și în mesajele din jurnal; fișierul de diagnosticare nu îl conține.
- **Schimbarea parolei**: după ce schimbi parola pe portal, Home Assistant ți-o cere pe
  cea nouă data viitoare când portalul cere integrării să se autentifice. La dezinstalare
  sunt șterse amândouă.

O intrare *Doar întreruperi* nu are date de autentificare: păstrează doar localitatea și
strada introduse.

### Ce se trimite și unde

- **La `mycas.casomes.ro`**: cererile din [Paginile accesate](#paginile-accesate), cu
  cookie-urile de sesiune ale portalului. Datele de autentificare, doar în formularul de
  autentificare.
- **La `notificari.casomes.ro`**: simple cereri GET pentru pagini publice, fără cookie-uri
  și fără nimic despre tine. Potrivirea cu adresa ta se face în Home Assistant.
- **Nicăieri altundeva.** Fără statistici de utilizare, fără telemetrie, fără serverul
  autorului acestui proiect.

Ca la orice site, ambele servere pot vedea adresa ta IP publică și user agent-ul.

### Ce se păstrează și unde

Totul rămâne în Home Assistant-ul tău:

| Ce | Unde | Când e șters |
|---|---|---|
| Emailul și parola (cont), sau localitatea și strada (adresă urmărită) | `.storage/core.config_entries` | Când ștergi intrarea |
| Indexurile din PDF-urile facturilor (index, date, m³, seria contorului, tipul citirii) | `.storage/casomes.<entry id>.bills` | Când ștergi contul |
| Anunțurile de întrerupere (publice: titlu, link, zi, localități, străzi) | `.storage/casomes.outages` | La 60 de zile după ce un anunț se încheie; toate când ștergi ultima intrare |
| Istoricul indexului | Baza de date Home Assistant, statistica `casomes:water_<cont contract>` | Rămâne după dezinstalare; o ștergi din **Instrumente pentru dezvoltatori → Statistici** |
| Cookie-urile de sesiune, paginile și PDF-urile descărcate | Doar în memorie | La repornire |

Strada ta apare în numele dispozitivelor și entităților (de ex.
`binary_sensor.apa_strada_exemplu_nr_1_water_outage`), ca orice altă dată locală din Home
Assistant. **Descarcă diagnosticarea** nu conține emailul, parola, numele, adresa, strada
urmărită, numerele de cont, seria contorului sau linkurile PDF, deci o poți atașa la un
issue.

### Verificat prin teste

[`tests/test_privacy.py`](tests/test_privacy.py) susține această secțiune. Verifică:

- că în cod există doar cererile din tabel și că doar `api.py` face cereri;
- că fiecare cerere făcută la adăugarea unui cont, la schimbarea opțiunilor, la citire,
  la reautentificare și la reîncărcare este una dintre ele, iar singurul POST este
  formularul de autentificare, cu exact `_token`, `email` și `password`;
- că sunt trimise doar cookie-urile portalului, doar portalului; site-ul de anunțuri nu
  primește niciunul;
- că parola nu apare niciodată într-un URL sau header;
- că o intrare *Doar întreruperi* nu contactează niciodată myCAS, iar un cont cu
  întreruperile oprite nu contactează niciodată site-ul de anunțuri;
- că paginile portalului care modifică ceva nu apar nicăieri în cod și că nu este
  folosită altă bibliotecă de rețea;
- că fișierul de diagnosticare nu conține date personale.

## Exemple de automatizări

Notificare când se oprește apa:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.apa_strada_exemplu_nr_1_water_outage
    to: "on"
actions:
  - action: notify.mobile_app_phone
    data:
      title: Apă oprită
      message: >
        {% set o = state_attr(trigger.entity_id, 'outages')[0] %}
        {{ o.title }}. Revine estimat: {{ as_datetime(o.end).strftime('%H:%M') if o.end else '?' }}.
      data:
        url: "{{ state_attr(trigger.entity_id, 'outages')[0].url }}"
```

Memento pentru trimiterea indexului pe portal:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.apa_strada_exemplu_nr_1_meter_reading_window_open
    to: "on"
actions:
  - action: notify.mobile_app_phone
    data:
      title: Apă
      message: >
        Poți trimite indexul până pe
        {{ states('sensor.apa_strada_exemplu_nr_1_meter_reading_window_end') }}.
      data:
        url: https://mycas.casomes.ro/cont/autocitire
```

Factură scadentă în 3 zile:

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
        Factura de apă ({{ states('sensor.apa_strada_exemplu_nr_1_amount_due') }} lei)
        e scadentă în 3 zile.
      data:
        # Atingerea notificării deschide pagina de facturi a portalului, pentru plată.
        url: "{{ state_attr('sensor.apa_strada_exemplu_nr_1_amount_due', 'pay_url') }}"
```

Id-urile entităților din exemple sunt cele create cu Home Assistant în engleză. Le găsești
pe ale tale în pagina dispozitivului.

## Depanare

### Ce vezi când ceva nu merge

| Situație | Ce vezi | Ce faci |
|---|---|---|
| Email sau parolă greșite la adăugarea contului | Formularul spune *„Portalul nu a acceptat emailul și parola”*. | Verifică dacă merg pe <https://mycas.casomes.ro/>. |
| Parola a fost schimbată sau nu mai e acceptată | O notificare îți cere să te autentifici din nou; în jurnal apare un ERROR *„The portal did not accept the email and password…”*. Citirea portalului se oprește, ca să nu se blocheze contul. | Introdu parola nouă în notificare (sau în Setări → Dispozitive și servicii). |
| Portalul nu răspunde sau nu ai internet | Un ERROR în jurnal, de ex. *„…/cont/facturi answered HTTP 503. Showing the last known bills; next try in 30 minutes”*. Valorile rămân. Un INFO *„the portal answers again”* când revine. | Nimic; își revine singur. |
| Prea multe autentificări (HTTP 429) | *„the portal refuses logins for a while after too many attempts”*. | Așteaptă; reîncearcă singur. |
| **O pagină a portalului s-a schimbat** (integrarea nu o poate citi) | O problemă în **Reparații** (Setări → Sistem → Reparații) *„myCAS: o pagină a portalului nu poate fi citită”* cu motivul, de ex. *„the bills table has no 'data scadenta' column (columns: …)”*, și un WARNING în jurnal. Ultimele facturi cunoscute rămân. | [Deschide un issue][issues] cu fișierul de diagnosticare. Problema dispare singură când pagina poate fi citită din nou. |
| Problemă la pornirea Home Assistant | Cardul integrării arată că configurarea a eșuat și va fi reîncercată, cu motivul și *„Next try at HH:MM”*; o pagină schimbată apare și în Reparații. Dacă încercarea eșuată a inclus autentificarea, portalul nu mai e contactat 30 de minute (Home Assistant singur ar reîncerca la fiecare 80 de secunde); dacă portalul nu a putut fi accesat deloc (de ex. rețeaua nu e încă pornită), se reîncearcă în câteva secunde. | Ca mai sus, după motiv. Reîncărcarea nu scurtează așteptarea; repornirea Home Assistant da. |
| PDF-ul unei facturi nu poate fi citit | WARNING *„could not read the meter readings on bill …”*. Factura apare în continuare; contorul arată indexul facturii anterioare; diagnosticarea arată motivul la `unreadable_bills`. | Dacă nici facturile mai noi nu pot fi citite, [deschide un issue][issues]. |
| Pagina *Autocitire* nu poate fi citită | WARNING *„Could not read the meter reading page, skipping it”*. Senzorii perioadei de autocitire arată necunoscut; facturile nu sunt afectate. | Semnalează dacă persistă. |
| **Pagina de anunțuri s-a schimbat** | Problemă în Reparații *„Anunțurile de întrerupere a apei nu pot fi citite”* și un WARNING. Ultimele anunțuri cunoscute rămân. | [Deschide un issue][issues]. |
| Site-ul de anunțuri nu răspunde | Un ERROR *„Error fetching … outage notices data”*. Ultimele anunțuri cunoscute rămân. | Nimic. |
| PDF-ul unui anunț nu poate fi citit | WARNING *„Could not read the outage notice …: Its title is used instead”*. Ziua și localitatea sunt luate din titlu. | Nimic. |
| *Apă oprită* rămâne oprit în timpul unei întreruperi despre care știi | | Verifică anunțul pe <https://notificari.casomes.ro/blogs>. Dacă strada ta e acolo, [deschide un issue][issues] cu linkul lui; diagnosticarea arată anunțurile citite și câte se potrivesc. |

Mesajele din jurnal sunt în engleză, sub `custom_components.casomes`. Jurnalul arată
emailul ca nume al contului; diagnosticarea nu.

### Diagnosticare

Setări → Dispozitive și servicii → Compania de Apă Someș → ⋮ → **Descarcă diagnosticarea**.
Conține starea și eroarea ultimei verificări, facturile (sume, date, stare), indexurile,
facturile care nu au putut fi citite, perioada de autocitire și anunțurile de întrerupere
cu numărul celor care se potrivesc adresei tale. Nu conține emailul, parola, numele,
adresa, strada urmărită, numerele de cont, seria contorului sau linkurile PDF.

### Jurnal detaliat (debug)

```yaml
logger:
  logs:
    custom_components.casomes: debug
```

## Dezinstalare

Setări → Dispozitive și servicii → Compania de Apă Someș → ⋮ la fiecare intrare →
**Șterge**. Astfel sunt șterse datele de autentificare și indexurile și anunțurile salvate
(vezi [Ce se păstrează](#ce-se-păstrează-și-unde)). Istoricul indexului rămâne în baza de
date până îl ștergi din **Instrumente pentru dezvoltatori → Statistici**. Apoi scoate
repository-ul din HACS.

## Dezvoltare

```sh
pip install -r requirements_test.txt
pytest
```

Paginile de test din `tests/fixtures/` sunt copii anonimizate ale paginilor reale ale
portalului; `factura.txt` este textul unei facturi reale, din care testele fac PDF-uri.
`notices.html` și textele `notice_*.txt` sunt anunțuri reale (publice). Pentru o
verificare pe site-urile reale (doar citire):

```sh
CASOMES_EMAIL=... CASOMES_PASSWORD=... pytest tests/test_live.py -v
CASOMES_LIVE=1 pytest tests/test_live.py -v -k notices   # doar anunțurile, fără cont
```

## Licență

[MIT](LICENSE). „Compania de Apă Someș”, „CAS Someș” și „myCAS” sunt denumiri ale
Compania de Apă Someș S.A., folosite aici doar pentru a spune ce serviciu citește
integrarea; nu implică nicio afiliere.

[issues]: https://github.com/TepesLucian/companiasomesapa/issues
