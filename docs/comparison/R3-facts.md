# R3 facts: numbers a film made from `R3-bike-share-hourly.csv` must get right

Computed by `make_R3_csv.py` (seed 20261226) from the file it writes. 168 rows, Monday 2026-06-01 00:00 to Sunday 23:00; `hour` is the hour the count starts at.

## Week

- Total rides in the week: **60057**
- Mean rides per hour over the week: 357.5
- Busiest single hour: **Wednesday 2026-06-03 18:00, 1173 rides**
- Quietest single hour: Thursday 2026-06-04 03:00, 7 rides

## Per day

| date | weekday | total | peak hour | rides in peak hour |
|---|---|---|---|---|
| 2026-06-01 | Monday | 8893 | 18:00 | 977 |
| 2026-06-02 | Tuesday | 9185 | 18:00 | 1040 |
| 2026-06-03 | Wednesday | 9480 | 18:00 | 1173 |
| 2026-06-04 | Thursday | 6370 | 08:00 | 762 |
| 2026-06-05 | Friday | 9664 | 18:00 | 1165 |
| 2026-06-06 | Saturday | 8787 | 14:00 | 789 |
| 2026-06-07 | Sunday | 7678 | 14:00 | 738 |

- Busiest day: **Friday, 9664**
- Quietest day: **Thursday, 6370**

## Weekdays against the weekend

- Weekday total (Mon-Fri): 43592, mean per day 8718.4
- Weekend total (Sat-Sun): 16465, mean per day 8232.5
- Weekday mean by hour peaks at 08:00 (983.8) in the morning and 18:00 (1014.8) in the evening
- Weekend mean by hour has one peak at 14:00 (763.5)
- Weekday rides in 07:00-09:59: 10565 (24.2 % of weekday rides); in 17:00-19:59: 12546 (28.8 %)

## Mean rides by hour

| hour | weekday mean | weekend mean |
|---|---|---|
| 00:00 | 38.6 | 70.5 |
| 01:00 | 22.4 | 48.5 |
| 02:00 | 14.2 | 29.5 |
| 03:00 | 10.0 | 19.0 |
| 04:00 | 16.0 | 14.5 |
| 05:00 | 57.0 | 23.5 |
| 06:00 | 214.2 | 58.0 |
| 07:00 | 613.6 | 123.0 |
| 08:00 | 983.8 | 257.5 |
| 09:00 | 515.6 | 439.0 |
| 10:00 | 323.0 | 574.5 |
| 11:00 | 362.8 | 619.0 |
| 12:00 | 436.0 | 720.5 |
| 13:00 | 387.0 | 749.0 |
| 14:00 | 342.8 | 763.5 |
| 15:00 | 370.6 | 726.0 |
| 16:00 | 535.0 | 668.0 |
| 17:00 | 886.4 | 597.5 |
| 18:00 | 1014.8 | 498.5 |
| 19:00 | 608.0 | 406.0 |
| 20:00 | 410.4 | 317.0 |
| 21:00 | 288.0 | 239.0 |
| 22:00 | 179.2 | 166.5 |
| 23:00 | 89.0 | 104.5 |

## How the check reads a film

Every number shown on screen is matched against the CSV or a value derived from it (sum, mean, maximum, minimum, share). A rounded value counts as right when it is the correct rounding of the true value at the precision shown (for example 54.3k for 54,312). A number that matches nothing derivable from the file is a wrong number.
