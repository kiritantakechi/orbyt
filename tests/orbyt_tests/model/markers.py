"""Pytest markers and registration plugin for the system tests.

``@spec`` names the scenario a test verifies; ``build_tree`` marks a
test that reads the OpenWrt build tree; ``proxy_backend`` declares which
proxy backends a test or module targets so the services layer skips it
under others. ``emulation`` and ``test_environment`` mark tests excluded
from ``just unit-test`` and run under ``just test``: ``emulation`` is
applied automatically to tests whose fixtures depend on prepared
emulator files, and ``test_environment`` marks modules that require
``orbyt-test-fhs``. ``tests/pytest.toml`` loads this module explicitly
for strict marker validation.
"""

# A runtime import: pluggy evaluates the annotations of hook
# implementations.
import pytest

# The fixture every fixture of a build's emulator files depends on
# (model.fixtures), which only scripts/test.sh provides.
EMULATION_FIXTURE = "emulation_dir"


def spec(capability: str, requirement: str, scenario: str) -> pytest.MarkDecorator:
    """Mark a test as the test of one spec scenario."""
    return pytest.mark.spec(capability, requirement, scenario)


def pytest_configure(config: pytest.Config) -> None:
    """Register the markers, as pytest's strict mode requires."""
    config.addinivalue_line(
        "markers",
        "spec(capability, requirement, scenario): the scenario this test verifies",
    )
    config.addinivalue_line(
        "markers",
        "build_tree: reads the OpenWrt build tree",
    )
    config.addinivalue_line(
        "markers",
        "proxy_backend(*names): runs only against the named proxy backends",
    )
    config.addinivalue_line(
        "markers",
        "emulation: reads a build's emulator files; applied from fixture closure",
    )
    config.addinivalue_line(
        "markers",
        "test_environment: requires orbyt-test-fhs tools and namespace root",
    )


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Mark ``emulation`` each test whose fixtures read a build's files.

    A fixture of the build's outputs, its manifest, its board or the
    sandbox around it depends on the emulator's files: the fixture
    closure tells, and no list of modules has to.
    """
    for item in items:
        if EMULATION_FIXTURE in getattr(item, "fixturenames", ()):
            item.add_marker(pytest.mark.emulation)
