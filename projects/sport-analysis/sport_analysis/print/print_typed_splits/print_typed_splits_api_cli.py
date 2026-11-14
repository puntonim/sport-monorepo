from contextlib import suppress

import click
import questionary

from ...base_cli_view import (
    QUESTIONARY_STYLE,
    ActivityId,
    ActivityIdParamType,
    BaseClickCommand,
    ConsoleAdapter,
)
from ...utils import questionary_parsers
from .print_typed_splits_api_cmd import PrintTypedSplitsApiCmd

console = ConsoleAdapter()

ACTIVITY_ID_PARAM_TYPE = ActivityIdParamType()


@click.command(
    cls=BaseClickCommand,
    name="print-typed-splits",
    help="""
    Print the (Garmin) typed splits for the given activity.

    \b
    EXAMPLES
    \b
    Required args: activity-id.
    To suppress any interactive questions:
      $ san print-typed-splits g-24473738940 --only-intervals-splits
    \b
    Most popular:
      $ san print-typed-splits LATEST-RUN-3
      $ san print-typed-splits g-23309590263 --all-splits
    """,
)
@click.argument(
    # REQUIRED arg (via cli arg or questionary).
    # id (int) of Garmin or Strava activity to analyze or a latest string in the following formats:
    # Eg. garmin-23309590263 | g-23309590263 | strava-18988079605 | s-18988079605 | LATEST | LATEST-3 | LATEST-RUN | LATEST-RIDE | LATEST-RUN-3.
    "activity-id",
    nargs=1,
    type=ACTIVITY_ID_PARAM_TYPE,
    required=False,  # `click.argument` is required by default (unlike `click.option`).
)
@click.option(
    # OPTIONAL arg.
    "--all-splits/--only-intervals-splits",
    "do_print_all_split_types",
    is_flag=True,
    default=None,
    help="Optionally do not skip any split type (not just INTERVAL_*)",
)
def print_typed_splits_api_cli_view(
    activity_id: ActivityId,
    do_print_all_split_types: bool | None = None,
) -> None:
    ## Prompt for all args that were not provided in the CLI.
    # Required arg: activity_id.
    while not activity_id:
        text = "*Required* ACTIVITY ID\n"
        instruction = "Eg. garmin-23309590263 | g-23309590263 | strava-18988079605 | s-18988079605 | LATEST | LATEST-3 | LATEST-RUN | LATEST-RIDE | LATEST-RUN-3\n"
        instruction += "  >"
        x = (
            # unsafe_ask() so it can be stopped with ctrl-c.
            # Cannot use `validate=<questionary.Validator subclass>` because that is for
            #  the live validation, it's run on every keystroke and returns None.
            questionary.text(
                text, instruction=instruction, style=QUESTIONARY_STYLE
            ).unsafe_ask()
            or None
        )
        if x is None:  # Required.
            console.print_error("Required!")
            continue
        with suppress(questionary_parsers.ParserValidationError):
            activity_id = questionary_parsers.parse_activity_id_input(
                x, activity_id_param_type=ACTIVITY_ID_PARAM_TYPE
            )

    # Optional arg: do_add_elev_to_pace_plot.
    if do_print_all_split_types is None:
        text = "Optional PRINT ALL SPLIT TYPES\n"
        instruction = " Do not skip any split type (not just INTERVAL_*)\n"
        instruction += "  > (y/N*) "
        do_print_all_split_types = questionary.confirm(
            text, default=False, instruction=instruction, style=QUESTIONARY_STYLE
        ).unsafe_ask()

    p = PrintTypedSplitsApiCmd(activity_id, do_print_all_split_types)
    return p.print()
