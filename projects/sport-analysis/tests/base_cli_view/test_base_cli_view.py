import click
import pytest
from garmin_connect_client.garmin_connect_token_managers import (
    FakeTestGarminConnectTokenManager,
    FileGarminConnectTokenManager,
)
from strava_client.strava_token_managers import (
    AwsParameterStoreStravaTokenManager,
    FakeTestStravaTokenManager,
)

from sport_analysis.base_cli_view import (
    ActivityId,
    ActivityIdParamType,
    ValidationError,
)
from sport_analysis.conf import settings
from sport_analysis.conf.settings_module import ROOT_DIR
from tests.conftest import is_vcr_enabled, is_vcr_record_mode


class TestActivityId:
    def test_no_args(self):
        with pytest.raises(ValueError):
            ActivityId()

    def test_strava_happy_flow(self):
        a = ActivityId(strava_id=18988079605)
        assert a.strava_id == 18988079605
        assert not a.garmin_id
        assert not a.latest_id
        assert not a.latest_activity_type

    def test_strava_id_small_int(self):
        with pytest.raises(ValueError):
            ActivityId(strava_id=1898)
        with pytest.raises(ValueError):
            ActivityId(strava_id=0)
        with pytest.raises(ValueError):
            ActivityId(strava_id=-18988079605)

    def test_strava_id_string(self):
        with pytest.raises(ValueError):
            ActivityId(strava_id="18988079605")

    def test_strava_extra_arg(self):
        for k, v in dict(
            # strava_id=18988079605,
            garmin_id=23309590263,
            latest_id=-1,
        ).items():
            with pytest.raises(ValueError):
                ActivityId(strava_id=18988079605, **{k: v})

    def test_garmin_happy_flow(self):
        a = ActivityId(garmin_id=23309590263)
        assert not a.strava_id
        assert a.garmin_id == 23309590263
        assert not a.latest_id
        assert not a.latest_activity_type

    def test_garmin_id_small_int(self):
        with pytest.raises(ValueError):
            ActivityId(garmin_id=233)
        with pytest.raises(ValueError):
            ActivityId(garmin_id=0)
        with pytest.raises(ValueError):
            ActivityId(garmin_id=-23309590263)

    def test_garmin_id_string(self):
        with pytest.raises(ValueError):
            ActivityId(garmin_id="23309590263")

    def test_garmin_extra_arg(self):
        for k, v in dict(
            strava_id=18988079605,
            # garmin_id=23309590263,
            latest_id=-1,
        ).items():
            with pytest.raises(ValueError):
                ActivityId(garmin_id=18988079605, **{k: v})

    def test_latest_happy_flow(self):
        a = ActivityId(latest_id=-3)
        assert not a.strava_id
        assert not a.garmin_id
        assert a.latest_id == -3
        assert not a.latest_activity_type

    def test_latest_0(self):
        a = ActivityId(latest_id=0)
        assert not a.strava_id
        assert not a.garmin_id
        assert a.latest_id == 0
        assert not a.latest_activity_type

    def test_latest_id_positive(self):
        with pytest.raises(ValueError):
            ActivityId(latest_id=1)
        with pytest.raises(ValueError):
            ActivityId(latest_id=2342342)

    def test_latest_id_string(self):
        with pytest.raises(ValueError):
            ActivityId(latest_id="-1")

    def test_latest_extra_arg(self):
        for k, v in dict(
            strava_id=18988079605,
            garmin_id=23309590263,
            # latest_id=-1,
        ).items():
            with pytest.raises(ValueError):
                ActivityId(latest_id=-3, **{k: v})

    def test_latest_run_happy_flow(self):
        a = ActivityId(latest_id=-3, latest_activity_type="RUN")
        assert not a.strava_id
        assert not a.garmin_id
        assert a.latest_id == -3
        assert a.latest_activity_type == "RUN"

    def test_latest_run_0(self):
        a = ActivityId(latest_id=0, latest_activity_type="RUN")
        assert not a.strava_id
        assert not a.garmin_id
        assert a.latest_id == 0
        assert a.latest_activity_type == "RUN"

    def test_latest_run_id_positive(self):
        with pytest.raises(ValueError):
            ActivityId(latest_id=1, latest_activity_type="RUN")
        with pytest.raises(ValueError):
            ActivityId(latest_id=2342342, latest_activity_type="RUN")

    def test_latest_run_id_string(self):
        with pytest.raises(ValueError):
            ActivityId(latest_id="-1", latest_activity_type="RUN")

    def test_latest_ride_happy_flow(self):
        a = ActivityId(latest_id=-3, latest_activity_type="RIDE")
        assert not a.strava_id
        assert not a.garmin_id
        assert a.latest_id == -3
        assert a.latest_activity_type == "RIDE"

    def test_latest_activity_type_unknown(self):
        with pytest.raises(ValueError):
            ActivityId(latest_id=3, latest_activity_type="XXX")

    def test_latest_activity_type_run_not_allowed(self):
        with pytest.raises(ValueError):
            ActivityId(
                latest_id=-3,
                latest_activity_type="RUN",
                do_allow_latest_activity_type_run=False,
            )
        ActivityId(
            latest_id=-3,
            latest_activity_type="RUN",
            do_allow_latest_activity_type_ride=False,
        )

    def test_latest_activity_type_ride_not_allowed(self):
        with pytest.raises(ValueError):
            ActivityId(
                latest_id=-3,
                latest_activity_type="RIDE",
                do_allow_latest_activity_type_ride=False,
            )
        ActivityId(
            latest_id=-3,
            latest_activity_type="RIDE",
            do_allow_latest_activity_type_run=False,
        )


class TestActivityIdMakeFromString:
    def test_not_string(self):
        with pytest.raises(ValidationError):
            ActivityId.make_from_string(18988079605)

    def test_not_valid_format(self):
        with pytest.raises(ValidationError):
            ActivityId.make_from_string("xxx-18988079605")
        with pytest.raises(ValidationError):
            ActivityId.make_from_string("st-18988079605")
        with pytest.raises(ValidationError):
            ActivityId.make_from_string("stravaXXX-18988079605")
        with pytest.raises(ValidationError):
            ActivityId.make_from_string("s-18988079605X")
        with pytest.raises(ValidationError):
            ActivityId.make_from_string("LATESTXX")
        with pytest.raises(ValidationError):
            ActivityId.make_from_string("LATEST--")
        with pytest.raises(ValidationError):
            ActivityId.make_from_string("LATEST-RUNNN")
        with pytest.raises(ValidationError):
            ActivityId.make_from_string("LATEST RUN")

    def test_strava_happy_flow(self):
        text = "strava-18988079605"
        a = ActivityId.make_from_string(text)
        assert a.strava_id == 18988079605
        assert not a.garmin_id
        assert not a.latest_id
        assert not a.latest_activity_type
        assert a.original_text == text

    def test_strava_s(self):
        a = ActivityId.make_from_string("s-18988079605")
        assert a.strava_id == 18988079605
        assert not a.garmin_id
        assert not a.latest_id
        assert not a.latest_activity_type

    def test_strava_small_int(self):
        with pytest.raises(ValidationError):
            ActivityId.make_from_string("s-1898")

    def test_garmin_happy_flow(self):
        text = "garmin-23309590263"
        a = ActivityId.make_from_string(text)
        assert not a.strava_id
        assert a.garmin_id == 23309590263
        assert not a.latest_id
        assert not a.latest_activity_type
        assert a.original_text == text

    def test_garmin_g(self):
        a = ActivityId.make_from_string("g-23309590263")
        assert not a.strava_id
        assert a.garmin_id == 23309590263
        assert not a.latest_id
        assert not a.latest_activity_type

    def test_garmin_small_int(self):
        with pytest.raises(ValidationError):
            ActivityId.make_from_string("g-1898")

    def test_latest_happy_flow(self):
        text = "LATEST-3"
        a = ActivityId.make_from_string(text)
        assert not a.strava_id
        assert not a.garmin_id
        assert a.latest_id == -3
        assert not a.latest_activity_type
        assert a.original_text == text

    def test_latest_0(self):
        for a in (
            ActivityId.make_from_string("LATEST"),
            ActivityId.make_from_string("LATEST-0"),
        ):
            assert not a.strava_id
            assert not a.garmin_id
            assert a.latest_id == -0
            assert not a.latest_activity_type

    def test_latest_positive(self):
        with pytest.raises(ValidationError):
            ActivityId.make_from_string("LATEST+3")

    def test_latest_run_happy_flow(self):
        text = "LATEST-RUN-3"
        a = ActivityId.make_from_string(text)
        assert not a.strava_id
        assert not a.garmin_id
        assert a.latest_id == -3
        assert a.latest_activity_type == "RUN"
        assert a.original_text == text

    def test_latest_ride_happy_flow(self):
        text = "LATEST-RIDE-5"
        a = ActivityId.make_from_string(text)
        assert not a.strava_id
        assert not a.garmin_id
        assert a.latest_id == -5
        assert a.latest_activity_type == "RIDE"
        assert a.original_text == text

    def test_latest_run_0(self):
        for a in (
            ActivityId.make_from_string("LATEST-RUN"),
            ActivityId.make_from_string("LATEST-RUN-0"),
        ):
            assert not a.strava_id
            assert not a.garmin_id
            assert a.latest_id == 0
            assert a.latest_activity_type == "RUN"

    def test_latest_activity_type_unknown(self):
        with pytest.raises(ValidationError):
            ActivityId.make_from_string("LATEST-XXX-3")


class TestActivityIdParamType:
    # Note: only basic tests as all the tests above are enough.

    def test_happy_flow(self):
        a = ActivityIdParamType().convert("strava-18988079605")
        assert a.strava_id == 18988079605
        assert not a.garmin_id
        assert not a.latest_id
        assert not a.latest_activity_type
        a = ActivityIdParamType().convert("s-18988079605")
        assert a.strava_id == 18988079605
        assert not a.garmin_id
        assert not a.latest_id
        assert not a.latest_activity_type
        a = ActivityIdParamType().convert("LATEST-RUN-3")
        assert not a.strava_id
        assert not a.garmin_id
        assert a.latest_id == -3
        assert a.latest_activity_type == "RUN"

    def test_not_valid_format(self):
        with pytest.raises(click.exceptions.BadParameter):
            ActivityIdParamType().convert("s-189")
        with pytest.raises(click.exceptions.BadParameter):
            ActivityIdParamType().convert("XXX-18988079605")
        with pytest.raises(click.exceptions.BadParameter):
            ActivityIdParamType().convert(18988079605)
        with pytest.raises(click.exceptions.BadParameter):
            ActivityIdParamType().convert("LATEXXX")
        with pytest.raises(click.exceptions.BadParameter):
            ActivityIdParamType().convert("LATEST-XXX")


class TestActivityIdParamTypeGetStravaActivityId:
    def setup_method(self):
        self.garmin_token_mgr = (
            # Use the regular file token manager when recording vcr episodes.
            FileGarminConnectTokenManager(
                token_file_path=ROOT_DIR / "garmin-connect-token.json"
            )
            if is_vcr_record_mode() or not is_vcr_enabled()
            # And using a fake test token (expiration in 3999) when replaying episodes.
            else FakeTestGarminConnectTokenManager()
        )
        self.strava_token_mgr = (
            # Use AWS Param Store token manager when recording vcr episodes.
            AwsParameterStoreStravaTokenManager(
                settings.TOKEN_JSON_PARAMETER_STORE_KEY_PATH,
                settings.CLIENT_ID_PARAMETER_STORE_KEY_PATH,
                settings.CLIENT_SECRET_PARAMETER_STORE_KEY_PATH,
            )
            ## Note: in order to record part of the cassette I had to use these.
            ##  Probably because there is an issue with AWS Param STore client, but
            #   I have no time to investigate it now.
            # FileStravaTokenManager(
            #     client_id="XXX",
            #     client_secret="XXX",
            #     token_json_file_path=ROOT_DIR / "strava-token.json",
            # )
            if is_vcr_record_mode() or not is_vcr_enabled()
            # And using a fake test token (expiration in 3999) when replaying episodes.
            else FakeTestStravaTokenManager()
        )

    def test_happy_flow(self):
        strava_id = 18988079605
        a = ActivityId(strava_id=strava_id)
        data = a.get_strava_activity_id(
            strava_token_manager=self.strava_token_mgr,
            garmin_connect_token_manager=self.garmin_token_mgr,
        )
        assert data[0] == strava_id
        assert data[1].strava_activity_dict == {}
        assert data[1].strava_activity_id is None
        assert data[1].garmin_activity_dict == {}
        assert data[1].garmin_activity_id is None

    def test_garmin_id(self):
        # TODO: the VCR cassette was cloned, as I dont have a Strava paid subscription
        #  atm so I cannot record a proper cassette.
        strava_id = 14038286532
        garmin_id = 18689027868
        a = ActivityId(garmin_id=garmin_id)
        data = a.get_strava_activity_id(
            strava_token_manager=self.strava_token_mgr,
            garmin_connect_token_manager=self.garmin_token_mgr,
        )
        assert data[0] == strava_id
        assert data[1].strava_activity_dict
        assert data[1].strava_activity_id == strava_id
        assert data[1].garmin_activity_dict
        assert data[1].garmin_activity_id == garmin_id

    def test_latest(self):
        # TODO: the VCR cassette was cloned, as I dont have a Strava paid subscription
        #  atm so I cannot record a proper cassette.
        strava_id = 14038286532
        garmin_id = 18689027868
        a = ActivityId(latest_id=0)
        data = a.get_strava_activity_id(
            strava_token_manager=self.strava_token_mgr,
            garmin_connect_token_manager=self.garmin_token_mgr,
        )
        assert data[0] == strava_id
        assert data[1].strava_activity_dict
        assert data[1].strava_activity_id == strava_id
        assert data[1].garmin_activity_dict
        assert data[1].garmin_activity_id == garmin_id

    def test_latest_minus_448(self):
        # TODO: the VCR cassette was cloned, as I dont have a Strava paid subscription
        #  atm so I cannot record a proper cassette.
        strava_id = 14038286532
        garmin_id = 18689027868
        a = ActivityId(latest_id=-448)
        data = a.get_strava_activity_id(
            strava_token_manager=self.strava_token_mgr,
            garmin_connect_token_manager=self.garmin_token_mgr,
        )
        assert data[0] == strava_id
        assert data[1].strava_activity_dict
        assert data[1].strava_activity_id == strava_id
        assert data[1].garmin_activity_dict
        assert data[1].garmin_activity_id == garmin_id

    def test_latest_minus_59_type_ride(self):
        # TODO: the VCR cassette was cloned, as I dont have a Strava paid subscription
        #  atm so I cannot record a proper cassette.
        strava_id = 14038286532
        garmin_id = 18689027868
        a = ActivityId(
            latest_id=-59,
            latest_activity_type=ActivityId.LATEST_ACTIVITY_TYPE_ENUM.RIDE,
        )
        data = a.get_strava_activity_id(
            strava_token_manager=self.strava_token_mgr,
            garmin_connect_token_manager=self.garmin_token_mgr,
        )
        assert data[0] == strava_id
        assert data[1].strava_activity_dict
        assert data[1].strava_activity_id == strava_id
        assert data[1].garmin_activity_dict
        assert data[1].garmin_activity_id == garmin_id


class TestActivityIdParamTypeGetGarminActivityId:
    def setup_method(self):
        self.garmin_token_mgr = (
            # Use the regular file token manager when recording vcr episodes.
            FileGarminConnectTokenManager(
                token_file_path=ROOT_DIR / "garmin-connect-token.json"
            )
            if is_vcr_record_mode() or not is_vcr_enabled()
            # And using a fake test token (expiration in 3999) when replaying episodes.
            else FakeTestGarminConnectTokenManager()
        )
        self.strava_token_mgr = (
            # Use AWS Param Store token manager when recording vcr episodes.
            AwsParameterStoreStravaTokenManager(
                settings.TOKEN_JSON_PARAMETER_STORE_KEY_PATH,
                settings.CLIENT_ID_PARAMETER_STORE_KEY_PATH,
                settings.CLIENT_SECRET_PARAMETER_STORE_KEY_PATH,
            )
            ## Note: in order to record part of the cassette I had to use these.
            ##  Probably because there is an issue with AWS Param STore client, but
            #   I have no time to investigate it now.
            # FileStravaTokenManager(
            #     client_id="XXX",
            #     client_secret="XXX",
            #     token_json_file_path=ROOT_DIR / "strava-token.json",
            # )
            if is_vcr_record_mode() or not is_vcr_enabled()
            # And using a fake test token (expiration in 3999) when replaying episodes.
            else FakeTestStravaTokenManager()
        )

    def test_happy_flow(self):
        garmin_id = 18689027868
        a = ActivityId(garmin_id=garmin_id)
        data = a.get_garmin_activity_id(
            strava_token_manager=self.strava_token_mgr,
            garmin_connect_token_manager=self.garmin_token_mgr,
        )
        assert data[0] == garmin_id
        assert data[1].garmin_activity_dict == {}
        assert data[1].garmin_activity_id is None
        assert data[1].strava_activity_dict == {}
        assert data[1].strava_activity_id is None

    def test_strava_id(self):
        # TODO: the VCR cassette was cloned, as I dont have a Strava paid subscription
        #  atm so I cannot record a proper cassette.
        strava_id = 14038286532
        garmin_id = 18689027868
        a = ActivityId(strava_id=strava_id)
        data = a.get_garmin_activity_id(
            strava_token_manager=self.strava_token_mgr,
            garmin_connect_token_manager=self.garmin_token_mgr,
        )
        assert data[0] == garmin_id
        assert data[1].strava_activity_dict
        assert data[1].strava_activity_id == strava_id
        assert data[1].garmin_activity_dict
        assert data[1].garmin_activity_id == garmin_id

    def test_latest(self):
        garmin_id = 25289306569
        a = ActivityId(latest_id=0)
        data = a.get_garmin_activity_id(
            strava_token_manager=self.strava_token_mgr,
            garmin_connect_token_manager=self.garmin_token_mgr,
        )
        assert data[0] == garmin_id
        assert data[1].strava_activity_dict == {}
        assert data[1].strava_activity_id is None
        assert data[1].garmin_activity_dict
        assert data[1].garmin_activity_id == garmin_id

    def test_latest_minus_5(self):
        garmin_id = 25199121912
        a = ActivityId(latest_id=-5)
        data = a.get_garmin_activity_id(
            strava_token_manager=self.strava_token_mgr,
            garmin_connect_token_manager=self.garmin_token_mgr,
        )
        assert data[0] == garmin_id
        assert data[1].strava_activity_dict == {}
        assert data[1].strava_activity_id is None
        assert data[1].garmin_activity_dict
        assert data[1].garmin_activity_id == garmin_id

    def test_latest_minus_10_run(self):
        garmin_id = 25008604401
        a = ActivityId(
            latest_id=-10,
            latest_activity_type=ActivityId.LATEST_ACTIVITY_TYPE_ENUM.RUN,
        )
        data = a.get_garmin_activity_id(
            strava_token_manager=self.strava_token_mgr,
            garmin_connect_token_manager=self.garmin_token_mgr,
        )
        assert data[0] == garmin_id
        assert data[1].strava_activity_dict == {}
        assert data[1].strava_activity_id is None
        assert data[1].garmin_activity_dict
        assert data[1].garmin_activity_id == garmin_id

    def test_latest_minus_25_ride(self):
        garmin_id = 20234653772
        a = ActivityId(
            latest_id=-25,
            latest_activity_type=ActivityId.LATEST_ACTIVITY_TYPE_ENUM.RIDE,
        )
        data = a.get_garmin_activity_id(
            strava_token_manager=self.strava_token_mgr,
            garmin_connect_token_manager=self.garmin_token_mgr,
        )
        assert data[0] == garmin_id
        assert data[1].strava_activity_dict == {}
        assert data[1].strava_activity_id is None
        assert data[1].garmin_activity_dict
        assert data[1].garmin_activity_id == garmin_id
