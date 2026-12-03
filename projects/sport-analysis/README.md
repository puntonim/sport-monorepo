**Sport monorepo: Sport Analysis**
==================================

A CLI to help analyze sport data collected from Garmin Connect and Strava.



Usage
=====

---

```sh
$ san --help
Usage: san [OPTIONS] COMMAND [ARGS]...

  Sport Analysis CLI.

  Docs: https://github.com/puntonim/sport-monorepo/blob/main/projects/sport-analysis/README.md

Options:
  --help  Show this message and exit.

Commands:
  db-count                        Count activities in the DB; eg.
  ...
```


Ride (bike)
-----------

### Simple ride (Garmin api)
```sh
$ san plot-simple-ride 19795436851 --title "Verdellino - Adda 20km" --figure-size 5.0 6.5 -d ~/output-images/
```
![](sport_analysis/plot/plot_ride_api/plot_simple_ride_api.png)

### Climb ride (Garmin api)
Optionally pass a segment, by its start-end distance or Strava segment name, to limit
 the bottom HR histogram to the segment only. 
```sh
$ san plot-climb-ride 19792668968 --title "Re Stelvio Mapei" --segment-start-meters 0 --segment-end-meters 21110 --segment-title "Climb segment only" --figure-size 5.0 6.5 -d ./output-images/
```
![](sport_analysis/plot/plot_ride_api/plot_climb_ride_api.png)


Run
---

### Simple run (Garmin api)
Optionally compare with previous runs.
```sh
$ san plot-simple-run 19005790234 -vs 19074660632 --title "Fosso BG" --figure-size 5.0 6.5 --pace-plot-set-y-axis-bottom-to-slowest-pace-perc 3.5 -d ./output-images/
```
![](sport_analysis/plot/plot_run_api/plot_simple_run_api/plot_simple_run_api-10km.png)
![](sport_analysis/plot/plot_run_api/plot_simple_run_api/plot_simple_run_api-7km-comparison.png)
![](sport_analysis/plot/plot_run_api/plot_simple_run_api/plot_simple_run_api-21km.png)
![](sport_analysis/plot/plot_run_api/plot_simple_run_api/plot_simple_run_api-trail.png)

### Interval run (Garmin api)
```sh
$ san plot-interval-run g-22407239690 --plan '5x 1000m@FAST 300s+-240s@REST' --typed-splits --time-or-pace-bars-plot 'TIME_ACTIVE__TIME_REST' --pace-plot-clip-x-axis-sec 60 60 --pace-plot-clip-y-axis-perc 0.3 1.1 --hr-in-pace-plot --title 'My tun' --figure-size 10 10 --hide-speed-threshold-autodetection -d ./output-images/
```
![](sport_analysis/plot/plot_run_api/plot_interval_run_api/plot_interval_run_api-1000m.png)
![](sport_analysis/plot/plot_run_api/plot_interval_run_api/plot_interval_run_api-variations.png)
![](sport_analysis/plot/plot_run_api/plot_interval_run_api/plot_interval_run_api-fast-and-medium.png)


Search
------

### Search Strava (api)
```sh
$ san search-strava --start-date-after 2024-06-01T00:00:00+01:00 --activity-type ride --segment selvino
```
![](sport_analysis/search/search_strava_api/search_strava_api.png)

### Search text (db)
```sh
$ san db-search-text 'del mortirolo'
```
![](sport_analysis/search/search_text_db.png)


Print
-----

### Print Typed Splits (Garmin api)
```sh
$ san print-typed-splits g-24473738940
```
![](sport_analysis/print/print_typed_splits/print_typed_splits_api.png)

### Print activity urls (Garmin api)
```sh
$ san print-activity-urls
$ san print-activity-urls g-18923007987
$ san print-activity-urls strava-9240064780
$ san print-activity-urls LATEST
$ san print-activity-urls LATEST-3
$ san print-activity-urls LATEST-RIDE
$ san print-activity-urls LATEST-RUN-3
```
![](sport_analysis/print/print_activity_urls/print_activity_urls_api.png)


Count
-----

### Count activities (db)
```sh
$ san count --start-date-after 2025-01-01T00:00:00+01:00 --start-date-before 2025-12-12T00:00:00+01:00
```
![](sport_analysis/count/count_activities_api.png)

### Count activities (db)
```sh
$ san db-count --start-date-after 2024-01-01T00:00:01+01:00 --start-date-before 2024-12-31T23:59:59+01:00 --activity-type ride
```
![](sport_analysis/count/count_activities_db.png)



Copyright
=========

---

Copyright puntonim (https://github.com/puntonim). No License.
