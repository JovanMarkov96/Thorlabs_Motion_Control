"""Offline rotation checks. No DLLs, hardware, or device discovery."""
from dataclasses import replace

import pytest

from ..base import MovementError
from ..rotation import BacklashRestoreError, RotationProfile, angle_error, move_rotation


PROFILE = RotationProfile("rotary", 3, 4, 1, 0.05, timeout=0.2, poll=0.001, settle=0.002)


class Stage:
    def __init__(self, pos=20.0):
        self.pos, self.native = pos, 0.5
        self.moves = []
        self.homed = True
        self.misses = []
        self.mode = "RotationalUnlimited"

    def get_status(self):
        return dict(position=self.pos, connected=True, is_homed=self.homed,
                    is_moving=False, enabled=True)

    def get_rotation_settings(self):
        return dict(stage="rotary", mode=self.mode, direction="Quickest", backlash=self.native)

    def get_backlash(self):
        return self.native

    def set_backlash(self, value):
        self.native = value

    def apply_motion_limits(self, velocity, acceleration):
        self.limits = dict(max_velocity=velocity, acceleration=acceleration)
        return True

    def get_velocity_params(self):
        return self.limits

    def move_relative(self, delta, wait, timeout):
        assert wait and self.native == 0
        self.moves.append(delta)
        self.pos = (self.pos + delta + (self.misses.pop(0) if self.misses else 0)) % 360
        return True


@pytest.mark.parametrize("target,legs", [(25, [5]), (10, [-11, 1]), (20, [-1, 1]),
                                          (0, [-21, 1]), (361, [-20, 1])])
def test_approach(target, legs):
    motor = Stage()
    assert move_rotation(motor, target, PROFILE) == target % 360
    assert motor.moves == legs
    assert motor.native == 0.5


def test_relative_and_wrapped_readback():
    motor = Stage(358)
    motor.misses = [-0.001]
    assert angle_error(move_rotation(motor, 2, PROFILE, relative=True), 0) < 0.002
    assert motor.moves == [2]


def test_staging_failure_blocks_second_leg():
    motor = Stage()
    motor.misses = [0.2]
    with pytest.raises(MovementError):
        move_rotation(motor, 10, PROFILE)
    assert motor.moves == [-11] and motor.native == 0.5


def test_retry_only_after_stopping():
    motor = Stage()
    motor.misses = [0.2]
    assert move_rotation(motor, 24, PROFILE) == pytest.approx(24)
    assert motor.moves == pytest.approx([4, -1.2, 1])


@pytest.mark.parametrize("fault", ["unhomed", "nan", "limits", "native", "stage", "boundary", "mode"])
def test_reject_before_movement(fault):
    motor = Stage()
    profile = PROFILE
    if fault == "unhomed":
        motor.homed = False
    if fault == "nan":
        motor.pos = float("nan")
    if fault == "limits":
        motor.apply_motion_limits = lambda *args: False
    if fault == "native":
        motor.set_backlash = lambda value: None
    if fault == "stage":
        profile = replace(profile, stage="other")
    if fault in ("boundary", "mode"):
        motor.mode = "LinearRange" if fault == "boundary" else "unknown"
    with pytest.raises(MovementError):
        move_rotation(motor, 0, profile)
    assert not motor.moves and motor.native == 0.5
    if fault == "boundary":
        assert not hasattr(motor, "limits")


def test_short_crossing_and_stationary_timeout():
    motor = Stage(359.5)
    assert move_rotation(motor, 0.5, PROFILE) == pytest.approx(0.5)
    assert motor.moves == [1]
    status = motor.get_status
    motor.get_status = lambda: dict(status(), is_moving=len(motor.moves) > 1)
    with pytest.raises(MovementError, match="Timed out"):
        move_rotation(motor, 12, replace(PROFILE, timeout=0.015))
    assert len(motor.moves) == 2


def test_drive_disabled_during_settle():
    motor = Stage()
    status = motor.get_status
    motor.get_status = lambda: dict(status(), enabled=not motor.moves)
    with pytest.raises(MovementError, match="disabled"):
        move_rotation(motor, 10, PROFILE)
    assert motor.moves == [-11] and motor.native == 0.5


def test_discovery_uses_configured_profile_without_enabling(monkeypatch):
    from ..device_manager import _get_stage_info_kinesis
    from ..kinesis import tdc001
    calls = []
    class FakeController:
        def __init__(self, serial):
            pass

        def connect(self, enable):
            calls.append(enable)

        def get_stage_info(self):
            return {"part_number": "rotary"}

        def disconnect(self):
            calls.append("closed")

    monkeypatch.setattr(tdc001, "TDC001Controller", FakeController)
    assert _get_stage_info_kinesis(83000000, "TDC001")["part_number"] == "rotary"
    assert calls == [False, "closed"]


@pytest.mark.parametrize("fault", ["rejected", "readback", "drift"])
def test_restoration_is_part_of_the_move(fault):
    motor = Stage()
    def set_backlash(value):
        if value and fault == "rejected":
            raise OSError("connection lost")
        if value and fault == "readback":
            return
        motor.native = value
        if value and fault == "drift":
            motor.pos += 0.2
    motor.set_backlash = set_backlash
    with pytest.raises(MovementError if fault == "drift" else BacklashRestoreError):
        move_rotation(motor, 25, PROFILE)
    assert motor.moves == [5]
