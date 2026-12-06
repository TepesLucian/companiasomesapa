<p align="center">
  <img src="https://raw.githubusercontent.com/TepesLucian/companiasomesapa/main/custom_components/casomes/brand/icon@2x.png" alt="Compania de Apă Someș (myCAS) icon" width="160">
</p>

<h1 align="center">Compania de Apă Someș (myCAS) for Home Assistant</h1>

<p align="center">
  <b>English</b> | <a href="README.ro.md">Română</a> | <a href="README.hu.md">Magyar</a>
</p>

<p align="center">
  Shows your water bills from <a href="https://mycas.casomes.ro/">myCAS</a>, the customer portal of Compania de Apă Someș (Cluj, Sălaj), in Home Assistant: what you owe, when it's due, your water meter index with its history, when the meter reading window is open, and <b>water outages at your address</b>, all on a calendar.
</p>

<p align="center">
  No myCAS account? It can also just watch an address for water outages.
</p>

<p align="center">
  <a href="https://github.com/hacs/integration"><img src="https://img.shields.io/badge/HACS-Custom-41BDF5.svg" alt="HACS Custom"></a>
  <a href="https://github.com/TepesLucian/companiasomesapa/actions/workflows/validate.yml"><img src="https://github.com/TepesLucian/companiasomesapa/actions/workflows/validate.yml/badge.svg" alt="Validate"></a>
  <a href="https://github.com/TepesLucian/companiasomesapa/releases"><img src="https://img.shields.io/github/v/release/TepesLucian/companiasomesapa" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/TepesLucian/companiasomesapa" alt="License: MIT"></a>
</p>

> [!IMPORTANT]
> **Community-made.** This integration is not affiliated with, endorsed, sponsored or
> supported by Compania de Apă Someș S.A. For problems with the integration,
> [open an issue][issues] here; don't contact Compania de Apă Someș about it. For your
> bills, payments and meter readings, the [myCAS portal](https://mycas.casomes.ro/) and
> Compania de Apă Someș are the reference: if a value here differs from the portal, the
> portal is right.

> 🤖 **Built with AI.** This project was written with [Claude](https://claude.ai) (Anthropic),
> under human direction. It is tested with an automated test suite and against the live
> mycas.casomes.ro portal and notificari.casomes.ro site. If you'd rather not use
> AI-assisted software, this integration isn't for you.

> [!NOTE]
> **Read only.** The integration never pays, sends a meter index or changes anything on
> your account. Your myCAS email and password stay in your Home Assistant and are sent
> only to the portal's own login form, `https://mycas.casomes.ro/login`. See
> [Privacy](#privacy) and [How it works](#how-it-works).

## Contents

- [What you get](#what-you-get)
- [Installation](#installation)
- [Setup](#setup)
- [Options](#options)
- [Meter index graph](#meter-index-graph)
- [Water outages](#water-outages)
- [How it works](#how-it-works)
- [Privacy](#privacy)
- [Automation examples](#automation-examples)
- [Troubleshooting](#troubleshooting)
- [Removing the integration](#removing-the-integration)
- [Development](#development)
- [License](#license)

## What you get

One device per location (*cont contract*) on your account, with:

| Entity | Example | Notes |
|---|---|---|
| Amount due | `0.00 RON` | Unpaid and part-paid bills added up. Attribute `unpaid_invoices` lists them; `pay_url` is where to pay them. |
| Number of unpaid bills | `0` | |
| Next due date | `2026-12-01` | Earliest due date among unpaid bills; unknown when all are paid. |
| Latest bill | `186.96 RON` | Attributes: number, issue and due date, paid, status. |
| Latest bill issued / due | `2026-11-16` / `2026-12-01` | |
| Unpaid bills | on / off | On while anything is owed. Attribute `pay_url`. |
| Overdue bills | on / off | On when an unpaid bill is past its due date. Updates at midnight. Attribute `pay_url`. |
| Meter index | `41 m³` | From the newest bill's PDF. Attributes: previous index, reading date, period, reading type (*Citit*, …), meter serial. |
| Consumption on latest bill | `10 m³` | |
| Meter reading window start / end | `2026-11-30` / `2026-12-09` | From *Autocitire*. |
| Meter reading window open | on / off | Updates at midnight. |
| Water outage | on / off | On while a notice says the water is off at this address. See [Water outages](#water-outages). |
| Calendar | | Outages, bill due dates and the meter reading window. |

The meter sensors need electronic bills (*factura electronică*) turned on in your account:
without it the portal offers no PDFs.

A watched address ([Outages only](#setup)) gets its own device with just *Water outage*
and *Calendar*.

**Paying.** `pay_url` is the portal's bills page, `https://mycas.casomes.ro/cont/facturi`:
open it, log in if asked, tick the bills and pay there. The calendar's event for an unpaid
bill has the same link. It's only a link for you: the portal has no payment link per bill
(payment is a form on that page), and the integration never submits it.

## Installation

### HACS (recommended)

Click the button to open this repository in HACS on your Home Assistant:

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=TepesLucian&repository=companiasomesapa&category=integration)

Then click **Download** and **restart Home Assistant**.

<details>
<summary>Without the button</summary>

1. In HACS, open ⋮ → **Custom repositories**, add
   `https://github.com/TepesLucian/companiasomesapa` as an **Integration**.
2. Download **Compania de Apă Someș (myCAS)** and restart Home Assistant.

</details>

### Manual

Copy `custom_components/casomes` into your Home Assistant's `config/custom_components/`
folder and restart Home Assistant.

### Requirements

- Home Assistant 2026.2 or newer.
- For an account: a myCAS **email and password**. If you sign in to myCAS with Google, first
  set a password on the portal (*Recuperare parolă*).
- The Python package `pypdf` (to read the bill PDFs) is installed by Home Assistant
  automatically.

## Setup

After installing and restarting, click:

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=casomes)

or go to **Settings → Devices & services → Add integration → Compania de Apă Someș**. Then
pick:

- **myCAS account**: your myCAS email and password. The integration logs in once to check
  them, then shows the bills, meter and outages for every location on the account.
- **Outages only (no account)**: a locality and, optionally, a street, e.g. `Cluj-Napoca`
  and `Strada Observatorului`. Nothing is sent to myCAS. Add it again for more addresses
  (parents, office, …). Leave the street empty to hear about any outage in the locality.

## Options

On an account, **Configure**:

- **Read the portal every** (default 12 hours, 1–48). Bills come once a month, so reading
  often doesn't help.
- **Water outages** (default on): look for the account's addresses in the outage notices.
  Off: nothing is read from `notificari.casomes.ro`.

## Meter index graph

Each bill's reading is added to Home Assistant's long-term statistics **at the date the
meter was read**, including the bills from before you installed the integration (the
portal lists about a year). The statistic is `casomes:water_<cont contract>`, named
*Apă … contor*; the *Meter index* sensor shows its id in the `statistic_id` attribute.

Index over time, and m³ per month, with **Statistics graph** cards:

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

It can also be picked under **Settings → Dashboards → Energy → Water consumption**. The
consumption then shows on the reading date, so the Energy dashboard's month and year views
are the meaningful ones.

A reading is only used when *new index − previous index* equals the m³ billed, so a
misread PDF can't put a wrong value in the history. A replaced meter is handled: the index
drops to the new meter's, and the m³ total carries on.

## Water outages

Compania de Apă Someș publishes outage notices at
[notificari.casomes.ro/blogs](https://notificari.casomes.ro/blogs) (the list on
casomes.ro → *Anunțuri*). The integration looks for your address in them, as written on
your bills (locality and street):

- **Pipe failure (avarie)**: the notice gives the day, the streets and an estimated restore
  time. *Water outage* is on from when the notice appears until that time. The company
  says these are often published *after* the water is already off, so expect "it's off,
  back by 22:00" more than an early warning.
- **Planned works**: on from the start to the end time given.
- **Other notices** (no water at the source, water on a schedule) don't give an end:
  on for the whole locality while the notice is listed.
- A notice taken off the list ends the outage.
- A street marked *(partial)*, or a notice for your locality when you watch a locality
  without a street, sets `partial: true`: it may not reach you.

*Water outage*'s attributes list the outages now (`outages`) and coming up (`upcoming`),
each with `title`, `kind` (`failure`, `planned`, `notice`), `start`, `end` (estimated),
`localities`, `streets`, `partial` and `url` (the notice's PDF).

Matching is by text: `Str. Ion Rațiu`, `ION RATIU` and `Strada Ion Ratiu` all match, but
`Calea Florești` and `Strada Florești` don't (they are different streets). If a notice for
your street was missed, please [open an issue][issues] with the notice's link.

## How it works

The portal has no API: pages are made on the server, the way a browser sees them. The
integration logs in like a browser, reads the pages and takes the data out of the HTML
and PDFs. The outage notices are a public page, read without logging in.

### The pages it calls

These are all the requests the integration can make. There are no others.

| | Request | When | What for |
|---|---|---|---|
| 1 | `GET https://mycas.casomes.ro/` | Before logging in | The login form's security token (`_token`) and a session cookie. |
| 2 | `POST https://mycas.casomes.ro/login` with `_token`, `email`, `password` | When there is no session yet or it expired: with the default 12-hour interval, at every check | Logging in. The only form ever submitted. |
| 3 | `GET https://mycas.casomes.ro/cont/facturi` | Every check (12 hours by default) | Bills, amounts, due dates, locations and their addresses, links to the bill PDFs. |
| 4 | `GET https://mycas.casomes.ro/cont/autocitire` | Every check | The meter reading window. |
| 5 | `GET https://mycas.casomes.ro/cont/facturi/…/download` | Once per bill | The bill PDF, for the meter reading on it. Only links on the bills page just read; up to 24 per location the first time. |
| 6 | `GET https://notificari.casomes.ro/blogs` | Every 30 minutes, once for all entries | The outage notices. No login, no cookies. |
| 7 | `GET https://notificari.casomes.ro/storage/website/….pdf` | Once per notice | The notice's details: day, localities, streets, restore time. Only links on the list just read. |

Requests 1–5 are made only for a myCAS account; 6–7 only while outages are on. All go
over HTTPS, with the user agent `Mozilla/5.0 (compatible; HomeAssistant-casomes)`.
Redirects are not followed: a redirect anywhere but back to the login page is an error.

### One check, step by step

1. **Session.** The portal's session cookies (`casomes-session`, `XSRF-TOKEN`) are kept
   in memory and reused. The portal ends a session after **2 hours** without a request
   (the cookies' `Max-Age=7200`), and its login form has no "remember me". So with the
   default 12-hour interval every check logs in first (1, 2, then 3, 4); only checks less
   than 2 hours apart (an interval of 1 hour) reuse the session. The integration keeps
   track of when the session ends, so it logs in straight away instead of asking for a
   page first. If the portal ends a session early and sends the integration to the login
   page, it logs in again and retries once.
2. **Bills.** The bills table is read by its column names, not positions, so a reordered
   table still reads correctly, and a renamed column is reported instead of being misread.
3. **Meter.** For each bill not seen before, its PDF is downloaded (5) and the meter line
   read: serial, previous and new index, m³, period. The result is saved, so each PDF is
   downloaded once, then added to the [meter index graph](#meter-index-graph).
4. **Outages.** Separately, every 30 minutes, the notices list is read (6) and each new
   notice's PDF (7). Your address is matched in Home Assistant: the notices site never
   learns it.
5. **Between checks.** *Overdue bills* and *Meter reading window open* are worked out
   again just after midnight, and *Water outage* turns on and off at the times the notice
   gives, without any request.

When something goes wrong:

- **Portal unreachable**: the last known bills stay and the portal is tried again after
  30 minutes. Same for the notices.
- **Password rejected**: polling stops at once, so repeated attempts can't get the
  account locked, and Home Assistant asks you to log in again.
- **A PDF that can't be read**: the bill still shows; the reason is kept and that PDF
  isn't downloaded again. A notice falls back to its title (day and locality).

### What it never calls

The portal's pages that change something, or that the integration doesn't need, are never
requested: paying a bill, sending a meter index (*Autocitire → Trimite*), contact details,
e-invoice settings, account editing, complaints (*Sesizări*), logging out, and the other
tabs (*Notificări*, *Istoric plăți*, *Somații*, *Contracte*, *Avize*, *Locații*,
*Informări clienți*). Do those on the portal.

## Privacy

### Your myCAS login: where it's stored and what it's used for

- **Stored** in Home Assistant's configuration entry for the account, in
  `config/.storage/core.config_entries`, like the login of any other integration. Home
  Assistant keeps that file unencrypted, and it is part of your Home Assistant backups:
  anyone who can read your configuration or backups can read the password. Use a password
  you don't use anywhere else.
- **Used** only to log in to the portal: the email and password are sent in the login
  form (request 2), over HTTPS, to `https://mycas.casomes.ro/login`, the same form your
  browser uses. They are never sent anywhere else, never put in a URL or header, and
  never sent to the notices site.
- **When**: when you add the account (to check the login), then whenever the portal's
  session has expired, which happens after 2 hours without a request. With the default
  12-hour interval that is once per check, twice a day.
- **Not logged.** The password never appears in logs or diagnostics. The email is the
  account's name in Home Assistant, so it does appear in the integrations page and in log
  messages; diagnostics leave it out.
- **Changing it**: after you change the password on the portal, Home Assistant asks for
  the new one the next time the portal asks the integration to log in. Removing the
  integration deletes both.

An *Outages only* entry has no login: it stores just the locality and street you typed.

### What is sent, and where

- **To `mycas.casomes.ro`**: the requests in [The pages it calls](#the-pages-it-calls),
  with the portal's own session cookies. Your login, only in the login form.
- **To `notificari.casomes.ro`**: plain GETs of public pages, without cookies and without
  anything about you. The matching with your address happens in Home Assistant.
- **Nowhere else.** No analytics, no telemetry, no server of this project's author.

As with any website, both servers can see your public IP address and the user agent.

### What is stored, and where

Everything stays inside your own Home Assistant:

| What | Where | Deleted |
|---|---|---|
| Email and password (account), or locality and street (watched address) | `.storage/core.config_entries` | When you remove the entry |
| Meter readings from the bill PDFs (index, dates, m³, meter serial, reading type) | `.storage/casomes.<entry id>.bills` | When you remove the account |
| Outage notices (public: title, link, day, localities, streets) | `.storage/casomes.outages` | 60 days after a notice ends; all when the last entry is removed |
| Meter index history | Home Assistant's database, statistic `casomes:water_<cont contract>` | Kept after removal; delete it under **Developer tools → Statistics** |
| Session cookies, the pages and PDFs as downloaded | Memory only | On restart |

Your street appears in the device and entity names (e.g.
`binary_sensor.apa_strada_exemplu_nr_1_water_outage`), like any local Home Assistant
data. **Download diagnostics** leaves out your email, password, name, address, watched
street, account numbers, meter serial and PDF links, so it's safe to attach to an issue.

### Checked by tests

[`tests/test_privacy.py`](tests/test_privacy.py) backs this section. It checks that:

- the code contains only the requests in the table, and only `api.py` makes requests;
- every request made while adding an account, changing options, polling, logging in
  again and reloading is one of them, and the only POST is the login form with exactly
  `_token`, `email` and `password`;
- only the portal's own cookies are sent, only to the portal; the notices site gets none;
- the password is never in a URL or header;
- an *Outages only* entry never contacts myCAS, and an account with outages off never
  contacts the notices site;
- the portal's pages that change something are not referenced anywhere in the code, and
  no other network library is used;
- diagnostics contain no personal data.

## Automation examples

Notification when the water goes off:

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
        {{ o.title }}. Estimated back: {{ as_datetime(o.end).strftime('%H:%M') if o.end else '?' }}.
      data:
        url: "{{ state_attr(trigger.entity_id, 'outages')[0].url }}"
```

Reminder to send the meter index on the portal:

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

Bill due in 3 days:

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
        # Tapping the notification opens the portal's bills page, to pay.
        url: "{{ state_attr('sensor.apa_strada_exemplu_nr_1_amount_due', 'pay_url') }}"
```

## Troubleshooting

### What you'll see when something goes wrong

| Situation | What you see | What to do |
|---|---|---|
| Wrong email or password when adding the account | The form says *"The portal did not accept this email and password"*. | Check that they work at <https://mycas.casomes.ro/>. |
| Password changed or no longer accepted | A notification asks you to log in again; the log has an ERROR *"The portal did not accept the email and password…"*. Reading the portal stops, so the account can't get locked. | Enter the new password in the notification (or Settings → Devices & services). |
| Portal down, or no internet | One ERROR in the log, e.g. *"…/cont/facturi answered HTTP 503. Showing the last known bills; next try in 30 minutes"*. The values stay. An INFO *"the portal answers again"* when it's back. | Nothing; it recovers by itself. |
| Too many logins (HTTP 429) | *"the portal refuses logins for a while after too many attempts"*. | Wait; it tries again by itself. |
| **A portal page changed** (the integration can't read it) | A **Repairs** issue (Settings → System → Repairs) *"myCAS: a portal page can't be read"* with the reason, e.g. *"the bills table has no 'data scadenta' column (columns: …)"*, and one WARNING in the log. The last known bills stay. | [Open an issue][issues] with the diagnostics. The repair goes away by itself once the page reads again. |
| Problem while Home Assistant starts | The integration's card shows that setup failed and will be retried, with the reason and *"Next try at HH:MM"*; a changed page also gets the Repairs issue. If the failed try had logged in, the portal is left alone for 30 minutes (Home Assistant on its own would retry every 80 seconds); if the portal couldn't be reached at all (e.g. the network isn't up yet), it's retried within seconds. | As above, depending on the reason. Reloading doesn't skip the wait; restarting Home Assistant does. |
| A bill's PDF can't be read | WARNING *"could not read the meter readings on bill …"*. The bill still shows; the meter shows the previous bill's reading; the diagnostics list the reason under `unreadable_bills`. | If newer bills can't be read either, [open an issue][issues]. |
| The *Autocitire* page can't be read | WARNING *"Could not read the meter reading page, skipping it"*. The reading window sensors show unknown; the bills are unaffected. | Report it if it lasts. |
| **The outage notices page changed** | Repairs issue *"Water outage notices can't be read"* and one WARNING. The last known notices stay. | [Open an issue][issues]. |
| Notices site down | One ERROR *"Error fetching … outage notices data"*. The last known notices stay. | Nothing. |
| A notice's PDF can't be read | WARNING *"Could not read the outage notice …: Its title is used instead"*. The day and locality still come from the title. | Nothing. |
| *Water outage* stays off during an outage you know of | | Check the notice at <https://notificari.casomes.ro/blogs>. If your street is there, [open an issue][issues] with its link; the diagnostics list the notices read and how many match. |

Messages are in English in the log, under `custom_components.casomes`. The log shows your
email as the account's name; the diagnostics don't.

### Diagnostics

Settings → Devices & services → Compania de Apă Someș → ⋮ → **Download diagnostics**. It
contains the last check's status and error, the bills (amounts, dates, status), the meter
readings, unreadable bills, the reading window and the outage notices with how many match
your address. It leaves out your email, password, name, address, watched street, account
numbers, meter serial and PDF links.

### Debug logging

```yaml
logger:
  logs:
    custom_components.casomes: debug
```

## Removing the integration

Settings → Devices & services → Compania de Apă Someș → ⋮ on each entry → **Delete**. This
deletes the login and the saved readings and notices (see
[What is stored](#what-is-stored-and-where)). The meter index history stays in the
database until you delete it under **Developer tools → Statistics**. Then remove the
repository from HACS.

## Development

```sh
pip install -r requirements_test.txt
pytest
```

The test pages in `tests/fixtures/` are anonymized copies of real portal pages;
`factura.txt` is the text of a real bill PDF, and the tests build PDFs from it.
`notices.html` and the `notice_*.txt` texts are real (public) outage notices. To check
against the real sites (read only):

```sh
CASOMES_EMAIL=... CASOMES_PASSWORD=... pytest tests/test_live.py -v
CASOMES_LIVE=1 pytest tests/test_live.py -v -k notices   # outage notices only, no account
```

## License

[MIT](LICENSE). "Compania de Apă Someș", "CAS Someș" and "myCAS" are names of Compania de
Apă Someș S.A., used here only to say which service the integration reads; no
affiliation is implied.

[issues]: https://github.com/TepesLucian/companiasomesapa/issues
