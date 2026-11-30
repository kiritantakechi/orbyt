# Spec Delta

## REMOVED Requirements

### Requirement: Every patch states its upstream status
**Reason**: It states several behaviors in one text, longer than strict validation takes (spec-strict D1). A modified requirement keeps every scenario it had, so the requirement is replaced whole.
**Migration**: "An upstream status in every patch" and "A write-up for every patch meant for upstream", below, hold its text and its scenarios between them.

## ADDED Requirements

### Requirement: An upstream status in every patch
Every patch file in the repository SHALL state its upstream status in an `Upstream-Status` trailer of its own, in OpenEmbedded's vocabulary:
- `Pending`: meant for upstream, not submitted;
- `Submitted [<where>]`: submitted, under review;
- `Backport [<source>]`: taken from upstream or another primary source;
- `Inappropriate [<reason>]`: project-specific.

This covers the series applied to the sources, the feed's own packages' patches, QEMU's, and those prepared for upstream but not carried.

#### Scenario: Patch without a status
- **WHEN** a patch file has no `Upstream-Status` trailer, or one outside the vocabulary
- **THEN** the check fails, and names the patch

### Requirement: A write-up for every patch meant for upstream
Every `Pending` or `Submitted` patch SHALL have a write-up in the patch documentation, and every write-up SHALL name a patch that exists.

#### Scenario: Patch meant for upstream without a write-up
- **WHEN** a `Pending` or `Submitted` patch has no write-up in the patch documentation
- **THEN** the check fails, and names the patch

#### Scenario: Write-up without a patch
- **WHEN** the patch documentation has a write-up for a patch that no file in the repository holds
- **THEN** the check fails, and names the write-up
