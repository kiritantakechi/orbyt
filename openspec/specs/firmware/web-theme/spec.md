# firmware/web-theme Specification

## Purpose
Define visual behavior, responsive layout, widget and icon coverage, light/dark theming, and strict offline self-containment for Orbyt's default Corona LuCI theme across desktop and mobile browsers.

## Requirements

### Requirement: The image's own theme on a fresh install
The firmware image SHALL ship Orbyt's custom Corona LuCI theme and select it by default on fresh installations while retaining LuCI's stock Bootstrap theme as a selectable option. Any theme explicitly chosen by an administrator SHALL persist across config-preserving upgrades.

#### Scenario: Fresh install
- **WHEN** the web interface of a freshly flashed router is opened
- **THEN** LuCI renders using Orbyt's default theme

#### Scenario: An administrator's choice across an upgrade
- **WHEN** an administrator switches LuCI to the stock Bootstrap theme and performs a config-preserving upgrade
- **THEN** LuCI continues rendering with the stock Bootstrap theme after the upgrade

### Requirement: Light and dark
The theme SHALL follow the browser's `prefers-color-scheme` setting by default while exposing a persistent light/dark mode toggle on every page that remembers an explicit override across pages and sessions in that browser. Dark-mode state SHALL be exposed through the DOM attribute/API LuCI's core JS widgets inspect so built-in views switch palettes in sync.

#### Scenario: A browser that prefers dark
- **WHEN** a browser configured with `prefers-color-scheme: dark` opens LuCI with no manual theme pin stored
- **THEN** the page renders in dark mode and LuCI's JS modules detect dark mode active

#### Scenario: Dark pinned in a light browser
- **WHEN** a user pins dark mode inside a browser defaulting to `prefers-color-scheme: light` and navigates to another LuCI page
- **THEN** the newly opened page also renders in dark mode

### Requirement: Usable at phone width
At mobile viewport widths (`375px`), every LuCI page SHALL remain fully operable without horizontal page overflow: navigation SHALL collapse into an off-canvas toggle drawer, form labels SHALL stack vertically above inputs, and only wide data tables MAY scroll horizontally inside bounded scroll containers.

#### Scenario: A page at phone width
- **WHEN** LuCI pages are opened inside a `375px`-wide browser viewport
- **THEN** navigation operates as a collapsible drawer and document-level horizontal scrolling never occurs

### Requirement: Every widget styled
Corona's stylesheet SHALL cover every widget class styled by LuCI's stock Bootstrap theme unless explicitly exempted with a documented rationale in the reviewed theme-exceptions register.

#### Scenario: Compare with the stock theme
- **WHEN** CSS class selectors defined by LuCI's stock Bootstrap stylesheet are diffed against Corona's stylesheet
- **THEN** every stock class is either styled by Corona or documented in the reviewed exceptions file

### Requirement: A menu to find a page in
Corona SHALL render LuCI's navigation menu as collapsible category groups—auto-expanding the active page's group while remembering manual open/closed state for other groups per browser (defaulting collapsed). A search filter above the menu SHALL filter visible items matching either page titles or group names, with `Enter` navigating directly to the first match.

#### Scenario: A page found by its name
- **WHEN** a user types a substring of a page title into the menu search box and presses `Enter`
- **THEN** the menu filters down to matching entries and navigates directly to the top matching page

#### Scenario: A group left open
- **WHEN** a user manually expands a second menu category and then navigates to a page inside a third category
- **THEN** the manually expanded category remains open on the new page

### Requirement: The overview in rows of cards
Corona SHALL lay out LuCI's status overview as aligned card rows spanning flush to both content edges with equalized card heights per row across all viewport widths and optional status sections. The storage card SHALL list root overlay space, `/tmp`, and any mounted data disk once each, omitting stacked virtual mounts and extra `tmpfs` filesystems.

#### Scenario: Cards side by side
- **WHEN** the LuCI status overview is rendered at desktop and mobile viewport widths
- **THEN** card rows span flush between content margins with uniform row heights, placing two cards per row on desktop and single-column cards on mobile

#### Scenario: The disks alone
- **WHEN** the LuCI status overview renders on a router with or without a mounted data disk
- **THEN** the storage section lists strictly root disk space, temporary memory space, and the mounted data disk (when present)

### Requirement: Words and pairs whole
Side-by-side table cells SHALL wrap text cleanly at word boundaries (and natural CJK break points), scrolling horizontally inside their parent card whenever table content exceeds card width. Multi-item status summaries and `key: value` metadata chips rendered by LuCI or Orbyt views SHALL wrap between items first, breaking inside an item only when a single item exceeds available line width.

#### Scenario: Lines broken between words
- **WHEN** the status overview and LuCI's processes, routes, and firewall pages are rendered at desktop and tablet widths
- **THEN** table cells never split words mid-token (aside from raw command-line strings broken intentionally by LuCI) and every metadata label stays on the line where its value begins

### Requirement: LuCI's icons and colors in the theme's style
Corona SHALL replace LuCI's stock status icons (interfaces, switch ports, Wi-Fi/signal bars, spinners, and file-browser icons) with cohesive custom vector glyphs while preserving distinct visual states (interface up/down, port link/no-link, signal level), and SHALL adapt LuCI's SVG realtime charts, firewall zone badges, and inline state colors to Corona's light and dark palettes without patching upstream LuCI views.

#### Scenario: Every icon has its glyph
- **WHEN** stock icon assets installed by LuCI on the router are compared against Corona's icon mappings
- **THEN** every installed LuCI icon has a custom Corona glyph and zero stale mappings target removed upstream icons

#### Scenario: A device up and one down
- **WHEN** a LuCI view displays one active interface alongside one down interface in either light or dark mode
- **THEN** both render Corona's custom glyphs, highlighting the active interface in accent color and muting the inactive interface

#### Scenario: A realtime graph
- **WHEN** a LuCI realtime traffic/load graph renders in light or dark mode
- **THEN** chart background, gridlines, and axis labels adopt the active mode's theme tokens and each plotted series matches its legend swatch

### Requirement: Nothing from outside the router
The theme MUST be 100% self-contained on the router and MUST NOT reference external hosts or CDNs for fonts, stylesheets, scripts, icons, or images.

#### Scenario: The theme's files
- **WHEN** all template, CSS, JS, and asset files shipped by the theme are scanned for external URLs
- **THEN** zero external network references exist

#### Scenario: The login page
- **WHEN** the rendered HTML login page and its linked stylesheets served by the router are inspected
- **THEN** zero external host references appear

### Requirement: Orbyt's mark
The web interface SHALL display Orbyt's brand mark in the top navigation header, on the login screen, and as the browser favicon, adapting cleanly to light and dark modes and served locally from the router.

#### Scenario: The mark on the pages
- **WHEN** both the unauthenticated login page and an authenticated dashboard page are fetched
- **THEN** both render Orbyt's brand mark and link the theme's local favicon asset

### Requirement: Every page of the menu drawn in a browser
Every navigation target exposed in LuCI's menu to an authenticated administrator SHALL render in Corona without uncaught JavaScript errors or horizontal viewport overflow, keeping every button and full button label contained within its parent card at `1280px` light mode and `375px` dark mode.

#### Scenario: Every page of the menu in a browser
- **WHEN** an automated browser visits every menu route at `1280px` width in light mode and `375px` width in dark mode
- **THEN** every view mounts cleanly with zero JS exceptions, zero horizontal document overflow, and zero clipped buttons
