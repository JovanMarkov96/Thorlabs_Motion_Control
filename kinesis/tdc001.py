"""
TDC001 T-Cube DC Servo Controller - Kinesis Backend

Uses Thorlabs Kinesis .NET DLLs via pythonnet.
Legacy controller, similar to KDC101 but T-Cube form factor.
"""

from __future__ import annotations
from math import isclose, isfinite
import sys
import time
from pathlib import Path
from typing import Dict, Any, Optional

from ..base import MotorController, ControllerState, ConnectionError, MovementError

# Kinesis DLL path
KINESIS_PATH = Path(r"C:\Program Files\Thorlabs\Kinesis")

DEFAULT_MOVE_TIMEOUT_S = 300.0


class TDC001Controller(MotorController):
    """DC servo controller. Limits are optional and use the loaded stage units."""

    def __init__(self, serial_number: int, channel: int = 1,
                 max_velocity: Optional[float] = None,
                 acceleration: Optional[float] = None):
        super().__init__(serial_number, channel)
        self._device = None
        self._is_initialized = False
        self.max_velocity = max_velocity
        self.acceleration = acceleration

    def _load_assemblies(self) -> bool:
        """Load required Kinesis .NET assemblies."""
        if self._is_initialized:
            return True
        
        try:
            import clr
            sys.path.append(str(KINESIS_PATH))
            
            clr.AddReference("Thorlabs.MotionControl.DeviceManagerCLI")
            clr.AddReference("Thorlabs.MotionControl.GenericMotorCLI")
            clr.AddReference("Thorlabs.MotionControl.TCube.DCServoCLI")
            
            self._is_initialized = True
            return True
        
        except Exception as e:
            print(f"Failed to load Kinesis assemblies: {e}")
            return False
    
    def connect(self, enable: bool = True) -> bool:
        """
        Connect to the TDC001 controller.

        Args:
            enable: Energize the servo drive as part of connecting. True is
                the default and matches the previous behaviour. Pass False
                to skip enabling the drive and writing motion limits.
                This does not disable an already enabled drive.
        """
        if not self._load_assemblies():
            raise ConnectionError("Failed to load Kinesis assemblies")
        
        try:
            from Thorlabs.MotionControl.DeviceManagerCLI import DeviceManagerCLI
            from Thorlabs.MotionControl.TCube.DCServoCLI import TCubeDCServo
            
            self._set_state(ControllerState.CONNECTING)
            
            DeviceManagerCLI.BuildDeviceList()
            
            serial_str = str(self.serial_number)
            self._device = TCubeDCServo.CreateTCubeDCServo(serial_str)
            
            if self._device is None:
                raise ConnectionError(f"Device {serial_str} not found")
            
            self._device.Connect(serial_str)
            
            if not self._device.IsSettingsInitialized():
                self._device.WaitForSettingsInitialized(5000)
            
            self._device.StartPolling(250)
            time.sleep(0.5)

            if enable:
                self._device.EnableDevice()
                time.sleep(0.5)

            self._configuration = self._device.LoadMotorConfiguration(serial_str)
            if enable and (self.max_velocity is not None or self.acceleration is not None):
                if not self.apply_motion_limits():
                    raise ConnectionError("Controller refused requested motion limits")

            self._set_state(ControllerState.CONNECTED)
            return True
        
        except Exception as e:
            self.disconnect()
            self._set_state(ControllerState.ERROR)
            raise ConnectionError(f"Failed to connect to TDC001 {self.serial_number}: {e}")
    
    def disconnect(self) -> None:
        """Disconnect from the controller."""
        if self._device:
            try:
                self._device.StopPolling()
                self._device.Disconnect()
            except Exception:
                pass
            self._device = None
        
        self._set_state(ControllerState.DISCONNECTED)
    
    def identify(self) -> None:
        """Flash the front panel LED."""
        if self._device:
            self._device.IdentifyDevice()

    def enable(self) -> None:
        """
        Energize the servo drive. Required before any move if the device was
        connected with enable=False. Safe to call when already enabled.
        """
        if self._device:
            self._device.EnableDevice()
            time.sleep(0.5)
    
    def home(self, wait: bool = True, timeout: float = 60.0) -> bool:
        """Home the stage."""
        if not self._device:
            return False
        
        try:
            self._set_state(ControllerState.HOMING)
            
            self._device.Home(int(timeout * 1000) if wait else 0)
            
            if wait:
                start = time.time()
                while self._device.Status.IsHoming:
                    if time.time() - start > timeout:
                        raise MovementError("Homing timeout")
                    time.sleep(0.1)
            
            self._set_state(ControllerState.CONNECTED)
            return True
        
        except Exception as e:
            self._set_state(ControllerState.ERROR)
            raise MovementError(f"Homing failed: {e}")
    
    def move_absolute(
        self,
        position: float,
        wait: bool = True,
        timeout: float = DEFAULT_MOVE_TIMEOUT_S
    ) -> bool:
        """Move in stage units using the configured controller profile."""
        if not self._device:
            return False
        
        try:
            self._set_state(ControllerState.MOVING)
            
            from System import Decimal
            pos_decimal = Decimal(position)
            
            self._device.MoveTo(pos_decimal, int(timeout * 1000) if wait else 0)
            
            if wait:
                start = time.time()
                while self._device.Status.IsMoving:
                    if time.time() - start > timeout:
                        raise MovementError("Move timeout")
                    time.sleep(0.1)
            
            self._set_state(ControllerState.CONNECTED)
            return True
        
        except Exception as e:
            self._set_state(ControllerState.ERROR)
            raise MovementError(f"Move failed: {e}")
    
    def move_relative(
        self,
        distance: float,
        wait: bool = True,
        timeout: float = DEFAULT_MOVE_TIMEOUT_S
    ) -> bool:
        """Move by relative distance.  Same generous timeout as move_absolute."""
        if not self._device:
            return False
        
        try:
            self._set_state(ControllerState.MOVING)
            
            from Thorlabs.MotionControl.GenericMotorCLI import MotorDirection
            
            direction = MotorDirection.Forward if distance > 0 else MotorDirection.Backward
            
            from System import Decimal
            dist_decimal = Decimal(abs(distance))
            
            self._device.MoveRelative(direction, dist_decimal, int(timeout * 1000) if wait else 0)
            
            if wait:
                start = time.time()
                while self._device.Status.IsMoving:
                    if time.time() - start > timeout:
                        raise MovementError("Move timeout")
                    time.sleep(0.1)
            
            self._set_state(ControllerState.CONNECTED)
            return True
        
        except Exception as e:
            self._set_state(ControllerState.ERROR)
            raise MovementError(f"Relative move failed: {e}")
    
    def stop(self) -> None:
        """Stop movement immediately."""
        if self._device:
            self._device.Stop(0)
            self._set_state(ControllerState.CONNECTED)
    
    def get_position(self) -> float:
        """Get current position."""
        if not self._device or not self._device.IsConnected:
            raise ConnectionError("Disconnected motor")
        # .NET Decimal needs conversion via Decimal.ToDouble
        pos = self._device.Position
        from System import Decimal as NetDecimal
        return float(NetDecimal.ToDouble(pos))
    
    def get_status(self) -> Dict[str, Any]:
        """Get comprehensive status."""
        if not self._device:
            return {"connected": False}
        
        if not self._device.IsConnected:
            return {"connected": False}
        status = self._device.Status
        return {
            "connected": True,
            "position": self.get_position(),
            "velocity": getattr(status, "Velocity", 0.0),
            "is_moving": bool(status.IsMoving or status.IsInMotion or status.IsJogging),
            "is_homing": bool(status.IsHoming),
            "is_homed": bool(status.IsHomed),
            "enabled": bool(status.IsEnabled),
            "error": bool(status.IsError),
            "forward_limit": bool(status.IsAtForwardHWLimit),
            "reverse_limit": bool(status.IsAtBackwardHWLimit),
        }

    def get_rotation_settings(self):
        rotation = self._device.MotorDeviceSettings.Rotation
        return dict(stage=str(self._configuration.DeviceSettingsPartNumber or
                              self._configuration.DeviceSettingsName),
                    mode=str(rotation.RotationMode),
                    direction=str(rotation.RotationDirection),
                    backlash=self.get_backlash())

    def get_backlash(self):
        from System import Decimal
        self._device.RequestBacklash()
        time.sleep(0.25)
        return Decimal.ToDouble(self._device.GetBacklash())

    def set_backlash(self, distance):
        from System import Decimal
        if not isfinite(distance) or distance < 0:
            raise ValueError("Invalid backlash distance")
        self._device.SetBacklash(Decimal(float(distance)))

    def apply_motion_limits(self, velocity=None, acceleration=None) -> bool:
        """Write both fields together and check controller readback."""
        from System import Decimal
        params = self._device.GetVelocityParams()
        v = self.max_velocity if velocity is None else velocity
        a = self.acceleration if acceleration is None else acceleration
        for field, value in (("MaxVelocity", v), ("Acceleration", a)):
            if value is not None:
                if not isfinite(value) or value <= 0:
                    raise ValueError("Invalid motion limit")
                setattr(params, field, Decimal(float(value)))
        self._device.SetVelocityParams(params)
        self._device.RequestVelocityParams()
        time.sleep(0.25)
        got = self.get_velocity_params()
        return all(value is None or isclose(got[field], value, rel_tol=0.01)
                   for field, value in (("max_velocity", v), ("acceleration", a)))

    def set_velocity(self, velocity: float) -> bool:
        """Set maximum velocity."""
        if not self._device:
            return False
        
        try:
            vel_params = self._device.GetVelocityParams()
            from System import Decimal
            vel_params.MaxVelocity = Decimal(velocity)
            self._device.SetVelocityParams(vel_params)
            return True
        except Exception as e:
            print(f"Failed to set velocity: {e}")
            return False
    
    def set_acceleration(self, acceleration: float) -> bool:
        """Set acceleration."""
        if not self._device:
            return False
        
        try:
            vel_params = self._device.GetVelocityParams()
            from System import Decimal
            vel_params.Acceleration = Decimal(acceleration)
            self._device.SetVelocityParams(vel_params)
            return True
        except Exception as e:
            print(f"Failed to set acceleration: {e}")
            return False
    
    def get_velocity_params(self) -> Dict[str, float]:
        from System import Decimal
        params = self._device.GetVelocityParams()
        return {"max_velocity": Decimal.ToDouble(params.MaxVelocity),
                "acceleration": Decimal.ToDouble(params.Acceleration)}

    def is_homed(self) -> bool:
        """Check if device is homed."""
        if not self._device:
            return False
        return self._device.Status.IsHomed
    
    def get_stage_info(self) -> Optional[Dict[str, Any]]:
        """
        Get the selected stage profile. This does not identify the physical cabling.
        
        Returns:
            Dict with stage info or None:
                - part_number: Stage model (e.g., "PRM1Z8")
                - serial_number: Stage serial number
                - stage_id: Internal stage ID
        """
        if not self._device:
            return None
        
        return {"part_number": str(self._configuration.DeviceSettingsPartNumber or
                                   self._configuration.DeviceSettingsName),
                "serial_number": None,
                "stage_id": str(self._device.MotorDeviceSettings.StageID)}
