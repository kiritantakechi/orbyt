# Spec Delta

## MODIFIED Requirements

### Requirement: Output paced by the page
A terminal SHALL send its output only while a page follows it, and no more than 260 KiB past what the page acknowledged drawing (a 256 KiB window and the one read past it), so that a page that stops drawing holds the shell's output back instead of the router's memory filling. Output lost with a connection SHALL NOT hold back what comes after it.

#### Scenario: A page that stops drawing
- **WHEN** a shell writes a megabyte while its page acknowledges nothing
- **THEN** the page receives no more than 260 KiB, and the rest once it acknowledges

#### Scenario: Followed again while output flows
- **WHEN** a page loses its connection with a full window of output on its way, and follows the terminal again
- **THEN** the terminal says where its output is, and sends on once the page has acknowledged that

## ADDED Requirements

### Requirement: Every byte typed arrives
A terminal SHALL give its shell what is typed byte for byte, whether or not it is text.

#### Scenario: A key and a mouse report that are no text
- **WHEN** Ctrl+Space is typed, which is a NUL, and a program that asked for mouse reports gets one that is not UTF-8
- **THEN** the shell reads those bytes, and all that is typed after them

### Requirement: A call that ends no terminal
A call whose arguments the terminal's daemon cannot read SHALL be answered as invalid, and every terminal SHALL run on.

#### Scenario: An argument without a type
- **WHEN** a call carries a null, a string that is not UTF-8 or tables nested too deep
- **THEN** the call is answered as one with an invalid argument, and the terminals run on
