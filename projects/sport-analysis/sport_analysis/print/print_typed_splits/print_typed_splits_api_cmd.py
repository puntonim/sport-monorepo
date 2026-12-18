import datetime_utils
import pandas as pd
import speed_utils
from garmin_connect_client import ActivityTypedSplitsResponse, GarminConnectClient
from garmin_connect_client.garmin_connect_token_managers import (
    FakeTestGarminConnectTokenManager,
    FileGarminConnectTokenManager,
)
from rich import box
from rich.table import Table
from strava_client.strava_token_managers import (
    AwsParameterStoreStravaTokenManager,
    FakeTestStravaTokenManager,
    FileStravaTokenManager,
)

from ...base_cli_view import ActivityId, ConsoleAdapter
from ...conf import settings
from ...conf.settings_module import ROOT_DIR

console = ConsoleAdapter()


class PrintTypedSplitsApiCmd:
    def __init__(
        self,
        activity_id: ActivityId | str,
        do_print_all_split_types: bool | None = None,
        strava_token_manager: (
            AwsParameterStoreStravaTokenManager
            | FileStravaTokenManager
            | FakeTestStravaTokenManager
            | None
        ) = None,
        garmin_connect_token_manager: (
            FileGarminConnectTokenManager | FakeTestGarminConnectTokenManager | None
        ) = None,
    ):
        """
        Print the (Garmin) typed splits for the given activity.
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
            do_print_all_split_types: do not skip any split type (not just INTERVAL_*).
            strava_token_manager: use FakeTestStravaTokenManager when
             replaying VCR episodes.
            garmin_connect_token_manager: use FakeTestGarminConnectTokenManager when
             replaying VCR episodes.
        """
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

        self.do_print_all_split_types = do_print_all_split_types
        self.strava_token_manager = (
            strava_token_manager
            or AwsParameterStoreStravaTokenManager(
                settings.TOKEN_JSON_PARAMETER_STORE_KEY_PATH,
                settings.CLIENT_ID_PARAMETER_STORE_KEY_PATH,
                settings.CLIENT_SECRET_PARAMETER_STORE_KEY_PATH,
            )
        )
        self.garmin_connect_token_manager = (
            garmin_connect_token_manager
            or FileGarminConnectTokenManager(
                token_file_path=ROOT_DIR / "garmin-connect-token.json"
            )
        )

    def print(self):
        garmin_activity_id, _ = self.activity_id.get_garmin_activity_id(
            strava_token_manager=self.strava_token_manager,
            garmin_connect_token_manager=self.garmin_connect_token_manager,
        )

        console.print(
            f"🔗 Garmin: https://connect.garmin.com/app/activity/{garmin_activity_id}"
        )

        garmin = GarminConnectClient(token_manager=self.garmin_connect_token_manager)
        activity_typed_splits_resp: ActivityTypedSplitsResponse = (
            garmin.get_activity_typed_splits(garmin_activity_id)
        )

        table = Table(
            title=":knife: (Garmin) Typed Splits",  # Print all emoji with: `python -m rich.emoji`.
            title_style="bold black on yellow",
            row_styles=["", "dim"],
            box=box.SIMPLE,
        )
        table.add_column("#", justify="right", no_wrap=True)
        table.add_column("split\n#", justify="right", no_wrap=True)
        table.add_column("type", justify="left", no_wrap=True, style="yellow")
        table.add_column("elap\ndur", justify="right", no_wrap=True)
        table.add_column("dist", justify="right", no_wrap=True)
        table.add_column("pace\navg", justify="right", no_wrap=True)
        table.add_column("HR\navg", justify="right", no_wrap=True)
        table.add_column("HR\nmax", justify="right", no_wrap=True)
        table.add_column("start", justify="right", no_wrap=True)
        table.add_column("end", justify="right", no_wrap=True)

        n = 0
        for i, split in enumerate(activity_typed_splits_resp.splits):
            if not self.do_print_all_split_types and not split["type"].startswith(
                "INTERVAL_"
            ):
                continue

            speed_avg = split.get("averageSpeed")
            pace_avg = "-"
            if speed_avg:
                pace_avg = speed_utils.minpkm_base10_to_base60(
                    speed_utils.mps_to_minpkm_base10(speed_avg)
                )
            elap_dur = datetime_utils.seconds_to_hh_mm_ss(
                round(split["elapsedDuration"]), do_hide_hours_and_mins_if_zero=True
            )
            table.add_row(
                str(n),
                str(i),
                split["type"],
                str(elap_dur),
                str(round(split["distance"])) if split.get("distance") else "-",
                pace_avg,
                str(round(split["averageHR"])) if split.get("averageHR") else "-",
                str(round(split["maxHR"])) if split.get("maxHR") else "-",
                str(pd.to_datetime(split["startTimeGMT"])),
                str(pd.to_datetime(split["endTimeGMT"])),
            )
            n += 1
        console.print()
        console.print(table)


class BasePrintTypedSplitsApiCmdException(Exception): ...


class ActivityNotFound(BasePrintTypedSplitsApiCmdException): ...


class GarminActivityTypeUnknown(BasePrintTypedSplitsApiCmdException): ...
