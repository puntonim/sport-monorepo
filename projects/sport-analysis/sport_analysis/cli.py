"""
Entrypoint for the CLI.
To be run (after a `poetry install`) from the root dir with:
$ san --help
"""

import click

from .count.count_activities_api import count_activities_api_cli_view
from .count.count_activities_db import count_activities_db_cli_view
from .health_cli_view import health_cli_view
from .plot.plot_ride_api.plot_climb_ride_api_cli import plot_climb_ride_api_cli_view
from .plot.plot_ride_api.plot_simple_ride_api_cli import plot_simple_ride_api_cli_view
from .plot.plot_run_api.plot_interval_run_api.plot_interval_run_api_cli import (
    plot_interval_run_api_cli_view,
)
from .plot.plot_run_api.plot_simple_run_api.plot_simple_run_api_cli import (
    plot_simple_run_api_cli_view,
)
from .print.print_activity_urls.print_activity_urls_api_cli import (
    print_activity_urls_api_cli_view,
)
from .print.print_typed_splits.print_typed_splits_api_cli import (
    print_typed_splits_api_cli_view,
)
from .search.search_strava_api import search_strava_api_cli_view
from .search.search_text_db import search_text_db_cli_view


@click.group(
    # The single line with \b disables the wrapping:
    #  https://click.palletsprojects.com/en/latest/documentation/#escaping-click-s-wrapping
    help="""Sport Analysis CLI.
    
    \b
    Docs: https://github.com/puntonim/sport-monorepo/blob/main/projects/sport-analysis/README.md
    """
)
def cli() -> None:
    pass


# Register all sub-commands.
cli.add_command(health_cli_view)
cli.add_command(plot_simple_run_api_cli_view)
cli.add_command(plot_interval_run_api_cli_view)
cli.add_command(plot_simple_ride_api_cli_view)
cli.add_command(plot_climb_ride_api_cli_view)
cli.add_command(search_text_db_cli_view)
cli.add_command(count_activities_db_cli_view)
cli.add_command(count_activities_api_cli_view)
cli.add_command(search_strava_api_cli_view)
cli.add_command(print_activity_urls_api_cli_view)
cli.add_command(print_typed_splits_api_cli_view)
