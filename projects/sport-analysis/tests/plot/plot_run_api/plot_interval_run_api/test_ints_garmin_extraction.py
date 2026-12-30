import inspect

import pytest
from garmin_connect_client import GarminConnectClient
from garmin_connect_client.garmin_connect_token_managers import (
    FakeTestGarminConnectTokenManager,
    FileGarminConnectTokenManager,
)

from sport_analysis.conf.settings_module import ROOT_DIR
from sport_analysis.plot.plot_run_api.plot_interval_run_api.ints_garmin_extraction import (
    ExtractError,
    GarminIntervalsExtractor,
)
from sport_analysis.plot.plot_run_api.plot_interval_run_api.ints_plan import (
    IntervalSpecs,
    IntervalsPlan,
)
from sport_analysis.plot.plot_run_api.plot_interval_run_api.plot_interval_run_api_cmd import (
    PlotIntervalRunApiCmd,
)
from tests.conftest import is_vcr_enabled, is_vcr_record_mode

TEST_ACTIVITIES = [
    # Note: The run classes not included here were done without Garmin Workout nor
    #  Garmin Intervals.
    #
    # 0. Run class #3, with Garmin Intervals.
    dict(
        title="8x1000m",
        strava_activity_id=20301159589,
        garmin_activity_id=24473738940,
        start_date="2026-09-23",
    ),
    # 1. Run class #4, with Garmin Intervals.
    dict(
        title="12x 2min fast, 1min slow",
        strava_activity_id=20423643019,
        garmin_activity_id=24581914277,
        start_date="2026-10-02",
    ),
    # 2. Run class #5, with Garmin Intervals.
    dict(
        title="10x500m",
        strava_activity_id=20493120721,
        garmin_activity_id=24643772904,
        start_date="2026-10-07",
    ),
    # 3. Run class #6, with Garmin Workout.
    dict(
        title="7x 2min fast, 1min slow, 1min fast, 1min slow",
        strava_activity_id=20612583657,
        garmin_activity_id=24748817092,
        start_date="2026-10-16",
    ),
    # 4. Run class #8, with Garmin Workout.
    dict(
        title="8x800m (400m medium, 400m fast)",
        strava_activity_id=20769659368,
        garmin_activity_id=24885760642,
        start_date="2026-10-28",
    ),
    # 5. Run class #9, with Garmin Workout.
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
    # 6. Run class #10, with Garmin Intervals.
    dict(
        title="5x1500m",
        strava_activity_id=20951275241,
        garmin_activity_id=25047251442,
        start_date="2026-11-11",
    ),
    # 7. 5x1000m in Verdellino, with Garmin Workout.
    dict(
        title="5x1000m",
        strava_activity_id=17977231593,
        garmin_activity_id=22407239690,
        start_date="2026-04-04",
    ),
]

FILE_TESTED_PATH = inspect.getfile(PlotIntervalRunApiCmd)


class TestGarminIntervalsExtractor:
    def setup_method(self):
        garmin_token_mgr = (
            # Use the regular file token manager when recording vcr episodes.
            FileGarminConnectTokenManager(
                token_file_path=ROOT_DIR / "garmin-connect-token.json"
            )
            if is_vcr_record_mode() or not is_vcr_enabled()
            # And using a fake test token (expiration in 3999) when replaying episodes.
            else FakeTestGarminConnectTokenManager()
        )
        self.garmin = GarminConnectClient(token_manager=garmin_token_mgr)
        self.png_file_root = ROOT_DIR / "tests" / "test-output-images"

    def _get_activity_typed_splits(self, garmin_activity_id):
        return self.garmin.get_activity_typed_splits(garmin_activity_id)

    def test_garmin_workout_8x1000m(self):
        activity = TEST_ACTIVITIES[0]
        typed_splits_resp = self._get_activity_typed_splits(
            activity["garmin_activity_id"]
        )
        intervals_plan = IntervalsPlan.make_from_string(
            "8x 1000m+-11m@FAST|PACE+TIME|HR_MAM 180s+-60s@REST|PACE+PACE_DROP|HR_DROP"
        )
        extractor = GarminIntervalsExtractor(
            typed_splits_resp=typed_splits_resp,
            interval_specs_sequence=intervals_plan.interval_specs_sequence,
        )
        intervals = extractor.extract_intervals()

        assert len(intervals) == len(intervals_plan.interval_specs_sequence)
        # -1 because the last interval is just a long cooldown, usually longer
        #  than the last on ein the specs.
        for i in range(len(intervals_plan.interval_specs_sequence) - 1):
            assert GarminIntervalsExtractor.does_typed_split_match_specs(
                intervals[i], intervals[i]["interval_specs"]
            )

    def test_garmin_intervals_12x_2min_fast_1min_slow(self):
        activity = TEST_ACTIVITIES[1]
        typed_splits_resp = self._get_activity_typed_splits(
            activity["garmin_activity_id"]
        )
        intervals_plan = IntervalsPlan.make_from_string(
            "12x 120s@FAST|PACE+TIME|HR_MAM 60s@SLOW|PACE+PACE_DROP|HR_DROP"
        )
        extractor = GarminIntervalsExtractor(
            typed_splits_resp=typed_splits_resp,
            interval_specs_sequence=intervals_plan.interval_specs_sequence,
        )
        intervals = extractor.extract_intervals()

        assert len(intervals) == len(intervals_plan.interval_specs_sequence)
        # -1 because the last interval is just a long cooldown, usually longer
        #  than the last on ein the specs.
        for i in range(len(intervals_plan.interval_specs_sequence) - 1):
            assert GarminIntervalsExtractor.does_typed_split_match_specs(
                intervals[i], intervals[i]["interval_specs"]
            )

    def test_garmin_workout_10x500m(self):
        activity = TEST_ACTIVITIES[2]
        typed_splits_resp = self._get_activity_typed_splits(
            activity["garmin_activity_id"]
        )
        intervals_plan = IntervalsPlan.make_from_string(
            "10x 500m+-11m@FAST|PACE+TIME|HR_MAM 180s+-60s@REST|TIME|HR_DROP"
        )
        extractor = GarminIntervalsExtractor(
            typed_splits_resp=typed_splits_resp,
            interval_specs_sequence=intervals_plan.interval_specs_sequence,
        )
        intervals = extractor.extract_intervals()

        assert len(intervals) == len(intervals_plan.interval_specs_sequence)
        # -1 because the last interval is just a long cooldown, usually longer
        #  than the last on ein the specs.
        for i in range(len(intervals_plan.interval_specs_sequence) - 1):
            assert GarminIntervalsExtractor.does_typed_split_match_specs(
                intervals[i], intervals[i]["interval_specs"]
            )

    def test_garmin_intervals_7x_2min_fast_1min_slow_1min_fast_1min_slow(self):
        activity = TEST_ACTIVITIES[3]
        typed_splits_resp = self._get_activity_typed_splits(
            activity["garmin_activity_id"]
        )
        intervals_plan = IntervalsPlan.make_from_string(
            "7x 120s@FAST|PACE+TIME|HR_MAM 60s@SLOW|PACE|HR_DROP 60s@FAST 60s@SLOW"
        )
        extractor = GarminIntervalsExtractor(
            typed_splits_resp=typed_splits_resp,
            interval_specs_sequence=intervals_plan.interval_specs_sequence,
        )
        intervals = extractor.extract_intervals()

        assert len(intervals) == len(intervals_plan.interval_specs_sequence)
        # -1 because the last interval is just a long cooldown, usually longer
        #  than the last on ein the specs.
        for i in range(len(intervals_plan.interval_specs_sequence) - 1):
            assert GarminIntervalsExtractor.does_typed_split_match_specs(
                intervals[i], intervals[i]["interval_specs"]
            )

    def test_garmin_workout_8x800m_with_400m_medium_400m_fast(self):
        activity = TEST_ACTIVITIES[4]
        typed_splits_resp = self._get_activity_typed_splits(
            activity["garmin_activity_id"]
        )
        intervals_plan = IntervalsPlan.make_from_string(
            "8x 400m@MEDIUM 400m+-11m@FAST|PACE+TIME|HR_MAM 180s+-60s@REST"
        )
        extractor = GarminIntervalsExtractor(
            typed_splits_resp=typed_splits_resp,
            interval_specs_sequence=intervals_plan.interval_specs_sequence,
        )
        intervals = extractor.extract_intervals()

        assert len(intervals) == len(intervals_plan.interval_specs_sequence)
        # -1 because the last interval is just a long cooldown, usually longer
        #  than the last on ein the specs.
        for i in range(len(intervals_plan.interval_specs_sequence) - 1):
            assert GarminIntervalsExtractor.does_typed_split_match_specs(
                intervals[i], intervals[i]["interval_specs"]
            )

    def test_garmin_intervals_8x_2min_fast_2min_slow(self):
        activity = TEST_ACTIVITIES[5]
        typed_splits_resp = self._get_activity_typed_splits(
            activity["garmin_activity_id"]
        )
        intervals_plan = IntervalsPlan.make_from_string(
            "8x 120s@FAST|PACE+TIME|HR_MAM 120s@SLOW"
        )
        extractor = GarminIntervalsExtractor(
            typed_splits_resp=typed_splits_resp,
            interval_specs_sequence=intervals_plan.interval_specs_sequence,
        )
        intervals = extractor.extract_intervals()

        assert len(intervals) == len(intervals_plan.interval_specs_sequence)
        # -1 because the last interval is just a long cooldown, usually longer
        #  than the last on ein the specs.
        for i in range(len(intervals_plan.interval_specs_sequence) - 1):
            assert GarminIntervalsExtractor.does_typed_split_match_specs(
                intervals[i], intervals[i]["interval_specs"]
            )

    def test_garmin_workout_5x1500m(self):
        activity = TEST_ACTIVITIES[6]
        typed_splits_resp = self._get_activity_typed_splits(
            activity["garmin_activity_id"]
        )
        intervals_plan = IntervalsPlan.make_from_string(
            "5x 1500m@FAST|PACE+TIME|HR_MAM 180s+-60s@REST"
        )
        extractor = GarminIntervalsExtractor(
            typed_splits_resp=typed_splits_resp,
            interval_specs_sequence=intervals_plan.interval_specs_sequence,
        )
        intervals = extractor.extract_intervals()

        assert len(intervals) == len(intervals_plan.interval_specs_sequence)
        # -1 because the last interval is just a long cooldown, usually longer
        #  than the last on ein the specs.
        for i in range(len(intervals_plan.interval_specs_sequence) - 1):
            assert GarminIntervalsExtractor.does_typed_split_match_specs(
                intervals[i], intervals[i]["interval_specs"]
            )

    def test_garmin_workout_5x1000m(self):
        activity = TEST_ACTIVITIES[7]
        typed_splits_resp = self._get_activity_typed_splits(
            activity["garmin_activity_id"]
        )
        intervals_plan = IntervalsPlan.make_from_string(
            "5x 1000m@FAST|PACE+TIME|HR_MAM 300s+-240s@REST"
        )
        extractor = GarminIntervalsExtractor(
            typed_splits_resp=typed_splits_resp,
            interval_specs_sequence=intervals_plan.interval_specs_sequence,
        )
        intervals = extractor.extract_intervals()

        assert len(intervals) == len(intervals_plan.interval_specs_sequence)
        # -1 because the last interval is just a long cooldown, usually longer
        #  than the last on ein the specs.
        for i in range(len(intervals_plan.interval_specs_sequence) - 1):
            assert GarminIntervalsExtractor.does_typed_split_match_specs(
                intervals[i], intervals[i]["interval_specs"]
            )

    def test_n_splits_less_than_expected(self):
        activity = TEST_ACTIVITIES[0]
        typed_splits_resp = self._get_activity_typed_splits(
            activity["garmin_activity_id"]
        )

        # Find the 1st INTERVAL_ACTIVE split and delete it so it will result in the
        #  wrong number of splits.
        for i, split in enumerate(typed_splits_resp.splits):
            if split["type"] == "INTERVAL_ACTIVE":
                break
        typed_splits_resp.data["splits"] = typed_splits_resp.data["splits"][i + 1 :]

        intervals_plan = IntervalsPlan.make_from_string(
            "8x 1000m+-11m@FAST|PACE+TIME|HR_MAM 180s+-60s@REST"
        )
        extractor = GarminIntervalsExtractor(
            typed_splits_resp=typed_splits_resp,
            interval_specs_sequence=intervals_plan.interval_specs_sequence,
        )
        with pytest.raises(ExtractError) as exc:
            extractor.extract_intervals()
        assert (
            "Garmin Intervals is less than the number of intervals in the plan"
            in str(exc.value)
        )

    def test_cannot_extract_the_first_interval(self):
        activity = TEST_ACTIVITIES[0]
        typed_splits_resp = self._get_activity_typed_splits(
            activity["garmin_activity_id"]
        )

        # Find all INTERVAL_ACTIVE split and change them to INTERVAL_REST so the 1st
        #  interval will not get identified.
        for split in typed_splits_resp.splits:
            if split["type"] == "INTERVAL_ACTIVE":
                split["type"] = "INTERVAL_REST"

        intervals_plan = IntervalsPlan.make_from_string(
            "8x 1000m+-11m@FAST|PACE+TIME|HR_MAM 180s+-60s@REST"
        )
        extractor = GarminIntervalsExtractor(
            typed_splits_resp=typed_splits_resp,
            interval_specs_sequence=intervals_plan.interval_specs_sequence,
        )
        with pytest.raises(ExtractError) as exc:
            extractor.extract_intervals()
        assert "Couldn't extract the 1st interval from the typed splits" in str(
            exc.value
        )

    def test_n_splits_after_1st_one_less_than_expected(self):
        activity = TEST_ACTIVITIES[0]
        typed_splits_resp = self._get_activity_typed_splits(
            activity["garmin_activity_id"]
        )

        # Find the 1st INTERVAL_ACTIVE split and change its distance to 3000 so it
        #  will not get identified as the 1st interval. So the 3rd split will be
        #  identified as the 1st interval resulting in the wrong n of splits.
        for i, split in enumerate(typed_splits_resp.splits):
            if split["type"] == "INTERVAL_ACTIVE":
                break
        typed_splits_resp.data["splits"][i]["distance"] = 3000

        intervals_plan = IntervalsPlan.make_from_string(
            "8x 1000m+-11m@FAST|PACE+TIME|HR_MAM 180s+-60s@REST"
        )
        extractor = GarminIntervalsExtractor(
            typed_splits_resp=typed_splits_resp,
            interval_specs_sequence=intervals_plan.interval_specs_sequence,
        )
        with pytest.raises(ExtractError) as exc:
            extractor.extract_intervals()
        assert (
            "Garmin Intervals, following the 1st interval identified, is less than the number of intervals in the plan"
            in str(exc.value)
        )

    def test_nth_split_does_not_match_the_specs(self):
        activity = TEST_ACTIVITIES[0]
        typed_splits_resp = self._get_activity_typed_splits(
            activity["garmin_activity_id"]
        )

        # Find the 1st INTERVAL_ACTIVE split, then the 8th split after that and
        #  change its distance to 3000 so it will not match the specs in the plan.
        for i, split in enumerate(typed_splits_resp.splits):
            if split["type"] == "INTERVAL_ACTIVE":
                break
        typed_splits_resp.data["splits"][i + 8]["distance"] = 3000

        intervals_plan = IntervalsPlan.make_from_string(
            "8x 1000m+-11m@FAST|PACE+TIME|HR_MAM 180s+-60s@REST"
        )
        extractor = GarminIntervalsExtractor(
            typed_splits_resp=typed_splits_resp,
            interval_specs_sequence=intervals_plan.interval_specs_sequence,
        )
        with pytest.raises(ExtractError) as exc:
            extractor.extract_intervals()
        assert "The typed split #4 does not match the specs in the plan" in str(
            exc.value
        )

    def test_interval_specs_key(self):
        activity = TEST_ACTIVITIES[7]
        typed_splits_resp = self._get_activity_typed_splits(
            activity["garmin_activity_id"]
        )
        intervals_plan = IntervalsPlan.make_from_string(
            "2x 1000m@FAST|PACE+TIME|HR_MAM 300s+-240s@REST"
        )
        extractor = GarminIntervalsExtractor(
            typed_splits_resp=typed_splits_resp,
            interval_specs_sequence=intervals_plan.interval_specs_sequence,
        )
        intervals = extractor.extract_intervals()

        assert (
            intervals[0]["interval_specs"]
            == intervals[2]["interval_specs"]
            == IntervalSpecs(
                length_value=1000,
                length_unit="m",
                length_tolerance=0,
                speed="FAST",
                group_id=0,
                original_text="1000m@FAST|PACE+TIME|HR_MAM",
            )
        )
        assert (
            intervals[1]["interval_specs"]
            == intervals[3]["interval_specs"]
            == IntervalSpecs(
                length_value=300,
                length_unit="s",
                length_tolerance=240,
                speed="REST",
                group_id=1,
                original_text="300s+-240s@REST",
            )
        )
