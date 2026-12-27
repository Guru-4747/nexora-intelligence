# Model card: Mumbai PM2.5 forecast (v1)

Predicts hourly PM2.5 at each Mumbai station, 9 and 27 hours after its newest reading. Readings arrive
about three hours late, so that is about 6 and 24 hours from now.

- Data: 32 OpenAQ stations, 2025-02-18 to 2026-12-27, and Open-Meteo forecasts issued 24 hours ahead
- Method: scikit-learn histogram gradient boosting (1.10.0), 604,379 training rows
- Shown in the app: model for 6 h and model for 24 h
- Tested on 2026-09-19 to 2026-12-27, which the saved model never saw

## Average miss on the test months, in µg/m³ (typical reading: 45)

One station:

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 19.2 | 17.2 |
| Same hour, a day earlier | 14.6 | 17.6 |
| Average of the last 24 hours | 14.3 | 16.5 |
| **Model** | 12.9 | 14.2 |

Middle of all stations:

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 19.3 | 15.0 |
| Same hour, a day earlier | 12.9 | 14.9 |
| Average of the last 24 hours | 13.8 | 15.2 |
| **Model** | 12.2 | 13.1 |

95% range for the error removed at one station, resampling weeks: against the newest reading,
3.6 to 10.3 (6 h) and 1.6 to 4.9 (24 h);
against the 24-hour average, 0.4 to 2.7 and 0.9 to 4.1.

## When the air was very bad (over 81 µg/m³)

Average miss in those hours only:

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 51 | 44 |
| Same hour, a day earlier | 39 | 45 |
| Average of the last 24 hours | 39 | 43 |
| **Model** | 41 | 43 |

In those hours the model was off by -39 and -42 µg/m³ on average, so **it underestimates the worst hours**. A simple method did as well or better in those hours (6 and 24 hours ahead).

## Last winter check (trained only on earlier data)

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 18.4 | 19.5 |
| Same hour, a day earlier | 16.9 | 22 |
| Average of the last 24 hours | 15.8 | 19.7 |
| **Model** | 13.9 | 16.7 |

## Limits

- Mumbai only. It has less than two years of history, so few examples of severe air
- It does not know about fires, fireworks, dust storms or traffic bans
- Readings of 900 and above are left out as suspect, so true extremes may be missing
- Educational prototype. Not an official forecast, health advice or warning
