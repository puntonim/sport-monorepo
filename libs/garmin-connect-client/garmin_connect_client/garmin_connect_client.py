"""
** SPORT MONOREPO: GARMIN CONNECT CLIENT **
===========================================

This client does NOT use any official Garmin API client because Garmin API are open
 to business client only, not for private clients.
Instead, this client wraps an unofficial library (garminconnect) that  leverages
 the backend-for-frontend used by Garmin Connect official website.

The authentication is interactive and it asks for the username and password used
 in Garmin Connect official website. It gets a token from their backend and
  stores it in a local file, with a long expiration time.
Use the same email and password that you use in Garmin Connect website.

NOTABLE DATA
------------
- **HR avg**, **min** and **max**
    are in the response to: client.get_activity_summary(<activity id>)
    I tested that those value are very close to the one I computed from the HR stream.

- The **data streams** (**hr**, **distance**, **altitude**, etc)
    are in both responses to:
        client.get_activity_details(<activity id>)
        client.download_activity(<activity id>)
    They contain the same datasets, and I recommend to use `client.get_activity_details`
     because it includes some extra info, like:
        response.original_dataset_size
        response.streams_size
     and it also you to request a subset of the original dataset.
    I verified that they both return the same dataset.

- The **splits** executed during a workout, when pressing the lap button, can be
   retrieved with client.get_activity_splits(<activity id>)
   and they include: **distance**, **elapsedDuration**, **averageHR**, **maxHR**

- **Name**, **start date**, **type**, **distance**, **duration**, **average HR**,
   **max speed** are in both responses to:
        client.list_activities(<date>)
        client.get_activity_summary(<activity id>)
    I tested that the average HR returned in both methods are the same.

- You can **search** activities by text, date, type, etc with
   client.search_activities(...)

- **Sensors** (like **HRM 200** heart rate monitor) are in the response to:
        client.get_activity_summary(<activity id>)

EXAMPLE
-------
```py
from garmin_connect_client import GarminConnectClient
from garmin_connect_client.garmin_connect_token_managers import (
    FileGarminConnectTokenManager,
)

client = GarminConnectClient()
# It will ask interactively for username and password the first time.

# You can also leverage the file token manager:
# garmin_tk_mgr = FileGarminConnectTokenManager(email="my@email.com", password="sss")
# garmin_tk_mgr = FileGarminConnectTokenManager(token_file_path=Path() / "token.txt")
# garmin_tk_mgr = FileGarminConnectTokenManager(do_use_fake_test_token=True)
# client = GarminConnectClient(garmin_tk_mgr)

response = client.list_activities("2025-03-22")
activities = list(response.get_activities())
assert len(activities) == 2
assert activities[0]["activityId"] == 18603794245
assert activities[0]["activityName"] == "Strength"
assert activities[1]["activityId"] == 18606916834
assert activities[1]["activityName"] == "Limone Piemonte Trail Running"

response = client.get_activity_summary(18606916834)
assert response.data["activityId"] == 18606916834
assert response.data["activityName"] == "Limone Piemonte Trail Running"
```
"""

from datetime import date, datetime
from typing import Any

import datetime_utils
import garth
import log_utils as logger
from garminconnect import Garmin, GarminConnectAuthenticationError
from strava_client.strava_token_managers import (
    AwsParameterStoreStravaTokenManager,
    FakeTestStravaTokenManager,
    FileStravaTokenManager,
)

from .garmin_connect_token_managers import (
    FileGarminConnectTokenManager,
    FileGarminConnectTokenManagerException,
)
from .responses import (
    ActivityDetailsResponse,
    ActivitySplitsResponse,
    ActivitySummaryResponse,
    ActivityTypedSplitsResponse,
    DownloadFitContentResponse,
    ListActivitiesResponse,
    MatchingActivitiesResponse,
    SearchActivitiesResponse,
)

__all__ = [
    "ActivityTypeUnknown",
    "GarminConnectClient",
    "InvalidDate",
    "BaseGarminConnectClientException",
    "MatchingActivityNotFound",
]


class GarminConnectClient:
    """
    See docstring at the top of this file.
    """

    # Garmin activity types, stored in the response JSON field "activityType"."typeKey".
    # I collected all the activity types with this sketch:
    #  https://github.com/puntonim/sport-monorepo/blob/main/projects/sport-analysis/sport_analysis/sketches/collect_all_garmin_activity_types.py
    GARMIN_ACTIVITY_TYPES = (
        "backcountry_snowboarding",
        "cross_country_skiing_ws",
        "cycling",
        "hiking",
        "mountain_biking",
        "multi_sport",
        "resort_snowboarding",
        "road_biking",
        "running",
        "track_running",
        "snow_shoe_ws",
        "strength_training",
        "trail_running",
        "walking",
    )

    # All possible values for the filter used by search_activities() on the activity
    #  type. They are used in the Garmin Connect website in the web page where you can
    #  filter by activity type (see the live changes in the browser's url).
    GARMIN_ACTIVITY_FOR_SEARCH_FILTER = (
        "cycling",  # All kinds of cycling like road, mountain boke, etc.
        "running",  # All kinds of running like trail running, road running, etc.
        "swimming",
        "multi_sport",
        "fitness_equipment",
        "hiking",
        "walking",
        "winter_sports",
        # All kinds of winter sports like snowboarding, xc skiing, etc.
    )

    # Broken ride because I switched sport half way.
    BROKEN_ACTIVITY = dict(
        title="PR Stelvio",
        strava_activity_id=15104529341,
        garmin_activity_id=19792668848,
        start_date="2025-07-13",
    )

    def __init__(self, token_manager: FileGarminConnectTokenManager | None = None):
        self._garmin: Garmin | None = None
        self._token_manager = token_manager or FileGarminConnectTokenManager()

    @property
    def garmin(self) -> Garmin:
        if not self._garmin:
            self._garmin = Garmin()

            try:
                token_base64 = self._token_manager.get_access_token()
                self._garmin.login(token_base64)
            except (
                FileGarminConnectTokenManagerException,
                FileNotFoundError,
                garth.exc.GarthHTTPError,
                GarminConnectAuthenticationError,
            ) as exc:
                # Session expired, interactive login with username and password.
                email = self._token_manager.get_email()
                password = self._token_manager.get_password()
                self._garmin = Garmin(email=email, password=password)
                self._garmin.login()
                token_base64 = self._garmin.garth.dumps()
                self._token_manager.store_access_token(token_base64)
        return self._garmin

    def list_activities(self, day: date | datetime | str) -> ListActivitiesResponse:
        """
        List all activities for the given day.

        Args:
            day: eg. datetime.date(2023, 5, 1) or datetime.datetime(2023, 5, 1, 0, 0)
             or "2023-05-01".

        Raw response data format: see `docs/list activities for date.md`.

        Example:
            client = GarminConnectClient()
            response = client.list_activities("2025-03-22")
            activities = list(response.get_activities())
            assert len(activities) == 2
            assert activities[0]["activityId"] == 18603794245
            assert activities[0]["activityName"] == "Strength"

        Iterate the activities with `response.get_activities()`.
        Each activity is a dict with these notable attrs, and others:
            {
                "activityId": 18603794245,
                "activityName": "Strength",
                "startTimeLocal": "2025-03-22T12:06:14.0",
                "startTimeGMT": "2025-03-22T11:06:14.0",
                "activityType": {
                    "typeId": 13,
                    "typeKey": "strength_training",
                    ...
                },
                "eventType": {"typeId": 9, "typeKey": "uncategorized", "sortOrder": 10},
                "distance": 0.0,
                "duration": 5267.6572265625,
                "calories": 410.0,
                "bmrCalories": 126.81397026909723,
                "activeCalories": 283.18602973090276,
                "steps": 428,
                "privacy": {"typeId": 2, "typeKey": "private"},
                "elapsedDuration": 5267.6572265625,
                "minTemperature": 31.0,
                "lapCount": 1,
                "averageHR": 72.0,
                "activeSets": 21,
                "moderateIntensityMinutes": 38,
                "vigorousIntensityMinutes": 3,
                "pr": False,
                "favorite": False,
                ...
            }
        I tested that `averageHR` returned here is the same as the one
         return in client.get_activity_summary(<activity id>).
        """
        if isinstance(day, date) or isinstance(day, datetime):
            date_str = day.isoformat()[:10]
        elif isinstance(day, str):
            try:
                date_str = datetime.fromisoformat(day).isoformat()[:10]
            except ValueError as exc:
                raise InvalidDate(day) from exc
        else:
            raise InvalidDate(day)
        data: dict[str, dict] = self.garmin.get_activities_fordate(date_str)
        return ListActivitiesResponse(data)

    def get_activity_summary(self, activity_id: int) -> ActivitySummaryResponse:
        """
        Get summary for the given activity_id.

        Args:
            activity_id: eg. 18606916834.

        Raw response data format: see `docs/activity summary.md`.

        Example:
            client = GarminConnectClient()
            response = client.get_activity_summary(18606916834)
            assert response.data["activityId"] == 18606916834
            assert response.summary["averageHR"] == 121.0

        Each summary is a dict with these notable attrs, and others:
            {
                "activityId": 18606916834,
                "activityUUID": {"uuid": "56e0a3b9-1e01-41fd-9706-969ddc783154"},
                "activityName": "Limone Piemonte Trail Running",
                "userProfileId": 113739130,
                "activityTypeDTO": {
                    "typeId": 6,
                    "typeKey": "trail_running",
                    "parentTypeId": 1,
                    "isHidden": False,
                    ...
                },
                "eventTypeDTO": {"typeId": 9, "typeKey": "uncategorized", "sortOrder": 10},
                "timeZoneUnitDTO": {
                    "unitId": 124,
                    "unitKey": "Europe/Paris",
                    "factor": 0.0,
                    "timeZone": "Europe/Paris",
                },
                "metadataDTO": {
                    "lastUpdateDate": "2025-03-22T17:29:36.0",
                    "uploadedDate": "2025-03-22T17:29:35.0",
                    "videoUrl": None,
                    "hasPolyline": True,
                    "hasChartData": True,
                    "hasHrTimeInZones": True,
                    "hasPowerTimeInZones": True,
                    "userInfoDto": {
                        "userProfilePk": 113739130,
                        "displayname": "3c9af3f5-eec2-4047-b9d8-bc98d3bb88c3",
                        "fullname": "Paolo",
                        "profileImageUrlLarge": "https://s3.amazonaws.com/garmin-connect-prod/profile_images/54ac91f0-443c-4611-a585-eb18d69ae44e-prof.png",
                        ...
                    },
                    "lapCount": 11,
                    "hasSplits": True,
                    "hasRunPowerWindData": True,
                    "favorite": False,
                    "personalRecord": False,
                    ...
                },
                "summaryDTO": {
                    "startTimeLocal": "2025-03-22T17:04:36.0",
                    "startTimeGMT": "2025-03-22T16:04:36.0",
                    "startLatitude": 44.16586736217141,
                    "startLongitude": 7.569181434810162,
                    "distance": 10803.7,
                    "duration": 4177.955,
                    "movingDuration": 4173.44,
                    "elapsedDuration": 4177.955,
                    "elevationGain": 514.0,
                    "elevationLoss": 508.0,
                    "maxElevation": 1803.6,
                    "minElevation": 1396.8,
                    "averageSpeed": 2.5859999656677246,
                    "averageMovingSpeed": 2.5886798967979896,
                    "maxSpeed": 4.4039998054504395,
                    "calories": 951.0,
                    "bmrCalories": 101.0,
                    "averageHR": 121.0,
                    "maxHR": 146.0,
                    "minHR": 98.0,
                    "averageRunCadence": 159.359375,
                    "maxRunCadence": 236.0,
                    "averageTemperature": 15.536073508039488,
                    "maxTemperature": 19.0,
                    "minTemperature": 12.0,
                    "averagePower": 333.0,
                    "maxPower": 473.0,
                    "minPower": 0.0,
                    "normalizedPower": 353.0,
                    "totalWork": 331.74065994911723,
                    "groundContactTime": 277.20001220703125,
                    "strideLength": 97.27000122070314,
                    "verticalOscillation": 8.34000015258789,
                    "trainingEffect": 3.700000047683716,
                    "anaerobicTrainingEffect": 2.0,
                    "aerobicTrainingEffectMessage": "IMPROVING_AEROBIC_ENDURANCE_9",
                    "anaerobicTrainingEffectMessage": "MAINTAINING_ANAEROBIC_BASE_1",
                    "verticalRatio": 8.930000305175781,
                    "endLatitude": 44.1658887360245,
                    "endLongitude": 7.569096609950066,
                    "maxVerticalSpeed": 0.8000488281250001,
                    "waterEstimated": 1025.0,
                    "trainingEffectLabel": "AEROBIC_BASE",
                    "activityTrainingLoad": 189.7177276611328,
                    "minActivityLapDuration": 205.186,
                    "directWorkoutFeel": 75,
                    "directWorkoutRpe": 80,
                    "moderateIntensityMinutes": 1,
                    "vigorousIntensityMinutes": 44,
                    "steps": 11150,
                    "beginPotentialStamina": 81.0,
                    "endPotentialStamina": 56.0,
                    "minAvailableStamina": 50.0,
                    "avgGradeAdjustedSpeed": 2.947999954223633,
                    "differenceBodyBattery": -10,
                },
                "locationName": "Limone Piemonte",
                "splitSummaries": [
                    {
                        "distance": 10803.7,
                        "duration": 4177.955,
                        "movingDuration": 4174.0,
                        "elevationGain": 514.0,
                        "elevationLoss": 508.0,
                        "averageSpeed": 2.5859999656677246,
                        "averageMovingSpeed": 2.588332581531504,
                        "maxSpeed": 4.4039998054504395,
                        "calories": 951.0,
                        "bmrCalories": 101.0,
                        "averageHR": 121.0,
                        "maxHR": 146.0,
                        "averageRunCadence": 159.34375,
                        "maxRunCadence": 236.0,
                        "averageTemperature": 16.0,
                        "maxTemperature": 19.0,
                        "minTemperature": 12.0,
                        "averagePower": 333.0,
                        "maxPower": 473.0,
                        "normalizedPower": 353.0,
                        "groundContactTime": 277.20001220703125,
                        "strideLength": 97.27000122070314,
                        "verticalOscillation": 8.34000015258789,
                        "verticalRatio": 8.930000305175781,
                        "totalExerciseReps": 0,
                        "avgVerticalSpeed": 0.0020000000949949026,
                        "avgGradeAdjustedSpeed": 2.947999954223633,
                        "splitType": "INTERVAL_ACTIVE",
                        "noOfSplits": 1,
                        "maxElevationGain": 514.0,
                        "averageElevationGain": 171.0,
                        "maxDistance": 10803,
                        "maxDistanceWithPrecision": 10803.7,
                    },
                    ...
                ],
            }
        I tested that the HR avg|min|max return here are very close to the ones
         computed directly from the HR stream.
        """
        if activity_id == self.BROKEN_ACTIVITY["garmin_activity_id"]:
            logger.info(
                "Mind that this ride is broken in Garmin as I switched sport half way"
                " (it's a  PR on Stelvio)!! However I merged the data in Strava, which"
                " might be easier to work with."
            )

        data: dict[str, Any] = self.garmin.get_activity(activity_id)
        return ActivitySummaryResponse(data)

    def get_activity_details(
        self,
        activity_id: int,
        max_metrics_data_count: int = 2000,
        do_include_polyline: bool = False,
        max_polyline_count: int = 4000,
        do_keep_raw_data: bool = False,
    ) -> ActivityDetailsResponse:
        """
        Get details for the given activity_id.

        Note: if you want to plot over time (eg. HR over time), like Garmin Connect
         website does, then use `response.non_paused_time_stream` for the x-axis.
         Strava website instead only plots over distance.

        Note: this response can be large, some Mb, so we do not collect polylines
         by default and also discard not relevant metrics to reduce the size.

        Args:
            activity_id: eg. 18606916834.
            max_metrics_data_count: max number of metrics datapoints to include in
             the response. It is <= the number of the original netrics collected.
            do_include_polyline: the polyline.
            max_polyline_count: max number of metrics datapoints to include in
             the response.
            do_keep_raw_data: keep the raw response data, duplicating some data.

        Raw response data format: see `docs/activity details.md`.

        Example:
            client = GarminConnectClient()
            response = client.get_activity_details(
                18606916834,
                max_metrics_data_count=999 * 1000,
                do_include_polyline=False,
                # max_polyline_count: int = 4000,
                do_keep_raw_data=False,
            )
            assert response.activity_id == 18606916834
            assert response.original_dataset_size == 4179
            assert response.streams_size == 4179
            assert response.get_elapsed_time_stream()[3] == 17.0

        The detail is a dict with these notable attrs, and others:
            {
                "activityId": 18606916834,
                "measurementCount": 26,
                "metricsCount": 125,
                "totalMetricsCount": 4179,
                "metricDescriptors": [
                    {
                        "metricsIndex": 0,
                        "key": "directTimestamp",
                        "unit": {"id": 120, "key": "gmt", "factor": 0.0},
                    },
                    {
                        "metricsIndex": 1,
                        "key": "directLongitude",
                        "unit": {"id": 60, "key": "dd", "factor": 1.0},
                    },
                    ... <MANY> ...
                ],
                "activityDetailMetrics": [
                    {
                        "metrics": [
                            56.0,  # directAvailableStamina
                            1476.4000244140625,  # directElevation meter
                            12.0,  # directAirTemperature
                            44.16305732913315,  # directLatitude
                            3996.0,  # sumElapsedDuration sec
                            7.572167655453086,  # directLongitude
                            3993.0,  # sumMovingDuration sec
                            22.0,  # directBodyBattery
                            10100.8203125,  # sumDistance meter
                            3.803999900817871,  # directGradeAdjustedSpeed mps
                            176.0,  # directDoubleCadence stepsPerMinute
                            3996.0,  # sumDuration sec
                            1742663472000.0,  # directTimestamp gmt
                            59.0,  # directPotentialStamina
                            4.198999881744385,  # directSpeed mps
                            138.0,  # directHeartRate bpm
                            355.0,  # directPower watt
                            88.0,  # directRunCadence stepsPerMinute
                            0.0,  # directFractionalCadence stepsPerMinute
                            -0.6000000238418579,  # directVerticalSpeed mps
                            6.769999980926514,  # directVerticalRatio
                            9.700000000000001,  # directVerticalOscillation cm
                            226.0,  # directGroundContactTime ms
                            1337258.0,  # sumAccumulatedPower watt
                            143.1,  # directStrideLength cm
                            2.0,  # directPerformanceCondition
                        ]
                    },
                    ... <MANY> ...
                ],
                "geoPolylineDTO": {
                    "startPoint": {
                        "lat": 44.16586736217141,
                        "lon": 7.569181434810162,
                        "altitude": None,
                        "time": 1742659476000,
                        "timerStart": False,
                        "timerStop": False,
                        "distanceFromPreviousPoint": None,
                        "distanceInMeters": None,
                        "speed": 0.0,
                        "cumulativeAscent": None,
                        "cumulativeDescent": None,
                        "extendedCoordinate": False,
                        "valid": True,
                    },
                    "endPoint": {
                        "lat": 44.16588747873902,
                        "lon": 7.56909342482686,
                        "altitude": None,
                        "time": 1742663654000,
                        "timerStart": False,
                        "timerStop": False,
                        "distanceFromPreviousPoint": None,
                        "distanceInMeters": None,
                        "speed": 0.0,
                        "cumulativeAscent": None,
                        "cumulativeDescent": None,
                        "extendedCoordinate": False,
                        "valid": True,
                    },
                    "minLat": 44.1529578063637,
                    "maxLat": 44.16588747873902,
                    "minLon": 7.5516420509666204,
                    "maxLon": 7.5731823686510324,
                    "polyline": [
                        {
                            "lat": 44.16586736217141,
                            "lon": 7.569181434810162,
                            "altitude": None,
                            "time": 1742659476000,
                            "timerStart": False,
                            "timerStop": False,
                            "distanceFromPreviousPoint": None,
                            "distanceInMeters": None,
                            "speed": 0.0,
                            "cumulativeAscent": None,
                            "cumulativeDescent": None,
                            "extendedCoordinate": False,
                            "valid": True,
                        },
                        ... <MANY> ...
                    ],
                },
                "heartRateDTOs": None,
                "pendingData": None,
                "detailsAvailable": True,
            }
        I tested that all the streams sizes match the original dataset size.
        Note that some streams can contain None values, see details in ActivityDetailsResponse.
        """
        if activity_id == self.BROKEN_ACTIVITY["garmin_activity_id"]:
            logger.info(
                "Mind that this ride is broken in Garmin as I switched sport half way"
                " (it's a  PR on Stelvio)!! However I merged the data in Strava, which"
                " might be easier to work with."
            )

        # BUG: note that there is a bug in the lib python-garminconnect
        #  that allows only integers > 0, and not 0. I submitted a PR to fix it:
        #  https://github.com/cyberjunky/python-garminconnect/pull/313/
        #  When merged and deployed I can change this to 0, then delete and record
        #  again the cassette for the test `test_with_no_polyline`.
        #  Also other cassettes have to be fixed (?maxChartSize=100000&maxPolylineSize=1).
        #  Mind that also tests in sport-analysis might have to be recorded again after
        #  a requirements bump (after my fix is merged and deployed).
        maxpoly = 1  # BUG: see comment above.
        if do_include_polyline:
            maxpoly = max_polyline_count
        response: dict[str, Any] = self.garmin.get_activity_details(
            activity_id,
            maxchart=max_metrics_data_count,
            maxpoly=maxpoly,
        )
        return ActivityDetailsResponse(response, do_keep_raw_data)

    def get_activity_typed_splits(
        self, activity_id: int
    ) -> ActivityTypedSplitsResponse:
        """
        Get the ** TYPED ** Splits (dicts) for the given activity.

        Garmin Typed Splits (in Garmin API) are the more detailed version of regular
         splits and they are handy 'cause they let me identify and analyze intervals
         data much easier than using autodetection.
        There are 3 ways for a run to have Typed Splits:
         - creating a Garmin Workout (this must be done on Garmin Connect website in
            advance)
         - creating Garmin Intervals (directly on the watch, before starting the
            activity)
         - pressing the lap button on the watch (bottom-right) at the start and end of
            each fast interval (while the activity is ongoing)
        See docs/Garmin Typed Splits.jpg.

        Note: regular splits, instead, are defined automatically with the Auto Lap
         feature: eg. every 1km in a run and 3km in a ride.

        Typed Splits are dicts and they have a "type" attr which can have these
         (and other) values:
          - "INTERVAL_ACTIVE": it should mark a fast interval;
          - "INTERVAL_REST": it should mark a standing still rest interval;
          - "INTERVAL_RECOVERY": it should mark a slow interval;
          - "INTERVAL_COOLDOWN": it should mark the last slow and long interval.

        Args:
            activity_id: eg. 18923007987  # 6x300m.

        Raw response data format: see `docs/typed splits.md`.

        Example:
            client = GarminConnectClient()
            response = client.get_activity_typed_splits(18923007987)
            for active_split in response.get_interval_active_splits():
                print(active_split["elapsedDuration"])

        Each Typed Split is a dict with these attrs:
            {
                "startTimeLocal": "2025-04-24T16:59:55.0",
                "startTimeGMT": "2025-04-24T14:59:55.0", <<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<
                "startLatitude": 45.62512510456145,
                "startLongitude": 9.63120530359447,
                "distance": 300.0, <<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<
                "duration": 49.99,
                "movingDuration": 46.0,
                "elapsedDuration": 49.99, <<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<
                "elevationGain": 0.0,
                "elevationLoss": 1.0,
                "averageSpeed": 6.000999927520752, <<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<
                "averageMovingSpeed": 6.521739130434782,
                "maxSpeed": 6.625000000000001,
                "calories": 12.0,
                "bmrCalories": 1.0,
                "averageHR": 134.0, <<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<
                "maxHR": 160.0, <<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<
                "averageRunCadence": 182.046875,
                "maxRunCadence": 220.0,
                "averageTemperature": 25.0,
                "maxTemperature": 26.0,
                "minTemperature": 25.0,
                "averagePower": 556.0,
                "maxPower": 727.0,
                "normalizedPower": 524.0,
                "groundContactTime": 168.3000030517578,
                "strideLength": 178.8,
                "verticalOscillation": 7.540000152587891,
                "verticalRatio": 4.21999979019165,
                "totalExerciseReps": 0,
                "endLatitude": 45.623174300417304,
                "endLongitude": 9.62955859489739,
                "avgVerticalSpeed": -0.019999999552965164,
                "avgGradeAdjustedSpeed": 5.619999885559082,
                "avgElapsedDurationVerticalSpeed": -0.02399993896484375,
                "type": "INTERVAL_ACTIVE",
                "messageIndex": 8,
                "lapIndexes": [4],
                "endTimeGMT": "2025-04-24T15:00:45.0", <<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<
                "startElevation": 187.4,
            }
        """
        data: dict = self.garmin.get_activity_typed_splits(activity_id)
        return ActivityTypedSplitsResponse(data)

    def get_activity_splits(self, activity_id: int) -> ActivitySplitsResponse:
        """
        Get the (regular) splits for the given activity.
        Regular splits are defined automatically with the Auto Lap feature: eg. every
         1km in a run and 3km in a ride.
        (TYPED splits are the more detailed version of regular splits, see
          get_activity_splits())

        Args:
            activity_id: eg. 18948270166  # Sarnico-Lovere run.

        Raw response data format: see `docs/splits.md`.

        Example:
            client = GarminConnectClient()
            response = client.get_activity_splits(18948270166)
            for split in response.splits:
                print(split["averageHR"])

        Each split is a dict with these attrs:
            {
                "startTimeGMT": "2025-04-27T07:32:59.0",
                "startLatitude": 45.66644126549363,
                "startLongitude": 9.956494476646185,
                "distance": 1000.0,
                "duration": 300.983,
                "movingDuration": 300.983,
                "elapsedDuration": 300.983,
                "elevationGain": 6.0,
                "elevationLoss": 0.0,
                "maxElevation": 199.0,
                "minElevation": 191.2,
                "averageSpeed": 3.322000026702881,
                "averageMovingSpeed": 3.322446763843774,
                "maxSpeed": 5.3460001945495605,
                "calories": 73.0,
                "bmrCalories": 7.0,
                "averageHR": 137.0,
                "maxHR": 157.0,
                "averageRunCadence": 163.984375,
                "maxRunCadence": 192.0,
                "averageTemperature": 27.0,
                "maxTemperature": 28.0,
                "minTemperature": 25.0,
                "averagePower": 394.0,
                "maxPower": 665.0,
                "minPower": 0.0,
                "normalizedPower": 430.0,
                "totalWork": 28.400819089169026,
                "groundContactTime": 250.60000610351562,
                "strideLength": 119.44000244140625,
                "verticalOscillation": 8.94000015258789,
                "verticalRatio": 7.670000076293945,
                "endLatitude": 45.66989134065807,
                "endLongitude": 9.965008646249771,
                "maxVerticalSpeed": 0.4000091552734375,
                "maxRespirationRate": 45.380001068115234,
                "avgRespirationRate": 36.70000076293945,
                "avgGradeAdjustedSpeed": 3.322000026702881,
                "lapIndex": 1,
                "lengthDTOs": [],
                "connectIQMeasurement": [],
                "intensityType": "INTERVAL",
                "messageIndex": 0,
            }
        """
        data: dict = self.garmin.get_activity_splits(activity_id)
        return ActivitySplitsResponse(data)

    def get_latest_activity(
        self,
        nth: int = 0,  # The Nth latest, eg. 0 for LATEST, 3 for LATEST-3.
        # One of self.GARMIN_ACTIVITY_FOR_SEARCH_FILTER, also lower case.
        activity_type: str | None = None,
        do_suppress_logs: bool = False,
    ) -> dict:
        """
        Get the Nth latest activity, of the given type (eg. "cycling") if given, in Garmin.
        The returned dict is the same as in search_activities().

        Note: this method is just a shortcut for search_activities(n_results=..., activity_type=...).

        Args:
            nth: the Nth latest, eg. 0 for LATEST, 3 for LATEST-3.
            activity_type: one of GARMIN_ACTIVITY_FOR_SEARCH_FILTER in
             garmin-connect-client. Eg. running, cycling.
            do_suppress_logs: if True, it does not print any log statement.
        """
        kwargs = {"n_results": abs(nth) + 1}
        if activity_type:
            kwargs["activity_type"] = activity_type
        response: SearchActivitiesResponse = self.search_activities(**kwargs)
        garmin_activity_dict = response.data[-1]
        if not do_suppress_logs:
            logger.info(
                f"LATEST{'-' + str(nth) if nth else ''}"
                f" {activity_type + ' ' if activity_type else ''}Garmin activity:"
                f" https://connect.garmin.com/app/activity/{garmin_activity_dict['activityId']}"
            )
        return garmin_activity_dict

    def search_activities(
        self,
        text: str | None = None,
        day_start: date | datetime | str | None = None,
        day_end: date | datetime | str | None = None,
        activity_type: str | None = None,
        distance_min: int | None = None,
        distance_max: int | None = None,
        duration_min: int | None = None,
        duration_max: int | None = None,
        elevation_min: int | None = None,
        elevation_max: int | None = None,
        start_offset: int = 0,
        n_results: int = 20,
    ) -> SearchActivitiesResponse:
        """
        Search activities.
        IMP: more filters can be implemented (eg. on activity subtype).
         See comments down here in the code.

        Args:
            day_start: optional, eg. datetime.date(2023, 5, 1) or
             datetime.datetime(2023, 5, 1, 0, 0) or "2023-05-01".
            day_end: optional, eg. datetime.date(2023, 5, 1) or
             datetime.datetime(2023, 5, 1, 0, 0) or "2023-05-01".
            activity_type: optional; a single string, possible values are in self.GARMIN_ACTIVITY_FOR_SEARCH_FILTER.
            start_offset: starting activity offset, where 0 means the most recent activity.
            n_results: number of activities to return.

        Raw response data format: see `docs/search activities.md`.

        Example:
            client = GarminConnectClient()
            response = client.search_activities(text="6x300m")
            for activity in response.data:
                print(active["activityId"])
                print(active["activityName"])

        Each activity is a dict with these notable attrs, and others:
            {
                "activityId": 18923007987,
                "activityName": "Verdellino - 6x300m",
                "startTimeLocal": "2025-04-24 16:42:20",
                "startTimeGMT": "2025-04-24 14:42:20",
                "activityType": {
                    "typeId": 1,
                    "typeKey": "running",
                    "parentTypeId": 17,
                    "isHidden": False,
                    "trimmable": True,
                    "restricted": False,
                },
                "eventType": {"typeId": 9, "typeKey": "uncategorized", "sortOrder": 10},
                "distance": 9621.26953125,
                "duration": 3951.35400390625,
                "elapsedDuration": 4060.751953125,
                "movingDuration": 3598.522994995117,
                "elevationGain": 38.0,
                "elevationLoss": 35.0,
                "averageSpeed": 2.434999942779541,
                "maxSpeed": 7.250000000000001,
                "startLatitude": 45.6090556550771,
                "startLongitude": 9.61661584675312,
                "hasPolyline": True,
                "hasImages": False,
                "ownerId": 113739130,
                "ownerDisplayName": "3c9af3f5-eec2-4047-b9d8-bc98d3bb88c3",
                "ownerFullName": "Paolo",
                "ownerProfileImageUrlSmall": "https://s3.amazonaws.com/garmin-connect-prod/profile_images/54ac91f0-443c-4611-a585-eb18d69ae44e-prth.png",
                "ownerProfileImageUrlMedium": "https://s3.amazonaws.com/garmin-connect-prod/profile_images/54ac91f0-443c-4611-a585-eb18d69ae44e-prfr.png",
                "ownerProfileImageUrlLarge": "https://s3.amazonaws.com/garmin-connect-prod/profile_images/54ac91f0-443c-4611-a585-eb18d69ae44e-prof.png",
                "calories": 801.0,
                "bmrCalories": 96.0,
                "averageHR": 123.0,
                "maxHR": 164.0,
                "averageRunningCadenceInStepsPerMinute": 129.90625,
                "maxRunningCadenceInStepsPerMinute": 220.0,
                "steps": 8946,
                "userRoles": [
                    ...
                ],
                "privacy": {"typeId": 3, "typeKey": "subscribers"},
                "userPro": False,
                "hasVideo": False,
                "timeZoneId": 124,
                "beginTimestamp": 1745505740000,
                "sportTypeId": 1,
                "avgPower": 264.0,
                "maxPower": 812.0,
                "aerobicTrainingEffect": 3.700000047683716,
                "anaerobicTrainingEffect": 4.400000095367432,
                "normPower": 364.0,
                "avgVerticalOscillation": 8.20999984741211,
                "avgGroundContactTime": 264.0,
                "avgStrideLength": 110.3699951171875,
                "vO2MaxValue": 48.0,
                "avgVerticalRatio": 8.119999885559082,
                "workoutId": 1090297018,
                "deviceId": 3444001964,
                "minTemperature": 24.0,
                "maxTemperature": 29.0,
                "minElevation": 172.1999969482422,
                "maxElevation": 190.39999389648438,
                "maxDoubleCadence": 220.0,
                "summarizedDiveInfo": {"summarizedDiveGases": []},
                "maxVerticalSpeed": 0.600006103515625,
                "manufacturer": "GARMIN",
                "locationName": "Verdellino",
                "lapCount": 18,
                "endLatitude": 45.609086751937866,
                "endLongitude": 9.616676112636924,
                "waterEstimated": 1014.0,
                "minRespirationRate": 22.670000076293945,
                "maxRespirationRate": 50.2599983215332,
                "avgRespirationRate": 37.65999984741211,
                "trainingEffectLabel": "ANAEROBIC_CAPACITY",
                "activityTrainingLoad": 384.4158630371094,
                "minActivityLapDuration": 48.29399871826172,
                "aerobicTrainingEffectMessage": "IMPROVING_AEROBIC_FITNESS_2",
                "anaerobicTrainingEffectMessage": "HIGHLY_IMPROVING_ANAEROBIC_CAPACITY_AND_POWER_3",
                "splitSummaries": [
                    {
                        "noOfSplits": 25,
                        "totalAscent": 0.0,
                        "duration": 264.6090087890625,
                        "splitType": "RWD_STAND",
                        "numClimbSends": 0,
                        "maxElevationGain": 0.0,
                        "averageElevationGain": 0.0,
                        "maxDistance": 9,
                        "distance": 83.02999877929688,
                        "averageSpeed": 0.3140000104904175,
                        "maxSpeed": 0.0,
                        "numFalls": 0,
                        "elevationLoss": 0.0,
                    },
                    # Note: they are automatic splits that are not interesting.
                ],
                "hasSplits": True,
                "moderateIntensityMinutes": 13,
                "vigorousIntensityMinutes": 51,
                "avgGradeAdjustedSpeed": 2.446000099182129,
                "differenceBodyBattery": -11,
                "hasHeatMap": False,
                "fastestSplit_1000": 305.4330139160156,
                "fastestSplit_1609": 503.88800048828125,
                "fastestSplit_5000": 2021.7840576171875,
                "hrTimeInZone_1": 45.688,
                "hrTimeInZone_2": 652.065,
                "hrTimeInZone_3": 563.297,
                "hrTimeInZone_4": 1753.023,
                "hrTimeInZone_5": 933.908,
                "powerTimeInZone_1": 516.993,
                "powerTimeInZone_2": 1099.002,
                "powerTimeInZone_3": 416.009,
                "powerTimeInZone_4": 51.998,
                "powerTimeInZone_5": 277.935,
                "pr": False,
                "purposeful": False,
                "manualActivity": False,
                "autoCalcCalories": False,
                "elevationCorrected": False,
                "atpActivity": False,
                "favorite": False,
                "decoDive": False,
                "parent": False,
            }
        """
        # IMP: the lib garminconnect (https://github.com/cyberjunky/python-garminconnect/blob/master/example.py)
        #  does not include a method to search for activities, despite Garmin Connect
        #  backend-for-frontend has it. So I implemented it myself, following the same
        #  pattern as the other methods, see for instance: self.garmin.get_activities_by_date()
        #
        # The original request supports more filters. You can inspect the request
        #  done by Garmin Connect website.
        # https://connect.garmin.com/activitylist-service/activities/search/activities?
        #  activityType=running
        #  &search=6x300m
        #  &activitySubType=track_running
        #  &minDistance=1
        #  &maxDistance=100
        #  &minDuration=3602
        #  &maxDuration=9356
        #  &minElevation=1
        #  &maxElevation=2500
        #  &startDate=2023-01-01
        #  &endDate=2024-12-31
        #  &eventType=race
        #  &limit=20
        #  &start=0
        #  &excludeChildren=false

        # Parse day start and end dates.
        if isinstance(day_start, date) or isinstance(day_start, datetime):
            day_start_str = day_start.isoformat()
        elif isinstance(day_start, str):
            try:
                datetime.fromisoformat(day_start)
            except ValueError as exc:
                raise InvalidDate(day_start) from exc
            day_start_str = day_start
        elif day_start:
            raise InvalidDate(day_start)
        if isinstance(day_end, date) or isinstance(day_end, datetime):
            day_end_str = day_end.isoformat()
        elif isinstance(day_end, str):
            try:
                datetime.fromisoformat(day_end)
            except ValueError as exc:
                raise InvalidDate(day_end) from exc
            day_end_str = day_end
        elif day_end:
            raise InvalidDate(day_end)

        # Validate activity_type.
        if (
            activity_type
            and activity_type.lower() not in self.GARMIN_ACTIVITY_FOR_SEARCH_FILTER
        ):
            raise ActivityTypeUnknown(activity_type)

        url = self.garmin.garmin_connect_activities
        params = dict(start=start_offset, limit=n_results)
        if text:
            params["search"] = text
        if day_start:
            params["startDate"] = day_start_str
        if day_end:
            params["endDate"] = day_end_str
        if activity_type:
            params["activityType"] = activity_type
        if distance_min is not None:
            params["minDistance"] = distance_min
        if distance_max is not None:
            params["maxDistance"] = distance_max
        if duration_min is not None:
            params["minDuration"] = duration_min
        if duration_max is not None:
            params["maxDuration"] = duration_max
        if elevation_min is not None:
            params["minElevation"] = elevation_min
        if elevation_max is not None:
            params["maxElevation"] = elevation_max

        data: list[dict[str, Any]] = self.garmin.connectapi(url, params=params)
        return SearchActivitiesResponse(data)

    def download_fit_content(self, activity_id: int) -> DownloadFitContentResponse:
        """
        Download the original .fit file content.

        IMP: do not use this method, but use client.get_activity_details(<activity id>)
         instead, because its response includes some extra info, like:
            response.original_dataset_size
            response.streams_size
        And also it allows you to download a subset of the original dataset.
        I made several tests to ensure that the data returned by the 2 methods
         are the same.
        """
        # Lib example: https://github.com/cyberjunky/python-garminconnect/blob/master/example.py#L501
        zip_data: bytes = self.garmin.download_activity(
            activity_id, dl_fmt=self.garmin.ActivityDownloadFormat.ORIGINAL
        )
        return DownloadFitContentResponse(zip_data)

    def search_garmin_activity_matching_strava_activity(
        self,
        strava_activity_id: int,
        do_suppress_logs: bool = False,
        strava_token_manager: (
            AwsParameterStoreStravaTokenManager
            | FileStravaTokenManager
            | FakeTestStravaTokenManager
            | None
        ) = None,
    ) -> MatchingActivitiesResponse:
        """
        Search the matching Garmin activity for the given Strava activity id.

        Args:
            strava_activity_id: eg. 14038286532.
            do_suppress_logs: if True, it does not print any log statement.
            strava_token_manager: use FakeTestStravaTokenManager when
             replaying VCR episodes.
        """
        # IMP: mind that this method requires the lib strava-client.

        # Local import to avoid circular imports.
        from strava_client import StravaClient

        TOKEN_JSON_PARAMETER_STORE_KEY_PATH = (
            "/strava-facade-api/production/strava-api-token-json"
        )
        CLIENT_ID_PARAMETER_STORE_KEY_PATH = (
            "/strava-facade-api/production/strava-api-client-id"
        )
        CLIENT_SECRET_PARAMETER_STORE_KEY_PATH = (
            "/strava-facade-api/production/strava-api-client-secret"
        )
        strava_token_manager = (
            strava_token_manager
            or AwsParameterStoreStravaTokenManager(
                TOKEN_JSON_PARAMETER_STORE_KEY_PATH,
                CLIENT_ID_PARAMETER_STORE_KEY_PATH,
                CLIENT_SECRET_PARAMETER_STORE_KEY_PATH,
            )
        )

        strava = StravaClient(strava_token_manager.get_access_token())
        strava_activity_details_resp = strava.get_activity_details(strava_activity_id)
        start_date_strava = datetime_utils.parse_datetime_arg(
            strava_activity_details_resp.data["start_date"],  # GMT.
            is_type_none_allowed=False,
            is_naive_allowed=False,
        )

        garmin_list_activities_resp: ListActivitiesResponse = self.list_activities(
            start_date_strava
        )
        for garmin_activity_dict in garmin_list_activities_resp.get_activities():
            start_date_garmin = datetime_utils.parse_datetime_arg(
                garmin_activity_dict["startTimeGMT"] + "+00:00",
                is_type_none_allowed=False,
                is_naive_allowed=False,
            )
            # If the start ts are very close (less than 1 min), match found.
            if abs((start_date_strava - start_date_garmin).total_seconds()) < 60:
                if not do_suppress_logs:
                    logger.info(
                        f"Matching Garmin activity id: {garmin_activity_dict['activityId']}"
                    )
                    logger.info(
                        f"https://connect.garmin.com/modern/activity/{garmin_activity_dict['activityId']}"
                    )
                return MatchingActivitiesResponse(
                    garmin_activity_dict=garmin_activity_dict,
                    strava_activity_dict=strava_activity_details_resp.data,
                )
        if not do_suppress_logs:
            logger.info("Matching Garmin activity not found")
        raise MatchingActivityNotFound("Matching Garmin activity not found")


class BaseGarminConnectClientException(Exception):
    pass


class InvalidDate(BaseGarminConnectClientException):
    def __init__(self, value):
        self.value = value


class ActivityTypeUnknown(BaseGarminConnectClientException):
    def __init__(self, activity_type, message: str | None = None):
        self.activity_type = activity_type

        if message is None:
            message = (
                f"Not a valid value for the Garmin activity type filter: {activity_type}\n"
                f"Valid values: {' | '.join(GarminConnectClient.GARMIN_ACTIVITY_FOR_SEARCH_FILTER)}"
            )
        super().__init__(message)


class MatchingActivityNotFound(BaseGarminConnectClientException): ...
