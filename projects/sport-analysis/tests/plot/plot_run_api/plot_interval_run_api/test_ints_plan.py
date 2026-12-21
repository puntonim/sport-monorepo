import pytest

from sport_analysis.plot.plot_run_api.plot_interval_run_api.ints_plan import (
    SPEED_ENUM,
    IntervalSpecs,
    IntervalsPlan,
    ParsingError,
)


class TestIntervalSpecs:
    def test_happy_flow(self):
        int_specs = IntervalSpecs(200, "m", 50, SPEED_ENUM.FAST, 0)
        assert int_specs.length_value == 200
        assert int_specs.length_unit == "m"
        assert int_specs.length_tolerance == 50
        assert int_specs.speed == SPEED_ENUM.FAST
        assert int_specs.group_id == 0

    def test_speed_unknown(self):
        with pytest.raises(ValueError):
            IntervalSpecs(200, "m", 50, "VERYFAST", 0)

    def test_length_non_int(self):
        with pytest.raises(ValueError):
            IntervalSpecs("200x", "m", 50, "FAST", 0)

    def test_length_unit_unknown(self):
        with pytest.raises(ValueError):
            IntervalSpecs(200, "x", 50, "FAST", 0)

    def test_tolerance_non_int(self):
        with pytest.raises(ValueError):
            IntervalSpecs(200, "m", "50x", "FAST", 0)

    def test_group_id_non_int(self):
        with pytest.raises(ValueError):
            IntervalSpecs(200, "m", 50, "FAST", "a")

    def test_group_id_negative(self):
        with pytest.raises(ValueError):
            IntervalSpecs(200, "m", 50, "FAST", -5)


class TestIntervalPlan:
    def test_happy_flow(self):
        intervals_plan = IntervalsPlan.make_from_string(
            "3x 60s@FAST 60s+-30s@SLOW; 2x 1000m+-10m@MEDIUM 60s@REST; 1x 400m@SLOW 200m@MEDIUM 100m+-10m@FAST"
        )
        ints: tuple[IntervalSpecs] = intervals_plan.interval_specs_sequence
        assert len(ints) == 13
        for i in [0, 2, 4]:
            assert ints[i] == IntervalSpecs(
                length_value=60,
                length_unit="s",
                length_tolerance=0,
                speed="FAST",
                group_id=0,
                original_text="60s@FAST",
            )
        for i in [1, 3, 5]:
            assert ints[i] == IntervalSpecs(
                length_value=60,
                length_unit="s",
                length_tolerance=30,
                speed="SLOW",
                group_id=1,
                original_text="60s+-30s@SLOW",
            )
        for i in [6, 8]:
            assert ints[i] == IntervalSpecs(
                length_value=1000,
                length_unit="m",
                length_tolerance=10,
                speed="MEDIUM",
                group_id=2,
                original_text="1000m+-10m@MEDIUM",
            )
        for i in [7, 9]:
            assert ints[i] == IntervalSpecs(
                length_value=60,
                length_unit="s",
                length_tolerance=0,
                speed="REST",
                group_id=3,
                original_text="60s@REST",
            )
        assert ints[10] == IntervalSpecs(
            length_value=400,
            length_unit="m",
            length_tolerance=0,
            speed="SLOW",
            group_id=4,
            original_text="400m@SLOW",
        )
        assert ints[11] == IntervalSpecs(
            length_value=200,
            length_unit="m",
            length_tolerance=0,
            speed="MEDIUM",
            group_id=5,
            original_text="200m@MEDIUM",
        )
        assert ints[12] == IntervalSpecs(
            length_value=100,
            length_unit="m",
            length_tolerance=10,
            speed="FAST",
            group_id=6,
            original_text="100m+-10m@FAST",
        )

    def test_single_group(self):
        intervals_plan = IntervalsPlan.make_from_string("1x 60s@FAST")
        ints: tuple[IntervalSpecs] = intervals_plan.interval_specs_sequence
        assert len(ints) == 1
        assert ints[0] == IntervalSpecs(
            length_value=60,
            length_unit="s",
            length_tolerance=0,
            speed="FAST",
            group_id=0,
            original_text="60s@FAST",
        )

    def test_no_x(self):
        with pytest.raises(ParsingError):
            IntervalsPlan.make_from_string("1 60s@FAST")

    def test_two_x(self):
        with pytest.raises(ParsingError):
            IntervalsPlan.make_from_string("1xx 60s@FAST")

    def test_reps_non_int(self):
        with pytest.raises(ParsingError):
            IntervalsPlan.make_from_string("ax 60s@FAST")

    def test_no_at(self):
        with pytest.raises(ParsingError):
            IntervalsPlan.make_from_string("1x 60s|FAST")

    def test_two_at(self):
        with pytest.raises(ParsingError):
            IntervalsPlan.make_from_string("1x 6@0s@FAST")

    def test_speed_unknown(self):
        with pytest.raises(ParsingError):
            IntervalsPlan.make_from_string("1x 60s@VERYFAST")

    def test_two_plusminus(self):
        with pytest.raises(ParsingError):
            IntervalsPlan.make_from_string("1x 60s+-30s+-@FAST")

    def test_length_unit_unknown(self):
        with pytest.raises(ParsingError):
            IntervalsPlan.make_from_string("1x 60u@FAST")

    def test_length_non_int(self):
        with pytest.raises(ParsingError):
            IntervalsPlan.make_from_string("1x bm@FAST")

    def test_tolerance_unit_different_than_length_unit(self):
        with pytest.raises(ParsingError):
            IntervalsPlan.make_from_string("1x 60s+-100m@FAST")

    def test_tolerance_non_int(self):
        with pytest.raises(ParsingError):
            IntervalsPlan.make_from_string("1x 100m+-am@FAST")
