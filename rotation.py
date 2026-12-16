"""Verified positioning for continuous rotary stages. All angles are degrees."""
from dataclasses import dataclass
from math import isfinite, isclose
import time

from .base import MovementError


class BacklashRestoreError(MovementError):
    """The controller's original backlash setting could not be verified."""


@dataclass(frozen=True)
class RotationProfile:
    stage: str
    velocity: float
    acceleration: float
    approach: float
    tolerance: float
    timeout: float = 300.0
    settle: float = 0.6
    poll: float = 0.3

    def __post_init__(self):
        values = (self.velocity, self.acceleration, self.approach, self.tolerance,
                  self.timeout, self.poll, self.settle)
        if not self.stage or not all(isfinite(x) and x > 0 for x in values):
            raise ValueError("Expected a stage and positive finite rotation parameters")
        if not self.tolerance * 2 < self.approach < 180 or self.timeout <= self.settle:
            raise ValueError("Invalid rotation approach, tolerance or timeout")


def angle_error(actual, expected):
    return abs((actual - expected + 180) % 360 - 180)


def _position(status, idle=True):
    if (not status.get("connected") or not status.get("is_homed") or status.get("error")
            or status.get("forward_limit") or status.get("reverse_limit")):
        raise MovementError("Stage disconnected, unreferenced or reporting a fault")
    if status.get("is_homing") or (idle and status.get("is_moving", True)):
        raise MovementError("Stage already in motion")
    pos = float(status["position"])
    if not isfinite(pos):
        raise MovementError("Non-finite position")
    return pos


def _settled(motor, profile, deadline):
    since = None
    anchor = None
    while time.monotonic() < deadline:
        status = motor.get_status()
        value = _position(status, idle=False)
        if not status.get("enabled"):
            raise MovementError("Drive disabled during motion")
        now = time.monotonic()
        if status.get("is_moving", True):
            since = None
        elif since is None or angle_error(value, anchor) > profile.tolerance / 2:
            since, anchor = now, value
        elif now - since >= profile.settle:
            return value
        time.sleep(profile.poll)
    raise MovementError("Timed out waiting for a stable, idle position")


def move_rotation(motor, target, profile, *, relative=False, report=None):
    """Caller must hold exclusive write access through the whole operation.

    Use signed relative moves to control the approach independently of absolute
    direction selection. A relative request preserves the requested travel.
    A missed intermediate position never authorizes the final leg.
    """
    target = float(target)
    if not isfinite(target) or (relative and abs(target) > 360):
        raise ValueError("Invalid rotary target or relative travel")
    def emit(**event):
        if report is not None:
            report(event)

    before = _position(motor.get_status())
    goal = (before + target if relative else target) % 360
    emit(start=before, target=goal)
    info = motor.get_rotation_settings()
    emit(settings=info)
    if info["stage"].upper().replace("-", "") != profile.stage.upper().replace("-", ""):
        raise MovementError("Unexpected configured stage")
    if info["mode"] not in ("RotationalUnlimited", "RotationalRange", "LinearRange"):
        raise MovementError("Unknown rotation range")
    if info["direction"] not in ("Forwards", "Reverse", "Quickest"):
        raise MovementError("Unknown rotation direction")
    native = info["backlash"]
    if not isfinite(native) or native < 0:
        raise MovementError("Invalid backlash readback")
    fixed = info["mode"] == "LinearRange"
    if fixed and relative and not 0 <= before + target <= 360:
        raise MovementError("Relative move would cross a fixed rotation boundary")
    if relative and target == 0:
        return before
    if fixed:
        endpoint = before + target if relative else goal
        if not 0 <= before <= 360 or (endpoint <= before and endpoint < profile.approach):
            raise MovementError("Move crosses a fixed rotation boundary")
    if not motor.apply_motion_limits(profile.velocity, profile.acceleration):
        raise MovementError("Velocity or acceleration verification failed")
    emit(limits=motor.get_velocity_params())
    try:
        if native:
            motor.set_backlash(0.0)
        if motor.get_backlash() != 0:
            raise MovementError("Native backlash still enabled")
        if not motor.get_status().get("enabled"):
            motor.enable()
        start = _position(motor.get_status())
        if angle_error(start, before) > profile.tolerance:
            raise MovementError("Position changed during setup")
        distance = target if relative else goal - start
        if not relative and not fixed:
            distance = (distance + 180) % 360 - 180
        for attempt in range(2):
            if attempt:
                distance = goal - start if fixed else (goal - start + 180) % 360 - 180
            stage = attempt or distance <= 0
            legs = [distance - profile.approach, profile.approach] if stage else [distance]
            for index, delta in enumerate(legs):
                intermediate = index < len(legs) - 1
                expected = (goal - profile.approach) % 360 if intermediate else goal
                # A fixed-range configuration cannot safely stage across zero.
                if fixed and not 0 <= start + delta <= 360:
                    raise MovementError("Move crosses a fixed rotation boundary")
                status = motor.get_status()
                if not status.get("enabled") or angle_error(_position(status), start) > profile.tolerance:
                    raise MovementError("Drive disabled or position changed before motion")
                limits = motor.get_velocity_params()
                if (motor.get_backlash() != 0 or
                    not isclose(limits["max_velocity"], profile.velocity, rel_tol=0.01) or
                    not isclose(limits["acceleration"], profile.acceleration, rel_tol=0.01)):
                    raise MovementError("Motion settings changed before motion")
                emit(attempt=attempt + 1, delta=delta, expected=expected)
                deadline = time.monotonic() + profile.timeout
                if delta and not motor.move_relative(delta, wait=True, timeout=profile.timeout):
                    raise MovementError("Controller rejected motion")
                start = _settled(motor, profile, deadline)
                emit(readback=start)
                error = angle_error(start, expected)
                if intermediate and error > profile.tolerance / 2:
                    raise MovementError("Failed to reach approach position")
            if error <= profile.tolerance:
                break
        else:
            raise MovementError("Final position outside tolerance after retry")
    finally:
        if native:
            try:
                motor.set_backlash(native)
                restored = motor.get_backlash()
                if not isclose(restored, native, abs_tol=1e-6):
                    raise ValueError(f"Expected {native}, read {restored}")
            except Exception as exc:
                raise BacklashRestoreError(
                    f"Cannot verify restoration of native backlash to {native}: {exc}"
                ) from exc
    final = motor.get_status()
    position = _position(final)
    if not final.get("enabled") or angle_error(position, goal) > profile.tolerance:
        raise MovementError("Final state changed during settings restoration")
    return position
