from garmin_connect_client import ActivityTypedSplitsResponse

from .ints_plan import SPEED_ENUM, IntervalSpecs

SPLIT_TYPES_KNOWN = (
    "INTERVAL_ACTIVE",
    "INTERVAL_REST",
    "INTERVAL_RECOVERY",
    "INTERVAL_COOLDOWN",
)


class GarminIntervalsExtractor:
    """
    Given
      the Garmin Typed Splits response of a run activity, done with Garmin Workouts
       or Garmin Intervals (see docs/Garmin Workouts and Garmin Intervals.jpg),
      and an intervals plan,
    return
      the proper intervals extracted from the typed splits list.
    """

    def __init__(
        self,
        typed_splits_resp: ActivityTypedSplitsResponse,
        interval_specs_sequence: tuple[IntervalSpecs],
    ):
        self.typed_splits_resp = typed_splits_resp
        self.interval_specs_sequence = interval_specs_sequence

    @staticmethod
    def does_typed_split_match_specs(typed_split: dict, specs: IntervalSpecs):
        # Checks on the length.
        if specs.length_unit == "s":
            len_val = typed_split["elapsedDuration"]
        else:  # So: interval_specs.length_unit == "m".
            len_val = typed_split["distance"]
        if abs(len_val - specs.length_value) > (specs.length_tolerance or 1):
            # This split does not have the right length.
            return False

        # Checks on the speed.
        if specs.speed in (SPEED_ENUM.FAST, SPEED_ENUM.MEDIUM):
            if typed_split["type"] != "INTERVAL_ACTIVE":
                # We are looking for a fast speed split, but it is not.
                return False
        else:  # We are looking for a slow or medium speed split.
            if typed_split["type"] not in (
                "INTERVAL_REST",
                "INTERVAL_RECOVERY",
                "INTERVAL_COOLDOWN",
            ):
                return False

        return True

    def extract_intervals(self) -> list[dict]:
        splits: list[dict] = self.typed_splits_resp.splits
        identified_splits: list[dict] = []

        # Filter only the splits types that we know.
        splits = [x for x in splits if x["type"] in SPLIT_TYPES_KNOWN]

        # Apply fixes for well-known activities that were collected with some fixable
        #  error.
        self.apply_fixes(splits)

        # Ensure we have at least as many splits as in the plan.
        if len(splits) < len(self.interval_specs_sequence):
            raise ExtractError(
                f"The number of typed splits recorded by Garmin Workout or Garmin"
                f" Intervals is less than the number of intervals in the plan: {len(splits)} vs {len(self.interval_specs_sequence)}"
            )

        # Search for the 1st interval_specs in the splits.
        specs = self.interval_specs_sequence[0]
        for ix_start, split in enumerate(splits):
            if split["type"] not in SPLIT_TYPES_KNOWN:
                # It's not a split type that we recognize.
                continue

            if self.does_typed_split_match_specs(split, specs):
                # Add the specs to the split.
                split["interval_specs"] = specs
                # Found the first interval.
                identified_splits.append(split)
                break

        if not identified_splits:
            raise ExtractError(
                "Couldn't extract the 1st interval from the typed splits"
            )

        # Now that we have found the 1st interval, ensure again that we have at least as
        #  many splits, following the 1st one, as in the plan.
        if len(splits[ix_start:]) < len(self.interval_specs_sequence):
            raise ExtractError(
                f"The number of typed splits recorded by Garmin Workout or Garmin"
                f" Intervals, following the 1st interval identified, is less than the"
                f" number of intervals in the plan: {len(splits[ix_start:])} vs {len(self.interval_specs_sequence)}\n"
                f" Split identified as 1st interval: #{ix_start}"
            )

        # Now search for all the remaining interval_specs, right after the 1st one.
        i = 1
        while i < len(self.interval_specs_sequence):
            specs: IntervalSpecs = self.interval_specs_sequence[i]
            split = splits[ix_start + i]
            # Add the specs to the split.
            split["interval_specs"] = specs

            # If it's the last interval in the specs, and it's a slow one, then just
            #  add this split as it is just a long cooldown that probably does not even
            #  match the specs.
            if i == len(self.interval_specs_sequence) - 1 and specs.speed in (
                SPEED_ENUM.REST,
                SPEED_ENUM.SLOW,
            ):
                identified_splits.append(split)
                break

            # If this split does not match the specs, then it's a problem.
            if not self.does_typed_split_match_specs(split, specs):
                raise ExtractError(
                    f"The typed split #{ix_start+i} does not match the specs in the plan\n"
                    f"Specs={specs}\n"
                    f"Typed split={split}"
                )
            identified_splits.append(split)
            i += 1

        return identified_splits

    def apply_fixes(self, typed_splits):
        """
        Entrypoint to apply any fix to Garmin activities identified by their Garmin id.
        """
        if self.typed_splits_resp.data["activityId"] == 24990041596:
            self._fix_24990041596(typed_splits)

    def _fix_24990041596(self, typed_splits):
        """
        Run class #9 on 2026-11-06, with Garmin Workout (garmin id 24990041596).
        I accidentally created the Garmin Workout with the slow intervals as
         "run" (instead of "recovery"), so they resulted in type "INTERVAL_ACTIVE"
         (instead of "INTERVAL_RECOVERY").
        """
        typed_splits[1]["type"] = "INTERVAL_RECOVERY"
        typed_splits[3]["type"] = "INTERVAL_RECOVERY"
        typed_splits[5]["type"] = "INTERVAL_RECOVERY"
        typed_splits[7]["type"] = "INTERVAL_RECOVERY"
        typed_splits[9]["type"] = "INTERVAL_RECOVERY"
        typed_splits[11]["type"] = "INTERVAL_RECOVERY"
        typed_splits[13]["type"] = "INTERVAL_RECOVERY"
        typed_splits[15]["type"] = "INTERVAL_RECOVERY"
        del typed_splits[-1]


class BaseGarminIntervalsExtractorException(Exception): ...


class ExtractError(BaseGarminIntervalsExtractorException): ...
