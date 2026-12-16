"""Python interface to Thorlabs motion controllers."""

__version__ = "2.0.0rc1"

# Import registries
from .rotation import BacklashRestoreError, RotationProfile, move_rotation
from .controllers import CONTROLLERS, get_controller_type, get_controller_info
from .stages import STAGES, get_stage_info, get_compatible_stages

# Import device management
from .device_manager import (
    discover_devices,
    discover_devices_with_stages,
    create_controller,
    load_device_config,
    save_device_config,
    validate_stage_compatibility,
)

# Import base classes for type hints and subclassing
from .base import MotorController, InertialController, PiezoController

# GUI entry point
def launch_gui():
    """Launch the Thorlabs Motion Control GUI."""
    from .gui import main
    main()

__all__ = [
    # Version
    "__version__",
    "BacklashRestoreError", "RotationProfile", "move_rotation",
    # Registries
    "CONTROLLERS",
    "STAGES",
    "get_controller_type",
    "get_controller_info",
    "get_stage_info",
    "get_compatible_stages",
    # Device management
    "discover_devices",
    "discover_devices_with_stages",
    "create_controller",
    "load_device_config",
    "save_device_config",
    "validate_stage_compatibility",
    # Base classes
    "MotorController",
    "InertialController",
    "PiezoController",
    # GUI
    "launch_gui",
]
