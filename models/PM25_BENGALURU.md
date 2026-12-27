# Model card: Bengaluru PM2.5 forecast (v1)

Predicts hourly PM2.5 at each Bengaluru station, 9 and 27 hours after its newest reading. Readings arrive
about three hours late, so that is about 6 and 24 hours from now.

- Data: 10 OpenAQ stations, 2025-02-18 to 2026-12-27, and Open-Meteo forecasts issued 24 hours ahead
- Method: scikit-learn histogram gradient boosting (1.10.0), 161,745 training rows
- Shown in the app: model for 6 h and model for 24 h
- Tested on 2026-09-18 to 2026-12-27, which the saved model never saw

## Average miss on the test months, in µg/m³ (typical reading: 35)

One station:

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 14.2 | 14.5 |
| Same hour, a day earlier | 11.8 | 16.5 |
| Average of the last 24 hours | 11.5 | 14.8 |
| **Model** | 10.0 | 12.2 |

Middle of all stations:

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 13.6 | 14.2 |
| Same hour, a day earlier | 11.7 | 16.3 |
| Average of the last 24 hours | 11.5 | 14.9 |
| **Model** | 9.7 | 12.1 |

95% range for the error removed at one station, resampling weeks: against the newest reading,
3.0 to 5.4 (6 h) and 1.7 to 3.0 (24 h);
against the 24-hour average, 1.1 to 1.9 and 1.8 to 3.6.

## When the air was very bad (over 66 µg/m³)

Average miss in those hours only:

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 31 | 30 |
| Same hour, a day earlier | 24 | 34 |
| Average of the last 24 hours | 24 | 30 |
| **Model** | 26 | 30 |

In those hours the model was off by -26 and -30 µg/m³ on average, so **it underestimates the worst hours**. A simple method did as well or better in those hours (6 and 24 hours ahead).

## Last winter check (trained only on earlier data)

| Method | About 6 hours ahead | About 24 hours ahead |
| --- | --- | --- |
| Newest reading stays the same | 14.3 | 15.1 |
| Same hour, a day earlier | 12.3 | 16.2 |
| Average of the last 24 hours | 11.8 | 14.9 |
| **Model** | 10.7 | 12.6 |

## Limits

- Bengaluru only. It has less than two years of history, so few examples of severe air
- It does not know about fires, fireworks, dust storms or traffic bans
- Readings of 900 and above are left out as suspect, so true extremes may be missing
- Educational prototype. Not an official forecast, health advice or warning
