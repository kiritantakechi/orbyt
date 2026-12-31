# firmware/web-pages Specification

## Purpose
Define the architecture, UX conventions, security model, localization, and test coverage of Orbyt's custom LuCI web pages: one dedicated LuCI app per subsystem backed by `luci-lib-page`, uniform status-actions-settings layout, theme-variable styling, complete Simplified Chinese translations, least-privilege `rpcd` ACLs, confirmation dialogs for destructive actions, and resilient reboot/error handling.

## Requirements

### Requirement: One order on every page
Every custom Orbyt LuCI page SHALL present sections in one fixed top-to-bottom order: a one-sentence summary of overall state paired with global actions, per-item status cards paired with item-level actions, and finally configuration settings. Open pages SHALL poll automatically to keep state fresh and keep verbose tool output collapsed unless expanded by the user or required to explain a failed action.

#### Scenario: The pages in a browser
- **WHEN** each custom page is rendered in Corona and stock Bootstrap themes across light/dark modes and desktop/mobile widths
- **THEN** overall status, managed items with actions, and settings appear in fixed order, and external state changes made over SSH reflect in the open page within 10 seconds

### Requirement: One stylesheet in the theme's colors
Custom pages SHALL build on standard LuCI widgets and layout classes styled through `luci-lib-page`'s single shared stylesheet declared in each page's menu entry. That stylesheet MUST source all colors via CSS custom properties defined by both Corona and LuCI's stock theme. Views MUST NOT embed custom `<style>` blocks, extra stylesheets, or inline `style` attributes beyond dynamic progress-bar widths (except the web terminal view, which loads `xterm.js`'s cell stylesheet).

#### Scenario: The pages' files
- **WHEN** custom LuCI app views and `luci-lib-page` sources are scanned for stylesheets, `<style>` elements, and inline `style` attributes
- **THEN** only `luci-lib-page`'s single stylesheet and dynamic progress-bar width attributes appear

#### Scenario: The menu's links
- **WHEN** menu JSON descriptors of all custom pages are inspected
- **THEN** every page declares `luci-lib-page`'s stylesheet except the web terminal entry, which declares its terminal emulator stylesheet

#### Scenario: Colors of both themes
- **WHEN** `luci-lib-page`'s stylesheet is checked against the stylesheets served by Corona and stock Bootstrap themes
- **THEN** `luci-lib-page` hardcodes zero color literals and both themes define every external CSS custom property it consumes

### Requirement: Simplified Chinese
Every user-facing string in custom LuCI views, menu descriptors, and `luci-lib-page` SHALL ship a complete Simplified Chinese (`zh-cn`) translation compiled into that owning package's `.lmo` message catalog on the image.

#### Scenario: Every string translated
- **WHEN** translatable strings across each custom LuCI app and `luci-lib-page` are checked against their respective `zh-cn` catalogs
- **THEN** every string has a non-empty Simplified Chinese translation installed on the router

### Requirement: Fixed operations for a logged-in administrator
Each custom LuCI app SHALL interact with the router strictly through fixed, named `ubus`/`rpcd` methods on its own backend and managed service daemons plus its own UCI package ACLs, accessible exclusively to authenticated administrators. ACL grants MUST NOT authorize arbitrary shell command execution or raw file writes; only the web terminal view accesses an interactive shell through `orbyt-terminal`'s dedicated session RPCs.

#### Scenario: Without a session
- **WHEN** any `ubus` method exposed by a custom LuCI backend or Orbyt daemon is invoked without an authenticated admin session
- **THEN** `rpcd`/`ubusd` denies the request

#### Scenario: The grants
- **WHEN** `/usr/share/rpcd/acl.d/` grants for custom LuCI apps are audited on the booted image
- **THEN** each grant authorizes strictly that app's dedicated `ubus` methods and UCI configs, with zero `file` exec or raw file-write permissions

### Requirement: Asked before what cannot be undone
Any web action that reboots the router, flashes an upgrade, switches A/B slots, or formats/erases a disk SHALL prompt for explicit administrator confirmation before invoking the backend operation, performing no action if cancelled.

#### Scenario: Asked first
- **WHEN** an administrator clicks slot switch, firmware upgrade, or disk format in LuCI and cancels the confirmation dialog
- **THEN** a confirmation modal was presented first and zero backend state changes occurred

### Requirement: A failed operation says so
Whenever an action triggered from a custom page fails—whether due to a nonzero tool exit status, an `rpcd`/`ubus` error, or loss of router connectivity—the page SHALL display an explicit failure banner including any diagnostic output returned by the underlying tool or RPC error.

#### Scenario: An operation that fails
- **WHEN** a page triggers an operation whose backing binary is missing, or triggers an operation while `rpcd` is stopped
- **THEN** both failures render visibly in the page with the tool's error output or RPC transport error

### Requirement: A page answers while a command runs
Long-running backend commands triggered by a custom page SHALL execute asynchronously outside `rpcd` so `rpcd` continues serving other LuCI requests concurrently, and duplicate concurrent polls/requests for the same in-flight operation SHALL coalesce onto that single running execution.

#### Scenario: A command that hangs
- **WHEN** the CLI tool backing the A/B slots page blocks indefinitely while two browser tabs query slots and a third tab queries another page
- **THEN** the unrelated page responds without delay and only a single instance of the blocking slots command runs

### Requirement: A page whose state cannot be read
Custom pages SHALL render their shell immediately without blocking initial layout on slow state queries. If initial state polling fails before any snapshot has loaded, the page SHALL display an explicit read-error notice with the failure reason while continuing background retries; once state has loaded, transient poll errors SHALL retain the last known state on screen.

#### Scenario: A first reading that fails
- **WHEN** a custom page opens while its initial state RPCs fail, and a subsequent background retry succeeds
- **THEN** the page first displays the state-read error banner and automatically populates the live view once the retry succeeds

### Requirement: A reboot followed
After starting a rebooting action, the page SHALL poll the current host (plus `10.0.0.1` after non-preserving upgrades) and reload once the router invalidates the pre-reboot LuCI session, ignoring transient errors or timeouts. If an upgrade exits without rebooting or the pre-reboot session remains valid for 3 minutes after a switch, the page SHALL report failure with tool output.

#### Scenario: A reboot that does not come
- **WHEN** a firmware upgrade started from LuCI exits with an error prior to rebooting
- **THEN** the page reports that the router did not reboot and displays the upgrade tool's diagnostic log

#### Scenario: A router busy, then back
- **WHEN** poll requests time out or error while the router prepares to reboot, followed by an HTTP/RPC response rejecting the old session token
- **THEN** the page continues waiting across transient errors and reloads cleanly once session invalidation confirms the fresh boot

### Requirement: One LuCI app for each software
Custom LuCI pages SHALL follow upstream packaging boundaries under `feed/luci/`: `luci-app-<software>` per third-party service, `luci-app-orbyt` for Orbyt's core system views, and `luci-app-orbyt-proxy` for the backend-agnostic proxy engine. Each package SHALL ship self-contained menu JSON, ACL grants, `rpcd` ucode backend, JS views, and `zh-cn` catalog named after its domain, and MUST NOT import or reference another app's views, backend, or ACLs.

#### Scenario: The apps in the feed
- **WHEN** packages under `feed/luci/` are audited
- **THEN** every `luci-app-*` owns consistently named menu, ACL, backend, view, and translation files for one domain and references zero modules, backends, or ACLs from sibling apps

### Requirement: One library for what the apps share
Code shared across multiple custom LuCI apps SHALL live in `luci-lib-page` (mirroring upstream `luci-lib-*` conventions), providing one frontend view helper module and one `rpcd` ucode helper module plus its own `zh-cn` catalog, with zero menu pages, `rpcd` plugins, or ACLs of its own. Every custom `luci-app-*` SHALL depend on `luci-lib-page` and use both shared modules.

#### Scenario: The library in the feed
- **WHEN** `feed/luci/luci-lib-page` and sibling `luci-app-*` packages are inspected
- **THEN** `luci-lib-page` ships strictly the frontend helper, `rpcd` ucode helper, and `zh-cn` catalog, and every custom app depends on and imports both helpers

### Requirement: A menu in one case
Every LuCI navigation menu title installed in the image—across both Orbyt's custom apps and upstream LuCI packages—SHALL begin with an uppercase Latin letter (or caseless script character): brand-named pages capitalize the software name (such as `Tailscale`), while daemon-named pages use capitalized capability titles (such as `QoS` for `qosify`).

#### Scenario: The menu's entries
- **WHEN** all installed `/usr/share/luci/menu.d/*.json` titles in the firmware image are inspected
- **THEN** every menu title starts with an uppercase letter or caseless character

### Requirement: Every operation of the pages tested
Every `ubus` operation authorized in any custom LuCI app's `rpcd` ACL grant SHALL be exercised end-to-end by at least one emulator system test invoking it over HTTP/JSON-RPC with an authenticated LuCI administrator session.

#### Scenario: An operation no test calls
- **WHEN** `ubus` methods granted across custom app ACL files are cross-checked against authenticated LuCI RPC calls in the system-test suite
- **THEN** every granted operation has direct system-test coverage

### Requirement: Foreign names shown as text
Every LuCI page in the image, upstream's included, SHALL show strings that LAN devices, containers, or remote peers choose—such as host names, process command lines, and port mapping descriptions—as text, and MUST NOT insert them into the document as markup. The processes page SHALL take each process's owner, state, and sizes from the system alone, whatever its command line reads like.

#### Scenario: A name with markup
- **WHEN** a LAN host's name and a process's command line contain an HTML element with a script, and an administrator opens the processes page, the status overview, the port mapping page, and the host's details in the bandwidth monitor
- **THEN** each page shows the whole string as text and the document contains no such element

#### Scenario: A command line that reads as another process
- **WHEN** a process whose last argument reads as the closing columns of a process listing runs, and the processes page asks for its list
- **THEN** the list names the process's own owner and its whole command line
