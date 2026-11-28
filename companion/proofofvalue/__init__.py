"""Proof of value: score staff AI ideas, choose pilots, agree the stop-or-scale rule up front and judge the evidence.

The model module mirrors the browser app's model exactly; the other modules add jobs the app does not do.
"""

from . import model
from .model import APP, VERSION

__all__ = ['model', 'APP', 'VERSION']
