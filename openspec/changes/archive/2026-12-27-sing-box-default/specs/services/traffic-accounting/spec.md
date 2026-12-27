# Spec Delta

## REMOVED Requirements

### Requirement: What the proxy takes counted for no one
**Reason**: It holds for honk alone: sing-box takes a connection through the router's connection table, where the accounting counts it for its device (sing-box-default D4).
**Migration**: "What the proxy takes counted for no other device", below, says what each backend's connections count for.

## ADDED Requirements

### Requirement: What the proxy takes counted for no other device
A connection sing-box takes SHALL be counted once, for the LAN device at its end. One honk takes is not counted, which makes a device's counts a lower bound of its traffic while honk runs: a mitigation, until the router counts at the LAN's edge, ahead of the proxy, in a change of its own. With either, its bytes SHALL NOT be counted as another device's or as the router's own: the LAN's subnets alone SHALL be counted as devices.

#### Scenario: A download through sing-box
- **WHEN** a LAN device downloads a file of known size through a connection sing-box takes, and the counts are read
- **THEN** the device's received bytes have grown by the file's size and by no more than its packets' headers add, no other entry has grown by it, and the subnets counted are the LAN's alone

#### Scenario: A download through honk
- **WHEN** a LAN device downloads a file of known size through a connection honk takes, and the counts are read once the accounting has refreshed them
- **THEN** no entry has grown by the file's size, the device's own among them, and the subnets counted are the LAN's alone
