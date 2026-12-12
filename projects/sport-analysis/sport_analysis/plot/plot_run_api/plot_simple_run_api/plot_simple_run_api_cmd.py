from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Sequence

import datetime_utils
import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import speed_utils
import text_utils
from garmin_connect_client import (
    ActivityDetailsResponse,
    ActivitySplitsResponse,
    ActivitySummaryResponse,
)
from garmin_connect_client.garmin_connect_token_managers import (
    FakeTestGarminConnectTokenManager,
    FileGarminConnectTokenManager,
)
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.legend_handler import HandlerTuple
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
from ...base_plot import (
    PERCENTILE_TO_DRAW_ENUM,
    _get_bpm_range_for_hr_zone,
    _make_subtitle,
    _make_title,
)
from . import stats

console = ConsoleAdapter()


@dataclass
class CollectedData:
    summary_resp: ActivitySummaryResponse = None
    details_resp: ActivityDetailsResponse = None
    splits_resp: ActivitySplitsResponse | None = None


class PlotSimpleRunApiCmd(
    base_api.MixinGarminRequestsApi,
    base_plot.MixinHrPlot,
    base_plot.MixinBarHPlot,
):
    """
    Plot charts to support the analysis of a half-marathon run activity performance,
     optionally compared with previous runs.
    """

    # Runs with more than this elevation gain are considered trai runs and the elevation
    #  is plot in the pace plot.
    MIN_ELEV_GAIN_TO_AUTO_PLOT_ELEV = 300  # meters.

    # The pace plot uses a moving average with a rolling window size that can be
    #  customized, and defaults to 15 datapoints, which is roughly 15 seconds.
    DEFAULT_PACE_PLOT_ROLLING_WINDOW_SIZE = 15

    def __init__(
        self,
        activity_id: ActivityId | str,
        prev_runs_activity_ids_to_compare: Sequence[ActivityId | str] | None = None,
        percentile_to_draw: PERCENTILE_TO_DRAW_ENUM | str | None = None,
        # List of HR zones that are "disabled" by hatching (drawing 45deg grey lines).
        hr_zones_to_hatch: Sequence[str] | None = None,
        pace_plot_clip_y_axis: tuple[float, float] | None = None,
        pace_plot_rolling_window_size: int | None = None,
        do_skip_hr_in_pace_plot: bool = False,
        # Add elevation to the pace plot. If None, then the elev is automatically
        #  plotted in pace plot when > 300m.
        do_add_elev_to_pace_plot: bool | None = None,
        custom_splits_distance: Literal["AUTO"] | int | None = None,
        title: str | None = None,
        figure_size: tuple[float, float] | None = None,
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
            activity_id: an ActivityId instance, examples:
             ActivityId.make_from_string("garmin-11313479371")
             ActivityId.make_from_string("g-11313479371")
             ActivityId.make_from_string("strava-9240064780")
             ActivityId.make_from_string("s-9240064780")
             ActivityId.make_from_string("LATEST")
             ActivityId.make_from_string("LATEST-3")
             ActivityId.make_from_string("LATEST-RUN")
             ActivityId.make_from_string("LATEST-RIDE-3")
            prev_runs_activity_ids_to_compare: list of previous activities (runs) to
             compare to the given activity.
            percentile_to_draw: either P80 or P98 to draw as vertical line on the
             histogram. Note that both percentiles are always written as text under the
             histogram.
            hr_zones_to_hatch: list of HR zones that are "disabled" by hatching
             (drawing 45deg grey lines). Eg. ["Z3", "Z4", "Z5"].
            pace_plot_clip_y_axis: eg. (1.2, 0.45) | (0, 0.5). In the
             MA(pace) plot, cutting out, of the visible part of the plot, the top % and
             bottom % of data (so the fastest and slowest datapoints). This is done
             because it is better visually: the plot is less compressed vertically.
            pace_plot_rolling_window_size: to smooth out the peaks in the pace plot that
             uses a moving average with a rolling window size that can be customized,
             defaults to 15 datapoints (about 15 secs).
            do_skip_hr_in_pace_plot: skip adding HR line in the pace plot. It's forcibly
             skipped when there are prev_runs_activity_ids_to_compare (otherwise the
             plot becomes too messy).
            do_add_elev_to_pace_plot: add elevation to the pace plot. If None, then the
             elev is automatically plotted in pace plot when > 300m.
            custom_splits_distance: "AUTO" to plot custom splits with default distance
             (5000m splits for run >= 15km, else 2000m splits); 2500 (or any int) to
             choose the splits distance; None (default) not to plot splits. Custom
             splits are not those automatically computer by Garmin.
            title: plot title.
            figure_size: width height; customize the figure size, eg. (3.0, 5.5).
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

        self.prev_runs_activity_ids_to_compare = (
            prev_runs_activity_ids_to_compare or tuple()
        )
        self.title = title
        self.figure_size = figure_size or tuple()
        self.pace_plot_clip_y_axis = pace_plot_clip_y_axis
        self.pace_plot_rolling_window_size = pace_plot_rolling_window_size
        self.do_skip_hr_in_pace_plot = do_skip_hr_in_pace_plot
        # Forcibly skip the HR line in the pace plot when there are
        #  prev_runs_activity_ids_to_compare (otherwise the plot becomes too messy).
        if self.prev_runs_activity_ids_to_compare:
            self.do_skip_hr_in_pace_plot = True
        self.do_add_elev_to_pace_plot = do_add_elev_to_pace_plot
        self.garmin_connect_token_manager = garmin_connect_token_manager
        self.strava_token_manager = (
            strava_token_manager
            or AwsParameterStoreStravaTokenManager(
                settings.TOKEN_JSON_PARAMETER_STORE_KEY_PATH,
                settings.CLIENT_ID_PARAMETER_STORE_KEY_PATH,
                settings.CLIENT_SECRET_PARAMETER_STORE_KEY_PATH,
            )
        )

        # custom_splits validation.
        self.custom_splits_distance = custom_splits_distance
        if (
            custom_splits_distance is not None
            and custom_splits_distance != "AUTO"
            and not isinstance(custom_splits_distance, int)
        ):
            raise ValueError(
                f"custom_splits_distance arg invalid: {custom_splits_distance}\nValid values: AUTO, None or an integer"
            )

        # self.custom_splits_stats_df example:
        #           start_distance  end_distance  start_moving_time  end_moving_time  split_hr_avg  split_speed_avg split_speed_avg_str
        # split_id
        # 0               0.000000   4998.080078                0.0           1435.0    142.786908         3.482983                4:47
        # 1            5001.240234   9998.389648             1436.0           2917.0    141.076248         3.374172                4:56
        # 2           10002.040039  14997.139648             2918.0           4398.0    145.268194         3.375067                4:56
        # 3           15000.259766  19997.599609             4399.0           5866.0    149.896458         3.406503                4:54
        # 4           20000.900391  24811.689453             5867.0           7239.0    155.822287         3.506406                4:45
        self.custom_splits_stats_df: pd.DataFrame = None

        ## Validate some args: hr_zones_to_hatch, percentile_to_draw.
        self.hr_zones_to_hatch = hr_zones_to_hatch or tuple()
        if self.hr_zones_to_hatch:
            for zone in hr_zones_to_hatch:
                if zone.upper() not in ("Z0", "Z1", "Z2", "Z3", "Z4", "Z5"):
                    raise ValueError(
                        f"hr_zones_to_hatch invalid: {zone}\nValid values: Z0 | Z1 | Z2 | Z3 | Z4 | Z5"
                    )
            self.hr_zones_to_hatch = tuple(x.upper() for x in hr_zones_to_hatch)
        self.percentile_to_draw = percentile_to_draw
        if (
            percentile_to_draw
            and percentile_to_draw.upper() not in PERCENTILE_TO_DRAW_ENUM
        ):
            raise ValueError(
                f"percentile_to_draw arg invalid: {percentile_to_draw}\nValid values: {' | '.join(PERCENTILE_TO_DRAW_ENUM)}"
            )

        # It's the store for responses collected for all activities.
        self._s: list[CollectedData] = []

        # Matplotlib axes mosaic. This figure is made of 3 charts in 2 rows and 1 col.
        #  These _axes_mosaic represent these 2 rows and 1 col.
        #  Each item in the _axes_mosaic dict is an Axes instance: the x-axis and y-axis
        #  of an actual chart.
        self._axes_mosaic: dict[str, Axes]

    def _plot_pace_line(self):
        a: Axes = self._axes_mosaic["pace-line"]

        ## MAIN activity.
        # X and y data.
        xdata_distance = self._s[0].details_resp.get_distance_stream()
        # Time stream required later on when building ticks for the x axis.
        _moving_time_stream = self._s[0].details_resp.get_moving_time_stream()
        # Y data should be the moving average of the PACE, computed from the speed.
        _speed_stream = self._s[0].details_resp.get_speed_stream(
            do_remove_none_values=False
        )
        # Compute the moving average for the speed stream.
        # Set the window size to 15 datapoints, which is roughly 15 seconds,
        #  however we will compute the windows size in meters and seconds later on.
        _rolling_window_size = self.pace_plot_rolling_window_size
        if self.pace_plot_rolling_window_size is None:
            _rolling_window_size = self.DEFAULT_PACE_PLOT_ROLLING_WINDOW_SIZE
        # Add 1 otherwise the actual windows size is 14 (and not 15).
        _rolling_window_size += 1
        # Convert to DataFrame.
        ydata_pace_mps_df = pd.DataFrame(_speed_stream, columns=["pace"])
        del _speed_stream

        ydata_pace_mps_df["MA(pace)"] = (
            ydata_pace_mps_df["pace"]
            # `min_periods=1` so that the initial and final data are not excluded
            #  (otherwise they get excluded because the window is < window size and
            #  the plot is missing those data).
            .rolling(_rolling_window_size, min_periods=1, center=True).mean()
        )
        del ydata_pace_mps_df["pace"]

        # We want to print some info about how large is the rolling window, so we
        #  compute the avg window size in meters and in seconds.
        rolling_window_avg_distance = (
            pd.DataFrame(xdata_distance)
            # Apply the same rolling window as MA(pace) to the distance stream.
            .rolling(window=_rolling_window_size, center=True)
            # And compute the diff in meters between the last and the first datapoint in the window.
            .apply(lambda x: x.iloc[-1] - x.iloc[0]).mean()[0]
        )
        rolling_window_avg_time = (
            pd.DataFrame(_moving_time_stream)
            # Apply the same rolling window as MA(pace) to the time stream.
            .rolling(window=_rolling_window_size, center=True)
            # And compute the diff in seconds between the last and the first datapoint in the window.
            .apply(lambda x: x.iloc[-1] - x.iloc[0]).mean()[0]
        )

        # Compute the y-axis bottom.
        # Setting the bottom of y-axis to the best pace of the lowest 0.5% pace
        #  datapoint. In simpler words: cutting out of the visible part of the chart
        #  the slowest 0.5% pace datapoints. This is done because it is better
        #  visually: the chart is less compressed vertically.
        _y_axis_top = None
        _y_axis_bottom = None
        if self.pace_plot_clip_y_axis:
            _y_axis_top = (
                ydata_pace_mps_df["MA(pace)"]
                # Get the 0.5% largest datapoints, so the slowest paces.
                .nlargest(
                    round(
                        ydata_pace_mps_df["MA(pace)"].size
                        / 100
                        * self.pace_plot_clip_y_axis[0]
                    )
                    or 1
                )
                # And get the last one, so the slowest of the fastest 0.5% paces.
                .iloc[-1]
            )
            _y_axis_bottom = (
                ydata_pace_mps_df["MA(pace)"]
                # Get the 0.5% largest datapoints, so the slowest paces.
                .nsmallest(
                    round(
                        ydata_pace_mps_df["MA(pace)"].size
                        / 100
                        * self.pace_plot_clip_y_axis[1]
                    )
                    or 1
                )
                # And get the last one, so the fastest of the slowest 0.5% paces.
                .iloc[-1]
            )

        # Plot PACE.
        a.plot(
            xdata_distance,
            ydata_pace_mps_df["MA(pace)"],
            label=self._make_legend_label(0),
            # color="red",
            color=base_plot.COL_PLUM,
            alpha=0.9,
            linewidth=3.0,
        )
        # Plot HR.
        if not self.do_skip_hr_in_pace_plot:
            # Get HR.
            ydata_hr = self._s[0].details_resp.get_heartrate_stream(
                do_remove_none_values=False
            )

            # Plot HR on twin x axis.
            # Create new Axes that share the x-axis.
            atwinx_hr: Axes = a.twinx()
            atwinx_hr.plot(
                xdata_distance,
                ydata_hr,
                color="red",
                alpha=0.2,
            )

        # Plot Elevation.
        if self.do_add_elev_to_pace_plot:
            ydata_elevation = self._s[0].details_resp.get_altitude_stream()
            # Create new axes that shares the x-axis.
            atwinx_elev: Axes = a.twinx()
            atwinx_elev.plot(
                xdata_distance,
                ydata_elevation,
                color="gray",
                alpha=0.2,
                linewidth=0,
                linestyle="-",
                # marker=".",
                # label="Elevation",
            )
            atwinx_elev.fill_between(
                x=xdata_distance,
                y1=ydata_elevation,
                color="gray",
                alpha=0.2,
            )
            atwinx_elev.get_yaxis().set_visible(False)
            # Annotate the max elevation.
            max_elev_ix = np.argmax(ydata_elevation)
            atwinx_elev.annotate(
                f"max {round(ydata_elevation[max_elev_ix])}m",
                (xdata_distance[max_elev_ix], ydata_elevation[max_elev_ix]),
                xytext=(0, 0),
                textcoords="offset fontsize",
                color="gray",
                alpha=0.7,
                fontsize=8,
                # fontweight="bold",
                horizontalalignment="center",
                path_effects=self.PATH_EFFECTS,
            )
            # Annotate the min elevation.
            min_elev_ix = np.argmin(ydata_elevation)
            atwinx_elev.annotate(
                f"min {round(ydata_elevation[min_elev_ix])}m",
                (xdata_distance[min_elev_ix], ydata_elevation[min_elev_ix]),
                xytext=(0, 0),
                textcoords="offset fontsize",
                color="gray",
                alpha=0.7,
                fontsize=8,
                # fontweight="bold",
                horizontalalignment="center",
                path_effects=self.PATH_EFFECTS,
            )
            atwinx_elev.set_ylim(bottom=min(ydata_elevation) * 0.9)

        ## SECONDARY activities (plot their PACE).
        # Tracking the max distance.
        max_dist = xdata_distance[-1]
        for i in range(1, len(self._s)):
            details_2nd = self._s[i].details_resp
            # summary_2nd = self._s[i].summary_resp

            # X and y data.
            xdata_distance_2nd = details_2nd.get_distance_stream()
            _speed_stream_2nd = details_2nd.get_speed_stream(
                do_remove_none_values=False
            )
            # Convert to DataFrame.
            ydata_pace_2nd_df = pd.DataFrame(_speed_stream_2nd, columns=["pace"])
            del _speed_stream_2nd
            ydata_pace_2nd_df["MA(pace)"] = (
                ydata_pace_2nd_df["pace"]
                .rolling(_rolling_window_size, center=True)
                .mean()
            )
            del ydata_pace_2nd_df["pace"]

            a.plot(
                xdata_distance_2nd,
                ydata_pace_2nd_df["MA(pace)"],
                label=self._make_legend_label(i),
                color=base_plot.COLS_SECONDARY[i - 1][0],
                alpha=base_plot.COLS_SECONDARY[i - 1][1],
            )

            # Update the max distance, if necessary.
            if xdata_distance_2nd[-1] > max_dist:
                max_dist = xdata_distance_2nd[-1]

            # Update the y-axis bottom.
            # Setting the bottom of y-axis to the best pace of the lowest 0.5% pace
            #  datapoint. In simpler words: cutting out of the visible part of the chart
            #  the slowest 0.5% pace datapoints. This is done because it is better
            #  visually: the chart is less compressed vertically.
            if self.pace_plot_clip_y_axis:
                _y_axis_top_2nd = (
                    ydata_pace_2nd_df["MA(pace)"]
                    # Get the 0.5% largest datapoints, so the slowest paces.
                    .nlargest(
                        round(
                            ydata_pace_2nd_df["MA(pace)"].size
                            / 100
                            * self.pace_plot_clip_y_axis[0]
                        )
                        or 1
                    )
                    # And get the first one, so the slowest of the fastest 0.5% paces.
                    .iloc[-1]
                )
                if _y_axis_top_2nd > _y_axis_top:
                    _y_axis_top = _y_axis_top_2nd

                _y_axis_bottom_2nd = (
                    ydata_pace_2nd_df["MA(pace)"]
                    # Get the 0.5% largest datapoints, so the slowest paces.
                    .nsmallest(
                        round(
                            ydata_pace_2nd_df["MA(pace)"].size
                            / 100
                            * self.pace_plot_clip_y_axis[1]
                        )
                        or 1
                    )
                    # And get the first one, so the fastest of the slowest 0.5% paces.
                    .iloc[-1]
                )
                if _y_axis_bottom_2nd < _y_axis_bottom:
                    _y_axis_bottom = _y_axis_bottom_2nd

        ## Format.
        # Axes labels.
        a.set_ylabel("Pace [min/km]", fontsize=9)
        a.set_xlabel("Distance [km], Moving time", fontsize=9, labelpad=13.0)

        # axes.xaxis.set_label_position("top")
        # Convert the y-axis ticks to pace in min/km (so from base10 to base60).
        a.yaxis.set_major_formatter(
            mpl.ticker.FuncFormatter(
                lambda x, pos: speed_utils.minpkm_base10_to_base60(
                    speed_utils.mps_to_minpkm_base10(x)
                )
            )
        )
        a.yaxis.grid(color="gray", alpha=0.2, linestyle="--")

        # Ticks for the x axis are in 2 lines:
        #  1st line: the distance in km, which is printed here as proper tick label.
        #  2nd line: the time, printed later on as regular text.
        a.xaxis.set_major_formatter(
            mpl.ticker.FuncFormatter(lambda x, pos: f"{round(x / 1000, 1)}")
        )

        # x axis limits.
        a.set_xlim(left=0, right=max_dist)

        # y axis limit: set the bottom of y-axis to the best pace of the lowest
        #  0.5% pace found.
        if self.pace_plot_clip_y_axis and self.pace_plot_clip_y_axis[0]:
            a.set_ylim(top=_y_axis_top)
        if self.pace_plot_clip_y_axis and self.pace_plot_clip_y_axis[1]:
            a.set_ylim(bottom=_y_axis_bottom)

        # Z0, Z1, Z2, etc on the y axis right.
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

            # Set tick on the y right axis with HR.
            # Hack: first just set it to anything, so it gets the min value, which is
            #  not simply min(ydata_hr) because this is a twin axis and the min can be
            #  min(ydata_pace_df["MA(pace)"]) which, also, is in a diff unit.
            # You see what I mean if you `san plot-simple-run g-18948270166`.
            atwinx_hr.set_yticks([120])  # Hack, see ^.
            distance_ticks_m = (z0_x1, z1_x1, z2_x1, z3_x1, z4_x1, z5_x1)
            atwinx_hr.set_yticks(distance_ticks_m)
            atwinx_hr.set_ylabel("HR [bpm]", fontsize=9)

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
                    )

            # Write text annotation for PACE and HR with the matching colors..
            a.annotate(
                "PACE",
                (a.get_xlim()[0], a.get_ylim()[1]),
                xytext=(0.3, -1.2),
                textcoords="offset fontsize",
                color=base_plot.COL_PLUM,
                alpha=0.6,
                fontsize=8,
                fontweight="bold",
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
                path_effects=self.PATH_EFFECTS,
            )

        # Pace avg horizontal line.
        _speed_avg = self._s[0].summary_resp.summary["averageSpeed"]
        a.axhline(
            y=_speed_avg,
            color=base_plot.COL_PLUM,
            alpha=0.5,
            linestyle=":",
        )
        # Pace avg annotation.
        a.annotate(
            f"{speed_utils.minpkm_base10_to_base60(speed_utils.mps_to_minpkm_base10(_speed_avg))}",
            (a.get_xlim()[0], _speed_avg),
            xytext=(0.1, 0.2),
            textcoords="offset fontsize",
            color=base_plot.COL_PLUM,
            fontsize=8,
            fontweight="bold",
            path_effects=self.PATH_EFFECTS,
        )

        # HR avg horizontal line.
        if not self.do_skip_hr_in_pace_plot:
            _hr_avg = self._s[0].summary_resp.summary["averageHR"]
            atwinx_hr.axhline(
                y=round(_hr_avg),
                color="red",
                alpha=0.2,
                linestyle=":",
            )
            # HR avg annotation.
            a.annotate(
                f"{round(_hr_avg)}bpm avg",
                (a.get_xlim()[1], a.get_ylim()[0]),
                xytext=(0, 0.2),
                textcoords="offset fontsize",
                color="red",
                alpha=0.3,
                fontsize=8,
                fontweight="bold",
                style="italic",
                horizontalalignment="right",
                path_effects=self.PATH_EFFECTS,
            )

        # Cadence avg (spm) annotation.
        cadence = self._s[0].summary_resp.summary["averageRunCadence"]
        a.annotate(
            f"{round(cadence)}spm avg",
            (a.get_xlim()[0], a.get_ylim()[0]),
            xytext=(0.2, 0.2),
            textcoords="offset fontsize",
            # color=base_plot.COL_PLUM,
            fontsize=8,
            # fontweight="bold",
            style="italic",
            path_effects=self.PATH_EFFECTS,
        )

        # MA window size text annotation under the unit of measure.
        a.annotate(
            f"MA(pace) window: ~{round(rolling_window_avg_time)}s, ~{round(rolling_window_avg_distance)}m",
            ((a.get_xlim()[0] + a.get_xlim()[1]) / 2, a.get_ylim()[0]),
            xytext=(0, -5.5),
            textcoords="offset fontsize",
            # color=COL_DARK_RED,
            # alpha=0.8,
            fontsize=9,
            # fontweight="bold",
            style="italic",
            horizontalalignment="center",
        )

        # Ticks for x axis optimization: we want the leftmost tick to be 0 and the
        #  rightmost to be the exact distance run.
        distance_ticks: np.array = a.get_xticks()
        # Filter the ticks to keep only values >=0 and <= distance run.
        distance_ticks = np.fromiter(
            (x for x in distance_ticks if x >= 0 and x <= xdata_distance[-1]),
            dtype=distance_ticks.dtype,
        )
        # If the rightmost tick is < distance run then append the distance run as
        #  the new rightmost tick.
        if distance_ticks[-1] < xdata_distance[-1]:
            distance_ticks = np.append(distance_ticks, xdata_distance[-1])
        # If the 2nd rightmost tick is too close to the last one, then eliminate it.
        #  And by too close we mean 40% of the distance among all other ticks.
        ticks_interval_regular = distance_ticks[1] - distance_ticks[0]
        if distance_ticks[-1] - distance_ticks[-2] < ticks_interval_regular * 0.4:
            distance_ticks = np.append(distance_ticks[:-2], distance_ticks[-1])
        a.set_xticks(distance_ticks)

        # Tick labels for the x axis: here we print the 2nd line: the time.
        # So, for each tick label, we want to find the time that matches that distance.
        # Logic:
        #  - first we get the ticks already printed (each of them has a tick label);
        #  - then we get the index, in the distance list, of this tick (the tick is
        #     a distance in meters)
        #  - then we get the element at the same index in the time list. This time is
        #     the time in seconds that matches that distance.
        for dist in distance_ticks:
            # Just ignore distance that out of the actual run range.
            if dist >= 0 and dist <= xdata_distance[-1]:
                if dist == 0:
                    time = 0
                else:
                    # Search the index of that distance in the `xdata_distance` list.
                    # Note: we can NOT simply search the index because the tick might be
                    #  at 2000m, but such round number is not in the list, so we
                    #  search for the index of the first value > 2000m (and we use
                    #  np.searchsorted for that).
                    # ix = xdata_distance.index(dist)  # Nope, see ^.
                    ix = np.searchsorted(xdata_distance, dist)
                    # Now we get the time (seconds) from the time_stream at that index
                    #  and we make an average with the prev data (because 2000m was not
                    #  an exact distance match, but the index of the first value >=2000m).
                    try:
                        if ix > 0:
                            time = round(
                                (_moving_time_stream[ix] + _moving_time_stream[ix - 1])
                                / 2
                            )
                        else:
                            time = round(_moving_time_stream[ix])
                    except IndexError:
                        continue
                time_str = datetime_utils.seconds_to_hh_mm(
                    time,
                    do_hide_hours_and_mins_if_zero=True,
                    do_not_use_colon_but_letters=True,
                )
                # Finally we print the time string at the tick x value, right under
                #  the existent tick label.
                a.annotate(
                    time_str,
                    xy=(dist, a.get_ylim()[0]),
                    xytext=(0, -2.3),
                    textcoords="offset fontsize",
                    # color=base_plot.COL_PLUM,
                    alpha=0.4,
                    fontsize=8,
                    # fontweight="bold",
                    horizontalalignment="center",
                    verticalalignment="top",
                )

    def _plot_hr_zones_bars(self):
        hr_stream = self._s[0].details_resp.get_heartrate_stream(
            # None values cause exceptions in self._plot_hr_zones_mixin().
            do_remove_none_values=True
        )
        self._plot_hr_zones_bars_mixin(
            self._axes_mosaic["hr-zones"],
            hr_stream,
            settings.HR_MIN,
            settings.HR_MAX_EVER_RUN,
            text_prefix="Time in zones\n",
            text_position="TOP_CENTER",
        )

    def _plot_hr_histogram(self):
        main_hr_stream = self._s[0].details_resp.get_heartrate_stream(
            # None values cause exceptions in self._plot_hr_histogram_mixin().
            do_remove_none_values=True
        )
        secondary_hr_streams = []
        for i in range(1, len(self._s)):
            details = self._s[i].details_resp
            summary = self._s[i].summary_resp
            # If the activity does not have a heart rate monitor, then I skip it.
            #  I chose this because data without HRM are unreliable and lower,
            #  so the effect on the chart is to visually reduce the differences.
            if not summary.has_heart_rate_monitor():
                continue
            secondary_hr_streams.append(
                details.get_heartrate_stream(do_remove_none_values=False)
            )

        self._plot_hr_histogram_mixin(
            self._axes_mosaic["hr-hist"],
            main_hr_stream,
            secondary_hr_streams=secondary_hr_streams,
            hr_max_ever=settings.HR_MAX_EVER_RUN,
            hr_zones_to_hatch=self.hr_zones_to_hatch,
            percentile_to_draw=self.percentile_to_draw,
        )

    def _plot_custom_splits_pace_bars(self):
        a: Axes = self._axes_mosaic["5km-splits-pace-bars"]

        xdata_speed = self.custom_splits_stats_df["split_speed_avg"]
        ydata_range = np.arange(len(xdata_speed))

        bar = a.barh(
            self._ydata_for_barh_mixin(ydata_range, 0, 1),
            xdata_speed,
            self._bar_height_for_barh_mixin(0, 1),
            # label=self._make_legend_label(0),
            color=[base_plot.COL_PLUM for _ in range(len(ydata_range))],
            alpha=0.9,
        )
        # Add the main activity's time values at the right of each bar.
        a.bar_label(bar, fmt=self._fmt_pace, padding=2, path_effects=self.PATH_EFFECTS)

        ## Format.
        # Invert the y-axis so the 1st attempt is on top.
        a.invert_yaxis()
        # Axes labels.
        a.set_xlabel("Pace avg [min/km]", fontsize=9)
        # Set the x-axis label to the top.
        a.xaxis.set_label_position("top")
        # Use log scale to amplify the small differences.
        # Using a diff base for the log does NOT change the chart.
        a.set_xscale("log")  # Add a base with arg: `base=2`.
        # Set the start and end scale for the x-axis, adding 2% width to make
        #  space for the bar labels.
        max_speed = max(xdata_speed)
        a.set_xlim(right=max_speed * 1.007)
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

        # Set the y tick labels as: "0-5km", "5-10km", etc.
        y_ticks_labels = []
        for i in range(len(self.custom_splits_stats_df)):
            _a = round(self.custom_splits_stats_df.iloc[i]["start_distance"] / 1000)
            _b = round(self.custom_splits_stats_df.iloc[i]["end_distance"] / 1000)
            # For the last split, use 1 decimal point.
            if i == len(self.custom_splits_stats_df) - 1:
                _b = round(
                    self.custom_splits_stats_df.iloc[i]["end_distance"] / 1000, 1
                )
            y_ticks_labels.append(f"{_a}-{_b}km")
        a.set_yticks(ydata_range, labels=y_ticks_labels, fontsize=8)
        a.tick_params(axis="y", pad=-2)  # pad smaller than default.

    def _plot_custom_splits_hr_bars(self):
        a: Axes = self._axes_mosaic["5km-splits-hr-bars"]

        xdata_hr = self.custom_splits_stats_df["split_hr_avg"]
        ydata_range = np.arange(len(xdata_hr))

        bar = a.barh(
            self._ydata_for_barh_mixin(ydata_range, 0, 1),
            xdata_hr,
            self._bar_height_for_barh_mixin(0, 1),
            # label=self._make_legend_label(0),
            color=[base_plot.COL_DARK_RED for _ in range(len(ydata_range))],
            # alpha=0.9,
        )
        # Add the main activity's time values at the right of each bar.
        a.bar_label(bar, fmt="{0:.0f}", padding=2, path_effects=self.PATH_EFFECTS)

        ## Format.
        # Invert the y-axis so the 1st attempt is on top.
        a.invert_yaxis()
        # Axes labels.
        a.set_xlabel("HR avg [bpm]", fontsize=9)
        # Set the x-axis label to the top.
        a.xaxis.set_label_position("top")
        # Use log scale to amplify the small differences.
        # Using a diff base for the log does NOT change the chart.
        a.set_xscale("log")  # Add a base with arg: `base=2`.
        # Set the start and end scale for the x-axis, adding 2% width to make
        #  space for the bar labels.
        max_hr = max(xdata_hr)
        a.set_xlim(right=max_hr * 1.007)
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

    def _print_germin_auto_splits(self):
        # Prepare the Splits table to be printed to the console.
        table = Table(
            title=":knife: Garmin Auto Splits",  # Print all emoji with: `python -m rich.emoji`.
            title_style="bold black on yellow",
            row_styles=["dim", ""],
            box=box.SIMPLE,
        )
        table.add_column("km", justify="right", no_wrap=True)
        table.add_column("cum\nkm", justify="right", no_wrap=True)
        table.add_column(
            "non-paus\npace", justify="right", style="yellow", no_wrap=True
        )
        table.add_column(
            "cum\nnon-paus\npace", justify="right", style="yellow", no_wrap=True
        )
        table.add_column("cum\nmoving\ntime", justify="right", no_wrap=True)
        table.add_column("cum\nelaps\ntime", justify="right", no_wrap=True)
        table.add_column("elev", justify="right", no_wrap=True)
        table.add_column("avg\nHR", justify="right", no_wrap=True)
        table.add_column("max\nHR", justify="right", no_wrap=True)

        distance_cum = 0
        non_paused_time_cum = 0
        elapsed_time_cum = 0
        moving_time_cum = 0
        for split in self._s[0].splits_resp.splits:
            distance = split["distance"]
            distance_cum += distance
            distance_str = str(round(distance / 1000, 1))
            distance_cum_str = str(round(distance_cum / 1000, 1))

            non_paused_time_cum += split["duration"]
            elapsed_time_cum += split["elapsedDuration"]
            moving_time_cum += split["movingDuration"]
            elapsed_time_cum_str = datetime_utils.seconds_to_hh_mm_ss(
                round(elapsed_time_cum), do_hide_hours_and_mins_if_zero=True
            )
            moving_time_cum_str = datetime_utils.seconds_to_hh_mm_ss(
                round(moving_time_cum), do_hide_hours_and_mins_if_zero=True
            )
            # Mind that Garmin computes the pace with the NON PAUSED TIME (and not with
            #  the MOVING TIME).
            pace_cum_str = datetime_utils.seconds_to_hh_mm_ss(
                round(non_paused_time_cum / distance_cum * 1000),
                do_hide_hours_and_mins_if_zero=True,
            )
            pace_str = speed_utils.minpkm_base10_to_base60(
                speed_utils.mps_to_minpkm_base10(split["averageSpeed"])
            )
            elevation_str = str(round(split["elevationGain"] - split["elevationLoss"]))
            # Add rows to the Splits table to be printed to the console.
            table.add_row(
                distance_str,
                distance_cum_str,
                pace_str,
                pace_cum_str,
                moving_time_cum_str,
                elapsed_time_cum_str,
                elevation_str,
                str(round(split["averageHR"])),
                str(round(split["maxHR"])),
            )
        console.print(table)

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

        # Convert all activity ids in self.prev_runs_activity_ids_to_compare.
        _ids = []
        for activity_id in self.prev_runs_activity_ids_to_compare:
            if not isinstance(activity_id, ActivityId):
                activity_id = ActivityId.make_from_string(
                    str(activity_id),
                    # To allow LATEST-RUN | LATEST-RUN-3.
                    do_allow_latest_activity_type_run=True,
                    # To allow LATEST-RIDE | LATEST-RIDE-3.
                    do_allow_latest_activity_type_ride=False,
                )
            garmin_activity_id, _ = activity_id.get_garmin_activity_id(
                garmin_connect_token_manager=self.garmin_connect_token_manager,
                strava_token_manager=self.strava_token_manager,
            )
            _ids.append(garmin_activity_id)
        self.prev_runs_activity_ids_to_compare = _ids

        ## Collect summary and details for MAIN and SECONDARY activities.
        for activity_id in [self.garmin_activity_id] + [
            *self.prev_runs_activity_ids_to_compare
        ]:
            self._s.append(
                CollectedData(
                    summary_resp=self._api_get_activity_summary(activity_id),
                    details_resp=self._api_get_activity_details(
                        activity_id,
                        max_metrics_data_count=100 * 1000,
                    ),
                    splits_resp=None,  # Filled only for the main activity.
                )
            )
        # Fill in the splits only for the main activity.
        self._s[0].splits_resp = self._api_get_activity_splits(self.garmin_activity_id)

        # Print dates to console.
        self.print_activity_date(self._s[0].summary_resp.summary["startTimeLocal"])

        # Decide if plotting the elevation gain or not.
        if self.do_add_elev_to_pace_plot is None:
            elevation_gain = self._s[0].summary_resp.summary["elevationGain"]
            if elevation_gain > self.MIN_ELEV_GAIN_TO_AUTO_PLOT_ELEV:
                self.do_add_elev_to_pace_plot = True
            else:
                self.do_add_elev_to_pace_plot = False

        if self.custom_splits_distance:
            self.custom_splits_stats_df = stats.compute_stats_for_custom_splits(
                distance_stream=self._s[0].details_resp.get_distance_stream(),
                moving_time_stream=self._s[0].details_resp.get_moving_time_stream(),
                hr_stream=self._s[0].details_resp.get_heartrate_stream(),
                splits_distance=self.custom_splits_distance,
            )

        # Figure.
        figure, self._axes_mosaic = self._make_subplot_mosaic()
        figure: Figure
        self._axes_mosaic: dict[str, Axes]

        # All plots.
        self._plot_pace_line()
        self._print_germin_auto_splits()
        self._plot_hr_zones_bars()
        self._plot_hr_histogram()
        if self.custom_splits_distance:
            self._plot_custom_splits_pace_bars()
            self._plot_custom_splits_hr_bars()

        # Title and subtitle.
        title = _make_title(
            activity_original_title=self._s[0].summary_resp.data["activityName"],
            custom_title=self.title,
        )
        figure.suptitle(title + "\n  ", fontweight="bold")
        elev_kwarg = dict()
        if self.do_add_elev_to_pace_plot:
            elevation_gain = self._s[0].summary_resp.summary["elevationGain"]
            elev_kwarg["activity_original_elevation_gain"] = elevation_gain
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
            **elev_kwarg,
        )
        figure.text(
            figure.get_figwidth() / 2,  # Inches.
            figure.get_figheight() - 0.35,  # Inches.
            subtitle,
            fontsize=9,
            horizontalalignment="center",
            transform=figure.dpi_scale_trans,  # Use inches as figure size.
        )

        if len(self._s) > 1:
            ## Legend.
            # Docs on legend location:
            #  https://matplotlib.org/stable/users/explain/axes/legend_guide.html
            # Alt 1/2: this is how to show a legend with only the plumb color of the main
            #  plot line in the pace chart.
            # figure.legend(
            #     loc="outside lower left",
            #     ncol=1,
            #     frameon=False,
            #     fontsize=9,
            #     labelspacing=0.8,
            # )
            # Alt 2/2: this is how to show a legend with both colors (plumb and red) of the
            #  main plot line in the pace chart and in the HR histogram chart.
            pace_axes = self._axes_mosaic["pace-line"]
            hr_hist_axes = self._axes_mosaic["hr-hist"]
            figure.legend(
                handles=[(hr_hist_axes.lines[0], pace_axes.lines[0])]
                + pace_axes.lines[1:-1],
                handler_map={tuple: HandlerTuple(ndivide=None)},
                labels=[x.get_label() for x in pace_axes.lines[:-1]],
                loc="outside lower left",
                ncol=1,
                frameon=False,
                fontsize=9,
                labelspacing=0.8,
            )
            # Customize legend to make it more visible: less alpha and larger line widths.
            for i in range(0, len(self._s)):
                figure.legends[0].legend_handles[0].set_linestyle("solid")
                figure.legends[0].legend_handles[i].set_alpha(0.8)
                figure.legends[0].legend_handles[i].set_linewidth(3.0)

        if save_to_png_file_path:
            self.print_created_image_path(save_to_png_file_path)
            plt.savefig(save_to_png_file_path)
        else:
            plt.show()

    def _make_figure_size(self) -> tuple[float, float]:
        k = 2.1 if not self.custom_splits_distance else 3
        height = max(len(self._s), 3.5) * k
        return 5, height

    def _make_subplot_mosaic(self) -> tuple[Figure, dict[str, Axes]]:
        figsize = self.figure_size or self._make_figure_size()
        console.print(
            f":triangular_ruler: Figure size: {', '.join([str(round(x, 2)) for x in figsize])}"
        )

        # Docs for subplot_mosaic():
        #  https://matplotlib.org/stable/users/explain/axes/arranging_axes.html#variable-widths-or-heights-in-a-grid
        #  https://matplotlib.org/stable/api/_as_gen/matplotlib.pyplot.subplot_mosaic.html#matplotlib.pyplot.subplot_mosaic

        mosaic = [
            # fmt: off
            ["pace-line", "pace-line",],
            [".",         ".",        ],
            ["hr-hist",   "hr-hist",  ],
            [".",         ".",        ],
            ["hr-zones",  "hr-zones", ],
            # fmt: on
        ]
        height_ratios = [1.5, 0.05, 1, 0.05, 0.22]
        if self.custom_splits_distance:
            mosaic.append([".", "."])
            mosaic.append(["5km-splits-pace-bars", "5km-splits-hr-bars"])
            height_ratios.append(0.05)
            height_ratios.append(0.8)
        return plt.subplot_mosaic(
            mosaic=mosaic,
            gridspec_kw=dict(
                # The relative sizes of the subplots.
                width_ratios=[1, 1],
                height_ratios=height_ratios,
            ),
            figsize=figsize,
            layout="constrained",
        )

    def _make_legend_label(self, activity_index: int) -> str:
        """
        Make the text used in the legend label for a plot.
        """
        ACTIVITY_NAME_MAX_LENGTH = 50
        summary_resp = self._s[activity_index].summary_resp

        # Start date.
        legend_label = summary_resp.summary["startTimeLocal"][:10]
        # Name.
        legend_label += " " + text_utils.truncate_text(
            summary_resp.data["activityName"], ACTIVITY_NAME_MAX_LENGTH
        )
        # Pace, cadence, duration, distance.
        speed_avg = summary_resp.summary["averageSpeed"]
        cadence = summary_resp.summary["averageRunCadence"]
        moving_duration = summary_resp.summary["movingDuration"]
        distance = summary_resp.summary["distance"]
        legend_label += f"\n{speed_utils.minpkm_base10_to_base60(speed_utils.mps_to_minpkm_base10(speed_avg))}/km"
        legend_label += f" {round(cadence)}spm"
        legend_label += f" for {round(distance/1000, 2)}km"
        elevation_gain = summary_resp.summary["elevationGain"]
        if elevation_gain > self.MIN_ELEV_GAIN_TO_AUTO_PLOT_ELEV:
            legend_label += f" {round(elevation_gain)}m+"
        legend_label += (
            f" in {datetime_utils.seconds_to_hh_mm_ss(round(moving_duration))}"
        )
        # HRM.
        if not summary_resp.has_heart_rate_monitor():
            legend_label += " without HRM"
        else:
            hr_avg = summary_resp.summary["averageHR"]
            hr_max = summary_resp.summary["maxHR"]
            legend_label += f" at {round(hr_avg)}-{round(hr_max)}bpm"
        return legend_label

    def _fmt_pace(self, pace_mps: float):
        if pace_mps == 0:
            return 0
        x = speed_utils.mps_to_minpkm_base10(pace_mps)
        return speed_utils.minpkm_base10_to_base60(x)


class BasePlotRunApiException(Exception):
    pass
