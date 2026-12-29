# quality/undefined-behavior Specification

## Purpose
Detect and eliminate C/C++ undefined behavior across shipped firmware packages so aggressive compiler optimizations cannot silently miscompile code, fixing defects at their source rather than masking them globally with permissive compiler flags.

## Requirements

### Requirement: UB-indicative warnings fixed or reviewed
Every compiler diagnostic emitted under a UB-indicative warning flag while building a shipped target package SHALL either be fixed via a source patch or carry an explicit false-positive justification in the reviewed-warnings register. The register MUST NOT retain stale entries matching zero warnings in the current build.

#### Scenario: Unreviewed warning
- **WHEN** a shipped package emits a UB-indicative compiler warning absent from the review register
- **THEN** the warning audit fails and reports the package name, warning flag, and source file/line

#### Scenario: Stale review
- **WHEN** an entry in the warning review register matches no diagnostic produced by the build
- **THEN** the warning audit fails and identifies the stale register entry

#### Scenario: Package packed again without a compile
- **WHEN** an incremental build repackages a target without recompiling its C/C++ sources (for example, after `.apk` removal or packaging rule updates)
- **THEN** diagnostics recorded during that package's most recent compilation are still evaluated by the audit

### Requirement: The UB-indicative options
The UB-indicative warning set SHALL consist strictly of: `-Waggressive-loop-optimizations`, `-Warray-bounds`, `-Wstringop-overflow`, `-Wstringop-overread`, `-Wuse-after-free`, `-Wdangling-pointer`, `-Wfree-nonheap-object`, `-Wuninitialized`, `-Wmaybe-uninitialized`, `-Wshift-count-overflow`, `-Wshift-count-negative`, `-Wshift-negative-value`, `-Wstrict-aliasing`, and `-Waddress-of-packed-member`.

#### Scenario: A warning of another option
- **WHEN** a build log contains an unrelated compiler warning alongside a UB-indicative warning
- **THEN** only the UB-indicative warning is collected and checked against the review register

### Requirement: Undefined behavior traps under UBSan
Under the `ubsan` build profile, every target package—excluding core toolchain libraries and the Linux kernel—SHALL be compiled with UndefinedBehaviorSanitizer in trap mode while retaining debug symbols. Any UBSan trap during emulator system tests SHALL fail the active test (or, if triggered in fixture teardown outside a test body, the last test using that fixture), reporting the trapping binary and function even across router reboots, power cuts, or VM snapshot rollbacks.

#### Scenario: Trap during a system test
- **WHEN** a target process compiled under `ubsan` hits an undefined-behavior trap during a system test
- **THEN** that test fails and reports both the process name and the symbol/function where the trap occurred

#### Scenario: A trap before a reboot
- **WHEN** a `ubsan`-instrumented process traps during a system test that subsequently reboots the emulated router
- **THEN** the trap record survives the reboot and fails the test, naming the trapping process and function

### Requirement: No global masking of undefined behavior
Global compiler flags shared across target packages or injected into the kernel build MUST NOT include flags that paper over classes of undefined behavior instead of fixing them: `-fwrapv`, `-fno-strict-overflow`, `-fno-strict-aliasing`, `-fno-delete-null-pointer-checks`, or `-fno-aggressive-loop-optimizations`. Individual packages MAY retain such flags only when their own upstream build systems explicitly add them.

#### Scenario: Check the shared flags
- **WHEN** board-wide target package `CFLAGS`/`CXXFLAGS` and project-injected kernel flags are inspected
- **THEN** none of the prohibited UB-masking compiler flags is present
