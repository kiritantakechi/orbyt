# Spec Delta

## MODIFIED Requirements

### Requirement: Each LAN device's forwarded traffic counted
The router SHALL count, for each device of the LAN's subnets, the bytes it sends and receives over the connections the router forwards itself, over IPv4 and IPv6, offloaded and translated ones among them, with the transparent proxy running or not. A connection SHALL be counted once, for the LAN device at its end, however many there are at the time.

#### Scenario: A download over IPv4
- **WHEN** a LAN device downloads a file of known size from the internet over IPv4 and the counts are read
- **THEN** the device's received bytes have grown by the file's size and by no more than its packets' headers add

#### Scenario: A download over IPv6
- **WHEN** a LAN device downloads a file of known size from the internet over IPv6 and the counts are read
- **THEN** the device's received bytes over IPv6 have grown by the file's size and by no more than its packets' headers add

#### Scenario: An upload
- **WHEN** a LAN device uploads data of known size to the internet and the counts are read
- **THEN** the device's sent bytes have grown by that size and by no more than its packets' headers add

#### Scenario: Many connections at once
- **WHEN** a LAN device opens hundreds of connections to the internet at once, over IPv4 and IPv6, sends data of known size over each, and the counts are read
- **THEN** the device's sent bytes over each family have grown by the size of all of its connections' packets
