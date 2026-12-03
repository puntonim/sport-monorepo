"""
Usage:
    >>> parse_intervals_plan("2x 120s@FAST 60s+-10s@SLOW 60s@FAST 60s@SLOW; 1x 1000m@MEDIUM")
    IntervalSpecs(speed='FAST', length_value=120, length_unit='s', length_tolerance=0)
    IntervalSpecs(speed='SLOW', length_value=60, length_unit='s', length_tolerance=10)
    IntervalSpecs(speed='FAST', length_value=60, length_unit='s', length_tolerance=0)
    IntervalSpecs(speed='SLOW', length_value=60, length_unit='s', length_tolerance=0)
    IntervalSpecs(speed='FAST', length_value=120, length_unit='s', length_tolerance=0)
    IntervalSpecs(speed='SLOW', length_value=60, length_unit='s', length_tolerance=10)
    IntervalSpecs(speed='FAST', length_value=60, length_unit='s', length_tolerance=0)
    IntervalSpecs(speed='SLOW', length_value=60, length_unit='s', length_tolerance=0)
    IntervalSpecs(speed='MEDIUM', length_value=1000, length_unit='m', length_tolerance=0)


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

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal, Sequence


class SPEED_ENUM(StrEnum):
    FAST = "FAST"
    MEDIUM = "MEDIUM"  # Rare, when it's not fast, but almost.
    SLOW = "SLOW"  # Recovery interval, running slow.
    REST = "REST"  # Still (fermo).


@dataclass
class IntervalSpecs:
    speed: SPEED_ENUM | str
    length_value: int
    length_unit: Literal["s"] | Literal["m"]
    # Eg. 60 for "+-60s" and 100 for "+-100m".
    # It's supposed to have the same unit as length_unit.
    length_tolerance: int = 0
    # Eg. "60s+-30s@REST".
    orig_str: str = None

    def __str__(self) -> str:
        return self.orig_str or self.__repr__()

    def __post_init__(self):
        self.validate_speed()
        self.validate_length_value()
        self.validate_length_unit()
        self.validate_length_tolerance()

    def validate_speed(self):
        if self.speed not in SPEED_ENUM:
            raise ValueError(f"Speed unknown: '{self.speed}'")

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


def parse_intervals_plan(text: str) -> list[IntervalSpecs]:
    """
    See docstring at the top of this file.
    """
    intervals: list[IntervalSpecs] = []

    ## Extract groups splitting by ";".
    # Eg. "3x 60s@FAST 60s+-30s@SLOW; 2x 1000m@FAST 60s@REST"
    groups = [x.strip() for x in text.split(";")]
    for i, group in enumerate(groups):
        ## Extract reps splitting by "x".
        # Eg. " 3x 60s@FAST 60s+-30s@SLOW"
        reps_tokens = [x.strip() for x in group.split("x")]
        if len(reps_tokens) != 2:
            raise ParsingError(
                f"Group '{group}' not in the right format like '3x 60s@FAST 60s+-30s@SLOW': splitting by 'x' resulted in {len(reps_tokens)} tokens, but expecting 2"
            )
        try:
            reps = int(reps_tokens[0])
        except ValueError as exc:
            raise ParsingError(
                f"Reps is not int: '{reps_tokens[0]}' in '{group}'"
            ) from exc

        ## Parse the remainder.
        # Eg. "60s@MEDIUM 400m@FAST 60s+-30s@SLOW".
        len_at_speed_tokens = [x.strip() for x in reps_tokens[1].split(" ")]
        group_intervals: list[IntervalSpecs] = []
        for len_at_speed_token in len_at_speed_tokens:
            ## Extract length and speed.
            # Eg. "60s+-30s@SLOW".
            len_and_speed_tokens = [x.strip() for x in len_at_speed_token.split("@")]
            if len(len_and_speed_tokens) != 2:
                raise ParsingError(
                    f"'{len_and_speed_tokens}' is not in the right format like '60s+-30s@SLOW': splitting by '@' resulted in {len(len_and_speed_tokens)} tokens, but expecting 2"
                )
            len_and_tol, speed = len_and_speed_tokens
            if speed not in SPEED_ENUM:
                raise ParsingError(f"Unknown speed: '{speed}'")
            ## Extract length, tolerance, length unit.
            # Eg. "60s+-30s".
            len_and_tol_tokens = [x.strip() for x in len_and_tol.split("+-")]
            if len(len_and_tol_tokens) > 2:
                raise ParsingError(
                    f"'{len_and_tol}' is not in the right format like '60s+-30s' or '400m': splitting by '+-' resulted in {len(len_and_tol_tokens)} tokens, but expecting 1 or 2"
                )
            len_and_unit = len_and_tol_tokens[0]
            try:
                tol_and_unit = len_and_tol_tokens[1]
            except IndexError:
                tol_and_unit = None
            length_unit = len_and_unit[-1:].lower()
            if length_unit not in ("s", "m"):
                raise ParsingError(f"Length unit unknown in '{len_and_unit}'")
            try:
                length_value = int(len_and_unit[:-1])
            except ValueError as exc:
                raise ParsingError(f"Length not an int in '{len_and_unit}'") from exc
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
            group_intervals.append(
                IntervalSpecs(
                    speed=speed,
                    length_value=length_value,
                    length_unit=length_unit,
                    length_tolerance=length_tolerance,
                    orig_str=len_at_speed_token,
                )
            )
        # Append all the group intervals for as many reps.
        for _ in range(reps):
            intervals.extend(x for x in group_intervals)

    return intervals


class BaseParseIntervalsPlanException(Exception): ...


class ParsingError(BaseParseIntervalsPlanException): ...
