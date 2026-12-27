"""Root pytest configuration composing fixtures from the harness layers.

Each layer of ``orbyt_tests`` provides domain fixtures as a pytest
plugin, from build data up to the online router; this file composes
those plugins without defining fixtures of its own. Suite-specific
fixtures live in their suite directory's ``conftest.py``.
"""

pytest_plugins = (
    "orbyt_tests.model.fixtures",
    "orbyt_tests.sandbox.fixtures",
    "orbyt_tests.device.fixtures",
    "orbyt_tests.services.fixtures",
)
