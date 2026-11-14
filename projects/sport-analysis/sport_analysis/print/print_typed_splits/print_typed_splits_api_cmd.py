from collections import namedtuple
from datetime import datetime

import datetime_utils
import log_utils as logger
import pandas as pd
import speed_utils
from garmin_connect_client import (
    ActivityTypedSplitsResponse,
    ActivityTypeUnknown,
    GarminConnectClient,
    ListActivitiesResponse,
    SearchActivitiesResponse,
)
from garmin_connect_client.garmin_connect_token_managers import (
    FakeTestGarminConnectTokenManager,
    FileGarminConnectTokenManager,
)
from rich import box
from rich.table import Table
from strava_client import ActivityDetailsResponse, ListActivitiesResponse, StravaClient
from strava_client.strava_token_managers import (
    AwsParameterStoreStravaTokenManager,
    FakeTestStravaTokenManager,
    FileStravaTokenManager,
)

from ...base_cli_view import ActivityId, ConsoleAdapter
from ...conf import settings
from ...conf.settings_module import ROOT_DIR

console = ConsoleAdapter()

MatchingActivities = namedtuple(
    # The 2 attrs are both dicts.
    "MatchingActivities",
    ["garmin_activity_dict", "strava_activity_dict"],
)


class PrintTypedSplitsApiCmd:
    def __init__(
        self,
        activity_id: ActivityId,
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
        self.activity_id: ActivityId = activity_id
        self.do_print_all_split_types = do_print_all_split_types
        self.strava_token_manager = strava_token_manager
        self.garmin_connect_token_manager = garmin_connect_token_manager

    def print(self, do_suppress_logs: bool = False):
        if self.activity_id.strava_id:
            matching_activities = search_garmin_activity_matching_strava_activity(
                self.activity_id.strava_id,
                do_suppress_logs=do_suppress_logs,
                strava_token_manager=self.strava_token_manager,
                garmin_connect_token_manager=self.garmin_connect_token_manager,
            )
            garmin_activity_id = matching_activities.garmin_activity_dict["activityId"]

        elif self.activity_id.garmin_id:
            garmin_activity_id = self.activity_id.garmin_id

        else:  # LATEST or LATEST-3 or LATEST-RIDE or LATEST-RUN-3.
            garmin_activity_type_filter = None
            if (
                self.activity_id.latest_activity_type
                == self.activity_id.LATEST_ACTIVITY_TYPE_ENUM.RUN
            ):
                garmin_activity_type_filter = "running"
            elif (
                self.activity_id.latest_activity_type
                == self.activity_id.LATEST_ACTIVITY_TYPE_ENUM.RIDE
            ):
                garmin_activity_type_filter = "cycling"
            garmin_activity_dict = get_latest_garmin_activity(
                abs(self.activity_id.latest_id),
                activity_type=garmin_activity_type_filter,
            )
            garmin_activity_id = garmin_activity_dict["activityId"]

        console.print(
            f"🔗 Garmin: https://connect.garmin.com/app/activity/{garmin_activity_id}"
        )

        garmin_token_manager = (
            self.garmin_connect_token_manager
            or FileGarminConnectTokenManager(
                token_file_path=ROOT_DIR / "garmin-connect-token.json"
            )
        )
        garmin = GarminConnectClient(token_manager=garmin_token_manager)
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

            pace_avg = speed_utils.minpkm_base10_to_base60(
                speed_utils.mps_to_minpkm_base10(split["averageSpeed"])
            )
            elap_dur = datetime_utils.seconds_to_hh_mm_ss(
                round(split["elapsedDuration"]), do_hide_hours_and_mins_if_zero=True
            )
            table.add_row(
                str(n),
                str(i),
                split["type"],
                str(elap_dur),
                str(round(split["distance"])),
                pace_avg,
                str(round(split["averageHR"])),
                str(round(split["maxHR"])),
                str(pd.to_datetime(split["startTimeGMT"])),
                str(pd.to_datetime(split["endTimeGMT"])),
            )
            n += 1
        console.print()
        console.print(table)


def search_garmin_activity_matching_strava_activity(
    strava_activity_id: int,
    do_suppress_logs: bool = False,
    strava_token_manager: (
        AwsParameterStoreStravaTokenManager
        | FileStravaTokenManager
        | FakeTestStravaTokenManager
        | None
    ) = None,
    garmin_connect_token_manager: (
        FileGarminConnectTokenManager | FakeTestGarminConnectTokenManager | None
    ) = None,
) -> MatchingActivities:
    """
    Search the matching Garmin activity for the given Strava activity id.

    Args:
        strava_activity_id: eg. 14038286532.
        do_suppress_logs: if True, it does not print any log statement.
        strava_token_manager: use FakeTestStravaTokenManager when
         replaying VCR episodes.
        garmin_connect_token_manager: use FakeTestGarminConnectTokenManager when
         replaying VCR episodes.
    """
    strava_token_manager = strava_token_manager or AwsParameterStoreStravaTokenManager(
        settings.TOKEN_JSON_PARAMETER_STORE_KEY_PATH,
        settings.CLIENT_ID_PARAMETER_STORE_KEY_PATH,
        settings.CLIENT_SECRET_PARAMETER_STORE_KEY_PATH,
    )
    strava = StravaClient(strava_token_manager.get_access_token())
    strava_activity_details_response: ActivityDetailsResponse = (
        strava.get_activity_details(strava_activity_id)
    )
    start_date_strava = datetime.fromisoformat(
        strava_activity_details_response.data["start_date"]  # GMT.
    )

    garmin_token_manager = (
        garmin_connect_token_manager
        or FileGarminConnectTokenManager(
            token_file_path=ROOT_DIR / "garmin-connect-token.json"
        )
    )
    garmin = GarminConnectClient(token_manager=garmin_token_manager)
    garmin_list_activities_response: ListActivitiesResponse = garmin.list_activities(
        start_date_strava
    )
    for garmin_activity_dict in garmin_list_activities_response.get_activities():
        start_date_garmin = datetime.fromisoformat(
            garmin_activity_dict["startTimeGMT"] + "+00:00"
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
            return MatchingActivities(
                garmin_activity_dict=garmin_activity_dict,
                strava_activity_dict=strava_activity_details_response.data,
            )
    if not do_suppress_logs:
        logger.info("Matching Garmin activity not found")
    raise ActivityNotFound("Matching Garmin activity not found")


# Note: Copied from sport_analysis/get/get_activity_urls/get_activity_urls_api_cmd.py.
def get_latest_garmin_activity(
    nth: int = 0,  # The Nth latest, eg. 0 for LATEST, 3 for LATEST-3.
    # One of GARMIN_ACTIVITY_FOR_SEARCH_FILTER in garmin-connect-client.
    activity_type: str | None = None,
    garmin_connect_token_manager: (
        FileGarminConnectTokenManager | FakeTestGarminConnectTokenManager | None
    ) = None,
    do_suppress_logs: bool = False,
) -> dict:
    """
    Get the Nth latest activity, of the given type (eg. "cycling") if given, in Garmin.

    Args:
        nth: the Nth latest, eg. 0 for LATEST, 3 for LATEST-3.
        activity_type: one of GARMIN_ACTIVITY_FOR_SEARCH_FILTER in
         garmin-connect-client. Eg. running, cycling.
        do_suppress_logs: if True, it does not print any log statement.
        garmin_connect_token_manager: use FakeTestGarminConnectTokenManager when
         replaying VCR episodes.
    """
    garmin_token_manager = (
        garmin_connect_token_manager
        or FileGarminConnectTokenManager(
            token_file_path=ROOT_DIR / "garmin-connect-token.json"
        )
    )
    garmin = GarminConnectClient(token_manager=garmin_token_manager)
    kwargs = dict(n_results=abs(nth) + 1)
    if activity_type:
        kwargs["activity_type"] = activity_type
    try:
        response: SearchActivitiesResponse = garmin.search_activities(**kwargs)
    except ActivityTypeUnknown as exc:
        raise GarminActivityTypeUnknown(
            f"Not a valid value for the Garmin activity type filter: {activity_type}\n"
            f"Valid values: {' | '.join(garmin.GARMIN_ACTIVITY_FOR_SEARCH_FILTER)}"
        ) from exc
    garmin_activity_dict = response.data[-1]
    if not do_suppress_logs:
        logger.info(
            f"LATEST{'-' + str(nth) if nth else ''}"
            f" {activity_type + ' ' if activity_type else ''}Garmin activity:"
            f" https://connect.garmin.com/app/activity/{garmin_activity_dict['activityId']}"
        )
    return garmin_activity_dict


class BasePrintTypedSplitsApiCmdException(Exception): ...


class ActivityNotFound(BasePrintTypedSplitsApiCmdException): ...


class GarminActivityTypeUnknown(BasePrintTypedSplitsApiCmdException): ...
