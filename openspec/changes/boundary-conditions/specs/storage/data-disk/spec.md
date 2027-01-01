# Spec Delta

## ADDED Requirements

### Requirement: An interrupted set-up is completed by adoption
Adopting a data disk SHALL create the subvolumes it lacks and leave the ones it has untouched, so that a disk whose initialization was cut short becomes a complete data disk without being formatted again.

#### Scenario: Set-up cut short by a power cut
- **WHEN** an administrator adopts a disk that carries the data disk's label and only the first of its subvolumes, with a file in it
- **THEN** the disk is mounted as the data disk with every subvolume, the file is kept, and snapshots can be taken

### Requirement: Disks with a medium on offer
`orbyt-data disks` and the Data disk page SHALL list USB block devices that hold a medium, and omit those without one, such as the empty slots of a card reader.

#### Scenario: A card reader without a card
- **WHEN** a USB SSD and a card reader with an empty slot are plugged in
- **THEN** the SSD alone is offered for initialization
