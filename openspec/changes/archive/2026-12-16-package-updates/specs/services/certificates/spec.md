# Spec Delta

## ADDED Requirements

### Requirement: Keys on ECDSA P-384
The router's certificates and its ACME account SHALL use ECDSA keys on the P-384 curve: the configuration's certificate names that key type, and a certificate that names none gets it by default. A key made on P-256 before SHALL be replaced by a P-384 key at its certificate's next renewal.

#### Scenario: The keys of an issued certificate
- **WHEN** the certificate has been issued
- **THEN** its private key and the ACME account's key are ECDSA keys on P-384
