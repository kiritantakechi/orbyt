# Spec Delta

## MODIFIED Requirements

### Requirement: Ordered patches, stop on failure
All modifications to upstream SHALL be stored as patch files in one directory per upstream repository, numbered contiguously from `0001` with no gaps and applied in file-name order. If any patch fails to apply cleanly, the build MUST abort and report that patch's file name. The resulting commit SHALL depend solely on `upstream.lock` and the patch files, independent of user or system git configuration.

#### Scenario: Patch conflict
- **WHEN** after an upstream update, a patch no longer applies cleanly
- **THEN** the build aborts and names the conflicting patch file, without generating configuration or producing anything

#### Scenario: All patches apply
- **WHEN** all patches apply cleanly
- **THEN** the resulting source tree depends only on `upstream.lock` and the patch files themselves, not on when the patches were applied

#### Scenario: A git configuration of the user's own
- **WHEN** the patches are applied by a user whose git configuration fixes whitespace on apply and signs every commit
- **THEN** the patched commit is the one a user without that configuration gets

#### Scenario: Contiguous patch numbering
- **WHEN** the patch series of each upstream repository is listed
- **THEN** its files are numbered contiguously from `0001` with no gaps
