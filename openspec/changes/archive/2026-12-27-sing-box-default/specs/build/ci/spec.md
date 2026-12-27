# Spec Delta

## MODIFIED Requirements

### Requirement: System tests within job time limits
CI SHALL run every system test of a board exactly once per run, and the proxy's tests, those of the transparent proxy, its DNS, its engine, the tc hooks it shares and what other services have to do with it, once more against honk, where the others run against sing-box, split into jobs that each finish within their time limit on a usual runner with room for one at least 1.8 times slower.

#### Scenario: Every test in one job
- **WHEN** the paths of a board's system test jobs are taken together
- **THEN** each test module of the suite is selected by exactly one of them against sing-box, and by none twice against the same backend

#### Scenario: The proxy's tests against each backend
- **WHEN** the paths of the system test jobs that run against honk are taken together
- **THEN** they select the proxy's tests alone, and the job hands each suite's backend to its tests
