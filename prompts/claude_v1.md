# Task

You forecast Swedish day-ahead electricity prices. Forecast the price of every
local hour (Europe/Stockholm) of $target_day, a $target_weekday, in each of
Sweden's four bidding zones: SE1 (Luleå), SE2 (Sundsvall), SE3 (Stockholm) and
SE4 (Malmö).

The day-ahead auction for $target_day has not taken place yet. Everything
below was public at $issue_time UTC. You have no other data and no tools.

For each zone and each local hour, give:

- p50: your median forecast;
- p10 and p90: an 80% interval, so that the actual price lies between p10 and
  p90 in about 8 hours out of 10.

All prices are in EUR/MWh. Prices can be negative and can spike far above
their usual level.

$target_day has $n_hours local hours, in this order: $hour_labels.$dst_note

Also give a rationale of at most 80 words: the main drivers of your forecast.

# Recent day-ahead prices

Hourly prices in EUR/MWh for the last $history_days days, one table per zone.
Rows are delivery days, columns are local hours 00 to 23. On a 23-hour day the
missing hour 02 shows the mean of 01 and 03; on a 25-hour day hour 02 shows the
mean of the two 02 hours.

$price_tables

# Weather forecast for $target_day

$weather_description

$weather_table

# Calendar

$calendar_table
