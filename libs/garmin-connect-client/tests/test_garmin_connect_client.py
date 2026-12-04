from datetime import datetime
from statistics import mean

import pytest
from strava_client.strava_token_managers import (
    AwsParameterStoreStravaTokenManager,
    FakeTestStravaTokenManager,
)

from garmin_connect_client import (
    ActivityTypeUnknown,
    GarminConnectClient,
    MetricsCountReminder,
)
from garmin_connect_client.garmin_connect_token_managers import (
    FakeTestGarminConnectTokenManager,
    FileGarminConnectTokenManager,
)

from .conftest import is_vcr_enabled, is_vcr_record_mode

TEST_ACTIVITIES = [
    # 0.
    dict(
        title="Bike, Selvino and Salmezza",
        # strava_activity_id=14038286532,
        garmin_activity_id=18689027868,
        start_date="2025-03-31",
    ),
    # 1.
    dict(
        title="Bike, Selvino and Salmezza - Selvino record with road bike",
        # strava_activity_id=11681601053,
        garmin_activity_id=15974223178,
        start_date="2024-06-18",
    ),
    # 2.
    dict(
        title="Run, Milano21",
        # strava_activity_id=10283002244,
        garmin_activity_id=12877651519,
        start_date="2023-11-26",
    ),
    # 3.
    dict(
        title="Bike, 1st Sellaronda - long activity with many pauses, with HRM dual",
        # strava_activity_id=9240064780,
        garmin_activity_id=11313479371,
        start_date="2023-06-10",
    ),
    # 4.
    dict(
        title="Snowboarding - never paused the watch, but many not moving times",
        # strava_activity_id=13983015686,
        garmin_activity_id=18633237715,
        start_date="2025-03-25",
    ),
    # 5.
    # It was a 5x40s but I messed up with the first interval, pressing the
    #  lap button by mistake, so I pressed it again.
    dict(
        title="Bike - Selvino 5x40s",
        # strava_activity_id=14211292173,
        garmin_activity_id=18861865288,
        start_date="2025-04-18",
    ),
    # 6.
    dict(
        title="Run - Limone Sunset Running Race",
        # strava_activity_id=13956710205,
        garmin_activity_id=18606916834,
        start_date="2025-03-22",
    ),
    # 7.
    dict(
        title="Run - 6x300m con HRM 200",
        # strava_activity_id=0,
        garmin_activity_id=18923007987,
        start_date="2025-04-24",
    ),
]


class TestListActivities:
    def setup_method(self):
        self.token_mgr = (
            # Use the regular file token manager when recording vcr episodes.
            FileGarminConnectTokenManager()
            if is_vcr_record_mode() or not is_vcr_enabled()
            # And using a fake test token (expiration in 3999) when replaying episodes.
            else FakeTestGarminConnectTokenManager()
        )

    def test_happy_flow(self):
        client = GarminConnectClient(self.token_mgr)
        response = client.list_activities("2025-03-22")
        activities = list(response.get_activities())
        assert len(activities) == 2
        assert activities[0]["activityId"] == 18603794245
        assert activities[0]["activityName"] == "Strength"
        assert activities[1]["activityId"] == 18606916834
        assert activities[1]["activityName"] == "Limone Piemonte Trail Running"

    def test_datetime(self):
        client = GarminConnectClient(self.token_mgr)
        response = client.list_activities(datetime(2025, 3, 22))
        activities = list(response.get_activities())
        assert len(activities) == 2

        assert activities[0]["activityId"] == 18603794245
        assert activities[0]["activityName"] == "Strength"
        assert activities[1]["activityId"] == 18606916834
        assert activities[1]["activityName"] == "Limone Piemonte Trail Running"

    def test_ensure_avg_hr_same_as_in_get_activity_summary(self):
        """
        The goal of this test is to ensure that the avg HR
         return by client.list_activities(<date>)
         is the same as the one in client.get_activity_summary(<id>).
        """
        client = GarminConnectClient(self.token_mgr)
        for test_activity in TEST_ACTIVITIES[:7]:
            response = client.list_activities(test_activity["start_date"])
            activities = list(response.get_activities())
            found = False
            for a in activities:
                if a["activityId"] == test_activity["garmin_activity_id"]:
                    found = a
                    break
            assert found

            # Get the summary.
            response = client.get_activity_summary(found["activityId"])
            assert found["averageHR"] == response.summary["averageHR"]


class TestGetActivitySummary:
    def setup_method(self):
        self.token_mgr = (
            # Use the regular file token manager when recording vcr episodes.
            FileGarminConnectTokenManager()
            if is_vcr_record_mode() or not is_vcr_enabled()
            # And using a fake test token (expiration in 3999) when replaying episodes.
            else FakeTestGarminConnectTokenManager()
        )

    def test_happy_flow(self):
        client = GarminConnectClient(self.token_mgr)
        activity_id = 18606916834
        response = client.get_activity_summary(activity_id)
        assert response.data["activityId"] == activity_id
        assert response.data["activityName"] == "Limone Piemonte Trail Running"

    def test_ensure_hr_avg_min_max_match_the_computed_from_streams(self):
        """
        The goal of this test is to ensure that the HR avg|max|min returned by
         the method get_activity_summary(<id>)
         are very close to the one I can compute directly from the HR stream dataset.
        """
        client = GarminConnectClient(self.token_mgr)
        for test_activity in TEST_ACTIVITIES[:7]:
            activity_id = test_activity["garmin_activity_id"]

            response = client.get_activity_summary(activity_id)
            avg_hr_summary = response.summary["averageHR"]
            max_hr_summary = response.summary["maxHR"]
            min_hr_summary = response.summary["minHR"]

            # Compute those values from the streams.
            response = client.get_activity_details(
                activity_id,
                max_metrics_data_count=100 * 1000,
                do_include_polyline=False,
                # max_polyline_count: int = 4000,
                do_keep_raw_data=False,
            )
            hr_stream = response.get_heartrate_stream(do_remove_none_values=True)
            avg_hr_computed = mean(hr_stream)
            max_hr_computed = max(hr_stream)
            min_hr_computed = min(hr_stream)

            assert abs(avg_hr_summary - avg_hr_computed) < 6
            assert abs(max_hr_summary - max_hr_computed) <= 1
            assert min_hr_summary == min_hr_computed

    def test_has_heart_rate_monitor_new_hrm_200(self):
        client = GarminConnectClient(self.token_mgr)
        response = client.get_activity_summary(TEST_ACTIVITIES[7]["garmin_activity_id"])
        assert response.has_heart_rate_monitor() is True

    def test_has_heart_rate_monitor_old_hrm_dual(self):
        client = GarminConnectClient(self.token_mgr)
        response = client.get_activity_summary(TEST_ACTIVITIES[3]["garmin_activity_id"])
        assert response.has_heart_rate_monitor() is True

    def test_has_NOT_heart_rate_monitor(self):
        client = GarminConnectClient(self.token_mgr)
        response = client.get_activity_summary(TEST_ACTIVITIES[0]["garmin_activity_id"])
        assert response.has_heart_rate_monitor() is False


class TestGetActivityDetails:
    def setup_method(self):
        self.token_mgr = (
            # Use the regular file token manager when recording vcr episodes.
            FileGarminConnectTokenManager()
            if is_vcr_record_mode() or not is_vcr_enabled()
            # And using a fake test token (expiration in 3999) when replaying episodes.
            else FakeTestGarminConnectTokenManager()
        )

    def test_happy_flow(self):
        client = GarminConnectClient(self.token_mgr)
        activity_id = 18606916834
        response = client.get_activity_details(
            activity_id,
            max_metrics_data_count=50,
            do_include_polyline=False,
            # max_polyline_count: int = 4000,
            do_keep_raw_data=False,
        )
        assert response.activity_id == activity_id
        assert response.original_dataset_size == 4179
        assert response.streams_size == 75
        assert len(response.get_elapsed_time_stream()) == 75
        assert len(response.get_moving_time_stream()) == 75
        assert len(response.get_non_paused_time_stream()) == 75
        assert len(response.get_ts_stream()) == 75
        assert len(response.get_distance_stream()) == 75
        assert len(response.get_speed_stream()) == 75
        assert len(response.get_lat_stream()) == 75
        assert len(response.get_lng_stream()) == 75
        assert len(response.get_altitude_stream()) == 75
        assert len(response.get_heartrate_stream()) == 75
        assert response.get_elapsed_time_stream()[3] == 17.0

        for i in range(len(response.get_elapsed_time_stream())):
            assert (
                response.get_non_paused_time_stream()[i]
                == response.get_elapsed_time_stream()[i]
            )

    def test_check_for_none_values_in_streams(self):
        """
        The goal fo this test is to check which streams can contain None values.
        And what I found is that None values can be found in:
            heartrate_stream
            speed_stream
            lat_stream
            lng_stream
        """
        client = GarminConnectClient(self.token_mgr)
        for test_activity in TEST_ACTIVITIES[:7]:
            activity_id = test_activity["garmin_activity_id"]
            response = client.get_activity_details(
                activity_id,
                max_metrics_data_count=100 * 1000,
                do_include_polyline=False,
                # max_polyline_count: int = 4000,
                do_keep_raw_data=False,
            )

            for n in response._all_stream_names:
                stream_data = getattr(response, f"get{n}")()
                assert stream_data
                for x in stream_data:
                    try:
                        assert x is not None
                    except AssertionError:
                        if n not in (
                            "_heartrate_stream",
                            "_speed_stream",
                            "_lat_stream",
                            "_lng_stream",
                        ):
                            raise
                        break

    def test_ensure_stream_data_size_match_original_data_size(self):
        client = GarminConnectClient(self.token_mgr)
        for test_activity in TEST_ACTIVITIES[:7]:
            activity_id = test_activity["garmin_activity_id"]
            response = client.get_activity_details(
                activity_id,
                max_metrics_data_count=100 * 1000,
                do_include_polyline=False,
                # max_polyline_count: int = 4000,
                do_keep_raw_data=False,
            )

            for n in response._all_stream_names:
                stream_data = getattr(response, f"get{n}")()
                assert stream_data
                assert (
                    len(stream_data)
                    == response.original_dataset_size
                    == response.streams_size
                )

    def test_streams_segment_by_distance(self):
        client = GarminConnectClient(self.token_mgr)
        activity_id = 18606916834
        response = client.get_activity_details(
            activity_id,
            max_metrics_data_count=50,
            do_include_polyline=False,
            # max_polyline_count: int = 4000,
            do_keep_raw_data=False,
        )
        assert response.activity_id == activity_id
        assert response.original_dataset_size == 4179
        assert response.streams_size == 75

        assert len(response.get_ts_stream()) == 75
        assert (
            len(
                response.get_ts_stream(
                    segment_start_meters=500, segment_end_meters=5000
                )
            )
            == 26
        )
        assert len(response.get_elapsed_time_stream()) == 75
        assert (
            len(
                response.get_elapsed_time_stream(
                    segment_start_meters=500, segment_end_meters=5000
                )
            )
            == 26
        )
        assert len(response.get_non_paused_time_stream()) == 75
        assert (
            len(
                response.get_non_paused_time_stream(
                    segment_start_meters=500, segment_end_meters=5000
                )
            )
            == 26
        )
        assert len(response.get_moving_time_stream()) == 75
        assert (
            len(
                response.get_moving_time_stream(
                    segment_start_meters=500, segment_end_meters=5000
                )
            )
            == 26
        )
        assert len(response.get_distance_stream()) == 75
        assert (
            len(
                response.get_distance_stream(
                    segment_start_meters=500, segment_end_meters=5000
                )
            )
            == 26
        )
        assert len(response.get_speed_stream()) == 75
        assert (
            len(
                response.get_speed_stream(
                    segment_start_meters=500, segment_end_meters=5000
                )
            )
            == 26
        )
        assert len(response.get_lat_stream()) == 75
        assert (
            len(
                response.get_lat_stream(
                    segment_start_meters=500, segment_end_meters=5000
                )
            )
            == 26
        )
        assert len(response.get_lng_stream()) == 75
        assert (
            len(
                response.get_lng_stream(
                    segment_start_meters=500, segment_end_meters=5000
                )
            )
            == 26
        )
        assert len(response.get_altitude_stream()) == 75
        assert (
            len(
                response.get_altitude_stream(
                    segment_start_meters=500, segment_end_meters=5000
                )
            )
            == 26
        )
        assert len(response.get_heartrate_stream()) == 75
        assert (
            len(
                response.get_heartrate_stream(
                    segment_start_meters=500, segment_end_meters=5000
                )
            )
            == 26
        )

    def test_with_100_polyline(self):
        client = GarminConnectClient(self.token_mgr)
        activity_id = 21201295638  # Fara Gera d'Adda Running.
        response = client.get_activity_details(
            activity_id,
            max_metrics_data_count=50,
            do_include_polyline=True,
            max_polyline_count=100,
            do_keep_raw_data=True,
        )
        polyline_count = len(response.data["geoPolylineDTO"]["polyline"])
        assert abs(polyline_count - 100) < 10

    def test_with_4000_polyline(self):
        client = GarminConnectClient(self.token_mgr)
        activity_id = 19360781587  # Sellaronda.
        response = client.get_activity_details(
            activity_id,
            max_metrics_data_count=50,
            do_include_polyline=True,
            max_polyline_count=4000,
            do_keep_raw_data=True,
        )
        polyline_count = len(response.data["geoPolylineDTO"]["polyline"])
        assert polyline_count == 2858

    def test_with_no_polyline(self):
        client = GarminConnectClient(self.token_mgr)
        activity_id = 21201295638  # Fara Gera d'Adda Running.
        response = client.get_activity_details(
            activity_id,
            max_metrics_data_count=50,
            do_include_polyline=False,
            # max_polyline_count=100,
            do_keep_raw_data=True,
        )
        polyline_count = len(response.data["geoPolylineDTO"]["polyline"])
        assert polyline_count == 1


class TestDownloadFitContent:
    def setup_method(self):
        self.token_mgr = (
            # Use the regular file token manager when recording vcr episodes.
            FileGarminConnectTokenManager()
            if is_vcr_record_mode() or not is_vcr_enabled()
            # And using a fake test token (expiration in 3999) when replaying episodes.
            else FakeTestGarminConnectTokenManager()
        )

    def test_happy_flow(self):
        client = GarminConnectClient(self.token_mgr)
        # activity_id = 18606916834  # Limone.
        activity_id = 18861865288  # Selvino 5x40s.
        response = client.download_fit_content(activity_id)
        hr_stream = response.get_stream("heart_rate")
        assert hr_stream

    # Slow tests are skipped by default, but can be run with: pytest -m slow tests/
    @pytest.mark.slow
    def test_ensure_same_data_as_in_get_activity_details(self):
        """
        The goal of this test is to ensure that the method download_fit_content()
         is useless because it returns exactly the same data as get_activity_details()
         which is better because it returns also other data.
        """
        client = GarminConnectClient(self.token_mgr)

        for activity in TEST_ACTIVITIES:
            activity_id = activity["garmin_activity_id"]

            # Get the HR stream with `download_fit_content()`.
            response = client.download_fit_content(activity_id)
            fit_hr_stream = response.get_stream("heart_rate")

            # Get the HR stream with `get_activity_details()`.
            response = client.get_activity_details(
                activity_id,
                max_metrics_data_count=100 * 1000,
                do_include_polyline=False,
            )
            details_hr_stream = response.get_heartrate_stream()
            details_original_dataset_size = response.original_dataset_size
            details_streams_size = response.streams_size

            # Ensure that all streams sizes in `get_activity_details()` are
            #  equal to the original dataset size.
            assert (
                len(details_hr_stream)
                == details_original_dataset_size
                == details_streams_size
            )

            # Remove the None datapoints in the details HR stream.
            details_hr_stream = response.get_heartrate_stream(
                do_remove_none_values=True
            )

            assert fit_hr_stream == details_hr_stream


class TestGetActivityTypedSplits:
    def setup_method(self):
        token_mgr = (
            # Use the regular file token manager when recording vcr episodes.
            FileGarminConnectTokenManager()
            if is_vcr_record_mode() or not is_vcr_enabled()
            # And using a fake test token (expiration in 3999) when replaying episodes.
            else FakeTestGarminConnectTokenManager()
        )
        self.client = GarminConnectClient(token_mgr)

    def test_happy_flow(self):
        activity_id = 18923007987  # 6x300m run.

        response = self.client.get_activity_typed_splits(activity_id)

        active_splits = list(response.get_interval_active_splits())

        assert len(active_splits) == 6

        assert active_splits[0]["distance"] == 300
        assert active_splits[0]["elapsedDuration"] == 49.99
        assert active_splits[0]["averageHR"] == 134.0
        assert active_splits[0]["maxHR"] == 160.0

        assert active_splits[5]["distance"] == 300
        assert active_splits[5]["elapsedDuration"] == 54.165
        assert active_splits[5]["averageHR"] == 134.0
        assert active_splits[5]["maxHR"] == 155.0

    def test_count_active_splits(self):
        """
        The goal of this test is to ensure that for some activities, when I never
         pressed the lap button, still have 1 single INTERVAL_ACTIVE split which is
          the whole activity.
        """
        lengths = []
        for activity in TEST_ACTIVITIES[:7]:
            response = self.client.get_activity_typed_splits(
                activity["garmin_activity_id"]
            )

            active_splits = list(response.get_interval_active_splits())
            lengths.append(len(active_splits))

        assert lengths[0] == 0
        assert lengths[1] == 1
        assert lengths[2] == 1
        assert lengths[3] == 1
        assert lengths[4] == 0
        # It was a 5x40s but I messed up with the first interval, pressing the
        #  lap button by mistake, so I pressed it again.
        assert lengths[5] == 4
        assert lengths[6] == 1

    def test_find_matching_stream_start_and_end_indexes_for_typed_split(self):
        activity_id = 24473738940

        types_split_resp = self.client.get_activity_typed_splits(activity_id)
        details_resp = self.client.get_activity_details(
            activity_id,
            max_metrics_data_count=100_000,
        )
        indexes = list()

        for split in types_split_resp.filter(split_type="KNOWN_INTERVALS"):
            start_ix, end_ix = (
                types_split_resp.find_matching_stream_start_and_end_indexes_for_typed_split(
                    split, details_resp
                )
            )
            indexes.append((start_ix, end_ix))

        assert indexes == [
            (0, 231),
            (232, 384),
            (385, 612),
            (613, 805),
            (806, 1029),
            (1030, 1201),
            (1202, 1432),
            (1433, 1635),
            (1636, 1865),
            (1866, 2063),
            (2064, 2300),
            (2301, 2518),
            (2519, 2740),
            (2741, 2961),
            (2962, 3177),
            (3178, 3546),
        ]

    def test_find_matching_stream_start_and_end_indexes_for_typed_split_low_metrics_count(
        self,
    ):
        activity_id = 24473738940

        types_split_resp = self.client.get_activity_typed_splits(activity_id)
        details_resp = self.client.get_activity_details(
            activity_id,
            max_metrics_data_count=100,
        )

        for split in types_split_resp.filter(split_type="KNOWN_INTERVALS"):
            with pytest.raises(MetricsCountReminder):
                types_split_resp.find_matching_stream_start_and_end_indexes_for_typed_split(
                    split, details_resp
                )


class TestGetActivitySplits:
    def setup_method(self):
        self.token_mgr = (
            # Use the regular file token manager when recording vcr episodes.
            FileGarminConnectTokenManager()
            if is_vcr_record_mode() or not is_vcr_enabled()
            # And using a fake test token (expiration in 3999) when replaying episodes.
            else FakeTestGarminConnectTokenManager()
        )

    def test_sarnico_lovere_with_auto_lap_feature(self):
        # This was a long run when I did not press any lap button, so the auto lap
        #  feature defined a split every 1km automatically.
        client = GarminConnectClient(self.token_mgr)
        activity_id = 18948270166  # Sarnico-Lover run.

        response = client.get_activity_splits(activity_id)

        assert len(response.splits) == 25
        for split in response.splits[:-2]:
            assert split["distance"] == 1000
        assert response.splits[-1]["distance"] == 811.69

    def test_6x300m_with_lap_button_press(self):
        # This was a 6x300m workout, so I pressed the lap button at the beginning of
        #  every 600m.
        client = GarminConnectClient(self.token_mgr)
        activity_id = 18923007987  # 6x300m run.

        response = client.get_activity_splits(activity_id)

        assert len(response.splits) == 18

        # Warm-up with the 1km auto laps.
        assert response.splits[0]["distance"] == 1000
        assert response.splits[1]["distance"] == 1000
        assert 500 < response.splits[2]["distance"] < 1000

        # 5x600m with my lap button press.
        for i in range(3, 12, 2):
            assert response.splits[i]["distance"] == 300
            assert 290 < response.splits[i + 1]["distance"] < 350

        # The 6th 600m with my lap button press.
        assert response.splits[13]["distance"] == 300
        # The cooldown with the 1km auto laps.
        assert response.splits[14]["distance"] == 1000
        assert response.splits[15]["distance"] == 1000
        assert response.splits[16]["distance"] == 1000
        assert 100 < response.splits[17]["distance"] < 1000


class TestGetLatestActivity:
    def setup_method(self):
        self.token_mgr = (
            # Use the regular file token manager when recording vcr episodes.
            FileGarminConnectTokenManager()
            if is_vcr_record_mode() or not is_vcr_enabled()
            # And using a fake test token (expiration in 3999) when replaying episodes.
            else FakeTestGarminConnectTokenManager()
        )

    def test_happy_flow(self):
        client = GarminConnectClient(self.token_mgr)
        response = client.get_latest_activity(
            # nth=2,
            # activity_type="running",
        )
        assert response["activityId"] == 25260297065
        assert response["activityType"]["typeKey"] == "strength_training"

    def test_latest_minus_3(self):
        client = GarminConnectClient(self.token_mgr)
        response = client.get_latest_activity(
            nth=3,
            # activity_type="running",
        )
        assert response["activityId"] == 25218746825
        assert response["activityType"]["typeKey"] == "track_running"

    def test_latest_run_minus_1(self):
        client = GarminConnectClient(self.token_mgr)
        response = client.get_latest_activity(
            nth=1,
            activity_type="running",
        )
        assert response["activityId"] == 25218746825
        assert response["activityType"]["typeKey"] == "track_running"

    def test_activity_type_unknown(self):
        client = GarminConnectClient(self.token_mgr)
        with pytest.raises(ActivityTypeUnknown):
            client.get_latest_activity(
                activity_type="XXX",
            )


class TestSearchActivities:
    def setup_method(self):
        self.token_mgr = (
            # Use the regular file token manager when recording vcr episodes.
            FileGarminConnectTokenManager()
            if is_vcr_record_mode() or not is_vcr_enabled()
            # And using a fake test token (expiration in 3999) when replaying episodes.
            else FakeTestGarminConnectTokenManager()
        )

    def test_happy_flow(self):
        client = GarminConnectClient(self.token_mgr)
        response = client.search_activities(
            text="6x300m",
            day_start="2024-01-01",
            day_end="2025-04-26",
            activity_type="running",
            start_offset=0,
            n_results=10,
        )
        assert len(response.data) == 6
        for activity in response.data:
            assert activity["activityType"]["typeKey"] in ("running", "trail_running")

    def test_1000m_interval(self):
        client = GarminConnectClient(self.token_mgr)
        response = client.search_activities(
            text="10x1000m",
            activity_type="running",
            start_offset=0,
            n_results=20,
        )
        assert response.data[0]["activityName"] == "Verdellino - 5x1000m"
        assert response.data[1]["activityName"] == "Verdellino - 5x1000m"
        assert response.data[2]["activityName"] == "Verdellino - 5x1000m"
        assert response.data[3]["activityName"] == "Verdellino - 5x1000m"
        assert response.data[4]["activityName"] == "Verdellino - 4x1000m"
        # NOTE: this is a 200m!!!!!!!!!!!!!
        # It gets matched because the text includes "10x".
        # I solved this in sport_analysis/plot/plot_interval_run_api/plot_interval_run_api_cmd.py
        #  by counting the # splits with 1000m distance.
        assert response.data[5]["activityName"] == "Verdellino - 10x200m"
        assert response.data[6]["activityName"] == "Verdellino - 4x1000m"
        # NOTE: this is a 400m!!!!!!!!!!!!!
        # It gets matched because the text includes "10x".
        # I solved this in sport_analysis/plot/plot_interval_run_api/plot_interval_run_api_cmd.py
        #  by counting the # splits with 1000m distance.
        assert response.data[7]["activityName"] == "Verdellino - 10x400m"

    def test_distance(self):
        client = GarminConnectClient(self.token_mgr)
        response = client.search_activities(
            distance_min=15000,
            distance_max=22000,
        )
        assert len(response.data) == 20
        for activity in response.data:
            assert activity["distance"] > 15000
            assert activity["distance"] < 22000

    def test_activity_type_unknown(self):
        client = GarminConnectClient(self.token_mgr)
        with pytest.raises(ActivityTypeUnknown):
            client.search_activities(
                activity_type="XXX",
            )

    def test_long_distance_run(self):
        client = GarminConnectClient(self.token_mgr)
        response = client.search_activities(
            distance_min=27000,
            activity_type="running",
        )
        assert len(response.data) == 1
        for activity in response.data:
            assert activity["distance"] > 27000
            assert activity["activityType"]["typeKey"] == "running"

    def test_duration(self):
        client = GarminConnectClient(self.token_mgr)
        response = client.search_activities(
            duration_min=9000,
            duration_max=10200,
            activity_type="running",
        )
        assert len(response.data) == 2
        for activity in response.data:
            assert activity["duration"] > 9000
            assert activity["duration"] < 10200
            assert activity["activityType"]["typeKey"] in ("running", "trail_running")

    def test_elevation(self):
        client = GarminConnectClient(self.token_mgr)
        response = client.search_activities(
            elevation_min=1000,
            elevation_max=1300,
            activity_type="running",
        )
        assert len(response.data) == 2
        for activity in response.data:
            assert activity["elevationGain"] > 1000
            assert activity["elevationGain"] < 1300
            assert activity["activityType"]["typeKey"] in ("running", "trail_running")

    def test_no_params(self):
        client = GarminConnectClient(self.token_mgr)
        response = client.search_activities()
        assert len(response.data) == 20

    def test_n_results(self):
        client = GarminConnectClient(self.token_mgr)
        response = client.search_activities(
            activity_type="running",
            start_offset=0,
            n_results=33,
        )
        assert len(response.data) == 33


class TestSearchGarminActivityMatchingStravaActivity:
    TOKEN_JSON_PARAMETER_STORE_KEY_PATH = (
        "/strava-facade-api/production/strava-api-token-json"
    )
    CLIENT_ID_PARAMETER_STORE_KEY_PATH = (
        "/strava-facade-api/production/strava-api-client-id"
    )
    CLIENT_SECRET_PARAMETER_STORE_KEY_PATH = (
        "/strava-facade-api/production/strava-api-client-secret"
    )

    def setup_method(self):
        self.garmin_token_mgr = (
            # Use the regular file token manager when recording vcr episodes.
            FileGarminConnectTokenManager()
            if is_vcr_record_mode() or not is_vcr_enabled()
            # And using a fake test token (expiration in 3999) when replaying episodes.
            else FakeTestGarminConnectTokenManager()
        )
        self.strava_token_mgr = (
            # Use AWS Param Store token manager when recording vcr episodes.
            AwsParameterStoreStravaTokenManager(
                self.TOKEN_JSON_PARAMETER_STORE_KEY_PATH,
                self.CLIENT_ID_PARAMETER_STORE_KEY_PATH,
                self.CLIENT_SECRET_PARAMETER_STORE_KEY_PATH,
            )
            if is_vcr_record_mode() or not is_vcr_enabled()
            # And using a fake test token (expiration in 3999) when replaying episodes.
            else FakeTestStravaTokenManager()
        )

    def test_happy_flow(self):
        client = GarminConnectClient(self.garmin_token_mgr)
        strava_activity_id = 14038286532
        garmin_activity_id = 18689027868

        matching_activities = client.search_garmin_activity_matching_strava_activity(
            strava_activity_id,
            do_suppress_logs=True,
            strava_token_manager=self.strava_token_mgr,
        )
        assert (
            matching_activities.garmin_activity_dict["activityId"] == garmin_activity_id
        )
        assert matching_activities.strava_activity_dict["id"] == strava_activity_id
