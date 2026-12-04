# India Election Results Portal

A Django + JavaScript site for Indian election results. Everything shown comes
from the database.

| Section | Address | Covers |
| --- | --- | --- |
| Parliament | `/parliament/india/` | Lok Sabha 2024, for India or one state |
| State assembly | `/assembly/` | The latest general election in each of 31 states and union territories |
| Local body | `/local-body/` | Kerala 2025; every other state opens a "Coming soon" page |

### Choosing what the home page shows

In the admin, open **Elections** under the *Elections* section and tick **Under way** for each
election being counted. The home page picks its layout from what is ticked:

| Under way | Home page |
| --- | --- |
| Parliament, with or without assemblies and bye-elections | Large parliament box, then one box per state |
| Assemblies, with or without bye-elections | One card per state, with tabs for bye-elections |
| Bye-elections only | One box per seat |
| Local bodies only | Totals and one card per type of local body |
| Nothing | A message, with links to past results |

To start a new election, add it there. Its seats are copied from the previous election and show
"Counting in progress" until results are entered. To enter them, open a seat under **Constituencies** and type
each candidate's votes per round, such as `3209,3350`; totals and the leader are worked out. For bye-elections, choose the seats on the same form.

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows  (source .venv/bin/activate on Linux/macOS)
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser   # for /admin/
```

### Load the data

Load the bundled snapshots, which work offline:

```bash
python -X utf8 manage.py loaddata elections/fixtures/elections.json.gz    # parliament and assemblies
python -X utf8 manage.py loaddata results/fixtures/kerala_results.json.gz # Kerala local bodies
```

To import parliament and assembly results from their source instead (about 45 MB to download):

```bash
python -X utf8 manage.py import_elections
```

The Kerala snapshot holds all 14 districts, 1,199 local bodies, 23,573 wards and
75,627 candidates. `-X utf8` is needed on Windows, where Python's default
encoding cannot handle the Malayalam names. To refresh the snapshot after an
import, run `python -X utf8 manage.py dumpdata results -o results/fixtures/kerala_results.json.gz`.

Or import Kerala live from the SEC TREND site:

```bash
python manage.py import_kerala_trend                  # districts, local bodies, wards (~1.3k requests)
python manage.py import_kerala_trend --candidates-only  # full candidate lists (~23.5k requests)
```

Useful options: `--district D01001` (repeatable) to import one district,
`--candidates` to do both passes in one run, `--force` with `--candidates-only`
to refetch wards that already have candidates, and `--workers` / `--delay` to
control the request rate. Rerunning is safe: records are updated in place, so
the command can be scheduled (for example every few minutes on counting day)
to keep the site current.

### Run

```bash
python manage.py runserver
```

Open http://127.0.0.1:8000/. The admin is at http://127.0.0.1:8000/admin/.

Settings read from the environment: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG` (`0` in production),
`DJANGO_ALLOWED_HOSTS` (comma separated), `DJANGO_DB_PATH` (SQLite file) and `KERALA_TREND_BASE`.

### Tests

```bash
python manage.py test
```

## Parliament and assembly

Each election has a party-wise page with an interactive constituency map, seat and
vote charts, a searchable list of all constituencies, and candidate and vote pages
for every constituency. Hover over the map for the result, click to open a
constituency, drag to move, and use the buttons or Ctrl + scroll to zoom.

| Part | Location |
| --- | --- |
| Models and admin | `elections/models.py`, `elections/admin.py` |
| Which election and area a page covers | `elections/scope.py` |
| Pages | `elections/views.py`, `templates/elections/`, `static/elections/` |
| Importer | `elections/importer.py` |
| Party names and colours, and unopposed seats missing from the source | `elections/data/` |
| Map builder | `elections/maps.py`, `elections/management/commands/build_maps.py` |

To enter results by hand, edit a constituency in the admin. Untick **declared**
while votes are being counted: the party is then shown as leading and the seat is
hatched on the map. Importing an election again replaces edits made to it.

### Sources

- **Results:** [india-lok-sabha-results](https://github.com/sameerumralkar/india-lok-sabha-results),
  built from the Election Commission of India's statistical reports. It has final
  votes only.
- **Round-wise votes:** for the October 2026 assembly bye-elections, the Election Commission's
  results site. For other seats they are worked out from the booth-wise results (Form 20) on the
  state Chief Electoral Officers' sites, taking 14 booths a round. For parliament, round 1 is the
  first assembly segment's first 14 booths, round 2 the second segment's, and so on. A seat has them only if its booths add up to every candidate's EVM votes. Many
  states publish Form 20 only as scans, which are not included. Importing an election again
  removes its rounds; reload the fixture to get them back.
- **Assembly boundaries:** [DataMeet](https://github.com/datameet/maps), CC BY 2.5 India.
- **Assam and J&K assembly boundaries**, which were redrawn later: Wikimedia Commons maps of
  [Assam](https://commons.wikimedia.org/wiki/File:Wahlkreise_zur_Vidhan_Sabha_von_Assam_(2023-).svg) and
  [J&K](https://commons.wikimedia.org/wiki/File:Wahlkreise_zur_Vidhan_Sabha_von_Jammu_%26_Kashmir_(2022).svg)
  by Furfur, CC BY-SA 4.0. The two maps built from them carry the same licence.
- **Parliament boundaries:** [2024 constituencies](https://gist.github.com/planemad/1e2b63f6b9806970db749f19980ffd25)
  from the NIC map server. No licence is stated, so check before publishing the site.

### Map gaps

- Two small patches in Assam are grey, because the source map does not number them.
- The file does not separate the seats inside Ahmedabad, Surat and Indore. They are
  listed under the map instead.
- Sikkim's Sangha seat has no territory, so it is also listed under the map.

To rebuild the maps from downloaded boundary files:

```bash
python manage.py build_maps --assembly assembly.geojson --parliament parliament.geojson \
    --assam assam.svg --jammu-kashmir jk.svg
```

## Kerala local bodies

This section shows Kerala local body election results
(source: [trend.sec.kerala.gov.in](https://trend.sec.kerala.gov.in/)) in the
layout of the [Tripura SEC results portal](https://sec-results.tripura.gov.in/sec):
a crimson header with an auto-refresh countdown, a front-wise doughnut chart and
seat cards, and drill-down tables from district to local body to ward to candidate.

Its pages load their data from a JSON API.

- **Home dashboard**: front-wise seats (UDF / LDF / NDA / Others) as a doughnut
  and cards, wards declared, uncontested seats, local bodies each front controls,
  and tabs for **District wise**, **Local Body wise** and **Party wise** results.
- **Local body type filter** on every summary view: Grama Panchayat, Block
  Panchayat, District Panchayat, Municipality and Corporation.
- **Drill-down**: district → local bodies (seats per front and leading front
  against the majority mark) → wards (status filter) → candidate cards (votes,
  vote share, margin, won / lost / leading).
- **Front pages**: wards won and leading, filtered by district, local body or a
  text search, with pagination.
- **Uncontested seats** and a **search** across local bodies, wards and
  candidates (English or Malayalam).
- **Auto refresh** every `refresh_seconds` (default 120, set in the admin).
- **Django admin** for editing any result by hand. Editing a ward's candidates
  recomputes its winner, runner-up and margin.

### How it is built

| Part | Location |
| --- | --- |
| Models (Election, Front, Party, District, LocalBody, Ward, Candidate) | `results/models.py` |
| TREND client and importer | `results/kerala_trend.py`, `results/management/commands/import_kerala_trend.py` |
| JSON API | `results/api.py`, routes in `results/urls.py` |
| Single page app (vanilla JS, hash routes) | `templates/results/index.html`, `static/results/js/app.js`, `static/results/css/app.css` |

#### API

All endpoints are under `/local-body/kerala`, are `GET` and accept `type=G|B|D|M|C` to limit results to one
local body type where it makes sense.

| Endpoint | Returns |
| --- | --- |
| `/api/summary/` | election info, totals, front tallies, local body control, district rows |
| `/api/local-bodies/?district=` | local body rows with seats per front and the leader |
| `/api/districts/<code>/` | one district with its local bodies |
| `/api/local-bodies/<code>/` | one local body with its wards |
| `/api/wards/<code>/` | one ward with its candidates |
| `/api/fronts/<code>/?status=declared\|counting&district=&local_body=&q=&page=` | wards won or leading by a front |
| `/api/parties/` | wards won, leading and contested per party |
| `/api/uncontested/?district=` | uncontested wards |
| `/api/search/?q=` | local bodies and wards matching a name or candidate |

Responses are cached for 10 seconds.

#### Notes

- A front "controls" a local body when it holds at least the majority mark.
  Otherwise the table shows the single largest front with an asterisk, or a tie.
- A ward is counted as uncontested when only one candidate stood.
- Parties without a known front are assigned the front of the wards they won
  (when at least 90% agree). Correct any of them under **Parties** in the admin.
- The source publishes candidate names only in Malayalam. The importer writes them
  in English letters (`results/transliterate.py`), so spellings are approximate and
  may differ from a candidate's own. The original is kept in `name_ml`, and search
  accepts either script. Add preferred spellings to `NAMES` in that file.
