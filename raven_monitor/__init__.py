"""Raven Monitor — real-time PC hardware monitor."""

__version__ = "2.1.0"
__author__ = "John (raven93939)"

from .collector import Collector, Sample, SystemInfo

__all__ = ["Collector", "Sample", "SystemInfo", "__version__"]
