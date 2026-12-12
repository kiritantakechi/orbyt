# Spec Delta

## ADDED Requirements

### Requirement: Text I/O names its encoding
Every text file the tests' Python reads or writes, and every process whose input or output it handles as text, SHALL name its encoding. A test or harness module that relies on the default encoding SHALL fail its test, whatever the interpreter's UTF-8 mode; a dependency's own reliance on it SHALL not fail the tests.

#### Scenario: A test writes text without naming its encoding
- **WHEN** a unit test writes a text file without naming its encoding
- **THEN** the test fails, and its report names the default encoding's warning

## MODIFIED Requirements

### Requirement: Python on the free-threaded interpreter
The tests' Python SHALL run on free-threaded CPython 3.15, managed by uv, with its tools (ruff, ty, tach, pytest) pinned to exact versions and every other dependency locked at a release at least a week old. Once the tests' environment has imported its dependencies, the GIL SHALL still be disabled: a dependency that turns it back on fails the tests.

#### Scenario: A dependency turns the GIL back on
- **WHEN** the tests' Python imports every dependency the tests use
- **THEN** the interpreter is a free-threaded 3.15 build and reports the GIL disabled
