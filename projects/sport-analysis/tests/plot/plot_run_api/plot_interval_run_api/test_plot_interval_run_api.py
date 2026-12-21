import inspect

from garmin_connect_client.garmin_connect_token_managers import (
    FakeTestGarminConnectTokenManager,
    FileGarminConnectTokenManager,
)

from sport_analysis.conf.settings_module import ROOT_DIR
from sport_analysis.plot.plot_run_api.plot_interval_run_api.plot_interval_run_api_cmd import (
    PlotIntervalRunApiCmd,
)
from tests.conftest import is_vcr_enabled, is_vcr_record_mode

TEST_ACTIVITIES = [
    # Nota: there is no Run class #1 because I run it WITHOUT the Garmin watch.
    #
    # 0. Run class #3, with Garmin Intervals.
    dict(
        title="8x1000m",
        strava_activity_id=20301159589,
        garmin_activity_id=24473738940,
        start_date="2026-09-23",
    ),
    # 1. Run class #2, without Garmin Workout nor Garmin Intervals.
    dict(
        title="16x 1min fast, 1min slow",
        strava_activity_id=20204274111,
        garmin_activity_id=24387737173,
        start_date="2026-09-16",
    ),
    # 2. Run class #4, with Garmin Intervals.
    dict(
        title="12x 2min fast, 1min slow",
        strava_activity_id=20423643019,
        garmin_activity_id=24581914277,
        start_date="2026-10-02",
    ),
    # 3. Run class #5, with Garmin Intervals.
    dict(
        title="10x500m",
        strava_activity_id=20493120721,
        garmin_activity_id=24643772904,
        start_date="2026-10-07",
    ),
    # 4. Run class #6, with Garmin Workout.
    dict(
        title="7x 2min fast, 1min slow, 1min fast, 1min slow",
        strava_activity_id=20612583657,
        garmin_activity_id=24748817092,
        start_date="2026-10-16",
    ),
    # 5. Run class #7, with Garmin Workout, but read more.
    # Note: I started the activity as "Track Run" with the Garmin Workout I prepared,
    #  but then we run on the road and not on the track, so the algo that computes
    #  distance went crazy. So this has to be handled with autodetection.
    dict(
        title="3000m, 1500m, 1500m, 3000m",
        strava_activity_id=20678794890,
        garmin_activity_id=24806546920,
        start_date="2026-10-16",
    ),
    # 6. Run class #8, with Garmin Workout.
    dict(
        title="8x800m (400m medium, 400m fast)",
        strava_activity_id=20769659368,
        garmin_activity_id=24885760642,
        start_date="2026-10-28",
    ),
    # 7. Tapasciata with intervals, without Garmin Workout nor Garmin Intervals, but
    #     pressing the lap button at the start and end of each interval.
    # Note: I run some intervals during a tapasciata. I did not have a Garmin Workout
    #  nor Garmin Intervals because I did not have a plan. But I pressed the lap
    #  button (bottom right) at the start and at the end of each interval but then
    #  during the 4th fast interval I got stopped after 1500m (cause I took the wrong
    #  way) and I deleted the lap on the watch. Garmin Connect created the right typed
    #  splits, but not for the interrupted interval, so it is better if I use
    #  autodetection for this run.
    dict(
        title="Long run with intervals",
        strava_activity_id=20813710126,
        garmin_activity_id=24925481702,
        start_date="2026-11-01",
    ),
    # 8. Run class #9, with Garmin Workout.
    # Note: I accidentally created the Garmin Workout with the slow intervals as
    #  "run" (instead of "recovery"), so they resulted in type "INTERVAL_ACTIVE"
    #  (instead of "INTERVAL_RECOVERY"). I am fixing this with
    #  `GarminIntervalsExtractor._fix_24990041596()`.
    dict(
        title="8x 2min fast, 2min slow",
        strava_activity_id=20886191182,
        garmin_activity_id=24990041596,
        start_date="2026-11-06",
    ),
    # 9. Run class #10, with Garmin Intervals.
    dict(
        title="5x1500m",
        strava_activity_id=20951275241,
        garmin_activity_id=25047251442,
        start_date="2026-11-11",
    ),
    # 10. 5x1000m in Verdellino, with Garmin Workout.
    dict(
        title="5x1000m",
        strava_activity_id=17977231593,
        garmin_activity_id=22407239690,
        start_date="2026-04-04",
    ),
    # 11. Run class #11, with Garmin Intervals.
    dict(
        title="7x1000m",
        strava_activity_id=21146278577,
        garmin_activity_id=25218746825,
        start_date="2026-11-27",
    ),
    # 12. Run class #12, without Garmin Workout nor Garmin Intervals.
    dict(
        title="1x5000m",
        strava_activity_id=21369772220,
        garmin_activity_id=25417560448,
        start_date="2026-12-16",
    ),
]

FILE_TESTED_PATH = inspect.getfile(PlotIntervalRunApiCmd)


class TestPlotIntervalRunApiCmd:
    def setup_method(self):
        self.garmin_token_mgr = (
            # Use the regular file token manager when recording vcr episodes.
            FileGarminConnectTokenManager(
                token_file_path=ROOT_DIR / "garmin-connect-token.json"
            )
            if is_vcr_record_mode() or not is_vcr_enabled()
            # And using a fake test token (expiration in 3999) when replaying episodes.
            else FakeTestGarminConnectTokenManager()
        )
        self.png_file_root = ROOT_DIR / "tests" / "test-output-images"

    def test_generate_garmin_workout_8x1000m(self):
        activity = TEST_ACTIVITIES[0]
        p = PlotIntervalRunApiCmd(
            f"g-{activity['garmin_activity_id']}",
            intervals_plan="8x 1000m+-11m@FAST 180s+-60s@REST",
            do_use_garmin_typed_splits=True,
            garmin_connect_token_manager=self.garmin_token_mgr,
        )
        p.plot(save_to_png_file_path=FILE_TESTED_PATH.replace("_cmd.py", "-1000m.png"))

    def test_generate_garmin_workout_fast_and_slow_variations(self):
        activity = TEST_ACTIVITIES[4]
        p = PlotIntervalRunApiCmd(
            f"g-{activity['garmin_activity_id']}",
            intervals_plan="7x 120s@FAST 60s@SLOW 60s@FAST 60s@SLOW",
            do_use_garmin_typed_splits=True,
            pace_plot_clip_x_axis_sec=(20, 210),
            pace_plot_clip_y_axis_perc=(0.01, 35),
            time_or_pace_bars_plot=PlotIntervalRunApiCmd.TIME_OR_PACE_BARS_ENUM.PACE_ACTIVE__PACE_RECOVERY,
            title=activity["title"],
            garmin_connect_token_manager=self.garmin_token_mgr,
        )
        p.plot(
            save_to_png_file_path=FILE_TESTED_PATH.replace("_cmd.py", "-variations.png")
        )

    def test_generate_garmin_workout_intervals_with_fast_and_medium(self):
        activity = TEST_ACTIVITIES[6]
        p = PlotIntervalRunApiCmd(
            f"g-{activity['garmin_activity_id']}",
            intervals_plan="8x 400m@MEDIUM 400m+-11m@FAST 180s+-60s@REST",
            do_use_garmin_typed_splits=True,
            # pace_plot_clip_x_axis_sec=(20, 210),
            # pace_plot_clip_y_axis_perc=(0.01, 35),
            time_or_pace_bars_plot=PlotIntervalRunApiCmd.TIME_OR_PACE_BARS_ENUM.PACE_ACTIVE__TIME_REST,
            title=activity["title"],
            garmin_connect_token_manager=self.garmin_token_mgr,
        )
        p.plot(
            save_to_png_file_path=FILE_TESTED_PATH.replace(
                "_cmd.py", "-fast-and-medium.png"
            )
        )

    def test_garmin_workout_8x1000m(self):
        activity = TEST_ACTIVITIES[0]
        p = PlotIntervalRunApiCmd(
            f"g-{activity['garmin_activity_id']}",
            intervals_plan="8x 1000m+-11m@FAST 180s+-60s@REST",
            do_use_garmin_typed_splits=True,
            # pace_plot_clip_x_axis_sec=None,
            # pace_plot_clip_y_axis_perc=(0.01, 25),
            # time_or_pace_bars_plot=PlotIntervalRunApiCmd.TIME_OR_PACE_BARS_ENUM.PACE_ACTIVE__PACE_RECOVERY,
            # title=activity["title"],
            garmin_connect_token_manager=self.garmin_token_mgr,
        )
        p.plot(
            save_to_png_file_path=self.png_file_root
            / f"{inspect.currentframe().f_code.co_qualname}.png"
        )

    # TODO with autodetection
    # Note: NOT a Garmin Workout!
    # def test_16x_1min_fast_1min_slow(self):
    #     activity = TEST_ACTIVITIES[1]
    #     garmin_activity_id = TEST_ACTIVITIES[1]["garmin_activity_id"]
    #     p = PlotIntervalRunApiCmd(
    #         garmin_activity_id,
    #         n_expected_intervals=16,
    #         is_garmin_workout=False,
    #         title="16x 1min fast, 1min slow",
    #         garmin_connect_token_manager=self.garmin_token_mgr,
    #     )
    #     p.plot(
    #         save_to_png_file_path=FILE_TESTED_PATH.replace(
    #             "_cmd.py", "-16x-1min-fast-1min-slow.png"
    #         )
    #     )

    def test_garmin_intervals_12x_2min_fast_1min_slow(self):
        activity = TEST_ACTIVITIES[2]
        p = PlotIntervalRunApiCmd(
            f"g-{activity['garmin_activity_id']}",
            intervals_plan="12x 120s@FAST 60s@SLOW",
            do_use_garmin_typed_splits=True,
            # pace_plot_clip_x_axis_sec=None,
            pace_plot_clip_y_axis_perc=(0, 8),
            time_or_pace_bars_plot=PlotIntervalRunApiCmd.TIME_OR_PACE_BARS_ENUM.PACE_ACTIVE__PACE_RECOVERY,
            title=activity["title"],
            garmin_connect_token_manager=self.garmin_token_mgr,
        )
        p.plot(
            save_to_png_file_path=self.png_file_root
            / f"{inspect.currentframe().f_code.co_qualname}.png"
        )

    def test_garmin_workout_10x500m(self):
        activity = TEST_ACTIVITIES[3]
        p = PlotIntervalRunApiCmd(
            f"g-{activity['garmin_activity_id']}",
            intervals_plan="10x 500m+-11m@FAST 180s+-60s@REST",
            do_use_garmin_typed_splits=True,
            # pace_plot_clip_x_axis_sec=None,
            # pace_plot_clip_y_axis_perc=(0, 8),
            # time_or_pace_bars_plot=PlotIntervalRunApiCmd.TIME_OR_PACE_BARS_ENUM.PACE_ACTIVE__PACE_RECOVERY,
            title=activity["title"],
            garmin_connect_token_manager=self.garmin_token_mgr,
        )
        p.plot(
            save_to_png_file_path=self.png_file_root
            / f"{inspect.currentframe().f_code.co_qualname}.png"
        )

    def test_garmin_intervals_7x_2min_fast_1min_slow_1min_fast_1min_slow(self):
        activity = TEST_ACTIVITIES[4]
        p = PlotIntervalRunApiCmd(
            f"g-{activity['garmin_activity_id']}",
            intervals_plan="7x 120s@FAST 60s@SLOW 60s@FAST 60s@SLOW",
            do_use_garmin_typed_splits=True,
            pace_plot_clip_x_axis_sec=(20, 210),
            pace_plot_clip_y_axis_perc=(0.01, 35),
            time_or_pace_bars_plot=PlotIntervalRunApiCmd.TIME_OR_PACE_BARS_ENUM.PACE_ACTIVE__PACE_RECOVERY,
            title=activity["title"],
            garmin_connect_token_manager=self.garmin_token_mgr,
        )
        p.plot(
            save_to_png_file_path=self.png_file_root
            / f"{inspect.currentframe().f_code.co_qualname}.png"
        )

    # TODO with autodetection
    # Note: I started the activity as "Track Run" with the Garmin Workout I prepared,
    #  but then we run on the road and not on the track, so the algo that computes
    #  distance went crazy. So this has to be handled with autodetection.
    # def test_3000m_1500m_1500m_3000m(self):
    #     activity = TEST_ACTIVITIES[5]
    #     garmin_activity_id = TEST_ACTIVITIES[5]["garmin_activity_id"]
    #     p = PlotIntervalRunApiCmd(
    #         garmin_activity_id,
    #         # n_expected_intervals=14,
    #         is_garmin_workout=False,
    #         pace_plot_clip_x_axis_sec=(20, 180),
    #         # pace_plot_clip_y_axis_perc=(0.01, 35),
    #         # time_or_pace_bars_plot=PlotIntervalRunApiCmd.TIME_OR_PACE_BARS_ENUM.PACE_ACTIVE__PACE_RECOVERY,
    #         time_or_pace_bars_plot=PlotIntervalRunApiCmd.TIME_OR_PACE_BARS_ENUM.PACE_ACTIVE__TIME_REST,
    #         title=TEST_ACTIVITIES[5]["title"],
    #         garmin_connect_token_manager=self.garmin_token_mgr,
    #         figure_size=(10, 8),
    #     )
    #     p.plot(
    #         save_to_png_file_path=self.png_file_root
    #         / f"{inspect.currentframe().f_code.co_qualname}.png"
    #     )

    def test_garmin_workout_8x800m_with_400m_medium_400m_fast(self):
        activity = TEST_ACTIVITIES[6]
        p = PlotIntervalRunApiCmd(
            f"g-{activity['garmin_activity_id']}",
            intervals_plan="8x 400m@MEDIUM 400m+-11m@FAST 180s+-60s@REST",
            do_use_garmin_typed_splits=True,
            # pace_plot_clip_x_axis_sec=(20, 210),
            # pace_plot_clip_y_axis_perc=(0.01, 35),
            time_or_pace_bars_plot=PlotIntervalRunApiCmd.TIME_OR_PACE_BARS_ENUM.PACE_ACTIVE__TIME_REST,
            title=activity["title"],
            garmin_connect_token_manager=self.garmin_token_mgr,
        )
        p.plot(
            save_to_png_file_path=self.png_file_root
            / f"{inspect.currentframe().f_code.co_qualname}.png"
        )

    # TODO with autodetection
    # Note: I run some intervals during a tapasciata. I did not have a Garmin Workout
    #  nor Garmin Intervals because I did not have a plan. But I pressed the lap
    #  button (bottom right) at the start and at the end of each interval but then
    #  during the 4th fast interval I got stopped after 1500m (cause I took the wrong
    #  way) and I deleted the lap on the watch. Garmin Connect created the right typed
    #  splits, but not for the interrupted interval, so it is better if I use
    #  autodetection for this run.
    # def test_garmin_workout_long_run_with_intervals(self):
    #     activity = TEST_ACTIVITIES[7]
    #     p = PlotIntervalRunApiCmd(
    #         activity["garmin_activity_id"],
    #         intervals_plan="1x 1000m+-50m@FAST 1000m+-100m@SLOW 2000m+-50m@FAST 1000m+-100m@SLOW 1000m+-50m@FAST 1000m+-50m@SLOW 1500m+-50m@FAST 1000m+-100m@SLOW 1000m+-50m@FAST 1000m+-50m@SLOW 2000m+-50m@FAST 2200m+-100m@SLOW",
    #         do_use_garmin_typed_splits=False,
    #         pace_plot_clip_x_axis_sec=None,
    #         pace_plot_clip_y_axis_perc=(0.0, 1),
    #         time_or_pace_bars_plot=PlotIntervalRunApiCmd.TIME_OR_PACE_BARS_ENUM.PACE_ACTIVE__PACE_RECOVERY,
    #         title=activity["title"],
    #         garmin_connect_token_manager=self.garmin_token_mgr,
    #     )
    #     p.plot(
    #         save_to_png_file_path=self.png_file_root
    #         / f"{inspect.currentframe().f_code.co_qualname}.png"
    #     )

    def test_garmin_intervals_8x_2min_fast_2min_slow(self):
        activity = TEST_ACTIVITIES[8]

        p = PlotIntervalRunApiCmd(
            f"g-{activity['garmin_activity_id']}",
            intervals_plan="8x 120s@FAST 120s@SLOW",
            do_use_garmin_typed_splits=True,
            # pace_plot_clip_x_axis_sec=None,
            pace_plot_clip_y_axis_perc=(0.01, 25),
            time_or_pace_bars_plot=PlotIntervalRunApiCmd.TIME_OR_PACE_BARS_ENUM.PACE_ACTIVE__PACE_RECOVERY,
            title=activity["title"],
            garmin_connect_token_manager=self.garmin_token_mgr,
            # figure_size=(10, 8),
        )
        p.plot(
            save_to_png_file_path=self.png_file_root
            / f"{inspect.currentframe().f_code.co_qualname}.png"
        )

    def test_garmin_workout_5x1500m(self):
        activity = TEST_ACTIVITIES[9]
        p = PlotIntervalRunApiCmd(
            f"g-{activity['garmin_activity_id']}",
            intervals_plan="5x 1500m@FAST 180s+-60s@REST",
            do_use_garmin_typed_splits=True,
            # pace_plot_clip_x_axis_sec=None,
            # pace_plot_clip_y_axis_perc=(0.01, 25),
            time_or_pace_bars_plot=PlotIntervalRunApiCmd.TIME_OR_PACE_BARS_ENUM.PACE_ACTIVE__TIME_REST,
            title=activity["title"],
            garmin_connect_token_manager=self.garmin_token_mgr,
            # figure_size=(10, 8),
        )
        p.plot(
            save_to_png_file_path=self.png_file_root
            / f"{inspect.currentframe().f_code.co_qualname}.png"
        )

    def test_garmin_workout_5x1000m(self):
        activity = TEST_ACTIVITIES[10]
        p = PlotIntervalRunApiCmd(
            f"g-{activity['garmin_activity_id']}",
            intervals_plan="5x 1000m@FAST 300s+-240s@REST",
            do_use_garmin_typed_splits=True,
            # pace_plot_clip_x_axis_sec=None,
            # pace_plot_clip_y_axis_perc=(0.01, 25),
            # time_or_pace_bars_plot=PlotIntervalRunApiCmd.TIME_OR_PACE_BARS_ENUM.PACE_ACTIVE__TIME_REST,
            title=activity["title"],
            garmin_connect_token_manager=self.garmin_token_mgr,
            # figure_size=(10, 8),
        )
        p.plot(
            save_to_png_file_path=self.png_file_root
            / f"{inspect.currentframe().f_code.co_qualname}.png"
        )

    def test_garmin_workout_7x1000m(self):
        activity = TEST_ACTIVITIES[11]
        p = PlotIntervalRunApiCmd(
            f"g-{activity['garmin_activity_id']}",
            intervals_plan="7x 1000m+-11m@FAST 120s+-65s@REST",
            do_use_garmin_typed_splits=True,
            # pace_plot_clip_x_axis_sec=None,
            # pace_plot_clip_y_axis_perc=(0.01, 25),
            # time_or_pace_bars_plot=PlotIntervalRunApiCmd.TIME_OR_PACE_BARS_ENUM.PACE_ACTIVE__TIME_REST,
            title=activity["title"],
            garmin_connect_token_manager=self.garmin_token_mgr,
            # figure_size=(10, 8),
        )
        p.plot(
            save_to_png_file_path=self.png_file_root
            / f"{inspect.currentframe().f_code.co_qualname}.png"
        )

    # # TODO this is a test for a future feature: interval by distance plan.
    # def test_dist_plan_1x5000m(self):
    #     activity = TEST_ACTIVITIES[12]
    #     p = PlotIntervalRunApiCmd(
    #         f"g-{activity['garmin_activity_id']}",
    #         intervals_plan="DIST 2440-7425@FAST",  # TODO
    #         do_use_garmin_typed_splits=True,
    #         pace_plot_clip_x_axis_sec=(60, 60),
    #         pace_plot_clip_y_axis_perc=(1, 32),
    #         # time_or_pace_bars_plot=PlotIntervalRunApiCmd.TIME_OR_PACE_BARS_ENUM.PACE_ACTIVE__TIME_REST,
    #         title=activity["title"],
    #         garmin_connect_token_manager=self.garmin_token_mgr,
    #         # figure_size=(10, 8),
    #     )
    #     p.plot(
    #         save_to_png_file_path=self.png_file_root
    #         / f"{inspect.currentframe().f_code.co_qualname}.png"
    #     )
