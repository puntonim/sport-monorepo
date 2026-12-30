from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from statistics import fmean

import datetime_utils
import matplotlib as mpl
import matplotlib.pyplot as plt
import number_utils
import numpy as np
import pandas as pd
import speed_utils
from garmin_connect_client import (
    ActivityDetailsResponse,
    ActivitySummaryResponse,
    ActivityTypedSplitsResponse,
)
from garmin_connect_client.garmin_connect_token_managers import (
    FakeTestGarminConnectTokenManager,
    FileGarminConnectTokenManager,
)
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from rich import box
from rich.table import Table
from strava_client.strava_token_managers import (
    AwsParameterStoreStravaTokenManager,
    FakeTestStravaTokenManager,
    FileStravaTokenManager,
)

from ....base_cli_view import ActivityId, ConsoleAdapter
from ....conf import settings
from ... import base_api, base_plot
from ...base_plot import _get_bpm_range_for_hr_zone, _make_subtitle, _make_title
from .ints_autodetection import autodetect_intervals
from .ints_garmin_extraction import (
    BaseGarminIntervalsExtractorException,
    GarminIntervalsExtractor,
)
from .ints_plan import SPEED_ENUM, IntervalSpecs, IntervalsPlan

console = ConsoleAdapter()


@dataclass
class CollectedData:
    summary_resp: ActivitySummaryResponse = None
    details_resp: ActivityDetailsResponse = None
    typed_splits_resp: ActivityTypedSplitsResponse = None
    intervals_data_df = pd.DataFrame(
        {
            "stream_start_ix": pd.Series(dtype="int64"),
            "stream_end_ix": pd.Series(dtype="int64"),
            # Eg. in 12x 2min fast, 1min slow there would be 2 groups: 0 for fast
            #  intervals and 1 for slow intervals. So, all fast intervals would have
            #  group id 0, and all slow intervals would have group id 1.
            "group_id": pd.Series(dtype="int64"),
            # Eg. "INTERVAL_ACTIVE" | "INTERVAL_REST".
            "type_original": pd.Series(dtype="str"),
            "elapsed_duration": pd.Series(dtype="int64"),
            "speed_avg": pd.Series(dtype="float64"),  # m/s.
            # Speed drop := speed avg curr interval [m/s] - speed avg prev interval [m/s].
            # Note: only for intervals w/ group_id=1 (slow), None for intervals w/
            #  group_id=0 (fast).
            "pace_drop_s": pd.Series(dtype="int64"),  # seconds.
            "hr_min": pd.Series(dtype="int64"),
            "hr_avg": pd.Series(dtype="int64"),
            "hr_max": pd.Series(dtype="int64"),
            # HR drop := HR max prev interval - HR min current interval.
            # Note: only for intervals w/ group_id=1 (slow), None for intervals w/
            #  group_id=0 (fast).
            "hr_drop": pd.Series(dtype="int64"),
            "distance": pd.Series(dtype="int64"),
            # Actual type ints_plan.IntervalSpecs.
            "interval_specs": pd.Series(dtype="object"),
            "start_ts": pd.Series(dtype="datetime64[ns]"),
            "end_ts": pd.Series(dtype="datetime64[ns]"),
        },
    )


class PlotIntervalRunApiCmd(
    base_api.MixinGarminRequestsApi,
    base_plot.MixinBarHPlot,
    base_plot.MixinHrPlot,
):
    """
    Plots to support the analysis of a distance interval run activity performance.
    """

    class TIME_OR_PACE_BARS_ENUM(StrEnum):
        TIME_ACTIVE__TIME_REST = "TIME_ACTIVE__TIME_REST"
        PACE_ACTIVE__PACE_RECOVERY = "PACE_ACTIVE__PACE_RECOVERY"
        PACE_ACTIVE__TIME_REST = "PACE_ACTIVE__TIME_REST"

    def __init__(
        self,
        activity_id: ActivityId | str,
        # Eg. "2x 120s@FAST|PACE+TIME|HR_MAM 60s+-10s@SLOW|PACE+PACE_DROP|HR_DROP 60s@FAST|PACE+PACE_DROP|HR_DROP 60s@SLOW|PACE+PACE_DROP|HR_DROP; 1x 1000m@MEDIUM".
        intervals_plan: str,
        # If False, use autodetection.
        do_use_garmin_typed_splits: bool = True,
        time_or_pace_bars_plot: (
            TIME_OR_PACE_BARS_ENUM | str
        ) = TIME_OR_PACE_BARS_ENUM.TIME_ACTIVE__TIME_REST,
        pace_plot_clip_x_axis_sec: tuple[int, int] | None = (60, 60),
        pace_plot_clip_y_axis_perc: tuple[float, float] | None = None,
        do_skip_hr_in_pace_plot: bool = False,
        title: str | None = None,
        figure_size: tuple[float, float] | None = None,  # width height.
        do_show_speed_threshold_autodetection: bool = False,
        garmin_connect_token_manager: (
            FileGarminConnectTokenManager | FakeTestGarminConnectTokenManager | None
        ) = None,
        strava_token_manager: (
            AwsParameterStoreStravaTokenManager
            | FileStravaTokenManager
            | FakeTestStravaTokenManager
            | None
        ) = None,
    ):
        """
        Args:
            activity_id: a str or an ActivityId instance, examples:
             ActivityId.make_from_string("garmin-11313479371")
             ActivityId.make_from_string("g-11313479371")
             ActivityId.make_from_string("strava-9240064780")
             ActivityId.make_from_string("s-9240064780")
             ActivityId.make_from_string("LATEST")
             ActivityId.make_from_string("LATEST-3")
             ActivityId.make_from_string("LATEST-RUN")
             ActivityId.make_from_string("LATEST-RIDE-3")
            intervals_plan: eg. "2x 120s@FAST|PACE+TIME|HR_MAM 60s+-10s@SLOW|PACE+PACE_DROP|HR_DROP 60s@FAST|PACE+PACE_DROP|HR_DROP 60s@SLOW|PACE+PACE_DROP|HR_DROP; 1x 1000m@MEDIUM";
             string to be parsed with ints_plan.py::IntervalsPlan.make_from_string()
             (see docs there).
            do_use_garmin_typed_splits: True to use Garmin Typed Splits to identify
             intervals. False to use autodetection.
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
             See docstring in GarminConnectClient.get_activity_typed_splits() in lib
              garmin-connect-client.
            time_or_pace_bars_plot: 3 options:
             TIME_OR_PACE_BARS_ENUM.TIME_ACTIVE__TIME_REST (default): use time bars for
              all intervals.
             TIME_OR_PACE_BARS_ENUM.PACE_ACTIVE__PACE_RECOVERY: use pace bars for all
              intervals.
             TIME_OR_PACE_BARS_ENUM.PACE_ACTIVE__TIME_REST: use pace bars for FAST and
              MEDIUM intervals and time for SLOW and REST intervals.
            pace_plot_clip_x_axis_sec: left sec from the 1st interval, right sec from
             the penultimate interval; default: (60, 60); None to disable. In the pace
             plot, cutting out, of the visible part of the plot the left seconds from
             the 1st interval and the right seconds from the penultimate interval.
             This is done because it is better visually: the plot is less compressed
             horizontally.
            pace_plot_clip_y_axis_perc: top %, bottom %; eg. (1.2, 0.45) | (0, 0.5). In
             the pace plot, cutting out, of the visible part of the plot, the top % and
             bottom % of data (so the fastest and slowest datapoints). This is done
             because it is better visually: the plot is less compressed vertically.
            do_skip_hr_in_pace_plot: skip adding HR line in the pace plot.
            title: figure title.
            figure_size: width height; customize the figure size, eg. (3.0, 5.5).
            do_show_speed_threshold_autodetection: for debug purpose, show the speed
             threshold autodetection in the plot.
            garmin_connect_token_manager: use FakeTestGarminConnectTokenManager when
             replaying VCR episodes.
            strava_token_manager: use FakeTestStravaTokenManager when
             replaying VCR episodes.
        """
        super().__init__(garmin_connect_token_manager)

        # Parse and validate activity_id.
        self.activity_id: ActivityId = activity_id
        if not isinstance(activity_id, ActivityId):
            self.activity_id = ActivityId.make_from_string(
                str(activity_id),
                # To allow LATEST-RUN | LATEST-RUN-3.
                do_allow_latest_activity_type_run=True,
                # To allow LATEST-RIDE | LATEST-RIDE-3.
                do_allow_latest_activity_type_ride=False,
            )
        # Computed later on.
        self.garmin_activity_id = None

        # The arg is str, but soon we are parsing it and casting to IntervalsPlan.
        self.intervals_plan: IntervalsPlan | str = intervals_plan

        self.do_use_garmin_typed_splits = do_use_garmin_typed_splits
        self.time_or_pace_bars_plot = time_or_pace_bars_plot
        self.pace_plot_clip_x_axis_sec = pace_plot_clip_x_axis_sec
        self.pace_plot_clip_y_axis_perc = pace_plot_clip_y_axis_perc
        self.do_skip_hr_in_pace_plot = do_skip_hr_in_pace_plot
        self.title = title
        self.figure_size = figure_size
        self.do_show_speed_threshold_autodetection = (
            do_show_speed_threshold_autodetection
        )
        self.garmin_connect_token_manager = garmin_connect_token_manager
        self.strava_token_manager = (
            strava_token_manager
            or AwsParameterStoreStravaTokenManager(
                settings.TOKEN_JSON_PARAMETER_STORE_KEY_PATH,
                settings.CLIENT_ID_PARAMETER_STORE_KEY_PATH,
                settings.CLIENT_SECRET_PARAMETER_STORE_KEY_PATH,
            )
        )

        # Computed later on.
        self.speed_threshold_autodetection = None

        # The store used for Garmin Connect API responses collected for all activities.
        self._s: list[CollectedData] = []

        # Matplotlib axes mosaic. This figure is made of 3 charts in 2 rows and 1 col.
        #  These _axes_mosaic represent these 2 rows and 1 col.
        #  Each item in the _axes_mosaic dict is an Axes instance: the x-axis and y-axis
        #  of an actual chart.
        self._axes_mosaic: dict[str, Axes]

    def _collect_intervals_data_from_garmin_typed_splits(self):
        self.intervals_plan: IntervalsPlan = IntervalsPlan.make_from_string(
            self.intervals_plan
        )
        extractor = GarminIntervalsExtractor(
            typed_splits_resp=self._s[0].typed_splits_resp,
            interval_specs_sequence=self.intervals_plan.interval_specs_sequence,
        )
        try:
            splits: list[dict] = extractor.extract_intervals()
        except BaseGarminIntervalsExtractorException as exc:
            raise IntervalExtractionError(
                f"Error while extracting intervals from Garmin Typed Splits\n"
                f"To view the typed splits run: `san print-typed-splits g-{self.garmin_activity_id}`"
            ) from exc

        # This has already been checked in GarminIntervalsExtractor.extract_intervals()
        #  so this line is just a reminder to myself.
        assert len(splits) == len(self.intervals_plan.interval_specs_sequence)

        # TODO deleteme?
        # # Collect all speeds to be used to define groups.
        # # Eg. ['MEDIUM', 'FAST', 'REST'] for Garmin activity id 24885760642 (with plan
        # #  "8x 400m@MEDIUM 400m+-11m@FAST 180s+-60s@REST").
        # speeds = []
        # for interval_specs in self.intervals_plan:
        #     if interval_specs.speed not in speeds:
        #         speeds.append(interval_specs.speed)

        # Find the matching stream start and end indexes for each typed split.
        rows = []
        for split in splits:
            start_ix, end_ix = self._s[
                0
            ].typed_splits_resp.find_matching_stream_start_and_end_indexes_for_typed_split(
                split, self._s[0].details_resp
            )
            hr_slice = self._s[0].details_resp.get_heartrate_stream(
                do_remove_none_values=True
            )[start_ix : end_ix + 1]
            hr_min = min(hr_slice)
            rows.append(
                dict(
                    stream_start_ix=start_ix,
                    stream_end_ix=end_ix,
                    group_id=split["interval_specs"].group_id,
                    type_original=split["type"],
                    elapsed_duration=round(split["elapsedDuration"]),
                    speed_avg=split["averageSpeed"],
                    # pace_drop_s
                    hr_min=round(hr_min),
                    hr_avg=round(split["averageHR"]),
                    hr_max=round(split["maxHR"]),
                    # hr_drop
                    distance=round(split["distance"]),
                    interval_specs=split["interval_specs"],
                    start_ts=pd.to_datetime(split["startTimeGMT"]),
                    end_ts=pd.to_datetime(split["endTimeGMT"]),
                )
            )
        # Finally load all data in a DataFrame.
        self._s[0].intervals_data_df = pd.DataFrame(rows)

        ## Compute PACE DROP and HR DROP (ony for intervals after the 1st).
        group_ids: list[int] = (
            self._s[0].intervals_data_df["group_id"].drop_duplicates().to_list()
        )
        for group_id in group_ids:
            # Skip the first group.
            if group_id == 0:
                continue

            df = self._s[0].intervals_data_df
            # Pace drop [s] := 60 * (speed avg curr interval [min/km base 10] - speed avg prev interval [min/km base 10]).
            # Note: only for intervals after the 1st.
            c = speed_utils.mps_to_minpkm_base10
            df.loc[df["group_id"] == group_id, "pace_drop_s"] = round(
                (c(df["speed_avg"]) - c(df["speed_avg"].shift(1))) * 60
            ).astype("Int64")
            # HR drop := HR min current interval - HR max prev interval.
            # Note: only for intervals after the 1st.
            df.loc[df["group_id"] == group_id, "hr_drop"] = (
                df["hr_min"] - df["hr_max"].shift(1)
            ).astype("Int64")

            # Reorder cols for a better print.
            df.insert(6, "pace_drop_s", df.pop("pace_drop_s"))
            df.insert(10, "hr_drop", df.pop("hr_drop"))

        console.print(
            f"Extracted the following intervals from the Garmin Typed Splits, with plan '{self.intervals_plan.original_text}':"
        )
        console.print(
            # Rename long col names so they can fit in my laptop's display.
            self._s[0].intervals_data_df.rename(
                {
                    "stream_start_ix": "st_ix",
                    "stream_end_ix": "en_ix",
                    "group_id": "grp",
                    "elapsed_duration": "ela_dur",
                    "distance": "dist",
                    "speed_avg": "spd_avg",
                    "pace_drop_s": "pce_drp_s",
                    "hr_drop": "hr_drp",
                },
                axis=1,
            )
        )
        console.print("")

    def _collect_intervals_data_with_autodetection(self):
        # TODO THIS METHOD HAS YET TO BE IMPLEMENTED!!!

        raise NotImplementedError

        # TODO See dir 'autodetect_intervals' that I moved to the Desktop.
        intervals_data, self.speed_threshold_autodetection = autodetect_intervals(
            self._s[0].details_resp
        )
        self._s[0].intervals_data_df = pd.DataFrame(intervals_data)

        # TODO this code is just copied from the method above.
        # Compute aggregated stats.
        _df = self._s[0].intervals_data_df
        # Speed drop := speed avg curr interval [m/s] - speed avg prev interval [m/s].
        # Note: only for intervals w/ group_id=1 (slow), None for intervals w/
        #  group_id=0 (fast).
        _ = speed_utils.mps_to_minpkm_base10
        _df.loc[_df["group_id"] == 1, "pace_drop_s"] = (
            _(_df["speed_avg"]) - _(_df["speed_avg"].shift(1))
        ) * 60
        # HR drop := HR max prev interval - HR min current interval.
        # Note: only for intervals w/ group_id=1 (slow), None for intervals w/
        #  group_id=0 (fast).
        # Note: not .astype(np.int64) because there are NaN values.
        _df.loc[_df["group_id"] == 1, "hr_drop"] = (
            _df["hr_max"].shift(1) - _df["hr_min"]
        ).astype("Int64")

        console.print("Autodetected the following intervals:")
        console.print(
            # Rename long col names so they can fit in my laptop's display.
            _df.rename(
                {
                    "stream_start_ix": "strm_start_ix",
                    "stream_end_ix": "strm_end_ix",
                    "group_id": "g_id",
                    "elapsed_duration": "ela_dur",
                    "distance": "dist",
                },
                axis=1,
            )
        )
        console.print("")

    def _collect_intervals_data_by_distance(self):
        # TODO this is just a draft, to be implemented soon.

        raise NotImplementedError

        dist_stream = self._s[0].details_resp.get_distance_stream()

        start_dist = 2440
        # end_dist = 7430
        end_dist = 7425

        ## Find what indexes, in the distance_stream, match the start and end distance.
        start_ix = end_ix = None
        for i, dist in enumerate(dist_stream):
            if start_ix is None and dist >= start_dist:
                start_ix = i
            if end_ix is None and dist >= end_dist:
                end_ix = i
                break

        # TODO in Garmin client, forse devo cambiare end_ix in end_ix+1!!!!

        ## Elapsed duration.
        elaps_time_slice = self._s[0].details_resp.get_elapsed_time_stream(
            segment_start_meters=start_dist, segment_end_meters=end_dist
        )
        elapsed_duration = elaps_time_slice[-1] - elaps_time_slice[0]

        ## Distance.
        distance = end_dist - start_dist

        ## Speed avg.
        speed_avg = distance / elapsed_duration

        ## HR.
        hr_slice = self._s[0].details_resp.get_heartrate_stream(
            segment_start_meters=start_dist,
            segment_end_meters=end_dist,
            do_remove_none_values=True,
        )
        hr_min = min(hr_slice)
        hr_avg = fmean(hr_slice)
        hr_max = max(hr_slice)

        #### TODO
        self.intervals_plan = IntervalsPlan(
            interval_specs_sequence=(
                IntervalSpecs(
                    speed=SPEED_ENUM.FAST,
                    length_value=distance,
                    length_unit="m",
                    length_tolerance=0,
                    group_id=0,
                ),
            ),
            original_text="1x 5000m+-100m@FAST",
        )

        rows = []
        rows.append(
            dict(
                stream_start_ix=start_ix,
                stream_end_ix=end_ix,
                group_id=0,  # TODO
                type_original=None,  # TODO
                elapsed_duration=round(elapsed_duration),
                speed_avg=speed_avg,
                pace_drop_s=None,  # TODO
                hr_min=round(hr_min),
                hr_avg=round(hr_avg),
                hr_max=round(hr_max),
                hr_drop=None,  # TODO
                distance=distance,
                interval_specs=self.intervals_plan.interval_specs_sequence[0],  # TODO
                start_ts=None,  # TODO
                end_ts=None,  # TODO
            )
        )
        # Finally load all data in a DataFrame.
        self._s[0].intervals_data_df = pd.DataFrame(rows)

        console.print(
            f"Extracted the following intervals, with distance plan '{self.intervals_plan.original_text}':"
        )
        console.print(
            # Rename long col names so they can fit in my laptop's display.
            self._s[0].intervals_data_df.rename(
                {
                    "stream_start_ix": "st_ix",
                    "stream_end_ix": "en_ix",
                    "group_id": "grp",
                    "elapsed_duration": "ela_dur",
                    "distance": "dist",
                    "speed_avg": "spd_avg",
                    "pace_drop_s": "pce_drp_s",
                    "hr_drop": "hr_drp",
                },
                axis=1,
            )
        )
        console.print("")

    def _plot_pace_line(self):
        # TODO this code was initially copied from plot-simple-run, so it would be nice
        #  to join the 2 method. The main diff are:
        #  - this plot is over time and not distance
        #  - there are less features (like the xtick labels are simpler here)
        #  - it supports trimming by elapsed time
        #  - it highlights the intervals by colouring the bg to gray
        #  Maybe I could create a mixin method that performs the common things
        #   and then do the specific things in each actual method.

        a: Axes = self._axes_mosaic["pace-line"]
        a.set_facecolor(base_plot.COL_BG)

        # X data: elapsed time is best for interval runs where I never stopped/paused.
        xdata_elapsed_time = self._s[0].details_resp.get_elapsed_time_stream()
        # Y data: PACE in m/s. And m/s is the best unit as it can be easily compared
        #  (while 4:10 min/km cannot be easily compared) and, being the original metric,
        #  it's not rounded up like it'd be if I converted to min/km base10 or base60.
        _speed_stream = self._s[0].details_resp.get_speed_stream(
            do_remove_none_values=False
        )
        ydata_pace_mps_df = pd.DataFrame(_speed_stream, columns=["pace"])
        del _speed_stream

        # Plot PACE line.
        a.plot(
            xdata_elapsed_time,
            ydata_pace_mps_df,
            color=base_plot.COL_PLUM,
            alpha=0.8,
            linewidth=3.0,
        )
        # Plot HR line.
        if not self.do_skip_hr_in_pace_plot:
            # Get HR.
            ydata_hr = self._s[0].details_resp.get_heartrate_stream(
                do_remove_none_values=False
            )
            # Plot HR on twin X axis.
            # Create new Axes that share the x-axis.
            atwinx_hr: Axes = a.twinx()
            atwinx_hr.plot(
                xdata_elapsed_time,
                ydata_hr,
                color="red",
                alpha=0.2,
            )

        ## Format.
        # Axes labels.
        a.set_ylabel("Pace [min/km]", fontsize=9, antialiased=True)
        a.set_xlabel("Elapsed time", fontsize=9, antialiased=True)  # labelpad=13.0)

        # Y ticks labels: convert the to pace from m/s to min/km base60.
        a.yaxis.set_major_formatter(
            mpl.ticker.FuncFormatter(lambda x, pos: self._fmt_pace(x))
        )
        a.yaxis.grid(color="gray", alpha=0.2, linestyle="--")

        # X ticks labels: time.
        a.xaxis.set_major_formatter(
            mpl.ticker.FuncFormatter(
                lambda x, pos: datetime_utils.seconds_to_hh_mm_ss(x)
            )
        )

        # Clip X axis: 60sec before the 1st interval, 60sec after the penultimate
        #  interval (as the last one is a long cooldown).
        if self.pace_plot_clip_x_axis_sec:
            stream_start_ix = self._s[0].intervals_data_df["stream_start_ix"].iloc[0]
            _x_axis_left = (
                xdata_elapsed_time[stream_start_ix] - self.pace_plot_clip_x_axis_sec[0]
            )
            if len(self._s[0].intervals_data_df) > 1:
                stream_end_ix = self._s[0].intervals_data_df["stream_end_ix"].iloc[-2]
            else:
                stream_end_ix = self._s[0].intervals_data_df["stream_end_ix"].iloc[-1]
            _x_axis_right = (
                xdata_elapsed_time[stream_end_ix] + self.pace_plot_clip_x_axis_sec[1]
            )
            a.set_xlim(left=_x_axis_left, right=_x_axis_right)
        else:
            a.set_xlim(left=0, right=xdata_elapsed_time[-1])

        # Clip Y axis: set the bottom|top of y-axis to the best pace of the
        #  lowest|highest 0.5% pace datapoint. With simpler words: cutting out of the
        #  visible part of the chart the slowest|fastest 0.5% pace datapoints. This is
        #  done because it is better visually: the chart is less compressed vertically.
        if self.pace_plot_clip_y_axis_perc and self.pace_plot_clip_y_axis_perc[0]:
            n = (
                ydata_pace_mps_df["pace"].size
                / 100
                * self.pace_plot_clip_y_axis_perc[0]
            )
            top = (
                ydata_pace_mps_df["pace"]
                # Get the 0.5% largest datapoints, so the fastest paces.
                .nlargest(round(n) or 1)
                # And get the last one, so the slowest of the fastest 0.5% paces.
                .iloc[-1]
            )
            a.set_ylim(top=top)
        if self.pace_plot_clip_y_axis_perc and self.pace_plot_clip_y_axis_perc[1]:
            n = (
                ydata_pace_mps_df["pace"].size
                / 100
                * self.pace_plot_clip_y_axis_perc[1]
            )
            bottom = (
                ydata_pace_mps_df["pace"]
                # Get the 0.5% smallest datapoints, so the slowest paces.
                .nsmallest(round(n) or 1)
                # And get the last one, so the fastest of the slowest 0.5% paces.
                .iloc[-1]
            )
            a.set_ylim(bottom=bottom)

        # Annotation: Z0, Z1, Z2, etc on the Y right.
        if not self.do_skip_hr_in_pace_plot:
            # Get the HR zones bpm ranges.
            hr_min = min(tuple(x for x in ydata_hr if x is not None))
            hr_max_ever = settings.HR_MAX_EVER_RUN
            z0_x0, z0_x1 = _get_bpm_range_for_hr_zone(0, hr_min, hr_max_ever)
            z1_x0, z1_x1 = _get_bpm_range_for_hr_zone(1, hr_min, hr_max_ever)
            z2_x0, z2_x1 = _get_bpm_range_for_hr_zone(2, hr_min, hr_max_ever)
            z3_x0, z3_x1 = _get_bpm_range_for_hr_zone(3, hr_min, hr_max_ever)
            z4_x0, z4_x1 = _get_bpm_range_for_hr_zone(4, hr_min, hr_max_ever)
            z5_x0, z5_x1 = _get_bpm_range_for_hr_zone(5, hr_min, hr_max_ever)

            # Set tick on the Y right axis with HR.
            # Hack: first just set it to anything, so it gets the min value, which is
            #  not simply min(ydata_hr) because this is a twin axis and the min can be
            #  min(ydata_pace_df["MA(pace)"]) which, also, is in a diff unit.
            # You see what I mean if you `san plot-simple-run 18948270166`.
            atwinx_hr.set_yticks([120])  # Hack, see ^.
            distance_ticks_m = (z0_x1, z1_x1, z2_x1, z3_x1, z4_x1, z5_x1)
            atwinx_hr.set_yticks(distance_ticks_m)
            atwinx_hr.set_ylabel("HR [bpm]", fontsize=9, antialiased=True)

            # Draw the labels Z0, Z1, Z2, ...
            for i, x in enumerate(
                (
                    (z0_x0, z0_x1),
                    (z1_x0, z1_x1),
                    (z2_x0, z2_x1),
                    (z3_x0, z3_x1),
                    (z4_x0, z4_x1),
                    (z5_x0, z5_x1),
                )
            ):
                x0, x1 = x
                # Draw "Z0" only if there's enough room.
                if x1 - atwinx_hr.get_ylim()[0] > 9:
                    atwinx_hr.annotate(
                        f"Z{i}",
                        (atwinx_hr.get_xlim()[1], (x0 + x1) / 2),
                        xytext=(2.0, -0.6),
                        textcoords="offset fontsize",
                        color="red",
                        alpha=0.3,
                        fontsize=8,
                        fontweight="bold",
                        horizontalalignment="center",
                        antialiased=True,
                        path_effects=self.PATH_EFFECTS,
                    )

            # Annotation: PACE HR at the top left corner, with the matching colors.
            a.annotate(
                "PACE",
                (a.get_xlim()[0], a.get_ylim()[1]),
                xytext=(0.3, -1.2),
                textcoords="offset fontsize",
                color=base_plot.COL_PLUM,
                alpha=0.6,
                fontsize=8,
                fontweight="bold",
                antialiased=True,
                path_effects=self.PATH_EFFECTS,
            )
            a.annotate(
                "HR",
                (a.get_xlim()[0], a.get_ylim()[1]),
                xytext=(3.7, -1.2),
                textcoords="offset fontsize",
                color="red",
                alpha=0.3,
                fontsize=8,
                fontweight="bold",
                antialiased=True,
                path_effects=self.PATH_EFFECTS,
            )

        # Highlight SPEED_ENUM.FAST and SPEED_ENUM.MEDIUM intervals with gray
        #  background areas.
        xticks = []
        i = 0
        for df in self._s[0].intervals_data_df.itertuples():
            df: pd.DataFrame
            time_start = xdata_elapsed_time[df.stream_start_ix]
            time_end = xdata_elapsed_time[df.stream_end_ix]
            xticks.append(time_start)
            alpha = 0
            if df.interval_specs.speed == SPEED_ENUM.FAST:
                alpha = 0.2
            if df.interval_specs.speed == SPEED_ENUM.MEDIUM:
                alpha = 0.1
            if alpha:
                a.axvspan(
                    time_start,
                    time_end,
                    color="black",
                    alpha=alpha,
                )
            dur = datetime_utils.seconds_to_hh_mm_ss(
                df.elapsed_duration, do_hide_hours_and_mins_if_zero=True
            )
            dist = round(df.distance)
            if df.group_id == 0:
                i += 1
            txt = f"#{i}{df.interval_specs.speed[:1]}\n{dur}"
            txt += f"\n{dist}m"
            a.annotate(
                txt,
                ((time_start + time_end) / 2, a.get_ylim()[1]),
                xytext=(0, 0.3),
                textcoords="offset fontsize",
                color="gray",
                alpha=1,
                fontsize=7,
                # fontweight="bold",
                horizontalalignment="center",
                antialiased=True,
                path_effects=self.PATH_EFFECTS,
            )
        # Duplicate the x axis top (but unlike twinx the axis is the same).
        ax_secondary = a.secondary_xaxis("top")
        ax_secondary.set_xticks(xticks)
        ax_secondary.tick_params(top=True, labeltop=False)

        if (
            self.speed_threshold_autodetection
            and self.do_show_speed_threshold_autodetection
        ):
            a.axhline(
                y=self.speed_threshold_autodetection,
                color="black",
                alpha=0.8,
                linestyle=":",
                linewidth=1,
            )
            a.annotate(
                f"{self._fmt_pace(self.speed_threshold_autodetection)}/km",
                (a.get_xlim()[0], self.speed_threshold_autodetection),
                xytext=(0.2, 0.3),
                textcoords="offset fontsize",
                color="black",
                alpha=0.8,
                fontsize=7,
                # fontweight="bold",
                # horizontalalignment="center",
                antialiased=True,
                path_effects=self.PATH_EFFECTS,
            )

    def _plot_speed_bars(self):
        _tp = self.TIME_OR_PACE_BARS_ENUM

        a: Axes = self._axes_mosaic["speed-bars"]
        a.set_facecolor(base_plot.COL_BG)

        # Eg. 0, 1, 2.
        group_ids: list[int] = (
            self._s[0].intervals_data_df["group_id"].drop_duplicates().to_list()
        )

        max_x = None
        min_x = None
        xdata = list()
        ydata_range = None
        for i, group_id in enumerate(group_ids):
            # Just append an empty list so later on we can do `xdata[i] = ...`.
            xdata.append([])

            intervals = self._s[0].intervals_data_df[
                self._s[0].intervals_data_df["group_id"] == group_id
            ]

            # Check if it is time or pace bars.
            if intervals.iloc[0]["interval_specs"].speed in (
                SPEED_ENUM.FAST,
                SPEED_ENUM.MEDIUM,
            ):
                is_time = self.time_or_pace_bars_plot == _tp.TIME_ACTIVE__TIME_REST
                is_fast_or_medium = True
                is_slow_or_rest = False
            else:
                is_time = self.time_or_pace_bars_plot != _tp.PACE_ACTIVE__PACE_RECOVERY
                is_fast_or_medium = False
                is_slow_or_rest = True

            # Note: it's an interval, so there is no pause nor still time, and so
            #  elapsed_duration is the best choice (better than moving time), when
            #  `is_time`. When not `is_time` use speed_avg (to be conv to pace).
            col = "elapsed_duration" if is_time else "speed_avg"
            # Exclude the last interval as it is just a long cool down, when is_slow_or_rest.
            _ = intervals[col].iloc[:-1] if is_slow_or_rest else intervals[col]
            xdata[i] = _.tolist()
            avg = fmean(xdata[i])
            if is_slow_or_rest:
                # Use 0 as placeholder for the last interval because it is just a long
                #  cool down, when is_slow_or_rest.
                xdata[i].append(0)
            # Finally add the avg (computed before adding the "placeholder" 0).
            xdata[i].append(round(avg) if is_time else avg)

            # Update max and min for xdata.
            if is_fast_or_medium:
                if not max_x or max(xdata[i]) > max_x:
                    max_x = max(xdata[i])
                if not min_x or min(xdata[i]) < min_x:
                    min_x = min(xdata[i])

            ydata_range = np.arange(len(xdata[i]))
            ydata_range_for_barh_mixin = self._ydata_for_barh_mixin(
                ydata_range, i, len(group_ids)
            )
            # If it is a slow or rest interval then create new axes that shares the
            #  y-axis.
            axes = a
            if is_slow_or_rest:
                axes: Axes = a.twiny()
                axes.set_xscale("log")
                axes.set_axis_off()
            bar = axes.barh(
                y=ydata_range_for_barh_mixin,
                width=xdata[i],
                height=self._bar_height_for_barh_mixin(i, len(group_ids)),
                # label=self._make_legend_label(0),
                color=[base_plot.COL_PLUM for _ in range(len(ydata_range) - 1)]
                + [base_plot.COL_DARK_GRAY],
                alpha=0.9 if i == 0 else 0.4,
            )

            # Labels: time.
            if is_time:
                axes.bar_label(
                    bar,
                    fmt=self._fmt_time,
                    padding=2,
                    fontsize=7,
                    color="black" if i == 0 else "gray",
                    alpha=0.7,
                    antialiased=True,
                    path_effects=self.PATH_EFFECTS,
                )
                # Pace (for FAST and MEDIUM only).
                if is_fast_or_medium:
                    speeds = intervals["speed_avg"].tolist()
                    speeds.append(fmean(speeds))
                    for j in range(len(ydata_range_for_barh_mixin)):
                        a.annotate(
                            self._fmt_pace(speeds[j]) + "/km",
                            (xdata[i][j], ydata_range_for_barh_mixin[j]),
                            xytext=(-0.5, -0.3),
                            textcoords="offset fontsize",
                            # color=base_plot.COL_PLUM,
                            # alpha=0.9,
                            fontsize=6,
                            # fontweight="bold",
                            # style="italic",
                            horizontalalignment="right",
                            antialiased=True,
                            path_effects=self.PATH_EFFECTS,
                        )

            # Labels: pace and pace drop.
            else:
                labels = [
                    self._fmt_pace_and_drop_label(
                        interval.speed_avg, interval.pace_drop_s
                    )
                    for interval in intervals.itertuples()
                ]

                # Finally add the label for the average.
                # But if it is the last interval and it's a slow cooldown, then remove
                #  the label for the last interval.
                is_last_cooldown = i == len(group_ids) - 1 and is_slow_or_rest
                if is_last_cooldown:
                    labels[-1] = ""
                # Compute the pace drop avg.
                # Note: we already have the speed avg in xdata[i][-1].
                pace_drop_series = (
                    intervals["pace_drop_s"].iloc[:-1]
                    if is_last_cooldown
                    else intervals["pace_drop_s"]
                )
                pace_drop_avg = (
                    pace_drop_series.mean().round()
                    if pd.notna(intervals.iloc[0].pace_drop_s)
                    else None
                )
                labels.append(
                    self._fmt_pace_and_drop_label(xdata[i][-1], pace_drop_avg)
                )

                axes.bar_label(
                    bar,
                    labels=labels,
                    padding=2,
                    fontsize=7,
                    color="black" if i == 0 else "gray",
                    alpha=0.7,
                    antialiased=True,
                    path_effects=self.PATH_EFFECTS,
                )

        ## Format.
        # Invert the y-axis so the 1st attempt is on top.
        a.invert_yaxis()
        # Axes labels.
        lbl = "Time [s]"
        if self.time_or_pace_bars_plot == _tp.PACE_ACTIVE__PACE_RECOVERY:
            lbl = "Pace [min/km]"
        elif self.time_or_pace_bars_plot == _tp.PACE_ACTIVE__TIME_REST:
            lbl = "Pace [min/km], Time [s]"
        a.set_xlabel(lbl, fontsize=9, antialiased=True)
        # Set the x-axis label to the top.
        a.xaxis.set_label_position("top")
        # Use log scale to amplify the small differences.
        # Using a diff base for the log does NOT change the chart.
        a.set_xscale("log")  # Add a base with arg: `base=2`.

        # Set the start and end scale for the x-axis, adding 2% width to make
        #  space for the bar labels.
        is_time = self.time_or_pace_bars_plot == _tp.TIME_ACTIVE__TIME_REST
        a.set_xlim((min_x * 0.993 if is_time else min_x * 0.996, max_x * 1.006))
        # Set the start and end scale for the y-axis, so the 2 plots are aligned.
        a.set_ylim((len(ydata_range) - 0.4, -0.6))

        # Remove ticks.
        a.tick_params(
            axis="both",  # Changes apply to both axes.
            which="both",  # Both major and minor ticks are affected.
            bottom=False,  # Ticks along the bottom edge are off.
            # top=False,
            left=False,  # Ticks along the left edge are off.
            # right=False,
            labelbottom=False,  # Ticks labels along the bottom are off.
            # labelleft=False,
        )
        # Hide all spines except the left one.
        a.spines[["right", "top", "bottom"]].set_visible(False)

        # Set the y tick labels as: "1000m|REST", "2nd", "3rd", ... "avg".
        y_ticks_labels = [number_utils.ordinal(_) for _ in range(1, len(ydata_range))]
        y_ticks_labels[0] = ""
        y_ticks_labels += ["avg"]
        a.set_yticks(ydata_range, labels=y_ticks_labels, antialiased=True)

        # Annotate the first bar group.
        for i, group_id in enumerate(group_ids):
            intervals = self._s[0].intervals_data_df[
                self._s[0].intervals_data_df["group_id"] == group_id
            ]
            a.annotate(
                intervals.iloc[0]["interval_specs"].speed,
                (
                    a.get_xlim()[0],
                    self._ydata_for_barh_mixin(ydata_range[0], i, len(group_ids)),
                ),
                xytext=(-0.3, -0.4),
                textcoords="offset fontsize",
                color=base_plot.COL_PLUM,
                alpha=0.9 if i == 0 else 0.4,
                fontsize=8,
                fontweight="bold",
                # style="italic",
                horizontalalignment="right",
                antialiased=True,
                path_effects=self.PATH_EFFECTS,
            )

    def _plot_hr_bars(self):
        a: Axes = self._axes_mosaic["hr-bars"]
        a.set_facecolor(base_plot.COL_BG)

        # Eg. 0, 1, 2.
        group_ids: list[int] = (
            self._s[0].intervals_data_df["group_id"].drop_duplicates().to_list()
        )

        max_hr = None
        min_hr = None
        ydata_range = None
        for i, group_id in enumerate(group_ids):
            intervals = self._s[0].intervals_data_df[
                self._s[0].intervals_data_df["group_id"] == group_id
            ]
            speed = intervals.iloc[0]["interval_specs"].speed
            is_fast_or_medium = speed in (SPEED_ENUM.FAST, SPEED_ENUM.MEDIUM)

            if pd.isna(intervals["hr_drop"].iloc[0]) or is_fast_or_medium:
                xdata_hr_avgs: list[float] = intervals["hr_avg"].tolist()
                xdata_hr_avgs.append(round(fmean(xdata_hr_avgs)))
                xdata_hr_maxs: list[float] = intervals["hr_max"].tolist()
                xdata_hr_maxs.append(round(fmean(xdata_hr_maxs)))
                xdata_hr_mins: list[float] = intervals["hr_min"].tolist()
                # Exclude the 1st interval as the HR min is at rest (but only if there
                #  are more than 1 intervals).
                s = 1 if len(xdata_hr_mins) > 1 else 0
                xdata_hr_mins.append(round(fmean(xdata_hr_mins[s:])))
                ydata_range = np.arange(len(xdata_hr_avgs))

                # Update max and min hr found.
                if not max_hr or max(xdata_hr_maxs) > max_hr:
                    max_hr = max(xdata_hr_maxs)
                if not min_hr or min(xdata_hr_mins[1:]) < min_hr:
                    min_hr = min(xdata_hr_mins[1:])
                if not min_hr or min(xdata_hr_avgs) < min_hr:
                    min_hr = min(xdata_hr_avgs)

                # 1/2. Plot bars from avg HR to max HR.
                HR_AVG_GAP = 0.4  # White space to indicate the HR avg.
                ydata_range_fast_for_barh_mixin = self._ydata_for_barh_mixin(
                    ydata_range, i, len(group_ids)
                )
                bar = a.barh(
                    y=ydata_range_fast_for_barh_mixin,
                    width=np.asarray(xdata_hr_maxs) - np.asarray(xdata_hr_avgs),
                    height=self._bar_height_for_barh_mixin(i, len(group_ids)),
                    left=np.asarray(xdata_hr_avgs) + (HR_AVG_GAP / 2),
                    color=[base_plot.COL_DARK_RED for _ in range(len(ydata_range) - 1)]
                    + [base_plot.COL_DARK_GRAY],
                    alpha=1,
                )
                a.bar_label(
                    bar,
                    labels=[round(x) for x in xdata_hr_maxs],
                    padding=2,
                    fontsize=7,
                    antialiased=True,
                    path_effects=self.PATH_EFFECTS,
                )

                # 2/2. Plot bar from min HR to avg HR.
                # Note: hide the 1st interval as the HR minis at rest and takes up too much
                #  horizontal space.
                _widths = list(
                    np.asarray(xdata_hr_avgs)
                    - np.asarray(xdata_hr_mins)
                    - (HR_AVG_GAP / 2)
                )
                _widths = [0] + _widths[1:]
                _mins = [xdata_hr_avgs[0]] + xdata_hr_mins[1:]
                bar = a.barh(
                    y=ydata_range_fast_for_barh_mixin,
                    width=_widths,
                    height=self._bar_height_for_barh_mixin(i, len(group_ids)),
                    left=_mins,
                    color=[base_plot.COL_DARK_RED for _ in range(len(ydata_range) - 1)]
                    + [base_plot.COL_DARK_GRAY],
                    alpha=1,
                )
                a.bar_label(
                    bar,
                    labels=[round(x) for x in xdata_hr_avgs],
                    padding=-5,
                    # color=base_plot.COL_DARK_GRAY,
                    fontsize=6,
                    antialiased=True,
                    path_effects=self.PATH_EFFECTS,
                )
                # Add the min HR bar labels.
                for j in range(len(ydata_range_fast_for_barh_mixin)):
                    # Skip the first interval min, as explained above.
                    if j == 0:
                        continue
                    a.annotate(
                        round(xdata_hr_mins[j]),
                        (xdata_hr_mins[j], ydata_range_fast_for_barh_mixin[j]),
                        xytext=(-0.3, -0.3),
                        textcoords="offset fontsize",
                        # color=base_plot.COL_PLUM,
                        # alpha=0.9,
                        fontsize=7,
                        # fontweight="bold",
                        # style="italic",
                        horizontalalignment="right",
                        antialiased=True,
                        path_effects=self.PATH_EFFECTS,
                    )

            else:  # So intervals["hr_drop"] is available, and we have to plot it.
                # Exclude the last interval as it is just a long cool down.
                # Note: using abs() to convert them to positive, because negative values
                #  won't show up in the plot (and it's not a matter of x lim). Later
                #  on we build the sign and we check that all signs are the same.
                xdata_hr_drops: list[int] = intervals["hr_drop"][:-1].abs().tolist()
                _avg = round(fmean(xdata_hr_drops))
                # Use 0 as value for the last interval because it is just a long cool down.
                xdata_hr_drops.append(0)
                # Finally add the avg (computed without the last interval).
                xdata_hr_drops.append(_avg)
                # Check the signs of the HR drops and if they are not all the same,
                #  then raise an exception because we have just computed the mean out
                #  of their abs() values.
                # Note: also mind that negative values won;t show up in the plot, and
                #  it is not a matter of x lim.
                if all(x >= 0 for x in intervals["hr_drop"][:-1].tolist()):
                    sign = "+"
                elif all(x <= 0 for x in intervals["hr_drop"][:-1].tolist()):
                    sign = "-"
                else:
                    raise HrDropsOppositeSigns(
                        "Some HR drops are positive and some negative, so and this code"
                        " is not ready for that. It's also a weired case, worth double"
                        " checking the data"
                    )

                # Create new Axes that share the y-axis.
                atwiny_hr_drop: Axes = a.twiny()
                ydata_range_drop_for_barh_mixin = self._ydata_for_barh_mixin(
                    ydata_range, i, len(group_ids)
                )
                bar = atwiny_hr_drop.barh(
                    y=ydata_range_drop_for_barh_mixin,
                    width=xdata_hr_drops,
                    height=self._bar_height_for_barh_mixin(i, len(group_ids)),
                    # left=xdata_hr_mins,
                    color=[base_plot.COL_DARK_RED for _ in range(len(ydata_range) - 1)]
                    + [base_plot.COL_DARK_GRAY],
                    alpha=0.4,
                )
                atwiny_hr_drop.bar_label(
                    bar,
                    fmt=lambda x: f"{sign}{x}",
                    padding=2,
                    fontsize=7,
                    color="gray",
                    alpha=0.7,
                    antialiased=True,
                    path_effects=self.PATH_EFFECTS,
                )
                # Use log scale to amplify the small differences.
                # Using a diff base for the log does NOT change the chart.
                # Note: do not use log scale in this case as it flattens the max HR.
                # a.set_xscale("log")  # Add a base with arg: `base=2`.
                atwiny_hr_drop.set_xscale("log")
                atwiny_hr_drop.set_axis_off()

        ## Format.
        # Invert the y-axis so the 1st attempt is on top.
        a.invert_yaxis()
        a.set_xlabel(
            "HR min|avg|max, HR drop [bpm]",
            fontsize=9,
            antialiased=True,
            # labelpad=10,
        )
        # Set the x-axis label to the top.
        a.xaxis.set_label_position("top")

        # Set the start and end scale for the x-axis, adding 2% width to make
        #  space for the bar labels.
        a.set_xlim((min_hr * 0.98, max_hr * 1.01))
        # Set the start and end scale for the y-axis, so the 2 plots are aligned.
        a.set_ylim((len(ydata_range) - 0.4, -0.6))

        # Remove ticks.
        a.tick_params(
            axis="both",  # Changes apply to both axes.
            which="both",  # Both major and minor ticks are affected.
            bottom=False,  # Ticks along the bottom edge are off.
            # top=False,
            left=False,  # Ticks along the left edge are off.
            # right=False,
            labelbottom=False,  # Ticks labels along the bottom are off.
            labelleft=False,
        )
        # Hide all spines except the left one.
        a.spines[["right", "top", "bottom"]].set_visible(False)

    def _plot_hr_zones_bars(self):
        a: Axes = self._axes_mosaic["hr-zones-bars"]
        a.set_facecolor(base_plot.COL_BG)

        # Collect HR datapoints for FAST and MEDIUM intervals only.
        hr_stream = self._s[0].details_resp.get_heartrate_stream(
            # None values cause exceptions in self._plot_hr_zones_mixin().
            do_remove_none_values=False
        )
        xdata = []

        are_there_fast_ints = False
        are_there_medium_ints = False

        # Eg. 0, 1, 2.
        group_ids: list[int] = (
            self._s[0].intervals_data_df["group_id"].drop_duplicates().to_list()
        )
        for group_id in group_ids:
            intervals = self._s[0].intervals_data_df[
                self._s[0].intervals_data_df["group_id"] == group_id
            ]
            # Only for FAST and MEDIUM intervals (we collect the HR data).
            speed = intervals.iloc[0]["interval_specs"].speed
            if speed == SPEED_ENUM.FAST:
                are_there_fast_ints = True
            elif speed == SPEED_ENUM.MEDIUM:
                are_there_medium_ints = True
            else:
                continue

            for interval in intervals.itertuples():
                xdata.extend(
                    hr_stream[interval.stream_start_ix : interval.stream_end_ix + 1]
                )

        text_prefix = "Time in zones"
        if are_there_fast_ints:
            text_prefix += ", FAST"
        if are_there_medium_ints:
            if are_there_fast_ints:
                text_prefix += " and "
            else:
                text_prefix += ", "
            text_prefix += "MEDIUM"
        if are_there_fast_ints or are_there_medium_ints:
            text_prefix += " intervals only"
        text_prefix += "\n"
        self._plot_hr_zones_bars_mixin(
            a,
            xdata,
            settings.HR_MIN,
            settings.HR_MAX_EVER_RUN,
            text_prefix=text_prefix,
            text_position="TOP_CENTER",
        )

    def _plot_notes(self):
        _ = self.TIME_OR_PACE_BARS_ENUM
        is_time = self.time_or_pace_bars_plot == _.TIME_ACTIVE__TIME_REST
        is_pace = self.time_or_pace_bars_plot == _.PACE_ACTIVE__PACE_RECOVERY
        is_pace_time = self.time_or_pace_bars_plot == _.PACE_ACTIVE__TIME_REST

        a: Axes = self._axes_mosaic["notes"]
        a.set_facecolor(base_plot.COL_BG)
        a.set_axis_off()

        text = f"{'Time' if is_time else 'Pace'} bars chart:"
        text += f"\n  - Last int.'s {'time' if is_time or is_pace_time else 'pace'} excluded (also from the avg) as it's a long cooldown."
        # text += "\nPace drop := avg pace prev int. - avg pace curr int."
        a.figure.text(
            0.007,
            # 0.055,
            0,
            text,
            fontsize=7,
            style="italic",
            antialiased=True,
            va="bottom",
            color="gray",
            path_effects=self.PATH_EFFECTS,
        )

        text = "HR bars chart:"
        text += "\n  - HR drop := min HR curr int. - max HR prev int."
        text += (
            "\n  - First int.'s min HR excluded (also from the avg) as it's at rest."
        )
        text += "\n  - Last int.'s drop HR excluded (also from the avg) as it's a long cooldown."
        a.figure.text(
            0.52,
            # 0.055,
            0,
            text,
            fontsize=7,
            style="italic",
            antialiased=True,
            va="bottom",
            color="gray",
            path_effects=self.PATH_EFFECTS,
        )

    def _print_intervals(self):
        """
        Print intervals to console. But also execute all computations for a second time
         (and in a different way) as a sort of secondary check.
        """
        FAST_STYLE = "black on rgb(205,115,0)"
        MEDIUM_STYLE = "black on rgb(130,75,0)"

        # Prepare the Splits table to be printed to the console.
        table = Table(
            title=f":knife: Intervals\n{self.intervals_plan.original_text}",  # Print all emoji with: `python -m rich.emoji`.
            title_style="bold black on yellow",
            box=box.SIMPLE,
        )
        table.add_column("#", justify="right", no_wrap=True)
        table.add_column("grp\nid", justify="right", no_wrap=True)
        table.add_column("spd", justify="right", no_wrap=True)
        table.add_column("elap\ndur", justify="right", no_wrap=True)
        table.add_column("dist", justify="right", no_wrap=True)
        table.add_column("pace\navg", justify="right", style="yellow", no_wrap=True)
        table.add_column("pace\ndrop", justify="right", no_wrap=True)
        table.add_column("HR\nmin", justify="right", no_wrap=True)
        table.add_column("HR\navg", justify="right", no_wrap=True)
        table.add_column("HR\nmax", justify="right", no_wrap=True)
        table.add_column("HR\ndrop", justify="right", no_wrap=True)

        for ix, df in self._s[0].intervals_data_df.iterrows():
            # Compute pace avg, pace drop and HR drop.
            pace_avg = self._fmt_pace(df["speed_avg"])
            pace_drop = (
                datetime_utils.seconds_to_hh_mm_ss(
                    abs(df["pace_drop_s"]), do_hide_hours_and_mins_if_zero=True
                )
                if pd.notna(df["pace_drop_s"])  # Or: if not df.isnull()["pace_drop_s"]
                else "-"
            )
            if pd.notna(df["pace_drop_s"]):
                if df["pace_drop_s"] > 0:
                    pace_drop = f"+{pace_drop}"
                else:
                    pace_drop = f"-{pace_drop}"
            elapsed_duration = datetime_utils.seconds_to_hh_mm_ss(
                df["elapsed_duration"], do_hide_hours_and_mins_if_zero=True
            )
            hr_drop = df["hr_drop"] if not df.isnull()["hr_drop"] else "-"
            if pd.notna(df["hr_drop"]) and df["hr_drop"] > 0:
                hr_drop = f"+{hr_drop}"
            speed = df["interval_specs"].speed
            row_style = ""
            if speed == SPEED_ENUM.FAST:
                row_style = FAST_STYLE
            elif speed == SPEED_ENUM.MEDIUM:
                row_style = MEDIUM_STYLE
            table.add_row(
                str(ix + 1),
                str(df["group_id"]),
                speed,
                elapsed_duration,
                f"{df['distance']}m",
                pace_avg,
                pace_drop,
                str(df["hr_min"]),
                str(df["hr_avg"]),
                str(df["hr_max"]),
                str(hr_drop),
                style=row_style,
            )
        console.print(table)

        ## Print averages.
        ## Note: here we repeat some of the computations done above while building
        ##  the plots. We do this intentionally as a secondary check.
        # Eg. 0, 1, 2.
        group_ids: list[int] = (
            self._s[0].intervals_data_df["group_id"].drop_duplicates().to_list()
        )
        for i, group_id in enumerate(group_ids):
            intervals = self._s[0].intervals_data_df[
                self._s[0].intervals_data_df["group_id"] == group_id
            ]
            speed = intervals.iloc[0]["interval_specs"].speed
            is_first_int = i == 0
            is_last_int = i == len(group_ids) - 1
            is_cooldown = is_last_int and speed in (SPEED_ENUM.REST, SPEED_ENUM.SLOW)

            # Duration.
            # For the duration, exclude the last interval as it is just a long cooldown.
            _ = (
                intervals["elapsed_duration"].iloc[:-1]
                if is_cooldown
                else intervals["elapsed_duration"]
            )
            dur_avg = datetime_utils.seconds_to_hh_mm_ss(
                _.mean().round(),
                do_hide_hours_and_mins_if_zero=True,
            )

            # Pace.
            # For the pace, exclude the last interval as it is just a long cooldown.
            _ = (
                intervals["speed_avg"].iloc[:-1]
                if is_cooldown
                else intervals["speed_avg"]
            )
            pace_avg = self._fmt_pace(_.mean())
            pace_drop_avg = None
            if pd.notna(intervals["pace_drop_s"].iloc[0]):
                _ = (
                    intervals["pace_drop_s"].iloc[:-1]
                    if is_cooldown
                    else intervals["pace_drop_s"]
                )
                pace_drop_avg = datetime_utils.seconds_to_hh_mm_ss(
                    _.abs().mean().round(),
                    do_hide_hours_and_mins_if_zero=True,
                )
                if _.mean().round() > 0:
                    pace_drop_avg = f"+{pace_drop_avg}"
                else:
                    pace_drop_avg = f"-{pace_drop_avg}"

            # HR.
            hr_max_avg = intervals["hr_max"].mean().round().astype(int)
            hr_avg_avg = intervals["hr_avg"].mean().round().astype(int)
            # For the HR min, exclude the 1st interval as the HR min is at rest.
            _ = (
                intervals["hr_min"].iloc[1:]
                if is_first_int and len(intervals) > 1
                else intervals["hr_min"]
            )
            hr_min_avg = _.mean().round().astype(int)

            hr_drop_avg = None
            if pd.notna(intervals["hr_drop"].iloc[0]):
                _ = (
                    intervals["hr_drop"].iloc[:-1]
                    if is_cooldown
                    else intervals["hr_drop"]
                )
                hr_drop_avg = _.mean().round().astype(int)
                if hr_drop_avg > 0:
                    hr_drop_avg = f"+{hr_drop_avg}"
                else:
                    hr_drop_avg = str(hr_drop_avg)

            # Finally print.
            style = ""
            if speed == SPEED_ENUM.FAST:
                style = FAST_STYLE
            elif speed == SPEED_ENUM.MEDIUM:
                style = MEDIUM_STYLE
            console.print(
                f"{'[' + style + ']' if style else ''}[underline]Group id={group_id} {speed}[/]"
            )
            console.print(
                f"  Duration avg: {dur_avg}"
                f"{' [italic dim](excl last interval)[/]' if is_cooldown else ''}"
            )
            console.print(
                f"  Pace avg: {pace_avg}/km"
                f"{' [italic dim](excl last interval)[/]' if is_cooldown else ''}"
            )
            if pace_drop_avg:
                console.print(
                    f"  Pace drop avg: {pace_drop_avg}/km"
                    f"{' [italic dim](excl last interval)[/]' if is_cooldown else ''}"
                )
            console.print(
                f"  HR avg: {hr_min_avg}|{hr_avg_avg}|{hr_max_avg} bpm"
                f"{' [italic dim](excl 1st interval in HR min avg)[/]' if is_first_int else ''}"
            )
            if hr_drop_avg:
                console.print(
                    f"  HR drop avg: {hr_drop_avg} bpm"
                    f"{' [italic dim](excl last interval)[/]' if is_cooldown else ''}"
                )

    def plot(self, save_to_png_file_path: Path | str | None = None):
        self.garmin_activity_id, _ = self.activity_id.get_garmin_activity_id(
            garmin_connect_token_manager=self.garmin_connect_token_manager,
            strava_token_manager=self.strava_token_manager,
        )
        self.print_activity_urls(
            original_activity_id_arg=self.activity_id.original_text,
            garmin_activity_id=self.garmin_activity_id,
            activity_txt_to_print="run",
        )

        ## Collect activity's summary, details and typed splits.
        self._s.append(
            CollectedData(
                summary_resp=self._api_get_activity_summary(self.garmin_activity_id),
                details_resp=self._api_get_activity_details(
                    self.garmin_activity_id,
                    max_metrics_data_count=100_000,
                ),
                typed_splits_resp=self._api_get_activity_typed_splits(
                    self.garmin_activity_id
                ),
            )
        )

        # Print dates to console.
        self.print_activity_date(self._s[0].summary_resp.summary["startTimeLocal"])

        # Collect intervals data.
        # TODO we need somethign better than this.
        if self.intervals_plan.startswith("DIST"):
            self._collect_intervals_data_by_distance()
        elif self.do_use_garmin_typed_splits:
            self._collect_intervals_data_from_garmin_typed_splits()
        else:
            self._collect_intervals_data_with_autodetection()

        # Figure.
        figure, self._axes_mosaic = self._make_subplot_mosaic()
        figure: Figure
        self._axes_mosaic: dict[str, Axes]

        # plt.rcParams["font.family"] = "serif"
        # plt.rcParams["font.serif"] = ["Times New Roman"]

        # All plots.
        self._plot_pace_line()
        self._plot_speed_bars()
        self._plot_hr_bars()
        self._plot_hr_zones_bars()
        self._plot_notes()
        self._print_intervals()

        # Title and subtitle.
        title = _make_title(
            activity_original_title=self._s[0].summary_resp.data["activityName"],
            custom_title=self.title,
        )
        figure.suptitle(title + "\n  ", fontweight="bold")
        subtitle = _make_subtitle(
            activity_original_start_time_local=self._s[0].summary_resp.summary[
                "startTimeLocal"
            ],
            activity_original_moving_duration=self._s[0].summary_resp.summary[
                "movingDuration"
            ],
            activity_original_elapsed_duration=self._s[0].summary_resp.summary[
                "elapsedDuration"
            ],
            activity_original_distance=self._s[0].summary_resp.summary["distance"],
        )
        figure.text(
            figure.get_figwidth() / 2,  # Inches.
            figure.get_figheight() - 0.35,  # Inches.
            subtitle,
            fontsize=9,
            horizontalalignment="center",
            transform=figure.dpi_scale_trans,  # Use inches as figure size.
        )

        # Finally save.
        if save_to_png_file_path:
            self.print_created_image_path(save_to_png_file_path)
            plt.savefig(save_to_png_file_path)
        else:
            plt.show()

    def _make_figure_size(self) -> tuple[float, float]:
        # TODO we should find the right formula or, better, let the use customize the
        #  proportions between the different rows in the figure (height_ratios in
        #  _make_subplot_mosaic())
        # height = max(len(self._s), 3.5) * 2.1
        # return 20, 21  # width, height.
        return 10, 10  # width, height.

    def _make_subplot_mosaic(self) -> tuple[Figure, dict[str, Axes]]:
        figsize = self.figure_size or self._make_figure_size()
        console.print(
            f":triangular_ruler: Figure size: {', '.join([str(round(x, 2)) for x in figsize])}"
        )

        # Docs for subplot_mosaic():
        #  https://matplotlib.org/stable/users/explain/axes/arranging_axes.html#variable-widths-or-heights-in-a-grid
        #  https://matplotlib.org/stable/api/_as_gen/matplotlib.pyplot.subplot_mosaic.html#matplotlib.pyplot.subplot_mosaic
        return plt.subplot_mosaic(
            # fmt: off
    [
                # 1 rows, 1 col.
                ["pace-line",     "pace-line"],
                [".",             "."],
                ["speed-bars",     "hr-bars"],
                [".",             "."],
                ["hr-zones-bars", "hr-zones-bars"],
                [".",             "."],
                ["notes",         "notes"],
            ],
            # fmt: on
            gridspec_kw=dict(
                # The relative sizes of the subplots.
                width_ratios=[1, 1],
                height_ratios=[0.4, 0.01, 1, 0.01, 0.1, 0.01, 0.09],
            ),
            figsize=figsize,
            layout="constrained",
            facecolor=base_plot.COL_BG,
        )

    def _fmt_pace(self, speed_mps: float) -> str:
        if speed_mps == 0:
            return "0"
        x = speed_utils.mps_to_minpkm_base10(speed_mps)
        return speed_utils.minpkm_base10_to_base60(x)

    def _fmt_pace_and_drop_label(
        self, speed_avg: float, pace_drop_s: float | None
    ) -> str:
        pace_avg = self._fmt_pace(speed_avg)
        if pd.isna(pace_drop_s):
            return f"{pace_avg}/km"
        pace_drop = datetime_utils.seconds_to_hh_mm_ss(
            abs(pace_drop_s),
            do_hide_hours_and_mins_if_zero=True,
        )
        if pace_drop_s > 0:
            pace_drop = f"+{pace_drop}"
        else:
            pace_drop = f"-{pace_drop}"
        return f"{pace_avg}/km ({pace_drop})"

    def _fmt_time_to_pace(self, seconds: float, meters: int) -> str:
        mps = meters / seconds
        return speed_utils.minpkm_base10_to_base60(
            speed_utils.mps_to_minpkm_base10(mps)
        )

    def _fmt_time(self, seconds: float, n_digits_precision: int | None = None) -> str:
        if n_digits_precision is None:
            n_digits_precision = 0
            if seconds <= 30:
                n_digits_precision = 1

        if seconds > 60:
            _ = datetime_utils.seconds_to_hh_mm_ss(
                round(seconds), do_hide_hours_and_mins_if_zero=True
            )
            if _.startswith("0"):
                _ = _[1:]
            return _
        if n_digits_precision == 0:
            return str(round(seconds))
        elif n_digits_precision == 1:
            return f"{seconds:.1f}"
        else:
            return f"{seconds:.2f}"


class BasePlotIntervalRunApiCmdException(Exception): ...


class NumberOfExpectedIntervalsError(BasePlotIntervalRunApiCmdException): ...


class IntervalDistanceNotSupported(BasePlotIntervalRunApiCmdException): ...


class IntervalExtractionError(BasePlotIntervalRunApiCmdException): ...


class HrDropsOppositeSigns(BasePlotIntervalRunApiCmdException): ...
