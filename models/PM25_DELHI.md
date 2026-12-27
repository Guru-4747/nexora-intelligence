# Model card: Delhi PM2.5 forecast (v1)

Predicts hourly PM2.5 at each Delhi station, 9 and 27 hours after its newest reading. Readings arrive
about three hours late, so that is about 6 and 24 hours from now.

- Data: 40 OpenAQ stations, 2025-02-18 to 2026-12-27, and Open-Meteo forecasts issued 24 hours ahead
- Method: scikit-learn histogram gradient boosting (1.10.0), 757,550 training rows
- Shown in the app: model for 6 h and model for 24 h
- Tested on 2026-09-17 to 2026-12-27, which the saved model never saw

## Average miss on the test months, in µg/m³ (typical reading: 98)

One station:

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 55 | 49 |
| Same hour, a day earlier | 42 | 51 |
| Average of the last 24 hours | 43 | 49 |
| **Model** | 36 | 40 |

Middle of all stations:

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 49.3 | 44.3 |
| Same hour, a day earlier | 36.5 | 47.1 |
| Average of the last 24 hours | 38.4 | 45.3 |
| **Model** | 31.1 | 35.6 |

95% range for the error removed at one station, resampling weeks: against the newest reading,
12.3 to 26.7 (6 h) and 5.4 to 12.6 (24 h);
against the 24-hour average, 4.3 to 9.2 and 6.0 to 12.7.

## When the air was very bad (over 250 µg/m³)

Average miss in those hours only:

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 121 | 107 |
| Same hour, a day earlier | 90 | 108 |
| Average of the last 24 hours | 97 | 110 |
| **Model** | 81 | 84 |

In those hours the model was off by -70 and -68 µg/m³ on average, so **it underestimates the worst hours**.

## Last winter check (trained only on earlier data)

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 70 | 72 |
| Same hour, a day earlier | 62 | 77 |
| Average of the last 24 hours | 58 | 70 |
| **Model** | 53 | 58 |

## Limits

- Delhi only. It has less than two years of history, so few examples of severe air
- It does not know about fires, fireworks, dust storms or traffic bans
- Readings of 900 and above are left out as suspect, so true extremes may be missing
- Educational prototype. Not an official forecast, health advice or warning
