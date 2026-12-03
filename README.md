# Kerala Local Body Election Results Portal

A Django + JavaScript site that shows Kerala local body election results
(source: [trend.sec.kerala.gov.in](https://trend.sec.kerala.gov.in/)) in the
layout of the [Tripura SEC results portal](https://sec-results.tripura.gov.in/sec):
a crimson header with an auto-refresh countdown, a front-wise doughnut chart and
seat cards, and drill-down tables from district to local body to ward to candidate.

All results are stored in the database and served from a JSON API. Nothing is
hardcoded in the frontend.

## Features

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

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows  (source .venv/bin/activate on Linux/macOS)
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser   # for /admin/
```

### Load the data

Either load the bundled snapshot (fast, works offline):

```bash
python -X utf8 manage.py loaddata results/fixtures/kerala_results.json.gz
```

The snapshot holds all 14 districts, 1,199 local bodies, 23,573 wards and
75,627 candidates. `-X utf8` is needed on Windows, where Python's default
encoding cannot handle the Malayalam names. To refresh the snapshot after an
import, run `python -X utf8 manage.py dumpdata results -o results/fixtures/kerala_results.json.gz`.

or import live from the SEC TREND site:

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
python manage.py test results
```

## How it is built

| Part | Location |
| --- | --- |
| Models (Election, Front, Party, District, LocalBody, Ward, Candidate) | `results/models.py` |
| TREND client and importer | `results/kerala_trend.py`, `results/management/commands/import_kerala_trend.py` |
| JSON API | `results/api.py`, routes in `results/urls.py` |
| Single page app (vanilla JS, hash routes) | `templates/results/index.html`, `static/results/js/app.js`, `static/results/css/app.css` |

### API

All endpoints are `GET` and accept `type=G|B|D|M|C` to limit results to one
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

### Notes

- A front "controls" a local body when it holds at least the majority mark.
  Otherwise the table shows the single largest front with an asterisk, or a tie.
- A ward is counted as uncontested when only one candidate stood.
- Parties without a known front are assigned the front of the wards they won
  (when at least 90% agree). Correct any of them under **Parties** in the admin.
- The source publishes candidate names only in Malayalam. The importer writes them
  in English letters (`results/transliterate.py`), so spellings are approximate and
  may differ from a candidate's own. The original is kept in `name_ml`, and search
  accepts either script. Add preferred spellings to `NAMES` in that file.
