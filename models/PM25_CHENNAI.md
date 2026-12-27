# Model card: Chennai PM2.5 forecast (v1)

Predicts hourly PM2.5 at each Chennai station, 9 and 27 hours after its newest reading. Readings arrive
about three hours late, so that is about 6 and 24 hours from now.

- Data: 6 OpenAQ stations, 2025-02-18 to 2026-12-25, and Open-Meteo forecasts issued 24 hours ahead
- Method: scikit-learn histogram gradient boosting (1.10.0), 125,559 training rows
- Shown in the app: model for 6 h and model for 24 h
- Tested on 2026-09-14 to 2026-12-25, which the saved model never saw

## Average miss on the test months, in µg/m³ (typical reading: 36)

One station:

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 13.4 | 15.6 |
| Same hour, a day earlier | 13.6 | 18.6 |
| Average of the last 24 hours | 12.0 | 15.8 |
| **Model** | 11.6 | 14.3 |

Middle of all stations:

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 11.5 | 13.2 |
| Same hour, a day earlier | 11.6 | 16.5 |
| Average of the last 24 hours | 10.5 | 14.1 |
| **Model** | 9.7 | 12.2 |

95% range for the error removed at one station, resampling weeks: against the newest reading,
0.5 to 3.5 (6 h) and 0.1 to 2.7 (24 h);
against the 24-hour average, -0.5 to 1.2 and 0.6 to 2.4.

The gain 6 hours ahead is small enough that it could be luck.

## When the air was very bad (over 77 µg/m³)

Average miss in those hours only:

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 29 | 32 |
| Same hour, a day earlier | 29 | 36 |
| Average of the last 24 hours | 26 | 32 |
| **Model** | 30 | 36 |

In those hours the model was off by -29 and -34 µg/m³ on average, so **it underestimates the worst hours**. A simple method did as well or better in those hours (6 and 24 hours ahead).

## Last winter check (trained only on earlier data)

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 25 | 26 |
| Same hour, a day earlier | 24 | 29 |
| Average of the last 24 hours | 21 | 25 |
| **Model** | 19.8 | 22 |

## Limits

- Chennai only. It has less than two years of history, so few examples of severe air
- It does not know about fires, fireworks, dust storms or traffic bans
- Readings of 900 and above are left out as suspect, so true extremes may be missing
- Educational prototype. Not an official forecast, health advice or warning
