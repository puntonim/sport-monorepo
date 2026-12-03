import re
import sys
from enum import StrEnum
from typing import Literal

import click
import log_utils as logger
import questionary
from garmin_connect_client import GarminConnectClient
from garmin_connect_client.garmin_connect_token_managers import (
    FakeTestGarminConnectTokenManager,
    FileGarminConnectTokenManager,
)
from rich.console import Console
from strava_client import StravaClient
from strava_client.strava_token_managers import (
    AwsParameterStoreStravaTokenManager,
    FakeTestStravaTokenManager,
    FileStravaTokenManager,
)

from .conf import settings
from .conf.settings_module import ROOT_DIR
from .plot.plot_run_api.plot_interval_run_api.ints_plan import (
    IntervalSpecs,
    ParsingError,
    parse_intervals_plan,
)

QUESTIONARY_STYLE = questionary.Style(
    [
        ("qmark", "fg:#859901 bold"),  # token in front of the question
        ("question", "fg:#859901 bold"),  # question text.
        ("highlighted", "fg:orange"),  # pointed-at choice in select & checkbox prompts.
        ("answer", "fg:orange bold"),  # submitted answer text behind the question.
        ("selected", "fg:orange"),  # style for a selected item of a checkbox
        #
        # Original:
        # ('qmark', 'fg:#673ab7 bold'),       # token in front of the question
        # ("question", "bold"),  # question text
        # ('answer', 'fg:#f44336 bold'),      # submitted answer text behind the question
        # ('pointer', 'fg:#673ab7 bold'),     # pointer used in select and checkbox prompts
        # ('highlighted', 'fg:#673ab7 bold'), # pointed-at choice in select and checkbox prompts
        # ('selected', 'fg:#cc5454'),         # style for a selected item of a checkbox
        # ('separator', 'fg:#cc5454'),        # separator in lists
        # ('instruction', ''),                # user instructions for select, rawselect, checkbox
        # ('text', ''),                       # plain text
        # ('disabled', 'fg:#858585 italic')   # disabled choices for select and checkbox prompts
    ]
)

rich_log = logger.RichAdapter()
rich_log.configure_default()
logger.set_adapter(rich_log)


class BaseClickCommand(click.Command):
    ## Commented out because now the disconnection from TWS is done in
    ##  tws_api_client module's atexit
    # from click import Context
    # def invoke(self, ctx: Context) -> Any:
    #     try:
    #         result = super().invoke(ctx)
    #     finally:
    #         from ..clients.tws_api_client import disconnect
    #         disconnect()
    #     return result
    pass


# TODO deleteme, use ActivityIdParamType instead.
class ActivityIdType(click.ParamType):
    """
    Parameter type that can be an int or the string "LATEST" or "LATEST-3".
    """

    name = "activity_id"

    def convert(self, value, param=None, ctx=None) -> int | tuple[str, int]:

        # Garmin ride activity 19792668848 is broken as I switched sport half way.
        if value == "19792668848" or value == 19792668848:
            ConsoleAdapter().print(
                "[black italic on yellow]:red_circle: Mind that this ride is broken in"
                " Garmin as I switched sport half way (it's a  PR on Stelvio)!!"
                " However I merged the data in Strava, which might be easier to work"
                " with.[/]"
            )

        if isinstance(value, int):
            return value

        if isinstance(value, str) and (match := re.match(r"^LATEST(-\d+)?$", value)):
            n = match.group(1) or 0
            n = int(n)
            return "LATEST", n  # Eg. ("LATEST", 0) or ("LATEST", -3).

        # Try to convert it to int.
        try:
            return int(value)
        except ValueError:
            self.fail(
                f"{value!r} is not a valid integer nor LATEST nor LATEST-3", param, ctx
            )


# TODO deleteme, use ACTIVITY_ID_PARAM_TYPE instead.
ACTIVITY_ID_TYPE = ActivityIdType()


class ConsoleAdapter:
    def __init__(self):
        self.stdout_console = Console(file=sys.stdout)

    def log(self, message: str, extra: dict | None = None):
        if not settings.ARE_CONSOLE_LOGS_ENABLED:
            return
        logger.get_adapter()._log(message, extra)

    def log_error(self, message: str, extra: dict | None = None):
        if not settings.ARE_CONSOLE_LOGS_ENABLED:
            return
        logger.get_adapter().error(f"[bold white on red]{message}[/]", extra)

    def print(self, *args, **kwargs):
        if not settings.ARE_CONSOLE_PRINTS_ENABLED:
            return
        self.stdout_console.print(*args, **kwargs)

    def print_error(self, *args, **kwargs):
        if not settings.ARE_CONSOLE_PRINTS_ENABLED:
            return
        self.stdout_console.print(*args, **kwargs, style="bold white on red")


class MatchingActivity:
    """
    A Garmin and Strava matching activity.
    """

    def __init__(self, garmin_activity_dict: dict, strava_activity_dict: dict):
        self.garmin_activity_dict = garmin_activity_dict
        self.strava_activity_dict = strava_activity_dict

    @property
    def garmin_activity_id(self):
        return self.garmin_activity_dict.get("activityId")

    @property
    def strava_activity_id(self):
        return self.strava_activity_dict.get("id")


class ActivityId:
    """
    This class handles a Garmin or Strava activity identifier given as a string in one
     of these formats:
         ActivityId.make_from_string("garmin-11313479371")
         ActivityId.make_from_string("g-11313479371")
         ActivityId.make_from_string("strava-9240064780")
         ActivityId.make_from_string("s-9240064780")
         ActivityId.make_from_string("LATEST")
         ActivityId.make_from_string("LATEST-3")
         ActivityId.make_from_string("LATEST-RUN")
         ActivityId.make_from_string("LATEST-RIDE-3")

    Note: this class is meant to be instantiated via the factory method,
     like: ActivityId.make_from_string("LATEST-3").
    """

    class LATEST_ACTIVITY_TYPE_ENUM(StrEnum):
        RUN = "RUN"
        RIDE = "RIDE"

    def __init__(
        self,
        strava_id: int | None = None,
        garmin_id: int | None = None,
        latest_id: int | None = None,
        latest_activity_type: str | None = None,  # One of LATEST_ACTIVITY_TYPE_ENUM.
        do_allow_latest_activity_type_run=True,  # To allow LATEST-RUN | LATEST-RUN-3.
        do_allow_latest_activity_type_ride=True,  # To allow LATEST-RIDE | LATEST-RIDE-3
        original_text: str | None = None,
    ):
        """
        Note: this class is meant to be instantiated via the factory method,
         like: ActivityId.make_from_string("LATEST-3").
        """
        self.original_text = original_text
        self.strava_id = strava_id
        self.garmin_id = garmin_id
        self.latest_id = latest_id
        self.latest_activity_type = latest_activity_type

        ## Validate all inputs.
        # Exactly 1 between (strava_id, garmin_id, latest_id) must be given.
        c = (strava_id, garmin_id, latest_id).count(None)
        if c != 2:
            raise ValueError(
                f"Exactly 1 arg between strava_id, garmin_id, latest_id should be given: strava_id={strava_id}, garmin_id={garmin_id}, latest_id={latest_id}"
            )

        # strava_id must be an int > 99999999.
        if strava_id is not None and (
            not isinstance(strava_id, int) or not strava_id > 99999999
        ):
            raise ValueError(f"strava_id must be an int > 99999999: {strava_id}")

        # garmin_id must be an int > 99999999.
        elif garmin_id is not None and (
            not isinstance(garmin_id, int) or not garmin_id > 99999999
        ):
            raise ValueError(f"garmin_id must be an int > 99999999: {garmin_id}")

        # latest_id must be an int <= 0.
        elif latest_id is not None and (
            not isinstance(latest_id, int) or not latest_id <= 0
        ):
            raise ValueError(f"latest_id must be an int <= 0: {latest_id}")

        # latest_activity_type can only be used with latest_id.
        # Note: we already ensured that exactly 1 between (strava_id, garmin_id,
        #  latest_id) was given.
        if latest_activity_type and latest_id is None:
            raise ValueError(f"latest_activity_type can be used only with latest_id")
        if (
            latest_activity_type
            and latest_activity_type not in self.LATEST_ACTIVITY_TYPE_ENUM
        ):
            raise ValueError(
                f"latest_activity_type unknown: {latest_activity_type}\n"
                f"Valid values: {', '.join(self.LATEST_ACTIVITY_TYPE_ENUM)}"
            )

        # Checks on do_allow_latest_activity_type_run and do_allow_latest_activity_type_ride.
        if (
            latest_activity_type
            and latest_activity_type == self.LATEST_ACTIVITY_TYPE_ENUM.RUN
            and not do_allow_latest_activity_type_run
        ):
            raise ValueError(
                f"Activity type RUN not allowed when do_allow_latest_activity_type_run={do_allow_latest_activity_type_run}"
            )
        elif (
            latest_activity_type
            and latest_activity_type == self.LATEST_ACTIVITY_TYPE_ENUM.RIDE
            and not do_allow_latest_activity_type_ride
        ):
            raise ValueError(
                f"Activity type RIDE not allowed when do_allow_latest_activity_type_ride={do_allow_latest_activity_type_ride}"
            )

    @staticmethod
    def _parse_string(value: str):
        """
        Args:
            value: Eg. "garmin-23309590263" | "g-23309590263" | "strava-18988079605"
             | "s-18988079605" | "LATEST" | "LATEST-3" | "LATEST-RUN"
             | "LATEST-RIDE" | "LATEST-RUN-3".
        """
        strava_id = garmin_id = latest_id = latest_activity_type = None

        if not isinstance(value, str):
            raise ValidationError(f"The given arg must be a string: {value}")

        # LATEST | LATEST-3.
        if match := re.match(r"^LATEST(-\d+)?$", value):
            n = match.group(1) or 0
            try:
                n = int(n)
            except ValueError as exc:
                raise ValidationError(f"Not a valid int: {n}") from exc
            latest_id = n

        # LATEST-RUN | LATEST-RUN-3 | LATEST-RIDE | LATEST-RIDE-3.
        elif match := re.match(r"^LATEST(-RUN|-RIDE)(-\d+)?$", value):
            latest_activity_type = match.group(1)[1:]  # RUN | RIDE.
            n = match.group(2) or 0
            try:
                n = int(n)
            except ValueError as exc:
                raise ValidationError(f"Not a valid int: {n}") from exc
            latest_id = n

        # garmin-23309590263 | g-23309590263.
        elif match := re.match(r"^g(?:armin)?-(\d{9,99})$", value):
            n = match.group(1)
            try:
                n = int(n)
            except ValueError as exc:
                raise ValidationError(f"Not a valid int: {n}") from exc
            garmin_id = n

        # strava-18988079605 | s-18988079605.
        elif match := re.match(r"^s(?:trava)?-(\d{9,99})$", value):
            n = match.group(1)
            try:
                n = int(n)
            except ValueError as exc:
                raise ValidationError(f"Not a valid int: {n}") from exc
            strava_id = n

        else:
            raise ValidationError(
                f"The given string is not in the right format: {value}\n"
                f"Valid formats: garmin-23309590263 | g-23309590263 | strava-18988079605 | s-18988079605 | LATEST | LATEST-3 | LATEST-RUN | LATEST-RIDE-3"
            )

        return strava_id, garmin_id, latest_id, latest_activity_type

    @classmethod
    def make_from_string(
        cls,
        value: str,
        do_allow_latest_activity_type_run=True,  # To allow LATEST-RUN | LATEST-RUN-3.
        do_allow_latest_activity_type_ride=True,  # To allow LATEST-RIDE | LATEST-RIDE-3.
    ):
        """
        Factory method to use to instantiate this class,
         like: ActivityId.make_from_string("LATEST-3").
        """
        return cls(
            *cls._parse_string(value),
            # To allow LATEST-RUN | LATEST-RUN-3.
            do_allow_latest_activity_type_run=do_allow_latest_activity_type_run,
            # To allow LATEST-RIDE | LATEST-RIDE-3.
            do_allow_latest_activity_type_ride=do_allow_latest_activity_type_ride,
            original_text=value,
        )

    def get_strava_activity_id(
        self,
        strava_token_manager: (
            AwsParameterStoreStravaTokenManager
            | FileStravaTokenManager
            | FakeTestStravaTokenManager
            | None
        ) = None,
        garmin_connect_token_manager: (
            FileGarminConnectTokenManager | FakeTestGarminConnectTokenManager | None
        ) = None,
        do_suppress_logs: bool = False,
    ) -> tuple[int, MatchingActivity]:
        if self.strava_id:
            return self.strava_id, MatchingActivity({}, {})

        if self.garmin_id:
            strava_token_manager = (
                strava_token_manager
                or AwsParameterStoreStravaTokenManager(
                    settings.TOKEN_JSON_PARAMETER_STORE_KEY_PATH,
                    settings.CLIENT_ID_PARAMETER_STORE_KEY_PATH,
                    settings.CLIENT_SECRET_PARAMETER_STORE_KEY_PATH,
                )
            )
            strava = StravaClient(strava_token_manager.get_access_token())
            matching_activities_resp = (
                strava.search_strava_activity_matching_garmin_activity(
                    garmin_activity_id=self.garmin_id,
                    do_suppress_logs=do_suppress_logs,
                    garmin_connect_token_manager=garmin_connect_token_manager,
                )
            )
            self.strava_id = matching_activities_resp.strava_activity_id
            return self.strava_id, MatchingActivity(
                garmin_activity_dict=matching_activities_resp.garmin_activity_dict,
                strava_activity_dict=matching_activities_resp.strava_activity_dict,
            )

        else:  # LATEST or LATEST-3 or LATEST-RIDE or LATEST-RUN-3.
            garmin_token_manager = (
                garmin_connect_token_manager
                or FileGarminConnectTokenManager(
                    token_file_path=ROOT_DIR / "garmin-connect-token.json"
                )
            )
            garmin = GarminConnectClient(token_manager=garmin_token_manager)

            garmin_activity_type_filter = None
            if self.latest_activity_type == self.LATEST_ACTIVITY_TYPE_ENUM.RUN:
                garmin_activity_type_filter = "running"
            elif self.latest_activity_type == self.LATEST_ACTIVITY_TYPE_ENUM.RIDE:
                garmin_activity_type_filter = "cycling"

            garmin_activity_dict = garmin.get_latest_activity(
                abs(self.latest_id),
                activity_type=garmin_activity_type_filter,
            )
            self.garmin_id = garmin_activity_dict["activityId"]
            return self.get_strava_activity_id(
                strava_token_manager=strava_token_manager,
                garmin_connect_token_manager=garmin_connect_token_manager,
            )

    def get_garmin_activity_id(
        self,
        strava_token_manager: (
            AwsParameterStoreStravaTokenManager
            | FileStravaTokenManager
            | FakeTestStravaTokenManager
            | None
        ) = None,
        garmin_connect_token_manager: (
            FileGarminConnectTokenManager | FakeTestGarminConnectTokenManager | None
        ) = None,
        do_suppress_logs: bool = False,
    ) -> tuple[int, MatchingActivity]:
        if self.garmin_id:
            return self.garmin_id, MatchingActivity({}, {})

        if self.strava_id:
            garmin_token_manager = (
                garmin_connect_token_manager
                or FileGarminConnectTokenManager(
                    token_file_path=ROOT_DIR / "garmin-connect-token.json"
                )
            )
            garmin = GarminConnectClient(token_manager=garmin_token_manager)

            matching_activities_resp = (
                garmin.search_garmin_activity_matching_strava_activity(
                    strava_activity_id=self.strava_id,
                    do_suppress_logs=do_suppress_logs,
                    strava_token_manager=strava_token_manager,
                )
            )
            self.garmin_id = matching_activities_resp.garmin_activity_id
            return self.garmin_id, MatchingActivity(
                garmin_activity_dict=matching_activities_resp.garmin_activity_dict,
                strava_activity_dict=matching_activities_resp.strava_activity_dict,
            )

        else:  # LATEST or LATEST-3 or LATEST-RIDE or LATEST-RUN-3.
            garmin_token_manager = (
                garmin_connect_token_manager
                or FileGarminConnectTokenManager(
                    token_file_path=ROOT_DIR / "garmin-connect-token.json"
                )
            )
            garmin = GarminConnectClient(token_manager=garmin_token_manager)

            garmin_activity_type_filter = None
            if self.latest_activity_type == self.LATEST_ACTIVITY_TYPE_ENUM.RUN:
                garmin_activity_type_filter = "running"
            elif self.latest_activity_type == self.LATEST_ACTIVITY_TYPE_ENUM.RIDE:
                garmin_activity_type_filter = "cycling"
            garmin_activity_dict = garmin.get_latest_activity(
                abs(self.latest_id),
                activity_type=garmin_activity_type_filter,
            )
            self.garmin_id = garmin_activity_dict["activityId"]
            return self.garmin_id, MatchingActivity(
                garmin_activity_dict=garmin_activity_dict,
                strava_activity_dict={},
            )


class BaseActivityIdException(Exception): ...


class ValidationError(BaseActivityIdException): ...


class ActivityIdParamType(click.ParamType):
    """
    Parameter type that can be a Garmin or Strava activity as string.
    Eg. garmin-23309590263 | g-23309590263 | strava-18988079605 | s-18988079605
        | LATEST | LATEST-3 | LATEST-RUN | LATEST-RIDE | LATEST-RUN-3.
    """

    name = "activity_id"

    def __init__(
        self,
        do_allow_latest_activity_type_run=True,  # To allow LATEST-RUN | LATEST-RUN-3.
        do_allow_latest_activity_type_ride=True,  # To allow LATEST-RIDE | LATEST-RIDE-3.
        *args,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.do_allow_latest_activity_type_run = do_allow_latest_activity_type_run
        self.do_allow_latest_activity_type_ride = do_allow_latest_activity_type_ride

    def convert(self, value, param=None, ctx=None) -> ActivityId:
        """
        Args:
            value: Eg. "garmin-23309590263" | "g-23309590263" | "strava-18988079605"
             | "s-18988079605" | "LATEST" | "LATEST-3" | "LATEST-RUN"
             | "LATEST-RIDE" | "LATEST-RUN-3".
        """

        try:
            a = ActivityId.make_from_string(
                value,
                # To allow LATEST-RUN | LATEST-RUN-3.
                do_allow_latest_activity_type_run=self.do_allow_latest_activity_type_run,
                # To allow LATEST-RIDE | LATEST-RIDE-3.
                do_allow_latest_activity_type_ride=self.do_allow_latest_activity_type_ride,
            )
        except (ValidationError, ValueError) as exc:
            self.fail(str(exc), param, ctx)

        # Garmin ride activity 19792668848 (Strava 15104529341) is broken as I switched sport half way.
        if a.garmin_id == 19792668848 or a.strava_id == 15104529341:
            ConsoleAdapter().print(
                "[black italic on yellow]:red_circle: Mind that this ride is broken in"
                " Garmin as I switched sport half way (it's a PR on Stelvio)!! However"
                " I merged the data in Strava 15104529341, which might be easier to"
                " work with.[/]"
            )

        return a


class AutoOrIntParamType(click.ParamType):
    """
    Parameter type that can be the string "AUTO" or an integer.
    Eg. AUTO | 5000 (for --custom-splits-distance in plot-simple-run).
    """

    name = "auto_or_int"

    def convert(self, value, param=None, ctx=None) -> Literal["AUTO"] | int | None:

        if value is not None and value != "AUTO" and not isinstance(value, int):
            try:
                value = int(value)
            except ValueError as exc:
                self.fail(f"{value} is not 'AUTO' nor an integer (even as a string)")

        return value


class IntervalsPlanParamType(click.ParamType):
    """
    Parameter type that is a intervals plan as string.
    Eg. "3x 800m+-10m@FAST 60s+-30s@REST" | "2x 120s@FAST 60s+-10s@SLOW 60s@FAST 60s@SLOW; 1x 1000m@MEDIUM".
    """

    name = "intervals_plan"

    def convert(self, value, param=None, ctx=None) -> Literal["AUTO"] | int | None:
        if value and isinstance(value, str):
            try:
                _: list[IntervalSpecs] = parse_intervals_plan(value)
            except ParsingError as exc:
                msg = f"{exc}\nValid formats: '3x 800m+-10m@FAST 60s+-30s@REST' | '2x 120s@FAST 60s+-10s@SLOW 60s@FAST 60s@SLOW; 1x 1000m@MEDIUM'"
                self.fail(msg, param, ctx)

        return value
