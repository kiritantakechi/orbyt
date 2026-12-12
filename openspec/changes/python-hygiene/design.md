# Design

## Context

- python-style D1 left grpcio in the lock, built from source for 3.15t, and kept it from loading by turning labgrid's pytest plugin off. The tests take `labgrid.Environment`, `Target`, `QEMUDriver`, `SSHDriver` and `labgrid.util.ssh.sshmanager`; importing all of them loads no `grpc` module (seen 2026-12-12).
- Python 3.15 runs in UTF-8 mode by default, so the default encoding is UTF-8 today; `PYTHONUTF8=0` makes it the locale's. The standard asks every text I/O to name its encoding (PS-OUT-01).
- ruff's rule for it, PLW1514, is a preview rule and resolves only calls on a `Path(...)` expression: it found 11 of the 263 calls.

## Goals / Non-Goals

**Goals:**
- No text I/O of the tests depends on the interpreter's encoding, and a new one that does fails at once.
- No dependency built from source that no test uses.

**Non-Goals:**
- tach: its wheel is `abi3`, which a free-threaded interpreter cannot load, so it still builds from source once per lock; it is the harness's layer check and stays.
- Dependencies' own default encodings: labgrid opens files and runs processes as text without one; their warnings are ignored.

## Decisions

### D1. grpcio left out of the lock

`[tool.uv] exclude-dependencies = ["grpcio", "grpcio-reflection"]`. labgrid still declares them; uv resolves without them, and the lock records the exclusion. labgrid's plugin, which would import grpc, is never loaded (D4); were it loaded, it would now fail at import rather than turn the GIL back on.

### D2. The encoding named, and the default made an error where it is ours

- Each call names `encoding="utf-8"`; `subprocess` calls take `encoding="utf-8"` in place of `text=True`, which it implies.
- `use_tests_venv` exports `PYTHONWARNDEFAULTENCODING=1`, so every Python the tests' environment runs warns where a default encoding is used (`EncodingWarning`).
- `pytest.toml` ignores `EncodingWarning`, then makes it an error for the modules the warning is attributed to when they are the tests' own: `conftest`, `orbyt_tests` and the suites' directories. The last matching filter wins, so a dependency's warning stays ignored.
- A runtime check rather than a lint: it sees every call a test makes, whatever the receiver's type, where PLW1514 sees 11 of 263.

### D3. Tools and the lock

- ruff 0.17.7 and ty 1.4.0 find nothing new in the tests (seen before the move). ty's `mismatched-enum-name` and `mismatched-namedtuple-name` join `mismatched-sentinel-name`.
- `exclude-newer = "7 days"` with `exclude-newer-package` naming exactly the `==` pins: a compromised release is usually pulled within hours, and a pin moved with `==` is a reviewed change already. The lock records the span (`P7D`), not a date, so `--locked` stays valid as days pass.

### D4. pytest

`strict = true` replaces `--strict-markers`, `--strict-config` and `xfail_strict`, and adds `strict_parametrization_ids`: every test collects with it.

`--disable-plugin-autoload` replaces `-p no:labgrid`: pytest loads the plugins the tests name and no installed package's by itself. That keeps labgrid's out, and tach's, which selects tests by a branch's changes, which no suite asks for, and runs git at every start. spec-coverage's collection passes it too, as it collects trees without the tests' configuration (the harness's scratch trees), where labgrid's plugin would load and fail on the missing grpc.

### D5. Constants and records

Module-level constant mappings become `frozendict`, constant sets `frozenset` and constant lists tuples: the free-threaded harness shares them between threads, and nothing writes them. They compare equal to the dicts and sets the router's answers parse into, and `json` writes them; none goes to YAML or to an `isinstance(…, dict)`. Signatures that take one read it as `Mapping`. The dataclasses without slots get them; the certificate wait's unit test then stands in for `Certs.router`, as it does for `Certs.http`, rather than cast a namespace to `Online`, which ty rejects once `Online` has slots (`disjoint-cast`).

## Risks / Trade-offs

- [A suite's new directory] The error filter names the suites' directories; a new one is added to it, or its encodings only warn. → spec-coverage's directory rules already make a new suite a reviewed change.
- [Values inside the frozen mappings] The lists inside them stay lists: the router's answers parse into lists, and a tuple would compare unequal.
