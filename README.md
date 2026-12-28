# NEXORA INTELLIGENCE

Live city intelligence for Bengaluru, Chennai, Salem, Mumbai, Delhi and Hyderabad.
Every value shows its source, its age, and whether it was measured or modelled.

**[Watch the demo, under 3 minutes](https://github.com/Guru-4747/nexora-intelligence/raw/demo/nexora-demo.mp4)** (no sound, with captions)

**[Open the live app](https://nexora-intelligence-yxkxcgwmnxc2ru2aervwzv.streamlit.app)**
(it sleeps after about 12 hours without visitors; press the button to wake it)

**Status**

| Phase | State |
| --- | --- |
| 0. Set up | Done |
| 1. Live data pipeline | Built and collecting. 48-hour check in progress |
| 2. Live dashboard | Done and online |
| 3. First ML model, and search for a place | Done |
| 4. Air quality: AQI and PM2.5 forecast | Done |
| 5. Flood susceptibility map | Done |
| 6. Scenario Lab | Done |
| 7. Roads and live traffic | Done. Live speeds show only on your own computer |
| 8. Assistant and reports | Done. The optional Gemini helper is untried with a real key |
| 9. Test, polish, launch | Done, apart from the 48-hour check and a person following this README |

Every step is in the [build plan](docs/PLAN.md).

## What the app shows

- **One dark dashboard:** cards with 24-hour trend lines, a notices list built from the app's own data, and maps in 2D, 3D or satellite view
- **Cities:** all six on one map and side by side, with how much data each one received
- **City Overview:** weather and air-quality cards that refresh every minute, and a station map
- **Find a place:** search an area or landmark to see everything known about that spot: weather now and for 24 hours, the nearest air-quality stations, AQI, PM2.5 forecast, the airport ML forecast and the flood score, with distances
- **Air quality:** India's AQI from 24-hour averages, PM2.5 hour by hour, a forecast for every city with stations, and unusual readings
- **Weather:** seven days of measured temperature and up to three days of forecast
- **Flood map:** areas of every city ranked by how easily water could collect, with reasons. Bengaluru's is checked against reported points; the others are experimental
- **Scenario Lab:** type what you want to try, such as "100 mm rain in Bellandur for 6 hours", or use sliders. Two maps, today and your scenario, play it hour by hour side by side, with the places to watch named. Compare the result with today, for the city or one place. Everything is marked Simulated
- **Routes and closures:** pick From and To, with suggestions as you type, to see the quickest way, another way, the areas passed and which are flood-prone. Or type "close Outer Ring Road near Bellandur" to see the way round, the extra time and which journeys are affected, for all six cities. Times use assumed speeds, not live traffic
- **Live speeds (own computer only):** current speed against empty-road speed on ten major roads, from TomTom. Needs a free `TOMTOM_API_KEY` in `.env`. TomTom's free plan is for your own testing and bans storing results, so the public app doesn't show this and nothing is saved
- **Maps:** every map shows streets, shops, hospitals and landmarks from OpenStreetMap, suggests places as you type in its search box, and explains any spot you click
- **Ask NEXORA:** ask in plain words, such as "Will it rain in Chennai tomorrow?" or "What if Bellandur gets 80 mm of rain?". Answers use only the app's own data, show their sources, and say no when there is nothing to go on
- **Data health:** what the hourly collector saved and missed, what each city gets, and every model's test score
- **City report:** a PDF with conditions now, the next 24 hours, a flood map, official advice, helplines, model results and sources
- **ML forecast:** the next 24 hours at each airport, corrected by a model, with its live and long-term accuracy

If a source is down, the app says so and shows the last saved values with their real age.

## The assistant

Fixed rules read the question, `nexora/tools.py` looks up the values, and fixed sentences present them. No AI model
writes an answer, and any answer with a number that is not in the looked-up values is held back.
Advice comes from 7 published documents in our own words (`config/guidance.yaml`).

Our 42 test questions, 10 of which must be refused, all pass. We wrote them and fixed the rules against them, so
expect a lower score on new questions. English only.

**Optional:** put a free [Gemini key](https://aistudio.google.com/apikey) in `.env` as `GEMINI_API_KEY`. It helps only with
questions the rules can't read, and sees only the question. On the free plan Google may keep and read what is typed.

## The ML model

Average miss of the 24-hour temperature forecast on 20,812 hours (19 Jul to 26 Dec 2026)
that the model never saw:

| Method | Average miss |
| --- | --- |
| Raw forecast | 1.31 °C |
| Same hour yesterday | 1.08 °C |
| Simple bias fix | 0.99 °C |
| **Model** | **0.87 °C** |

It was the best method in all six cities. A second model gives the chance of rain. Data, method,
rain scores and limits are in the [model card](models/MODEL_CARD.md).

To train again: run `training-data` in the Actions tab, download the `training-data` branch
into a folder, then `python -m nexora.ml.train FOLDER`.

## The PM2.5 models

One model per city. Average miss at one station, in µg/m³, from mid-September to late December 2026,
which the models never saw. "Simple" is the best of three simple methods:

| City | Stations | Typical reading | Simple, 6 h | Model, 6 h | Simple, 24 h | Model, 24 h |
| --- | --- | --- | --- | --- | --- | --- |
| [Delhi](models/PM25_DELHI.md) | 40 | 98 | 42 | **36** | 49 | **40** |
| [Mumbai](models/PM25_MUMBAI.md) | 32 | 45 | 14.3 | **12.9** | 16.5 | **14.2** |
| [Bengaluru](models/PM25_BENGALURU.md) | 10 | 35 | 11.5 | **10.0** | 14.5 | **12.2** |
| [Hyderabad](models/PM25_HYDERABAD.md) | 10 | 29 | 8.0 | **7.0** | 9.3 | **7.9** |
| [Chennai](models/PM25_CHENNAI.md) | 6 | 36 | 12.0 | **11.6** | 15.6 | **14.3** |
| Salem | 0 | No stations, so no forecast | | | | |

**All five underestimate the worst hours.** In very bad air, a simple method did as well or better in Mumbai,
Bengaluru and Chennai, and 24 hours ahead in Hyderabad. Chennai's 6-hour gain is small enough to be luck. The linked model cards have the details.
To train again: run `air-history` in the Actions tab, download the `air-history` branch into a
folder, then `python -m nexora.ml.train_air FOLDER`.

The AQI needs 16 of the last 24 hours. OpenAQ's feed from Indian government stations had large gaps
from 23 Dec 2026, and the app shows no AQI while that lasts.

## The flood maps

Every city has a map of areas of about 0.7 km², ranked against each other using four equally weighted factors: low compared with nearby land,
little height above a channel, near a mapped drain, and a large area draining through. It is a
susceptibility estimate, not a flood forecast.

| City | Areas | Status |
| --- | --- | --- |
| Bengaluru | 942 | **Checked**: clearly better than chance on 191 listed points |
| Chennai | 557 | **Experimental**: no better than chance on the 16 listed places we could locate (AUC 0.48, 95% range 0.36 to 0.63) |
| Delhi | 1,940 | **Experimental**: no list with locations found |
| Hyderabad | 806 | **Experimental**: no list with locations found |
| Mumbai | 701 | **Experimental**: no list with locations found |
| Salem (10 km circle) | 411 | **Experimental**: no list with locations found |

The weights were chosen for Bengaluru and used unchanged elsewhere. Chennai and Mumbai have tides, which the
maps leave out. Very flat land, as in Chennai and Delhi, is hard to rank from satellite heights.

Bengaluru, checked against 191 flood-vulnerable points BBMP listed in 2020:

| Score | Areas | Listed points | Areas with a listed point |
| --- | --- | --- | --- |
| 81-100 | 185 | 80 | 31% |
| 61-80 | 187 | 46 | 20% |
| 41-60 | 189 | 35 | 15% |
| 21-40 | 188 | 23 | 10% |
| 0-20 | 193 | 7 | 4% |

AUC 0.70 (95% range 0.66 to 0.75). The list came from the stormwater drain department, so it may favour
places near drains; without that factor the AUC is 0.69. To rebuild: run `flood-data` in the Actions tab,
download the `flood-data` branch into a folder, then `python scripts/build_flood_map.py FOLDER`.

## Air-quality coverage

Stations within 25 km that reported in 24 hours, checked 27 Dec 2026:

| City | Stations |
| --- | --- |
| Delhi | 40 (the per-city limit, so there may be more) |
| Mumbai | 32 |
| Bengaluru | 10 |
| Hyderabad | 10 |
| Chennai | 6 |
| Salem | None found |

Readings were typically 2 to 3 hours old when collected.

## Run it

These steps are followed on new Mac, Windows and Linux computers by the [`fresh-install`](.github/workflows/fresh-install.yml)
check whenever they or the packages change.

You need Python 3.12 or newer. Keep the folder outside OneDrive and iCloud.

    git clone https://github.com/Guru-4747/nexora-intelligence.git
    cd nexora-intelligence

Mac with conda (your prompt shows `(base)`):

    conda create -y -n nexora python=3.12
    conda activate nexora

Mac without conda:

    python3.12 -m venv .venv
    source .venv/bin/activate

Windows (Command Prompt) only:

    py -3.12 -m venv .venv
    .venv\Scripts\activate

The prompt must now start with `(nexora)` or `(.venv)`, not `(base)`. Then:

    python -m pip install -r requirements.txt
    python -m pytest -q
    python -m nexora.collector
    python -m streamlit run app.py

The collector should print `ok` for `metar` and `open_meteo`. `openaq` says
`skipped` until you add a key.

## Add air quality

1. Get a free key at https://explore.openaq.org/register
2. Copy `.env.example` to `.env` and paste the key after `OPENAQ_API_KEY=`
3. Run `python -m nexora.collector` again. OpenAQ can take a few minutes,
   because it is limited to 60 requests a minute

## Collect every hour, even with your laptop off

This repo already does this through `.github/workflows/collect.yml`, and saves the
history in the `data` branch. To set it up in a fork:

1. Settings > Secrets and variables > Actions > New repository secret. Name it
   `OPENAQ_API_KEY` and paste the key
2. Actions tab > collect > Run workflow. A branch named `data` should appear

GitHub can start scheduled runs late. Each run asks airports for the last three
hours, so short delays leave no gap. OpenAQ and Open-Meteo give only their latest
values, so a missed run does leave a gap there. GitHub also pauses schedules after
60 days without repo activity; re-enable from the Actions tab.

To collect on your own computer instead: `python -m nexora.collector --every 60`

## Phase 1 is done when

- [ ] `collect` has run on its own for 48 hours
- [x] All six cities have METAR readings
- [x] The number of OpenAQ stations in each city is recorded

## How it is organised

| File | Job |
| --- | --- |
| `config/cities.yaml` | The city list |
| `nexora/schema.py` | The one record shape, and the checks every value must pass |
| `nexora/sources/` | One file per live source |
| `nexora/collector.py` | Runs every source, saves results and `status.json` |
| `nexora/store.py` | One Parquet file per day. `python -m nexora.store export-sqlite` makes a SQLite copy |
| `nexora/freshness.py` | Live, Delayed and Stale rules |
| `nexora/live.py` | Live values for the app, with saved values when a source is down |
| `nexora/ml/` | Features, training and live predictions |
| `nexora/aqi.py` | India's AQI rules |
| `nexora/flood.py`, `maps/` | Flood map data, scoring and reasons |
| `nexora/places.py` | Place search and the nearest stations |
| `nexora/ask.py`, `assistant.py`, `tools.py` | Read a question, look up the values, write the answer |
| `nexora/library.py`, `config/guidance.yaml` | Published advice, helplines and the search over them |
| `nexora/report.py` | The PDF city report |
| `app.py`, `views/` | The Streamlit app and its pages |
| `nexora/look.py`, `assets/` | Colours, cards, the top bar and our own drawings |
| `nexora/health.py` | What the collector saved and missed |
| `scripts/demo.py` | Films the demo video. Run `demo-video` from the Actions tab |
| `scripts/live_check.py` | Tries every live source and page. Runs from the Actions tab |

## Known limits

- METAR describes the airport, not the whole city
- Open-Meteo values are from a model and are labelled "Model estimate"
- Cities without OpenAQ stations show no air quality. Nothing is filled in

## Credits

Weather: Aviation Weather Center (NOAA) and [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0).
Air quality: [OpenAQ](https://openaq.org/) and its data providers.
Satellite view: [Sentinel-2 cloudless](https://s2maps.eu) by EOX IT Services GmbH (contains modified Copernicus Sentinel data 2016 & 2017), CC BY 4.0.

NEXORA INTELLIGENCE is an educational prototype. Its values are not official
warnings or emergency instructions.
