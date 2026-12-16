"""
APT COM backend implementations for 32-bit Python fallback.

Wraps the existing apt_wrapper.py from the Python environment.
"""

from .motor import APTMotorAdapter
from .piezo import APTPiezoAdapter

__all__ = [
    "APTMotorAdapter",
    "APTPiezoAdapter",
]
