# Spec Delta

## ADDED Requirements

### Requirement: A page answers while a command runs
A command that a page's operation runs SHALL hold up nothing but that operation: the web interface SHALL answer every other call meanwhile, and calls for the same operation SHALL share one run of its command.

#### Scenario: A command that hangs
- **WHEN** the command behind the slots' page hangs, two pages ask for it and another page asks for its own state
- **THEN** the other page is answered, and the command runs once

### Requirement: A page whose state cannot be read
A page SHALL be drawn before its state is known. While it has not read any state yet and a reading fails, it SHALL say that the state cannot be read, and why, and SHALL keep trying; a state read before SHALL stay on the page.

#### Scenario: A first reading that fails
- **WHEN** a page is opened whose first readings of its state fail, and a later one succeeds
- **THEN** the page says that its state cannot be read, and then shows the state

## MODIFIED Requirements

### Requirement: A reboot followed
A page that reboots the router SHALL wait for it to go down and come back, at its address or, after an upgrade without the settings, at the image's own, and SHALL then load again. The router is back once it no longer knows the page's session; an answer that fails or is late says nothing of it. An upgrade that ended, or a router that answers on for three minutes after a switch, did not reboot: the page SHALL say so, and show what its tool said.

#### Scenario: A reboot that does not come
- **WHEN** an upgrade started from the page ends before the reboot
- **THEN** the page says that the router did not reboot, and shows the upgrade's messages

#### Scenario: A router busy, then back
- **WHEN** answers fail while the router works on what will reboot it, and it then no longer knows the page's session
- **THEN** the page goes on waiting for the reboot, and then loads again
