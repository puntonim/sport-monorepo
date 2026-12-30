import pytest

from sport_analysis.plot.plot_run_api.plot_interval_run_api.ints_plan import (
    SPEED_ENUM,
    ChartConfigForGroup,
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
            "3x 60s@FAST|PACE+TIME|HR_MAM 60s+-30s@SLOW|PACE+PACE_DROP|HR_DROP; 2x 1000m+-10m@MEDIUM|PACE|HR_MAM 60s@REST|TIME; 1x 400m@SLOW 200m@MEDIUM 100m+-10m@FAST"
        )

        # Checks on `charts_config_for_groups`.
        config: tuple[ChartConfigForGroup] = intervals_plan.charts_config_for_groups
        assert config[0] == ChartConfigForGroup(
            group_id=0,
            speed_bars_primary_unit="PACE",
            speed_bars_secondary_unit="TIME",
            hr_bars_unit="HR_MAM",
        )
        assert config[1] == ChartConfigForGroup(
            group_id=1,
            speed_bars_primary_unit="PACE",
            speed_bars_secondary_unit="PACE_DROP",
            hr_bars_unit="HR_DROP",
        )
        assert config[2] == ChartConfigForGroup(
            group_id=2,
            speed_bars_primary_unit="PACE",
            speed_bars_secondary_unit=None,
            hr_bars_unit="HR_MAM",
        )
        assert config[3] == ChartConfigForGroup(
            group_id=3,
            speed_bars_primary_unit="TIME",
            speed_bars_secondary_unit=ChartConfigForGroup.DEFAULT_SPEED_BARS_2_UNIT,
            hr_bars_unit=ChartConfigForGroup.DEFAULT_HR_BARS_UNIT,
        )
        for i in (4, 5, 6):
            assert config[i] == ChartConfigForGroup(
                group_id=i,
                speed_bars_primary_unit=ChartConfigForGroup.DEFAULT_SPEED_BARS_1_UNIT,
                speed_bars_secondary_unit=ChartConfigForGroup.DEFAULT_SPEED_BARS_2_UNIT,
                hr_bars_unit=ChartConfigForGroup.DEFAULT_HR_BARS_UNIT,
            )

        # Checks on `interval_specs_sequence`.
        ints: tuple[IntervalSpecs] = intervals_plan.interval_specs_sequence
        assert len(ints) == 13
        for i in [0, 2, 4]:
            assert ints[i] == IntervalSpecs(
                length_value=60,
                length_unit="s",
                length_tolerance=0,
                speed="FAST",
                group_id=0,
                original_text="60s@FAST|PACE+TIME|HR_MAM",
            )
        for i in [1, 3, 5]:
            assert ints[i] == IntervalSpecs(
                length_value=60,
                length_unit="s",
                length_tolerance=30,
                speed="SLOW",
                group_id=1,
                original_text="60s+-30s@SLOW|PACE+PACE_DROP|HR_DROP",
            )
        for i in [6, 8]:
            assert ints[i] == IntervalSpecs(
                length_value=1000,
                length_unit="m",
                length_tolerance=10,
                speed="MEDIUM",
                group_id=2,
                original_text="1000m+-10m@MEDIUM|PACE|HR_MAM",
            )
        for i in [7, 9]:
            assert ints[i] == IntervalSpecs(
                length_value=60,
                length_unit="s",
                length_tolerance=0,
                speed="REST",
                group_id=3,
                original_text="60s@REST|TIME",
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
        intervals_plan = IntervalsPlan.make_from_string("1x 60s@FAST|TIME+PACE|HR_MAM")

        config: tuple[ChartConfigForGroup] = intervals_plan.charts_config_for_groups
        assert config[0] == ChartConfigForGroup(
            group_id=0,
            speed_bars_primary_unit="TIME",
            speed_bars_secondary_unit="PACE",
            hr_bars_unit="HR_MAM",
        )

        ints: tuple[IntervalSpecs] = intervals_plan.interval_specs_sequence
        assert len(ints) == 1
        assert ints[0] == IntervalSpecs(
            length_value=60,
            length_unit="s",
            length_tolerance=0,
            speed="FAST",
            group_id=0,
            original_text="60s@FAST|TIME+PACE|HR_MAM",
        )

    def test_config_default_units(self):
        intervals_plan = IntervalsPlan.make_from_string("1x 60s@FAST")
        config: tuple[ChartConfigForGroup] = intervals_plan.charts_config_for_groups
        assert config[0] == ChartConfigForGroup(
            group_id=0,
            speed_bars_primary_unit=ChartConfigForGroup.DEFAULT_SPEED_BARS_1_UNIT,
            speed_bars_secondary_unit=ChartConfigForGroup.DEFAULT_SPEED_BARS_2_UNIT,
            hr_bars_unit=ChartConfigForGroup.DEFAULT_HR_BARS_UNIT,
        )

    def test_config_speed_bars_all_valid_combos(self):
        for x in (
            "PACE",
            "TIME",
            "PACE+PACE",
            "PACE+TIME",
            "PACE+PACE_DROP",
            "TIME+PACE",
            "TIME+TIME",
            "TIME+PACE_DROP",
        ):
            intervals_plan = IntervalsPlan.make_from_string(f"1x 60s@FAST|{x}")
            config: tuple[ChartConfigForGroup] = intervals_plan.charts_config_for_groups
            s = x.split("+")
            x0 = s[0]
            x1 = ChartConfigForGroup.DEFAULT_SPEED_BARS_2_UNIT
            if len(s) > 1:
                x1 = s[1]
            assert config[0] == ChartConfigForGroup(
                group_id=0,
                speed_bars_primary_unit=x0,
                speed_bars_secondary_unit=x1,
                hr_bars_unit=ChartConfigForGroup.DEFAULT_HR_BARS_UNIT,
            )

    def test_config_speed_bars_invalid_primary_unit(self):
        with pytest.raises(ParsingError):
            IntervalsPlan.make_from_string(f"1x 60s@FAST|XXX")

    def test_config_speed_bars_invalid_secondary_unit(self):
        with pytest.raises(ParsingError):
            IntervalsPlan.make_from_string(f"1x 60s@FAST|PACE+XXX")

    def test_config_hr_bars_all_valid_units(self):
        for x in ("HR_MAM", "HR_DROP"):
            intervals_plan = IntervalsPlan.make_from_string(f"1x 60s@FAST|PACE|{x}")
            config: tuple[ChartConfigForGroup] = intervals_plan.charts_config_for_groups
            assert config[0] == ChartConfigForGroup(
                group_id=0,
                speed_bars_primary_unit="PACE",
                speed_bars_secondary_unit=ChartConfigForGroup.DEFAULT_SPEED_BARS_2_UNIT,
                hr_bars_unit=x,
            )

    def test_config_hr_bars_invalid_units(self):
        with pytest.raises(ParsingError):
            IntervalsPlan.make_from_string(f"1x 60s@FAST|PACE|XXX")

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
