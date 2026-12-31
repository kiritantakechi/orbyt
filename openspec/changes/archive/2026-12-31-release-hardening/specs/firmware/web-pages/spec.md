# Spec Delta

## MODIFIED Requirements

### Requirement: Foreign names shown as text
Every LuCI page in the image, upstream's included, SHALL show strings that LAN devices, containers, or remote peers choose—such as host names, process command lines, and port mapping descriptions—as text, and MUST NOT insert them into the document as markup. The processes page SHALL take each process's owner, state, and sizes from the system alone, whatever its command line reads like.

#### Scenario: A name with markup
- **WHEN** a LAN host's name and a process's command line contain an HTML element with a script, and an administrator opens the processes page, the status overview, the port mapping page, and the host's details in the bandwidth monitor
- **THEN** each page shows the whole string as text and the document contains no such element

#### Scenario: A command line that reads as another process
- **WHEN** a process whose last argument reads as the closing columns of a process listing runs, and the processes page asks for its list
- **THEN** the list names the process's own owner and its whole command line
