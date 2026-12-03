import pytest

from sport_analysis.plot.plot_run_api.plot_interval_run_api.ints_plan import (
    SPEED_ENUM,
    IntervalSpecs,
    ParsingError,
    parse_intervals_plan,
)


class TestIntervalSpecs:
    def test_happy_flow(self):
        int_specs = IntervalSpecs(SPEED_ENUM.FAST, 200, "m", 50)
        assert int_specs.speed == SPEED_ENUM.FAST
        assert int_specs.length_value == 200
        assert int_specs.length_unit == "m"
        assert int_specs.length_tolerance == 50

    def test_no_tolerance(self):
        int_specs = IntervalSpecs(SPEED_ENUM.FAST, 200, "m")
        assert int_specs.speed == SPEED_ENUM.FAST
        assert int_specs.length_value == 200
        assert int_specs.length_unit == "m"
        assert int_specs.length_tolerance == 0

    def test_speed_unknown(self):
        with pytest.raises(ValueError):
            IntervalSpecs("VERYFAST", 200, "m", 50)

    def test_length_non_int(self):
        with pytest.raises(ValueError):
            IntervalSpecs("FAST", "200x", "m", 50)

    def test_length_unit_unknown(self):
        with pytest.raises(ValueError):
            IntervalSpecs("FAST", 200, "x", 50)

    def test_tolerance_non_int(self):
        with pytest.raises(ValueError):
            IntervalSpecs("FAST", 200, "m", "50x")


class TestParseIntervalPlan:
    def test_happy_flow(self):
        intervals = parse_intervals_plan(
            "3x 60s@FAST 60s+-30s@SLOW; 2x 1000m+-10m@MEDIUM 60s@REST; 1x 400m@SLOW 200m@MEDIUM 100m+-10m@FAST"
        )
        assert len(intervals) == 13
        for i in [0, 2, 4]:
            assert intervals[i] == IntervalSpecs(
                speed="FAST",
                length_value=60,
                length_unit="s",
                length_tolerance=0,
                orig_str="60s@FAST",
            )
        for i in [1, 3, 5]:
            assert intervals[i] == IntervalSpecs(
                speed="SLOW",
                length_value=60,
                length_unit="s",
                length_tolerance=30,
                orig_str="60s+-30s@SLOW",
            )
        for i in [6, 8]:
            assert intervals[i] == IntervalSpecs(
                speed="MEDIUM",
                length_value=1000,
                length_unit="m",
                length_tolerance=10,
                orig_str="1000m+-10m@MEDIUM",
            )
        for i in [7, 9]:
            assert intervals[i] == IntervalSpecs(
                speed="REST",
                length_value=60,
                length_unit="s",
                length_tolerance=0,
                orig_str="60s@REST",
            )
        assert intervals[10] == IntervalSpecs(
            speed="SLOW",
            length_value=400,
            length_unit="m",
            length_tolerance=0,
            orig_str="400m@SLOW",
        )
        assert intervals[11] == IntervalSpecs(
            speed="MEDIUM",
            length_value=200,
            length_unit="m",
            length_tolerance=0,
            orig_str="200m@MEDIUM",
        )
        assert intervals[12] == IntervalSpecs(
            speed="FAST",
            length_value=100,
            length_unit="m",
            length_tolerance=10,
            orig_str="100m+-10m@FAST",
        )

    def test_single_group(self):
        intervals = parse_intervals_plan("1x 60s@FAST")
        assert len(intervals) == 1
        assert intervals[0] == IntervalSpecs(
            speed="FAST",
            length_value=60,
            length_unit="s",
            length_tolerance=0,
            orig_str="60s@FAST",
        )

    def test_no_x(self):
        with pytest.raises(ParsingError):
            parse_intervals_plan("1 60s@FAST")

    def test_two_x(self):
        with pytest.raises(ParsingError):
            parse_intervals_plan("1xx 60s@FAST")

    def test_reps_non_int(self):
        with pytest.raises(ParsingError):
            parse_intervals_plan("ax 60s@FAST")

    def test_no_at(self):
        with pytest.raises(ParsingError):
            parse_intervals_plan("1x 60s|FAST")

    def test_two_at(self):
        with pytest.raises(ParsingError):
            parse_intervals_plan("1x 6@0s@FAST")

    def test_speed_unknown(self):
        with pytest.raises(ParsingError):
            parse_intervals_plan("1x 60s@VERYFAST")

    def test_two_plusminus(self):
        with pytest.raises(ParsingError):
            parse_intervals_plan("1x 60s+-30s+-@FAST")

    def test_length_unit_unknown(self):
        with pytest.raises(ParsingError):
            parse_intervals_plan("1x 60u@FAST")

    def test_length_non_int(self):
        with pytest.raises(ParsingError):
            parse_intervals_plan("1x bm@FAST")

    def test_tolerance_unit_different_than_length_unit(self):
        with pytest.raises(ParsingError):
            parse_intervals_plan("1x 60s+-100m@FAST")

    def test_tolerance_non_int(self):
        with pytest.raises(ParsingError):
            parse_intervals_plan("1x 100m+-am@FAST")
