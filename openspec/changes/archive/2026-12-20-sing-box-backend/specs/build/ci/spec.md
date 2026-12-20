# Spec Delta

## MODIFIED Requirements

### Requirement: System tests within job time limits
CI SHALL run every system test of a board exactly once per run, and the proxy's tests, those of the transparent proxy, its DNS, its engine and its state on the data disk, once more against the backend the others do not run against, split into jobs that each finish within their time limit on a usual runner with room for one at least 1.8 times slower.

#### Scenario: Every test in one job
- **WHEN** the paths of a board's system test jobs are taken together
- **THEN** each test module of the suite is selected by exactly one of them against honk, and by none twice against the same backend

#### Scenario: The proxy's tests against each backend
- **WHEN** the paths of the system test jobs that run against sing-box are taken together
- **THEN** they select the proxy's test modules alone, and the job hands each suite's backend to its tests
