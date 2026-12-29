# Build plan

Ten phases, each finished before the next begins. Progress is ticked here as each phase lands.

## Live data sources

Real time here means each value is as fresh as its source allows, with its age shown on screen. Only traffic changes minute by minute. Weather is roughly hourly. Air-quality readings were typically 2 to 3 hours old when collected on 27 Dec 2026.

| Source | Gives you | Label | Fetch every | Free limit | Key |
| --- | --- | --- | --- | --- | --- |
| [Aviation Weather METAR](https://aviationweather.gov/api/data/metar?ids=VOBL,VOMM,VOSM,VABB,VIDP,VOHS&format=json) | Measured temperature, wind, pressure, rain or no rain at each airport | Observed | 30 min | 100 requests/min | No |
| [Open-Meteo](https://open-meteo.com/) | Weather now, rainfall amount, forecast | Model estimate / Forecast | 60 min | 10,000 calls/day, non-commercial | No |
| [OpenAQ v3](https://docs.openaq.org/using-the-api/rate-limits) | Station PM2.5, PM10, NO2 | Observed | 60 min | 60/min, 2,000/hour | Free key |
| [Open-Meteo Air Quality](https://open-meteo.com/en/docs/air-quality-api) | Backup air quality where stations are missing | Model estimate | 12 hours | Shared with Open-Meteo | No |
| [TomTom Traffic Flow](https://docs.tomtom.com/pricing) | Current and free-flow speed on a road | Observed | 30 min, 10 roads | 20,000/month | Free key, no card |
| OpenStreetMap | Roads, lakes, hospitals, schools | Reference | Once, then saved | Fair use | No |

All six airports returned a METAR when checked on 27 Dec 2026: VOBL Bengaluru, VOMM Chennai, VOSM Salem, VABB Mumbai, VIDP Delhi, VOHS Hyderabad.

**Limits to design around**

- One airport is one point. Show it as “at the airport”, never as the whole city.
- The backup air-quality model has a grid of about 45 km over India. One value covers a whole city, so do not draw it as a neighbourhood map.
- Ten roads every 30 minutes uses about 14,900 TomTom requests a month. The same in six cities would go over the limit, so traffic stays in one city.
- TomTom’s rules on storing data still need reading. Until you have read them, show traffic live but do not save it to a public repo or train on it.
- Salem has no OpenAQ station within 25 km, so it shows no air quality. See the coverage table in the [README](../README.md).

## Step-by-step workflow

Tick each step as you finish it. Do not start a phase until the “Done when” line of the one before is true.

### Phase 0: Set up (done)

- [x] Create a public GitHub repo named `nexora-intelligence` and clone it outside any OneDrive or iCloud folder
- [x] Install Python 3.12 and create the environment with the commands below
- [x] Register for a free OpenAQ key. Leave the TomTom and LLM keys until Phases 7 and 8
- [x] Put keys in `.env`, add `.env` to `.gitignore`, and commit only `.env.example`
- [x] Write `config/cities.yaml` with name, coordinates, timezone and airport code for all six cities
- [x] Make `app.py` show the NEXORA title and a working city selector

Setup commands are in the [README](../README.md).

**Done when:** `streamlit run app.py` opens, and changing the city changes the coordinates shown.

### Phase 1: Live data pipeline (done, 48-hour check passed 29 Dec 2026)

- [x] Define the shared record in `schema.py`, so a value without a source, unit or time is rejected
- [x] Write `metar.py`: one request for all six airports, asking for the last 3 hours each time so gaps fill themselves
- [x] Write `open_meteo.py`: values for now as `model_estimate`, future hours as `forecast`
- [x] Write `openaq.py`: find stations near each city, then fetch their latest readings
- [x] Give every request a 10-second timeout and 3 retries with growing waits. One failed source must not stop the others
- [x] Build `collector.py`: fetch, validate, drop duplicates on source + location + metric + `observed_at`, save
- [x] Schedule it in `collect.yml` with `17 * * * *`, and store keys as GitHub Actions secrets
- [x] Save one Parquet file per day to a separate `data` branch, so the code history stays clean
- [x] Record per city how many stations reported in the last 24 hours. This is your real coverage table

GitHub can start scheduled jobs late, sometimes by an hour or more, and stops them after 60 days without repo activity. The 3-hour overlap covers normal delays for airport weather only.

**Done when:** the collector has run for 48 hours on its own, and every city has METAR rows with no duplicates.

### Phase 2: Live dashboard, online (done; offline test on a laptop still to do)

- [x] Build City Overview: measured temperature and wind, model rainfall, PM2.5 where it exists, and a map
- [x] Put the live cards inside `@st.fragment(run_every="60s")`, so only they refresh
- [x] Cache each source with a shared cache in `live.py`: 10 minutes for airports, 15 for Open-Meteo. The screen checks every minute; the APIs are not called every minute
- [x] Show label, unit, source, reading time and freshness badge on every value
- [x] Add Weather Intelligence: the last 7 days measured, the next 3 days forecast, in visibly different line styles
- [x] Deploy to Streamlit Community Cloud now, not at the end
- [ ] Turn off your Wi-Fi during a local run and check that the app shows old values with their age instead of crashing

**Done when:** a friend opens the public link and can tell what is measured, what is modelled and how old each value is.

### Phase 3: First ML model, temperature correction (done)

The model learns how far the 24-hour forecast misses at each airport, then corrects it.

- [x] Search for a place inside a city: model weather at that point, and the nearest air-quality stations with their distance
- [x] Download past forecasts from Open-Meteo’s Previous Runs API, using the 1-day-ahead values (available from January 2024)
- [x] Download matching past METAR readings from the Iowa State archive, at no more than one request per second
- [x] Build features known at prediction time only: the forecast, hour, month, humidity, wind, cloud, and errors already known when the forecast was issued
- [x] Split by time: oldest 70% train, next 15% validation, newest 15% test
- [x] Score two baselines first: the raw forecast, and “same as this hour yesterday”
- [x] Train scikit-learn’s `HistGradientBoostingRegressor`. Try XGBoost only if this works
- [x] Report MAE and RMSE per city on the test period, and write a model card
- [x] Score the last 7 days live, using the forecasts archived 24 hours before each hour. The model is frozen, so these hours are new to it
- [x] Repeat the setup for rain yes/no at the airport, scored with the Brier score

**Done when:** the app shows the model, both baselines and a live accuracy figure. If the model loses to the raw forecast in a city, say so and show the raw forecast there.

### Phase 4: Air quality (done)

- [x] Build the station map with PM2.5, PM10 and NO2, station names and reading times
- [x] Calculate India’s AQI from 24-hour average concentrations. Never turn a single hourly reading into an “AQI”
- [x] Pick the pilot city with the best station coverage in your Phase 1 table
- [x] Train a PM2.5 model for 6 and 24 hours ahead, using station history plus forecast weather. Trained on 22 months from 40 OpenAQ stations, so the OpenCity files were not needed
- [x] Compare with a persistence baseline, station by station
- [x] Extend it to Mumbai, Bengaluru, Hyderabad and Chennai, each with its own model and test. Salem has no stations
- [x] Add anomaly flags with a rolling z-score, shown as “unusual reading”, not “pollution event”

**Done when:** the pilot city has a scored PM2.5 forecast, and cities without stations say “No station data”.

### Phase 5: Flood susceptibility map (done)

- [x] Divide the pilot city into H3 cells of about 0.7 km² (resolution 8)
- [x] Add height compared with nearby land and channels, distance to drains and upstream area (slope was tried and did not help) for each cell, once, and save the result
- [x] Combine them with rainfall into a 0–100 score, with the weights written in a config file
- [x] Colour the map by score and list the top reasons for any cell the user clicks
- [x] Compare high-score cells with waterlogging spots reported by the city or in the news, and record hits and misses
- [x] Extend the map to all six cities. Only Bengaluru's is checked; Chennai's did no better than chance on 16 places, and no usable list was found for the rest
- [x] Show everything about a spot on Find a place

Rainfall comes from a coarse model, so it is nearly uniform across a city. Differences between cells come from terrain, not rain. Say this on the page.

**Done when:** the map loads in under 5 seconds and is titled “Susceptibility estimate, not a flood forecast”.

### Phase 6: Scenario Lab

This is the main differentiator. Build the calculations with sliders first; typed prompts come in Phase 8.

- [x] Define each scenario in `scenarios.yaml`: inputs, limits, data needed, formula, readiness label
- [x] Rainfall: user sets % increase and hours, starting from the live forecast. Recalculate every cell’s score
- [x] Heatwave: user adds degrees and days. Recalculate the heat index from temperature and humidity
- [x] Air episode: user sets % PM2.5 increase. Show the change in AQI category at each station
- [x] Show baseline and scenario maps side by side, with the number of cells that changed band. Air and heat use tables and charts instead of maps
- [x] Show prevention, impact and recovery advice as written checklists with sources. Never invent a “reduces risk by X%” figure
- [x] Added: a wind and rain scenario that runs each city's PM2.5 model twice, with a warning outside the weather it learned from
- [x] Added: typed scenarios (plain rules, no AI or key), an animated map by the hour, and named places with hospitals, stations, schools and underpasses
- [x] Label every output Simulated, and show “Unavailable” with the missing data when a scenario cannot run

**Done when:** the same inputs always give the same result, and a 0% change returns exactly the baseline.

### Phase 7: Roads and live traffic

- [x] Download the road network from OpenStreetMap. All six cities fit once simplified (22 MB in total), so it is not limited to one district
- [x] Build the road-closure scenario: remove a road, find the new quickest path, compare distance and time
- [x] Added: a route between any two places with a second way, and suggestions while typing on every page
- [x] Added: typed closures, your own trip, "every road in the area" as in a flood, and cars driving both routes on the map
- [x] Read TomTom’s storage and display terms, then register for the free key. Finding (terms of 1 December 2026): the free plan is for "internal evaluation and testing", and results may not be stored or shared between users
- [x] Show current speed against free-flow speed on 10 major roads. Changed because of those terms: it asks only when you press the button, saves nothing, and runs only on your own computer, not on the public app
- [x] Add a monthly request counter that stops calls at 18,000 (per computer; the free plan allows 20,000)

**Done when:** closing a road draws a valid detour, and live speeds show their reading time. No traffic prediction is claimed.

### Phase 8: Assistant and reports

- [x] Wrap existing functions as tools the assistant can call (`nexora/tools.py`)
- [x] Turn a typed question into structured fields, checked with Pydantic. Fixed rules do this first, and Gemini only helps when they can't
- [x] For a scenario, show the fields it understood and let the user edit them. It runs at once, and again on every change
- [x] Collect trusted documents and search them with BM25. There are 7 so far, short of the 10 to 15 planned, plus a helpline list for each city
- [x] Check that every number in an answer appears in a tool result. If one does not, block the answer and show the raw data
- [x] Set up the order: fixed rules, then Gemini's free tier if there is a key. Answers are always fixed sentences, so no second provider is needed. Gemini has not been tried with a real key yet
- [x] Generate a downloadable city report (PDF) with sources, times, model versions and the disclaimer
- [x] Write test questions, including ones it must refuse: 42, with 10 refusals. All pass, but we wrote them and fixed the rules against them, so real questions will do worse

Gemini shows your own project’s limits in AI Studio. The app caches repeated questions, sends at most 5 a visit and 100 a day, and says on the page that Google may keep and read them.

**Done when:** “What if Chennai gets 50% more rain for six hours?” runs a real simulation, and a question about an unsupported city is refused clearly.

### Phase 9: Test, polish, launch

- [x] Test the parsers against saved API responses, plus the badge rules, scenario formulas and time splits
- [x] Run tests automatically on every push with `tests.yml`
- [x] Add a Data Health page: last collector run, failures, coverage and model scores
- [x] Follow the README on a second machine from an empty folder. GitHub does this on new Mac, Windows and Linux computers, which found and fixed a Windows fault. A person still has to try it
- [x] Add source credits and the prototype disclaimer to every page
- [x] Record a 3-minute demo and keep it as a backup, because the free site sleeps after 12 hours without visitors (`demo` branch)
- [x] Write resume bullets using only measured numbers

**Done when:** the public link works on a phone, the tests pass, and someone else has set it up from the README.

## What each phase gives you

Work at your own pace. Move on when a phase’s “Done when” line is true, not when a date arrives.

| Phase | What you can show |
| --- | --- |
| 0. Set up | App opens with a working city selector |
| 1. Live data pipeline | Live data collecting itself every hour |
| 2. Live dashboard | Public live dashboard |
| 3. First ML model | ML model beating, or honestly losing to, a baseline |
| 4. Air quality | Station map and PM2.5 forecast |
| 5. Flood map | Flood susceptibility map |
| 6. Scenario Lab | Rainfall, heatwave and air-quality what-ifs |
| 7. Roads and traffic | Road closures and live traffic speeds |
| 8. Assistant and reports | Typed questions and downloadable city reports |
| 9. Launch | Finished public link, demo video, resume bullets |

For a smaller version, cut Phase 7 first, then Phase 4’s model. Phases 1, 2, 3 and 6 already make a complete project.

## Demo script

1. Open the live link and point to a value’s source, reading time and Live badge.
2. Switch city and show an honest “No station data” message.
3. Show the ML model against its baselines, with live accuracy.
4. Run the 50% rainfall scenario and compare the two maps.
5. Ask the assistant the same thing in plain words.
6. Download the report and open the Data Health page.
