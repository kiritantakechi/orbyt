# Spec Delta

## MODIFIED Requirements

### Requirement: UB-indicative warnings fixed or reviewed
Every warning that the build of a package the image ships emits for one of the UB-indicative options SHALL either be fixed by a patch, or be reviewed in the register as not undefined behavior, with the reason. The register MUST NOT keep an entry that no warning of the build matches.

#### Scenario: Unreviewed warning
- **WHEN** a package the image ships emits a UB-indicative warning that the register does not review
- **THEN** the check fails, and names the package, the option and the source location of the warning

#### Scenario: Stale review
- **WHEN** an entry of the register matches no warning of the build
- **THEN** the check fails, and names the entry

#### Scenario: Package packed again without a compile
- **WHEN** an incremental build packs a package again without compiling it, as when its package is gone from the output directory or OpenWrt's packaging rules changed
- **THEN** the warnings of the package's last compile still count in the check

## ADDED Requirements

### Requirement: The UB-indicative options
The warnings that count as UB-indicative SHALL be those of these options, and of no other: `-Waggressive-loop-optimizations`, `-Warray-bounds`, `-Wstringop-overflow`, `-Wstringop-overread`, `-Wuse-after-free`, `-Wdangling-pointer`, `-Wfree-nonheap-object`, `-Wuninitialized`, `-Wmaybe-uninitialized`, `-Wshift-count-overflow`, `-Wshift-count-negative`, `-Wshift-negative-value`, `-Wstrict-aliasing` and `-Waddress-of-packed-member`.

#### Scenario: A warning of another option
- **WHEN** a build's log holds a warning of another option beside a UB-indicative one
- **THEN** the UB-indicative warning alone is collected for the check
