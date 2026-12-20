"""The system tests' markers and the pytest plugin that registers them.

``@spec`` names the scenario a test verifies; ``drill`` marks the
upgrade drill, which CI's upgrade-drill job runs (r4s-release-pipeline
D5); ``build_tree`` a test that reads the build tree, which runs where
the tree is (test-hygiene D8); ``proxy_backend`` a test of one backend
of the proxy alone, which the services layer skips under the other
(sing-box-backend D9). ``emulation`` and ``test_environment``
mark the tests that ``just unit-test`` leaves to ``just test``
(unit-tests-early D2): ``emulation`` every test whose fixtures read the
emulator's files of a build, which this plugin marks itself, and
``test_environment`` a module that needs orbyt-test-fhs. ``tests/
pytest.toml`` loads this module as a plugin, so that its strict mode
accepts them. See r4s-build-foundation D13.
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
        "drill: the upgrade drill, CI's upgrade-drill job (r4s-release-pipeline D5)",
    )
    config.addinivalue_line(
        "markers",
        "build_tree: reads the build tree, so runs where it is (test-hygiene D8)",
    )
    config.addinivalue_line(
        "markers",
        "proxy_backend(name): tests that backend of the proxy alone, so runs"
        " only against it (sing-box-backend D9)",
    )
    config.addinivalue_line(
        "markers",
        "emulation: reads a build's emulator files, so runs under just test"
        " (unit-tests-early D2); marked by its fixtures",
    )
    config.addinivalue_line(
        "markers",
        "test_environment: needs orbyt-test-fhs, its tools and a namespace's"
        " root, so runs under just test (unit-tests-early D2)",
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
