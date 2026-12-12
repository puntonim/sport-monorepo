from garmin_connect_client.garmin_connect_token_managers import (
    FakeTestGarminConnectTokenManager,
    FileGarminConnectTokenManager,
)
from strava_client.strava_token_managers import (
    AwsParameterStoreStravaTokenManager,
    FakeTestStravaTokenManager,
    FileStravaTokenManager,
)

from ...base_cli_view import ActivityId, ConsoleAdapter, MatchingActivity
from ...conf import settings
from ...conf.settings_module import ROOT_DIR

console = ConsoleAdapter()


class PrintActivityUrlsApiCmd:
    def __init__(
        self,
        activity_id: ActivityId | str,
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
        Print both Garmin and Strava activity urls, given any id: either Garmin activity
         id or Strava activity id or LATEST or LATEST-3.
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

    def print(self, do_suppress_logs: bool = False):
        strava_id, matching_activity_0 = self.activity_id.get_strava_activity_id(
            strava_token_manager=self.strava_token_manager,
            garmin_connect_token_manager=self.garmin_connect_token_manager,
        )
        matching_activity_1 = None
        if not (garmin_id := matching_activity_0.garmin_activity_id):
            garmin_id, matching_activity_1 = self.activity_id.get_garmin_activity_id(
                strava_token_manager=self.strava_token_manager,
                garmin_connect_token_manager=self.garmin_connect_token_manager,
            )

        strava_activity_dict = matching_activity_0.strava_activity_dict
        if not strava_activity_dict and matching_activity_1:
            strava_activity_dict = matching_activity_1.strava_activity_dict
        garmin_activity_dict = matching_activity_0.garmin_activity_dict
        if not garmin_activity_dict and matching_activity_1:
            garmin_activity_dict = matching_activity_1.garmin_activity_dict
        matching_activity = MatchingActivity(
            strava_activity_dict=strava_activity_dict,
            garmin_activity_dict=garmin_activity_dict,
        )

        console.print(f"🔗 Garmin: https://connect.garmin.com/app/activity/{garmin_id}")
        console.print(
            f"{matching_activity.garmin_activity_dict['activityName']} on {matching_activity.garmin_activity_dict.get('startTimeLocal') or matching_activity.garmin_activity_dict.get('summaryDTO', {}).get('startTimeLocal')}"
        )
        console.print(f"🔗 Strava: https://www.strava.com/activities/{strava_id}")
        console.print(
            f"{matching_activity.strava_activity_dict['name']} on {matching_activity.strava_activity_dict['start_date_local']}"
        )

        return matching_activity


class BasePrintActivityUrlsApiCmdException(Exception): ...
