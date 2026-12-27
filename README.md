# NEXORA INTELLIGENCE

Live city intelligence for Bengaluru, Chennai, Salem, Mumbai, Delhi and Hyderabad.
Every value shows its source, its age, and whether it was measured or modelled.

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
| 6. Scenario Lab | Next |
| 7 to 9 | Planned |

Every step is in the [build plan](docs/PLAN.md).

## What the app shows

- **City Overview:** weather and air-quality cards that refresh every minute, a station map and all six cities side by side
- **Find a place:** search an area or landmark to see everything known about that spot: weather now and for 24 hours, the nearest air-quality stations, AQI, PM2.5 forecast, the airport ML forecast and the flood score, with distances
- **Air quality:** India's AQI from 24-hour averages, PM2.5 hour by hour, a Delhi forecast and unusual readings
- **Weather:** seven days of measured temperature and up to three days of forecast
- **Flood map:** areas of every city ranked by how easily water could collect, with reasons. Bengaluru's is checked against reported points; the others are experimental
- **ML forecast:** the next 24 hours at each airport, corrected by a model, with its live and long-term accuracy

If a source is down, the app says so and shows the last saved values with their real age.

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

## The Delhi PM2.5 model

Average miss at one station from 17 Sep to 27 Dec 2026, which the model never saw. The typical
reading was 98 µg/m³:

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 55 | 49 |
| Same hour, a day earlier | 42 | 51 |
| Average of the last 24 hours | 43 | 49 |
| **Model** | **36** | **40** |

It underestimates the worst hours. See the [model card](models/PM25_DELHI.md).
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
| `app.py`, `views/` | The Streamlit app and its pages |
| `scripts/live_check.py` | Tries every live source and page. Runs from the Actions tab |

## Known limits

- METAR describes the airport, not the whole city
- Open-Meteo values are from a model and are labelled "Model estimate"
- Cities without OpenAQ stations show no air quality. Nothing is filled in

## Credits

Weather: Aviation Weather Center (NOAA) and [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0).
Air quality: [OpenAQ](https://openaq.org/) and its data providers.

NEXORA INTELLIGENCE is an educational prototype. Its values are not official
warnings or emergency instructions.
