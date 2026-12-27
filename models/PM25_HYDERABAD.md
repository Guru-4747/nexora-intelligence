# Model card: Hyderabad PM2.5 forecast (v1)

Predicts hourly PM2.5 at each Hyderabad station, 9 and 27 hours after its newest reading. Readings arrive
about three hours late, so that is about 6 and 24 hours from now.

- Data: 10 OpenAQ stations, 2025-02-18 to 2026-12-25, and Open-Meteo forecasts issued 24 hours ahead
- Method: scikit-learn histogram gradient boosting (1.10.0), 196,278 training rows
- Shown in the app: model for 6 h and model for 24 h
- Tested on 2026-09-14 to 2026-12-25, which the saved model never saw

## Average miss on the test months, in µg/m³ (typical reading: 29)

One station:

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 10.0 | 9.7 |
| Same hour, a day earlier | 8.1 | 9.6 |
| Average of the last 24 hours | 8.0 | 9.3 |
| **Model** | 7.0 | 7.9 |

Middle of all stations:

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 5.2 | 5.1 |
| Same hour, a day earlier | 4.6 | 5.6 |
| Average of the last 24 hours | 4.2 | 5.1 |
| **Model** | 3.6 | 4.3 |

95% range for the error removed at one station, resampling weeks: against the newest reading,
2.5 to 3.7 (6 h) and 1.3 to 2.4 (24 h);
against the 24-hour average, 0.8 to 1.4 and 0.9 to 1.9.

## When the air was very bad (over 68 µg/m³)

Average miss in those hours only:

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 31 | 33 |
| Same hour, a day earlier | 30 | 33 |
| Average of the last 24 hours | 30 | 34 |
| **Model** | 29 | 33 |

In those hours the model was off by -29 and -33 µg/m³ on average, so **it underestimates the worst hours**. A simple method did as well or better in those hours (24 hours ahead).

## Last winter check (trained only on earlier data)

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 10.5 | 10.2 |
| Same hour, a day earlier | 8.4 | 9.3 |
| Average of the last 24 hours | 8.4 | 8.9 |
| **Model** | 7.6 | 8.0 |

## Limits

- Hyderabad only. It has less than two years of history, so few examples of severe air
- It does not know about fires, fireworks, dust storms or traffic bans
- Readings of 900 and above are left out as suspect, so true extremes may be missing
- Educational prototype. Not an official forecast, health advice or warning
