import io
import re
import warnings
import zipfile
from collections.abc import Generator
from datetime import timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

import datetime_utils
from garmin_fit_sdk import Decoder, Profile, Stream

__all__ = [
    "ActivityDetailsResponse",
    "ListActivitiesResponse",
    "ActivitySummaryResponse",
    "DownloadFitContentResponse",
    "ActivityTypedSplitsResponse",
    "SearchActivitiesResponse",
    "ActivitySplitsResponse",
    "MetricsCountReminder",
    "DateIsoFormatError",
    "MatchingActivitiesResponse",
]


class BaseGarminResponse:
    def __init__(self, data: Any):
        # `data` is the raw response data received by `garminconnect` lib.
        self.data = data


class ListActivitiesResponse(BaseGarminResponse):
    """
    See docstring in GarminConnectClient.list_activities().
    """

    # IMP: do NOT assign values to INSTANCE attrs here at class-level, but only type
    #  annotations. If you assign values they become CLASS attrs.
    data: dict[str, dict]

    @lru_cache
    def get_activities(self) -> Generator[dict]:
        for x in self.data["ActivitiesForDay"]["payload"]:
            x: dict[str, Any]
            yield x


class ActivitySummaryResponse(BaseGarminResponse):
    """
    See docstring in GarminConnectClient.get_activity_summary().
    """

    # IMP: do NOT assign values to INSTANCE attrs here at class-level, but only type
    #  annotations. If you assign values they become CLASS attrs.
    data: dict[str, Any]

    @property
    def summary(self) -> dict:
        return self.data["summaryDTO"]

    def has_heart_rate_monitor(self):
        for sensor in self.data["metadataDTO"].get("sensors") or []:
            # Sensor is a dict like:
            # {
            #     "manufacturer": "GARMIN",
            #     "serialNumber": 3511385941,
            #     "sku": "006-B4606-00",
            #     "fitProductNumber": 4606,
            #     "sourceType": "ANTPLUS",
            #     "antplusDeviceType": "HEART_RATE",
            #     "softwareVersion": 3.9,
            #     "batteryStatus": "OK",
            # }
            for val in sensor.values():
                if isinstance(val, str) and "HEART_RATE".lower() in val.lower():
                    return True
        return False


class ActivityDetailsResponse(BaseGarminResponse):
    """
    See docstring in GarminConnectClient.get_activity_details().
    """

    # IMP: do NOT assign values to INSTANCE attrs here at class-level, but only type
    #  annotations. If you assign values they become CLASS attrs.

    data: dict[str, Any] | None
    _relevant_metric_descriptors: dict[str, int]

    ## Public attrs annotations.
    activity_id: int
    # The tot number datapoints in the original dataset collected by the device.
    original_dataset_size: int
    # The number of datapoints in this response: it is <= `original_dataset_size`
    #  as it can be a subset of the original dataset collected by the device.
    streams_size: int

    ## Interesting metrics.
    # There are more like directGradeAdjustedSpeed, directVerticalSpeed,
    #  directGroundContactTime, ...
    # Timestamp GMT when the datapoint was collected.
    _ts_stream: list[float]  # directTimestamp in gmt [s], eg. 1742663472000.0.
    # Wall-clock from start to end of the activity. So seconds elapsed since the start.
    #  So it's just the diff between timestamps.
    _elapsed_time_stream: list[float]  # sumElapsedDuration [s], eg. 3996.0.
    # The total time that the device's internal timer was actively recording.
    #  It excludes the time when I manually paused the watch, and when the watch was
    #  auto-paused (if such feat was enabled).
    # Note that the device might not have been manually or automatically paused, but
    #  the athlete be still (because the athlete forgot to pause and auto-pause was off).
    # Note: it's the x-axis used in Garmin Connect website for charts over time,
    #  for example for the chart HR over time.
    _non_paused_time_stream: list[float]  # sumDuration [s], eg. 3996.0.
    # The actual and precise moving time, calculated with post-processing of the GPS
    #  coords. It excludes the time when I manually paused the watch, and when the watch
    #  was auto-paused (if such feat was enabled), and when I was (almost) still but
    #  my watch was not auto-paused.
    _moving_time_stream: list[float]  # sumMovingDuration [s], eg. 3993.0.
    _distance_stream: list[float]  # sumDistance [m], eg. 10100.8203125.
    _speed_stream: list[float]  # directSpeed [mps], eg. 4.198999881744385.
    _lat_stream: list[float]  # directLatitude, eg. 44.16305732913315.
    _lng_stream: list[float]  # directLongitude, eg. 7.572167655453086.
    _altitude_stream: list[float]  # directElevation [m], eg. 1476.4000244140625.
    _heartrate_stream: list[float]  # directHeartRate [bpm], eg. 138.0.

    _all_stream_names: list[str] = (
        "_ts_stream",
        "_elapsed_time_stream",
        "_non_paused_time_stream",
        "_moving_time_stream",
        "_distance_stream",
        "_speed_stream",
        "_lat_stream",
        "_lng_stream",
        "_altitude_stream",
        "_heartrate_stream",
    )

    def __init__(self, data: dict, do_keep_raw_data: bool = False):
        """

        Args:
            data [dict]: the raw response data received by `garminconnect` lib.
            do_keep_raw_data: True to keep the raw response data. It can be large.
        """
        self.data = None

        self._parse_raw_data(data)

        # Store data only if requested. It duplicates data and it can be large.
        if not do_keep_raw_data:
            del data
        else:
            super().__init__(data)

    def get_ts_stream(
        self,
        segment_start_meters: int | None = None,
        segment_end_meters: int | None = None,
    ) -> list[float]:
        """
        Args:
            segment_start_meters: extract a segment by distance, by meters, eg. 0.
            segment_end_meters: extract a segment by distance, by meters, eg. 21000.
        """
        # I've never found None values in this stream.
        return self._get_stream(
            self._ts_stream,
            False,
            segment_start_meters,
            segment_end_meters,
        )

    def get_elapsed_time_stream(
        self,
        segment_start_meters: int | None = None,
        segment_end_meters: int | None = None,
    ) -> list[float]:
        """
        Args:
            segment_start_meters: extract a segment by distance, by meters, eg. 0.
            segment_end_meters: extract a segment by distance, by meters, eg. 21000.
        """
        # I've never found None values in this stream.
        return self._get_stream(
            self._elapsed_time_stream,
            False,
            segment_start_meters,
            segment_end_meters,
        )

    def get_non_paused_time_stream(
        self,
        segment_start_meters: int | None = None,
        segment_end_meters: int | None = None,
    ) -> list[float]:
        """
        Args:
            segment_start_meters: extract a segment by distance, by meters, eg. 0.
            segment_end_meters: extract a segment by distance, by meters, eg. 21000.
        """
        # I've never found None values in this stream.
        return self._get_stream(
            self._non_paused_time_stream,
            False,
            segment_start_meters,
            segment_end_meters,
        )

    def get_moving_time_stream(
        self,
        segment_start_meters: int | None = None,
        segment_end_meters: int | None = None,
    ) -> list[float]:
        """
        Args:
            segment_start_meters: extract a segment by distance, by meters, eg. 0.
            segment_end_meters: extract a segment by distance, by meters, eg. 21000.
        """
        # I've never found None values in this stream.
        return self._get_stream(
            self._moving_time_stream,
            False,
            segment_start_meters,
            segment_end_meters,
        )

    def get_distance_stream(
        self,
        segment_start_meters: int | None = None,
        segment_end_meters: int | None = None,
    ) -> list[float]:
        """
        Args:
            segment_start_meters: extract a segment by distance, by meters, eg. 0.
            segment_end_meters: extract a segment by distance, by meters, eg. 21000.
        """
        # I've never found None values in this stream.
        return self._get_stream(
            self._distance_stream,
            False,
            segment_start_meters,
            segment_end_meters,
        )

    def get_speed_stream(
        self,
        do_remove_none_values: bool = False,
        segment_start_meters: int | None = None,
        segment_end_meters: int | None = None,
    ) -> list[float]:
        """
        Args:
            do_remove_none_values: filter out None values.
            segment_start_meters: extract a segment by distance, by meters, eg. 0.
            segment_end_meters: extract a segment by distance, by meters, eg. 21000.
        """
        # I found None values in this stream.
        return self._get_stream(
            self._speed_stream,
            do_remove_none_values,
            segment_start_meters,
            segment_end_meters,
        )

    def get_lat_stream(
        self,
        do_remove_none_values: bool = False,
        segment_start_meters: int | None = None,
        segment_end_meters: int | None = None,
    ) -> list[float]:
        """
        Args:
            do_remove_none_values: filter out None values.
            segment_start_meters: extract a segment by distance, by meters, eg. 0.
            segment_end_meters: extract a segment by distance, by meters, eg. 21000.
        """
        # I found None values in this stream.
        return self._get_stream(
            self._lat_stream,
            do_remove_none_values,
            segment_start_meters,
            segment_end_meters,
        )

    def get_lng_stream(
        self,
        do_remove_none_values: bool = False,
        segment_start_meters: int | None = None,
        segment_end_meters: int | None = None,
    ) -> list[float]:
        # I found None values in this stream.
        """
        Args:
            do_remove_none_values: filter out None values.
            segment_start_meters: extract a segment by distance, by meters, eg. 0.
            segment_end_meters: extract a segment by distance, by meters, eg. 21000.
        """
        # I found None values in this stream.
        return self._get_stream(
            self._lng_stream,
            do_remove_none_values,
            segment_start_meters,
            segment_end_meters,
        )

    def get_altitude_stream(
        self,
        segment_start_meters: int | None = None,
        segment_end_meters: int | None = None,
    ) -> list[float]:
        """
        Args:
            segment_start_meters: extract a segment by distance, by meters, eg. 0.
            segment_end_meters: extract a segment by distance, by meters, eg. 21000.
        """
        # I've never found None values in this stream.
        return self._get_stream(
            self._altitude_stream,
            False,
            segment_start_meters,
            segment_end_meters,
        )

    def get_heartrate_stream(
        self,
        do_remove_none_values: bool = False,
        segment_start_meters: int | None = None,
        segment_end_meters: int | None = None,
    ) -> list[float]:
        """
        Args:
            do_remove_none_values: filter out None values.
            segment_start_meters: extract a segment by distance, by meters, eg. 0.
            segment_end_meters: extract a segment by distance, by meters, eg. 21000.
        """
        # I found None values in this stream.
        return self._get_stream(
            self._heartrate_stream,
            do_remove_none_values,
            segment_start_meters,
            segment_end_meters,
        )

    def _get_stream(
        self,
        stream: list,
        do_remove_none_values: bool = False,
        segment_start_meters: int | None = None,
        segment_end_meters: int | None = None,
    ) -> list:
        data = stream

        if do_remove_none_values:
            data = [x for x in data if x is not None]

        if segment_start_meters or segment_end_meters:
            data = self._extract_segment_by_distance(
                data, segment_start_meters, segment_end_meters
            )

        return data

    def _parse_raw_data(self, data: dict[str, Any]):
        ## Parse basic attrs.
        self.activity_id = data["activityId"]
        # The tot number datapoints in the original dataset collected by the device.
        self.original_dataset_size = data["totalMetricsCount"]
        # The number of datapoints in this response: it is <= `original_dataset_size`
        #  as it can be a subset of the original dataset collected by the device.
        self.streams_size = data["metricsCount"]

        ## Parse the metrics descriptors, which have different order in every response.
        self._parse_relevant_metric_descriptors(data["metricDescriptors"])

        ## Parse the relevant metrics (and ignore the rest).
        self._parse_relevant_metrics(data["activityDetailMetrics"])

    def _parse_relevant_metric_descriptors(self, metric_descriptors_attr: list[dict]):
        self._relevant_metric_descriptors = dict()
        for m in metric_descriptors_attr:
            if m["key"] == "sumElapsedDuration":
                self._relevant_metric_descriptors["elapsed_time_stream"] = m[
                    "metricsIndex"
                ]
            elif m["key"] == "sumMovingDuration":
                self._relevant_metric_descriptors["moving_time_stream"] = m[
                    "metricsIndex"
                ]
            elif m["key"] == "sumDuration":
                self._relevant_metric_descriptors["non_paused_time_stream"] = m[
                    "metricsIndex"
                ]
            elif m["key"] == "directTimestamp":
                self._relevant_metric_descriptors["ts_stream"] = m["metricsIndex"]
            elif m["key"] == "sumDistance":
                self._relevant_metric_descriptors["distance_stream"] = m["metricsIndex"]
            elif m["key"] == "directSpeed":
                self._relevant_metric_descriptors["speed_stream"] = m["metricsIndex"]
            elif m["key"] == "directLatitude":
                self._relevant_metric_descriptors["lat_stream"] = m["metricsIndex"]
            elif m["key"] == "directLongitude":
                self._relevant_metric_descriptors["lng_stream"] = m["metricsIndex"]
            elif m["key"] == "directElevation":
                self._relevant_metric_descriptors["altitude_stream"] = m["metricsIndex"]
            elif m["key"] == "directHeartRate":
                self._relevant_metric_descriptors["heartrate_stream"] = m[
                    "metricsIndex"
                ]

    def _parse_relevant_metrics(
        self, activity_detail_metrics_attr: list[dict[str, list[float | None]]]
    ):
        # Initialize all streams vars to en empty list.
        for stream_name in self._all_stream_names:
            setattr(self, stream_name, [])

        # Fill all streams lists.
        for metric in activity_detail_metrics_attr:
            x: list = metric["metrics"]
            self._elapsed_time_stream.append(
                x[self._relevant_metric_descriptors["elapsed_time_stream"]]
            )
            self._moving_time_stream.append(
                x[self._relevant_metric_descriptors["moving_time_stream"]]
            )
            self._non_paused_time_stream.append(
                x[self._relevant_metric_descriptors["non_paused_time_stream"]]
            )
            self._ts_stream.append(x[self._relevant_metric_descriptors["ts_stream"]])
            self._distance_stream.append(
                x[self._relevant_metric_descriptors["distance_stream"]]
            )
            self._speed_stream.append(
                x[self._relevant_metric_descriptors["speed_stream"]]
            )
            self._lat_stream.append(x[self._relevant_metric_descriptors["lat_stream"]])
            self._lng_stream.append(x[self._relevant_metric_descriptors["lng_stream"]])
            self._altitude_stream.append(
                x[self._relevant_metric_descriptors["altitude_stream"]]
            )
            self._heartrate_stream.append(
                x[self._relevant_metric_descriptors["heartrate_stream"]]
            )

    def _extract_segment_by_distance(
        self,
        stream: list,
        segment_start_meters: int | None = None,
        segment_end_meters: int | None = None,
    ) -> list:
        """
        Given a stream, extract a segment by distance.
        """
        ix_start, ix_end = self._get_streams_indices_for_distance_segment(
            segment_start_meters, segment_end_meters
        )
        return stream[ix_start:ix_end]

    def _get_streams_indices_for_distance_segment(
        self,
        segment_start_meters: int | None = None,
        segment_end_meters: int | None = None,
    ) -> tuple[int, int]:
        """
        Get the start and end indices to be used on any stream to extract a segment
         by distance.
        """
        distance = self.get_distance_stream()

        if segment_start_meters is None:
            segment_start_meters = distance[0]
        if segment_end_meters is None:
            segment_end_meters = distance[-1]

        ix_start = None
        ix_end = None
        for i in range(len(distance)):
            if ix_start is None and distance[i] >= segment_start_meters:
                ix_start = i
            if ix_end is None and distance[i] >= segment_end_meters:
                ix_end = i
            if ix_start is not None and ix_end is not None:
                break
        return ix_start, ix_end


class ActivityTypedSplitsResponse(BaseGarminResponse):
    """
    See docstring in GarminConnectClient.get_activity_typed_splits().
    """

    # IMP: do NOT assign values to INSTANCE attrs here at class-level, but only type
    #  annotations. If you assign values they become CLASS attrs.
    data: dict[str, Any]

    @property
    def splits(self) -> list[dict]:
        """
        See docstring in GarminConnectClient.get_activity_typed_splits().
        """
        return self.data["splits"]

    def get_interval_active_splits(self) -> Generator[dict]:
        """
        See docstring in GarminConnectClient.get_activity_typed_splits().

        Get Typed Splits with "type": "INTERVAL_ACTIVE".

        Note: it's obsolete, instead use .filter(split_type=...).
        """
        warnings.warn("use filter(split_type=...)", DeprecationWarning)
        return self.filter(split_type="INTERVAL_ACTIVE")

    def filter(
        self,
        split_type: str | list[str] | None = None,
    ) -> Generator[dict]:
        """
        See docstring in GarminConnectClient.get_activity_typed_splits().

        Get Typed Splits with "type": "INTERVAL_ACTIVE".
        """
        # Note: if I want to extend this method to support different filters, then see
        #  the architecture of ListActivitiesResponse.filter() in lib strava-client.

        for split in self.splits:
            matched = True

            if split_type:
                if isinstance(split_type, str):
                    if split_type == "KNOWN_INTERVALS":
                        split_type = [
                            "INTERVAL_ACTIVE",
                            "INTERVAL_REST",
                            "INTERVAL_RECOVERY",
                            "INTERVAL_COOLDOWN",
                        ]
                    else:
                        # Just make it a list.
                        split_type = [split_type]
            if split["type"] not in split_type:
                matched = False

            if matched:
                yield split

    @staticmethod
    def find_matching_stream_start_and_end_indexes_for_typed_split(
        typed_split: dict,
        # Note: make sure the details_resp has `max_metrics_data_count=100 * 1000`,
        #  otherwise you get wrong indexes.
        details_resp: ActivityDetailsResponse,
        do_ignore_metrics_count=False,
    ) -> tuple[int, int]:
        """
        Given a Typed Split (extracted from ActivityTypedSplitsResponse.splits or
         ActivityTypedSplitsResponse.get_interval_active_splits()), get the matching
         start and end indexes to be used in the streams returned by ActivityDetailsResponse.

        Use case: suppose I want to compute the min HR (which is not included in the
         Typed Splits data) or
         suppose I want to plot the pace in the slow intervals between two fast intervals
         that were tracked as Typed Split by pressing the lap button on the watch (so the
         slow intervals are NOT Typed Splits).
         Then I have to extract the start and end indexes of those fast Typed Splits, then
         analyze the ActivityDetailsResponse.get_speed_stream() by slicing from the end
         index of the first fast Typed Split and the start index of the second fast Typed
         Split (because that is the slow interval I am looking for).

        Args:
            typed_split: the dict returned by ActivityTypedSplitsResponse.splits or
             ActivityTypedSplitsResponse.get_interval_active_splits()
            details_resp: the ActivityDetailsResponse for the same activity that the Typed
             Split belongs to.

        Returns: a tuple of 2 ints with the start and end indexes.
        """

        def _get_ts(attr_name: str) -> int:
            date_str = typed_split[attr_name]
            if m := re.match(r"^.*\.(\d*)$", date_str):
                if m.group(1) == "0":
                    date_str = date_str[:-2]
                else:
                    raise DateIsoFormatError(value=date_str)
            date_dt = datetime_utils.parse_datetime_arg(
                date_str, is_naive_allowed=True
            ).replace(tzinfo=timezone.utc)
            date_ts: int = datetime_utils.utc_date_to_timestamp(date_dt)
            return date_ts

        start_ts = _get_ts("startTimeGMT")
        end_ts = _get_ts("endTimeGMT")

        ts_stream = details_resp.get_ts_stream()
        l = len(ts_stream)
        for i in (l / 3, l / 2, l * 2 / 3):
            i = round(i)
            delta = ts_stream[i + 1] - ts_stream[i]
            # The distance bewteen metrics seems to be bigger than 1 sec.
            # Maybe the given ActivityDetailsResponse was requested with a too low
            #  count of metrics, make sure to use `max_metrics_data_count=100 * 1000`.
            if delta > 1100 and not do_ignore_metrics_count:
                raise MetricsCountReminder(
                    "It looks like the distance between some"
                    " metrics is less than 1 sec. Please make sure to use"
                    " `max_metrics_data_count=100_000` in get_activity_details()"
                    " for the given ActivityDetailsResponse. This is not an error"
                    " but just a reminder."
                )

        # Find what indexes, in the ts_stream, match the start and end timestamp.
        start_ix = end_ix = None
        for i, ts in enumerate(ts_stream):
            if start_ix is None and ts >= start_ts * 1000:
                start_ix = i
            if end_ix is None and ts >= end_ts * 1000:
                end_ix = i
                break

        return start_ix, end_ix


class ActivitySplitsResponse(BaseGarminResponse):
    """
    See docstring in GarminConnectClient.get_activity_splits().
    """

    # IMP: do NOT assign values to INSTANCE attrs here at class-level, but only type
    #  annotations. If you assign values they become CLASS attrs.
    data: dict[str, Any]

    @property
    def splits(self) -> dict:
        """
        Regular splits are defined automatically with the Auto Lap feature: eg. every
         1km in a run and 3km in a ride.
        (TYPED splits are the more detailed version of regular splits, see
          get_activity_splits())
        """
        return self.data["lapDTOs"]


class SearchActivitiesResponse(BaseGarminResponse):
    """
    See docstring in GarminConnectClient.search_activity().
    """

    # IMP: do NOT assign values to INSTANCE attrs here at class-level, but only type
    #  annotations. If you assign values they become CLASS attrs.
    data: list[dict[str, Any]]


class DownloadFitContentResponse(BaseGarminResponse):
    # IMP: do NOT assign values to INSTANCE attrs here at class-level, but only type
    #  annotations. If you assign values they become CLASS attrs.

    # Zip bytes.
    data: bytes

    def save_to_file(self, zip_file_path: Path | str):
        with open(zip_file_path, "wb") as fb:
            fb.write(self.data)

    def get_stream(self, stream_name: str):
        if stream_name not in (
            "timestamp",
            "position_lat",
            "position_long",
            "distance",
            "enhanced_speed",
            "enhanced_altitude",
            "heart_rate",
            "temperature",
        ):
            raise DownloadFitContentResponseError(f"Stream name unknown: {stream_name}")

        content = None

        with zipfile.ZipFile(io.BytesIO(self.data)) as zip_file:
            file_names = zip_file.namelist()
            if len(file_names) < 1:
                raise DownloadFitContentResponseError(
                    "No file found in the downloaded zip file"
                )
            elif len(file_names) > 1:
                raise DownloadFitContentResponseError(
                    "Many files found in the downloaded zip file"
                )
            file_name = file_names[0]
            with zip_file.open(file_name) as fit_file:
                content = fit_file.read()

        # stream = Stream.from_file("~/Desktop/18606916834_ACTIVITY.fit")
        stream = Stream.from_bytes_io(io.BytesIO(content))
        decoder = Decoder(stream)

        data_stream = []

        def mesg_listener(mesg_num, message):
            if mesg_num == Profile["mesg_num"]["RECORD"]:
                # `message` is a dict like:
                # {
                #     "timestamp": datetime.datetime(
                #         2025, 4, 18, 7, 17, 9, tzinfo=datetime.timezone.utc
                #     ),
                #     "position_lat": 545465659,
                #     "position_long": 115541086,
                #     "distance": 0.0,
                #     "enhanced_speed": 0.205,
                #     "enhanced_altitude": 289.79999999999995,
                #     "grit": 0.0,
                #     "flow": 0.0,
                #     "heart_rate": 54,
                #     "temperature": 25,
                #     107: 0,
                #     134: 100,
                #     135: 1,
                #     136: 51,
                #     137: 99,
                #     138: 99,
                #     143: 83,
                #     144: 54,
                # }
                data = message.get(stream_name)
                if data:
                    data_stream.append(data)

        messages, errors = decoder.read(mesg_listener=mesg_listener)

        if len(errors) > 0:
            raise DownloadFitContentResponseError(
                f"Error while decoding fit file: {errors}"
            )

        return data_stream


class MatchingActivitiesResponse(BaseGarminResponse):
    """
    See docstring in GarminConnectClient.search_garmin_activity_matching_strava_activity().
    """

    def __init__(self, garmin_activity_dict: dict, strava_activity_dict: dict):
        self.garmin_activity_dict = garmin_activity_dict
        self.strava_activity_dict = strava_activity_dict

    @property
    def garmin_activity_id(self):
        return self.garmin_activity_dict["activityId"]

    @property
    def strava_activity_id(self):
        return self.strava_activity_dict["id"]


class BaseGarminResponseException(Exception): ...


class DownloadFitContentResponseError(BaseGarminResponseException): ...


class MetricsCountReminder(BaseGarminResponseException): ...


class DateIsoFormatError(BaseGarminResponseException):
    """
    '2024-02-06T17:20:32' or '2024-02-06T17:20:32+00:00' or any other format known
     by `datetime.fromisoformat()`.
    But instead it ends with '.5' which is like a fraction of a second.
    And that fraction is not '.0', otherwise we woud just ignore it.
    """

    def __init__(
        self,
        value: str,
        message="Wrong ISO format. Supported formats like '2024-02-06T17:20:32' and"
        " '2024-02-06T17:20:32+00:00' and any other format known by"
        " `datetime.fromisoformat()`.  But instead it ends with '.5' which is like a"
        " fraction of a second. And that fraction is not '.0', otherwise we woud just"
        " ignore it.",
    ):
        super().__init__(message)
