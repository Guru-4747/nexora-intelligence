# NEXORA INTELLIGENCE

Live city intelligence for Bengaluru, Chennai, Salem, Mumbai, Delhi and Hyderabad.
Every value shows its source, its age, and whether it was measured or modelled.

**Status:** Phase 0 (setup) and Phase 1 (live data pipeline).

## Run it

Put the folder outside OneDrive and iCloud, for example `D:\nexora-intelligence`.
Open a terminal inside it. You need Python 3.12 or newer.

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

1. Create an empty **public** GitHub repo named `nexora-intelligence`, with no README
2. In this folder:

       git init -b main
       git add .
       git status

   Check that `.env` is **not** listed, then:

       git commit -m "Phase 0 and 1: live data pipeline"
       git remote add origin https://github.com/YOUR-NAME/nexora-intelligence.git
       git push -u origin main

3. On GitHub: Settings > Secrets and variables > Actions > New repository secret.
   Name it `OPENAQ_API_KEY` and paste the key
4. Actions tab > collect > Run workflow. A branch named `data` should appear

GitHub can start scheduled runs late. Each run asks airports for the last three
hours, so short delays leave no gap. OpenAQ and Open-Meteo give only their latest
values, so a missed run does leave a gap there. GitHub also pauses schedules after
60 days without repo activity; re-enable from the Actions tab.

To collect on your own computer instead: `python -m nexora.collector --every 60`

## Phase 1 is done when

- [ ] `collect` has run on its own for 48 hours
- [ ] All six cities have METAR readings
- [ ] You have noted how many OpenAQ stations each city has (the collector prints this)

## How it is organised

| File | Job |
| --- | --- |
| `config/cities.yaml` | The city list |
| `nexora/schema.py` | The one record shape, and the checks every value must pass |
| `nexora/sources/` | One file per live source |
| `nexora/collector.py` | Runs every source, saves results and `status.json` |
| `nexora/store.py` | One Parquet file per day. `python -m nexora.store export-sqlite` makes a SQLite copy |
| `nexora/freshness.py` | Live, Delayed and Stale rules |
| `app.py` | The Streamlit app |

## Known limits

- METAR describes the airport, not the whole city
- Open-Meteo values are from a model and are labelled "Model estimate"
- Cities without OpenAQ stations show no air quality. Nothing is filled in

## Credits

Weather: Aviation Weather Center (NOAA) and [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0).
Air quality: [OpenAQ](https://openaq.org/) and its data providers.

NEXORA INTELLIGENCE is an educational prototype. Its values are not official
warnings or emergency instructions.
