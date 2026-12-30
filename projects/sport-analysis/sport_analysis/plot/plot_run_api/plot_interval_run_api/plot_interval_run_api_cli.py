from contextlib import suppress
from pathlib import Path

import click
import questionary

from ....base_cli_view import (
    QUESTIONARY_STYLE,
    ActivityId,
    ActivityIdParamType,
    BaseClickCommand,
    ConsoleAdapter,
    IntervalsPlanParamType,
)
from ....conf.settings_module import ROOT_DIR
from ....utils import questionary_parsers
from ... import base_plot
from .plot_interval_run_api_cmd import PlotIntervalRunApiCmd

QUESTIONARY_SELECT_STYLE = questionary.Style([("highlighted", "fg:red")])
ACTIVITY_ID_PARAM_TYPE = ActivityIdParamType(
    do_allow_latest_activity_type_run=True,
    do_allow_latest_activity_type_ride=False,
)
INTERVALS_PLAN_PARAM_TYPE = IntervalsPlanParamType()
console = ConsoleAdapter()


@click.command(
    cls=BaseClickCommand,
    name="plot-interval-run",
    help="""Plot an interval run.

     \b
     EXAMPLES
     \b
     Required args: activity-id, plan.
     So to suppress any interactive questions:
       $ san plot-interval-run g-22407239690 --plan '5x 1000m@FAST|PACE+TIME|HR_MAM 300s+-240s@REST|TIME|HR_DROP' --no-questions
     \b
     All possible args, no questions:
       $ san plot-interval-run g-22407239690 --plan '5x 1000m@FAST|PACE+TIME|HR_MAM 300s+-240s@REST|TIME|HR_DROP' --typed-splits --time-or-pace-bars-plot 'TIME_ACTIVE__TIME_REST' --pace-plot-clip-x-axis-sec 60 60 --pace-plot-clip-y-axis-perc 0.3 1.1 --hr-in-pace-plot --title 'My tun' --figure-size 10 10 --hide-speed-threshold-autodetection --dir './output-images/2026-12-12T15-28-40-654506-01-00.png' --no-questions
     """,
)
@click.argument(
    # REQUIRED arg (via cli arg or questionary).
    # id (int) of Garmin or Strava activity to analyze or a latest string in the following formats:
    # Eg. garmin-23309590263 | g-23309590263 | strava-18988079605 | s-18988079605 | LATEST | LATEST-3 | LATEST-RUN | LATEST-RIDE | LATEST-RUN-3.
    "activity-id",
    nargs=1,
    type=ACTIVITY_ID_PARAM_TYPE,
    default=None,  # Actually required, later on, with questionary.
    required=False,  # `click.argument` is required by default (unlike `click.option`).
)
@click.option(
    # REQUIRED arg (via cli arg or questionary).
    "--plan",
    "intervals_plan",
    type=INTERVALS_PLAN_PARAM_TYPE,
    default=None,  # Actually required, later on, with questionary.
    help="Required intervals plan; eg. --plan '3x 800m+-10m@FAST 60s+-30s@REST' | --plan '2x 120s@FAST|PACE+TIME|HR_MAM 60s+-10s@SLOW|PACE+PACE_DROP|HR_DROP 60s@FAST|PACE+PACE_DROP|HR_DROP 60s@SLOW|PACE+PACE_DROP|HR_DROP; 1x 1000m@MEDIUM'",
)
@click.option(
    # OPTIONAL arg.
    "--typed-splits/--autodetection",
    "do_use_garmin_typed_splits",
    is_flag=True,
    default=None,  # Actual default, set in the *Cmd class, is True (so --typed-splits).
    help="Optionally use Garmin Typed Splits or autodetection to identify intervals",
)
@click.option(
    # OPTIONAL arg.
    "--time-or-pace-bars-plot",
    "time_or_pace_bars_plot",
    type=click.Choice(
        [*PlotIntervalRunApiCmd.TIME_OR_PACE_BARS_ENUM],
        case_sensitive=False,
    ),
    default=None,  # Actual default, set in the *Cmd class, is TIME_ACTIVE__TIME_REST.
    help="Optionally use time|pace bars for fast|slow intervals in the center-left chart; eg. --time-or-pace-bars-plot TIME_ACTIVE__TIME_REST | --time-or-pace-bars-plot PACE_ACTIVE__PACE_RECOVERY | --time-or-pace-bars-plot PACE_ACTIVE__TIME_REST",
)
@click.option(
    # OPTIONAL arg.
    "--pace-plot-clip-x-axis-sec",
    "pace_plot_clip_x_axis_sec",
    nargs=2,
    type=click.Tuple([int, int]),
    default=None,  # Actual default, set in the *Cmd class, is (60, 60).
    help="Optionally cutting out, of the visible part of the pace plot,"
    " the given left and right seconds so the plot becomes less compressed horizontally;"
    " order: left, right; eg. --pace-plot-clip-y-axis 60 125",
)
@click.option(
    # OPTIONAL arg.
    "--pace-plot-clip-y-axis-perc",
    "pace_plot_clip_y_axis_perc",
    nargs=2,
    type=click.Tuple([float, float]),
    default=None,  # Actual default, set in the *Cmd class, is one (no clip).
    help="Optionally cutting out, of the visible part of the pace plot,"
    " the top % and bottom % of data (so the fastest and slowest datapoints);"
    " the plot becomes less compressed vertically; order: top, bottom; eg. --pace-plot-clip-y-axis-perc 1.3 0.45 | --pace-plot-clip-y-axis-perc 0 0.45",
)
@click.option(
    # OPTIONAL arg.
    "--no-hr-in-pace-plot/--hr-in-pace-plot",
    "do_skip_hr_in_pace_plot",
    is_flag=True,
    default=None,  # Actual default, set in the *Cmd class, is False (so --hr-in-pace-plot).
    help="Optionally skip the HR line in the pace plot",
)
@click.option(
    # OPTIONAL arg.
    "--title",
    type=str,
    default=None,  # Actual default, set in the *Cmd class, is None.
    help="Optional title; eg. --title '80/20 run'",
)
@click.option(
    # OPTIONAL arg.
    "--figure-size",
    nargs=2,
    type=click.Tuple([float, float]),
    default=None,  # Actual default, set in the *Cmd class, is None.
    help="Optional figure size (width height); eg. --figure-size 5.5 7.0",
)
@click.option(
    # OPTIONAL arg.
    "--show-speed-threshold-autodetection/--hide-speed-threshold-autodetection",
    "do_show_speed_threshold_autodetection",
    is_flag=True,
    default=None,  # Actual default, set in the *Cmd class, is False (so --hide-speed-threshold-autodetection).
    help="Optionally skip the HR line in the pace plot",
)
@click.option(
    # OPTIONAL arg.
    "--dir",
    "-d",
    "dir_or_file_path",
    type=click.Path(
        exists=False,
        file_okay=True,
        dir_okay=True,
        readable=True,
        writable=True,
        resolve_path=True,
        path_type=Path,
    ),
    default=None,  # Actual default is a file with a name based on a timestamp, in ROOT_DIR / "output-images".
    help="Optional DIR or FILE PATH; eg. -d output-images | -d /tmp/my-dir | -d /tmp/foo.png",
)
@click.option(
    # OPTIONAL arg.
    "--no-questions",
    "-no-?",  # Note: use -no-\? in the shell.
    "-no?",  # Note: use -no\? in the shell.
    "-no-q",
    "-noq",
    "--noq",
    "do_skip_any_questions",
    is_flag=True,
    default=False,
    help="Do not ask any questions to provide args via user input",
)
@click.option(
    # OPTIONAL arg.
    "--debug-args",
    "do_debug_args",
    is_flag=True,
    default=False,
    help="Print debug info about the provided args",
)
def plot_interval_run_api_cli_view(
    # id (int) of Garmin or Strava activity to analyze or a latest string in the following formats:
    # Eg. garmin-23309590263 | g-23309590263 | strava-18988079605 | s-18988079605 | LATEST | LATEST-3 | LATEST-RUN | LATEST-RIDE | LATEST-RUN-3.
    activity_id: ActivityId | None = None,
    # Eg. "3x 800m+-10m@FAST 60s+-30s@REST" | "2x 120s@FAST|PACE+TIME|HR_MAM 60s+-10s@SLOW|PACE+PACE_DROP|HR_DROP 60s@FAST|PACE+PACE_DROP|HR_DROP 60s@SLOW|PACE+PACE_DROP|HR_DROP; 1x 1000m@MEDIUM".
    intervals_plan: str | None = None,
    # If False, use autodetection.
    do_use_garmin_typed_splits: bool = True,
    time_or_pace_bars_plot: (
        PlotIntervalRunApiCmd.TIME_OR_PACE_BARS_ENUM | str
    ) = PlotIntervalRunApiCmd.TIME_OR_PACE_BARS_ENUM.TIME_ACTIVE__TIME_REST,
    pace_plot_clip_x_axis_sec: tuple[int, int] | None = (60, 60),
    pace_plot_clip_y_axis_perc: tuple[float, float] | None = None,
    do_skip_hr_in_pace_plot: bool = False,
    title: str | None = None,
    figure_size: tuple[float, float] | None = None,
    do_show_speed_threshold_autodetection: bool = False,
    dir_or_file_path: Path | None = None,
    do_skip_any_questions: bool = False,
    do_debug_args: bool = False,
) -> None:
    """
    Plot the given Garmin activity id as an interval run.
    """
    # Parse dir_or_file_path.
    save_to_png_file_path: Path | None = None
    if dir_or_file_path is not None:
        try:
            save_to_png_file_path = base_plot.make_png_file_path(dir_or_file_path)
        except base_plot.DirOrFilePathError as exc:
            raise click.BadParameter(str(exc)) from exc

    ## Prompt for all args that were not provided in the CLI.
    # Required arg: activity_id.
    # Note: there is no default as it is required.
    is_input_valid = True if activity_id else False
    if not is_input_valid and do_skip_any_questions:
        raise click.BadParameter("activity-id required with --no-questions")
    while not is_input_valid:
        text = "*Required* ACTIVITY ID\n"
        instruction = (
            "Eg. garmin-23309590263 | g-23309590263 | strava-18988079605 | s-18988079605 | LATEST | LATEST-3 | LATEST-RUN | LATEST-RIDE-3\n"
            "  >"
        )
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
            is_input_valid = True

    # Required arg: intervals_plan.
    # Note: there is no default as it is required.
    is_input_valid = True if intervals_plan else False
    if not is_input_valid and do_skip_any_questions:
        raise click.BadParameter("--plan required with --no-questions")
    while not is_input_valid:
        text = "*Required* INTERVALS PLAN\n"
        instruction = (
            "Eg. 3x 800m+-10m@FAST|PACE+TIME|HR_MAM 60s+-30s@REST|TIME|HR_DROP | 2x 120s@FAST|PACE+TIME|HR_MAM 60s+-10s@SLOW|PACE+PACE_DROP|HR_DROP 60s@FAST|PACE+PACE_DROP|HR_DROP 60s@SLOW|PACE+PACE_DROP|HR_DROP; 1x 1000m@MEDIUM\n"
            "  >"
        )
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
            intervals_plan = questionary_parsers.parse_intervals_plan_input(x)
            is_input_valid = True

    # Optional arg: do_use_garmin_typed_splits.
    # Note: actual default, set in the *Cmd class, is True.
    if do_use_garmin_typed_splits is None and not do_skip_any_questions:
        text = "Optional USE GARMIN TYPED SPLITS?\n"
        instruction = (
            " Use Garmin Types Splits to identify intervals?\n"
            "  If 'no', then use autodetection\n"
            "  > (y*/n) "
        )
        do_use_garmin_typed_splits = (
            # unsafe_ask() so it can be stopped with ctrl-c.
            # Cannot use `validate=<questionary.Validator subclass>` because that is for
            #  the live validation, it's run on every keystroke and returns None.
            questionary.confirm(
                text, default=True, instruction=instruction, style=QUESTIONARY_STYLE
            ).unsafe_ask()
        )

    # Optional arg: time_or_pace_bars_plot.
    # Note: actual default, set in the *Cmd class, is TIME_ACTIVE__TIME_REST.
    if not time_or_pace_bars_plot and not do_skip_any_questions:
        text = "Optional TIME OR PACE BARS PLOT\n"
        instruction = (
            " Use time|pace bars for fast|slow intervals in the center-left chart"
        )
        time_or_pace_bars_plot = (
            # unsafe_ask() so it can be stopped with ctrl-c.
            # Cannot use `validate=<questionary.Validator subclass>` because that is for
            #  the live validation, it's run on every keystroke and returns None.
            questionary.select(
                text,
                instruction=instruction,
                choices=[*PlotIntervalRunApiCmd.TIME_OR_PACE_BARS_ENUM],
                default=PlotIntervalRunApiCmd.TIME_OR_PACE_BARS_ENUM.TIME_ACTIVE__TIME_REST,
                style=QUESTIONARY_STYLE,
            ).unsafe_ask()
        )

    # Optional arg: pace_plot_clip_x_axis_sec.
    # Note: actual default, set in the *Cmd class, is (60, 60).
    is_input_valid = True if pace_plot_clip_x_axis_sec is not None else False
    while not is_input_valid and not do_skip_any_questions:
        text = "Optional PACE PLOT CLIP X AXIS SECONDS\n"
        instruction = (
            "Cut out, of the visible part of the pace plot, the given left and right"
            " seconds so the plot becomes less compressed horizontally\n"
            "  Order: top, bottom\n"
            "  Eg. 60 125\n"
            "  >"
        )
        x = (
            # unsafe_ask() so it can be stopped with ctrl-c.
            # Cannot use `validate=<questionary.Validator subclass>` because that is for
            #  the live validation, it's run on every keystroke and returns None.
            questionary.text(
                text, default="60 60", instruction=instruction, style=QUESTIONARY_STYLE
            ).unsafe_ask()
            or None
        )
        with suppress(questionary_parsers.ParserValidationError):
            if x is not None:
                pace_plot_clip_x_axis_sec = (
                    questionary_parsers.parse_multiple_ints_input(
                        x, length=2, format_like="60 125"
                    )
                )
            is_input_valid = True

    # Optional arg: pace_plot_clip_y_axis_perc.
    # Note: actual default, set in the *Cmd class, is None (no clip).
    is_input_valid = True if pace_plot_clip_y_axis_perc is not None else False
    while not is_input_valid and not do_skip_any_questions:
        text = "Optional PACE PLOT CLIP Y AXIS PERCENTAGE\n"
        instruction = (
            "Cut out, of the visible part of the pace plot, the top % and bottom %"
            " of data (so the fastest and slowest datapoints) so the plot becomes"
            " less compressed vertically\n"
            "  Order: top, bottom\n"
            "  Eg. 0.3 1.35\n"
            "  >"
        )
        x = (
            # unsafe_ask() so it can be stopped with ctrl-c.
            # Cannot use `validate=<questionary.Validator subclass>` because that is for
            #  the live validation, it's run on every keystroke and returns None.
            questionary.text(
                text, instruction=instruction, style=QUESTIONARY_STYLE
            ).unsafe_ask()
            or None
        )
        with suppress(questionary_parsers.ParserValidationError):
            if x is not None:
                pace_plot_clip_y_axis_perc = (
                    questionary_parsers.parse_multiple_floats_input(
                        x, length=2, format_like="0.3 1.35"
                    )
                )
            is_input_valid = True

    # Optional arg: do_skip_hr_in_pace_plot.
    # Note: actual default, set in the *Cmd class, is False.
    if do_skip_hr_in_pace_plot is None and not do_skip_any_questions:
        text = "Optional SKIP HR IN PACE PLOT?\n"
        instruction = " Skip the HR line in the pace plot?\n  > (y/n*) "
        do_skip_hr_in_pace_plot = (
            # unsafe_ask() so it can be stopped with ctrl-c.
            # Cannot use `validate=<questionary.Validator subclass>` because that is for
            #  the live validation, it's run on every keystroke and returns None.
            questionary.confirm(
                text, default=False, instruction=instruction, style=QUESTIONARY_STYLE
            ).unsafe_ask()
        )

    # Optional arg: title.
    # Note: actual default, set in the *Cmd class, is None.
    if title is None and not do_skip_any_questions:
        text = "Optional TITLE\n"
        instruction = "Eg. 80/20 run\n  >"
        # unsafe_ask() so it can be stopped with ctrl-c.
        # Cannot use `validate=<questionary.Validator subclass>` because that is for
        #  the live validation, it's run on every keystroke and returns None.
        title = (
            questionary.text(
                text, instruction=instruction, style=QUESTIONARY_STYLE
            ).unsafe_ask()
            or None
        )

    # Optional arg: figure_size.
    # Note: actual default, set in the *Cmd class, is None.
    is_input_valid = True if figure_size is not None else False
    while not is_input_valid and not do_skip_any_questions:
        text = "Optional FIGURE SIZE\n"
        instruction = "Width height, eg. 5.5 7.0)\n  >"
        # unsafe_ask() so it can be stopped with ctrl-c.
        # Cannot use `validate=<questionary.Validator subclass>` because that is for
        #  the live validation, it's run on every keystroke and returns None.
        x = (
            questionary.text(
                text, instruction=instruction, style=QUESTIONARY_STYLE
            ).unsafe_ask()
            or None
        )
        with suppress(questionary_parsers.ParserValidationError):
            if x is not None:
                figure_size = questionary_parsers.parse_multiple_floats_input(
                    x, length=2, format_like="5.0 7.0"
                )
            is_input_valid = True

    # Optional arg: do_show_speed_threshold_autodetection.
    # Note: actual default, set in the *Cmd class, is False.
    if do_show_speed_threshold_autodetection is None and not do_skip_any_questions:
        text = "Optional SHOW SPEED THRESHOLD AUTODETECTION IN PACE PLOT?\n"
        instruction = " For debugging the autodetection feature\n  > (y/n*) "
        do_show_speed_threshold_autodetection = (
            # unsafe_ask() so it can be stopped with ctrl-c.
            # Cannot use `validate=<questionary.Validator subclass>` because that is for
            #  the live validation, it's run on every keystroke and returns None.
            questionary.confirm(
                text, default=False, instruction=instruction, style=QUESTIONARY_STYLE
            ).unsafe_ask()
        )

    # Optional arg: dir_or_file_path.
    # Note: actual default is a file with a name based on a timestamp, in ROOT_DIR / "output-images".
    is_input_valid = True if save_to_png_file_path is not None else False
    while not is_input_valid and not do_skip_any_questions:
        text = "Optional DIR or FILE PATH\n"
        instruction = "Eg. output-images | /tmp/my-dir | /tmp/foo.png)\n  >"
        # unsafe_ask() so it can be stopped with ctrl-c.
        # Cannot use `validate=<questionary.Validator subclass>` because that is for
        #  the live validation, it's run on every keystroke and returns None.
        x = (
            questionary.text(
                text,
                default=str((ROOT_DIR / "output-images").relative_to(ROOT_DIR)),
                instruction=instruction,
                style=QUESTIONARY_STYLE,
            ).unsafe_ask()
            or None
        )
        with suppress(questionary_parsers.ParserValidationError):
            if x is not None:
                save_to_png_file_path = (
                    questionary_parsers.parse_dir_or_file_path_input(
                        x, format_like="output-images | /tmp/my-dir | /tmp/foo.png"
                    )
                )
            is_input_valid = True
    if save_to_png_file_path is None:
        save_to_png_file_path = base_plot.make_png_file_path(ROOT_DIR / "output-images")

    # Print how to re-run this command.
    if not do_skip_any_questions:
        cli_msg = f"$ san plot-interval-run {activity_id.original_text} --plan '{intervals_plan}'"
        if do_use_garmin_typed_splits is not None:
            value = (
                "--typed-splits" if do_use_garmin_typed_splits else "--autodetection"
            )
            cli_msg += f" {value}"
        if time_or_pace_bars_plot is not None:
            cli_msg += f" --time-or-pace-bars-plot '{time_or_pace_bars_plot}'"
        if pace_plot_clip_x_axis_sec is not None:
            cli_msg += f" --pace-plot-clip-x-axis-sec {' '.join(str(x) for x in pace_plot_clip_x_axis_sec)}"
        if pace_plot_clip_y_axis_perc is not None:
            cli_msg += f" --pace-plot-clip-y-axis-perc {' '.join(str(x) for x in pace_plot_clip_y_axis_perc)}"
        if do_skip_hr_in_pace_plot is not None:
            value = (
                "--no-hr-in-pace-plot"
                if do_skip_hr_in_pace_plot
                else "--hr-in-pace-plot"
            )
            cli_msg += f" {value}"
        if title:
            cli_msg += f" --title '{title}'"
        if figure_size:
            cli_msg += f" --figure-size {' '.join(str(x) for x in figure_size)}"
        if do_show_speed_threshold_autodetection is not None:
            value = (
                "--show-speed-threshold-autodetection"
                if do_show_speed_threshold_autodetection
                else "--hide-speed-threshold-autodetection"
            )
            cli_msg += f" {value}"
        if save_to_png_file_path:
            cli_msg += f" --dir '{save_to_png_file_path}'"
        cli_msg += " --no-questions"
        console.print(f"\nYou can re-run this same command with:\n{cli_msg}\n")

    # If do_debug_args then print all the provided args.
    cmd_kwargs_names = (
        "activity_id",
        "intervals_plan",
        "do_use_garmin_typed_splits",
        "time_or_pace_bars_plot",
        "pace_plot_clip_x_axis_sec",
        "pace_plot_clip_y_axis_perc",
        "do_skip_hr_in_pace_plot",
        "title",
        "figure_size",
        "do_show_speed_threshold_autodetection",
    )
    if do_debug_args:
        for arg in cmd_kwargs_names + (
            "do_skip_any_questions",
            "do_debug_args",
        ):
            console.print(f"{arg}: {locals()[arg]} | {type(locals()[arg])}")
        console.print(
            f"dir_or_file_path: {save_to_png_file_path} | {type(save_to_png_file_path)}"
        )

    # Finally invoke the actual command.
    kwargs = dict()
    for name in cmd_kwargs_names:
        value = locals()[name]
        # Skip kwargs that are None, otherwise we break the default values
        #  defined in PlotIntervalRunApiCmd.__init__().
        if value is not None:
            kwargs[name] = value
    p = PlotIntervalRunApiCmd(**kwargs)

    return p.plot(save_to_png_file_path=save_to_png_file_path)
