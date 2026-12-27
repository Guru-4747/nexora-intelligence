# Model card: airport weather, 24 hours ahead (v1)

## What it does

- **Temperature:** predicts how wrong the 24-hour forecast will be at each airport, and corrects it
- **Rain:** gives the chance that an airport report mentions rain or drizzle in a given hour

Both are scikit-learn histogram gradient boosting models (1.10.0), one for all six airports.

## Data

- Forecasts: Open-Meteo Previous Runs API, issued 24 hours before each hour
- Truth: airport reports (METAR) from the Iowa State archive
- 2024-01-20 to 2026-02-08 to train, to 2026-07-19 to choose settings, to 2026-12-26 to test
- No shuffling. A prediction uses no measurement newer than 25 hours before the hour it describes

## Temperature: average error in °C on the test months (smaller is better)

| City | Raw forecast | Same hour yesterday | Simple bias fix | Model | Hours |
| --- | --- | --- | --- | --- | --- |
| Bengaluru | 1.19 | 1.02 | 0.99 | 0.84 | 3,800 |
| Chennai | 1.52 | 0.98 | 0.97 | 0.82 | 3,864 |
| Salem | 1.43 | 1.28 | 1.35 | 1.17 | 1,602 |
| Mumbai | 1.59 | 0.89 | 0.78 | 0.74 | 3,862 |
| Delhi | 1.31 | 1.36 | 1.11 | 0.99 | 3,852 |
| Hyderabad | 0.91 | 1.07 | 0.94 | 0.81 | 3,832 |
| **All** | **1.31** | **1.08** | **0.99** | **0.87** | 20,812 |

RMSE: raw 1.67, simple bias fix 1.35, model 1.18.
95% range for the improvement, resampling weeks: 0.40 to 0.49 °C over the raw forecast,
0.10 to 0.15 °C over the simple bias fix.

## Rain: Brier score on the test months (smaller is better)

| City | Hours with rain | Usual rate for month and hour | Forecast rain only | Model |
| --- | --- | --- | --- | --- |
| Bengaluru | 4.4% | 0.0424 | 0.0420 | 0.0373 |
| Chennai | 7.7% | 0.0726 | 0.0670 | 0.0599 |
| Salem | 1.2% | 0.0129 | 0.0230 | 0.0128 |
| Mumbai | 9.7% | 0.0765 | 0.0677 | 0.0665 |
| Delhi | 5.6% | 0.0509 | 0.0459 | 0.0451 |
| Hyderabad | 9.0% | 0.0753 | 0.0788 | 0.0614 |
| **All** | 6.8% | **0.0596** | **0.0574** | **0.0508** |

When the model says a chance, how often did it rain?

| Model said | It rained | Hours |
| --- | --- | --- |
| 1% | 1% | 13,352 |
| 7% | 6% | 2,955 |
| 14% | 15% | 2,404 |
| 28% | 27% | 1,727 |
| 48% | 49% | 389 |
| 67% | 76% | 114 |

## Limits

- Airports only. It says nothing about conditions elsewhere in the city
- Airport temperatures are whole degrees, so an average error near 0.25 °C is the best possible
- Salem's airport mostly reports in the daytime, so its scores describe daytime hours
- The test covers one stretch of one year, not every season
- Open-Meteo changes its models over time, which can make the correction out of date
- Educational prototype. Not an official forecast or warning
