"""
Usage:
    >>> ints_plan = IntervalsPlan.make_from_string("2x 120s@FAST 60s+-10s@SLOW 60s@FAST 60s@SLOW; 1x 1000m@MEDIUM")
    >>> ints_plan.interval_specs_sequence
    (IntervalSpecs(length_value=120, length_unit='s', length_tolerance=0, speed='FAST', group_id=0, original_text='120s@FAST'),
     IntervalSpecs(length_value=60, length_unit='s', length_tolerance=10, speed='SLOW', group_id=1, original_text='60s+-10s@SLOW'),
     IntervalSpecs(length_value=60, length_unit='s', length_tolerance=0, speed='FAST', group_id=2, original_text='60s@FAST'),
     IntervalSpecs(length_value=60, length_unit='s', length_tolerance=0, speed='SLOW', group_id=3, original_text='60s@SLOW'),
     IntervalSpecs(length_value=120, length_unit='s', length_tolerance=0, speed='FAST', group_id=0, original_text='120s@FAST'),
     IntervalSpecs(length_value=60, length_unit='s', length_tolerance=10, speed='SLOW', group_id=1, original_text='60s+-10s@SLOW'),
     IntervalSpecs(length_value=60, length_unit='s', length_tolerance=0, speed='FAST', group_id=2, original_text='60s@FAST'),
     IntervalSpecs(length_value=60, length_unit='s', length_tolerance=0, speed='SLOW', group_id=3, original_text='60s@SLOW'),
     IntervalSpecs(length_value=1000, length_unit='m', length_tolerance=0, speed='MEDIUM', group_id=4, original_text='1000m@MEDIUM'))

Scenarios:
    - 3x 60s@FAST 60s@SLOW
    - 5x 60s@FAST 60s@MEDIUM 60s@SLOW; 10x 400m@FAST 60s@REST

    - Run class
      https://www.strava.com/activities/20612583657
      7x 120s@FAST 60s@SLOW 60s@FAST 60s@SLOW

    - Idle rest of 1 min, but not really precise:
      3x 800m@FAST 60s+-30s@REST

    - 1000m followed by slow pace for some time (without counting time or distance).
      Eg. the 1000m intervals that I used to run in Verdellino:
      3x 1000m@FAST 2000m+-1500m@SLOW

    - Run class with 800m run at medium pace for the first 400m and at fast pace for
      the last 400m.
      https://www.strava.com/activities/20769659368
      8x 400m@MEDIUM 400m@FAST 60s+-30s@REST

    - Run class with one 3000, then two 1500, finally one last 3000.
      https://www.strava.com/activities/20678794890
      In this case I want to aggregate all fast intervals together:
      1x 3000m@FAST 120s@REST 1500m@FAST 120s@REST 1500m@FAST 120s@REST 3000m@FAST

    - Run class: 4x400m, 1x2000m, 4x400m
      This can be better analyzed with 2 plots: one with the 400s and one with the 2000.
      Unfortunately I did not wear the Garmin watch.
      https://www.strava.com/activities/20108376631
      First plot:
      4x 400m@FAST 60s+-30s@REST; 4x 400m@FAST 60s+-30s@REST
      Second plot:
      1x 2000m
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal


class SPEED_ENUM(StrEnum):
    FAST = "FAST"
    MEDIUM = "MEDIUM"  # Rare, when it's not fast, but almost.
    SLOW = "SLOW"  # Recovery interval, running slow.
    REST = "REST"  # Still (fermo).


@dataclass
class IntervalSpecs:
    """
    A **SINGLE** INTERVAL in the whole intervals plan.
    Eg. the attributes extracted from:
       "60s+-30s@REST"
     (when the whole plan is "5x 60s@FAST 60s+-30s@REST").
    """

    length_value: int
    length_unit: Literal["s"] | Literal["m"]
    # Eg. 60 for "+-60s" and 100 for "+-100m".
    # It's supposed to have the same unit as length_unit.
    length_tolerance: int
    speed: SPEED_ENUM | str
    group_id: int
    original_text: str | None = None  # Eg. "60s+-30s@REST".

    def __str__(self) -> str:
        return self.original_text or self.__repr__()

    def __post_init__(self):
        self.validate_length_value()
        self.validate_length_unit()
        self.validate_length_tolerance()
        self.validate_speed()
        self.validate_group_id()

    def validate_length_value(self):
        try:
            int(self.length_value)
        except ValueError as exc:
            raise ValueError(f"Length value non int: '{self.length_value}'") from exc

    def validate_length_unit(self):
        if self.length_unit not in ("m", "s"):
            raise ValueError(
                f"Length unit unknown: '{self.length_unit}'\nValid values: 'm', 's'"
            )

    def validate_length_tolerance(self):
        try:
            int(self.length_tolerance)
        except ValueError as exc:
            raise ValueError(
                f"Length tolerance non int: '{self.length_tolerance}'"
            ) from exc

    def validate_speed(self):
        if self.speed not in SPEED_ENUM:
            raise ValueError(f"Speed unknown: '{self.speed}'")

    def validate_group_id(self):
        try:
            int(self.group_id)
        except ValueError as exc:
            raise ValueError(f"Group id non int: '{self.group_id}'") from exc

        if self.group_id < 0:
            raise ValueError(f"Group id must be a non-negative int: '{self.group_id}'")


class IntervalsPlan:
    def __init__(
        self,
        interval_specs_sequence: tuple[IntervalSpecs],
        original_text: str | None = None,
    ):
        """
        Note: this class is meant to be instantiated via the factory method,
         like: ActivityId.make_from_string("LATEST-3").
        """
        self.original_text = original_text
        self.interval_specs_sequence = interval_specs_sequence

    @classmethod
    def make_from_string(cls, text: str) -> "IntervalsPlan":
        """
        Factory method to instantiate this class, like:
         >>> IntervalsPlan.make_from_string("3x 60s@FAST 60s+-30s@SLOW; 2x 1000m@FAST 60s@REST")
        """
        return cls(
            interval_specs_sequence=cls._parse_intervals_plan(text),
            original_text=text,
        )

    @staticmethod
    def _parse_intervals_plan(text: str) -> tuple[IntervalSpecs]:
        """
        See docstring at the top of this file.
        """
        intervals: list[IntervalSpecs] = []
        group_id = 0

        ## Extract tokens splitting by ";".
        # Eg. "3x 60s@FAST 60s+-30s@SLOW; 2x 1000m@FAST 60s@REST"
        tks_by_semicolon = [x.strip() for x in text.split(";")]
        for tk_by_semicolon in tks_by_semicolon:
            ## Extract reps splitting by "x".
            # Eg. " 3x 60s@FAST 60s+-30s@SLOW"
            tks_by_x = [x.strip() for x in tk_by_semicolon.split("x")]
            if len(tks_by_x) != 2:
                raise ParsingError(
                    f"Part '{tk_by_semicolon}' not in the right format like '3x 60s@FAST 60s+-30s@SLOW': splitting by 'x' resulted in {len(tks_by_x)} tokens, but expecting 2"
                )
            try:
                reps = int(tks_by_x[0])
            except ValueError as exc:
                raise ParsingError(
                    f"Reps is not int: '{tks_by_x[0]}' in '{tk_by_semicolon}'"
                ) from exc

            ## Parse the remainder.
            # Eg. "60s@MEDIUM 400m@FAST 60s+-30s@SLOW".
            tks_by_space = [x.strip() for x in tks_by_x[1].split(" ")]
            # A single group is the IntervalSpecs created from a str like "60s@MEDIUM".
            groups: list[IntervalSpecs] = []
            for tk_by_space in tks_by_space:
                ## Extract length and speed.
                # Eg. "60s+-30s@SLOW".
                tks_by_at = [x.strip() for x in tk_by_space.split("@")]
                if len(tks_by_at) != 2:
                    raise ParsingError(
                        f"'{tks_by_at}' is not in the right format like '60s+-30s@SLOW': splitting by '@' resulted in {len(tks_by_at)} tokens, but expecting 2"
                    )
                len_and_tol, speed = tks_by_at
                if speed not in SPEED_ENUM:
                    raise ParsingError(f"Unknown speed: '{speed}'")
                ## Extract length, tolerance, length unit.
                # Eg. "60s+-30s".
                tks_by_plus_minus = [x.strip() for x in len_and_tol.split("+-")]
                if len(tks_by_plus_minus) > 2:
                    raise ParsingError(
                        f"'{len_and_tol}' is not in the right format like '60s+-30s' or '400m': splitting by '+-' resulted in {len(tks_by_plus_minus)} tokens, but expecting 1 or 2"
                    )
                len_and_unit = tks_by_plus_minus[0]
                try:
                    tol_and_unit = tks_by_plus_minus[1]
                except IndexError:
                    tol_and_unit = None
                length_unit = len_and_unit[-1:].lower()
                if length_unit not in ("s", "m"):
                    raise ParsingError(f"Length unit unknown in '{len_and_unit}'")
                try:
                    length_value = int(len_and_unit[:-1])
                except ValueError as exc:
                    raise ParsingError(
                        f"Length not an int in '{len_and_unit}'"
                    ) from exc
                length_tolerance = 0
                if tol_and_unit:
                    tol_unit = tol_and_unit[-1:].lower()
                    if tol_unit != length_unit:
                        raise ParsingError(
                            f"Tolerance unit != length unit in '{len_and_tol}'"
                        )
                    try:
                        length_tolerance = int(tol_and_unit[:-1])
                    except ValueError as exc:
                        raise ParsingError(
                            f"Tolerance not an int in '{len_and_unit}'"
                        ) from exc
                # Append to the group intervals.
                groups.append(
                    IntervalSpecs(
                        length_value=length_value,
                        length_unit=length_unit,
                        length_tolerance=length_tolerance,
                        speed=speed,
                        group_id=group_id,
                        original_text=tk_by_space,
                    )
                )
                group_id += 1
            # Append all the group intervals for as many reps.
            for _ in range(reps):
                intervals.extend(x for x in groups)

        return tuple(intervals)


class BaseParseIntervalsPlanException(Exception): ...


class ParsingError(BaseParseIntervalsPlanException): ...
