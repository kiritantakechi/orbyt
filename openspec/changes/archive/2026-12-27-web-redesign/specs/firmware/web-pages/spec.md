# Spec Delta

## ADDED Requirements

### Requirement: One stylesheet in the theme's colors
The image's own pages SHALL draw with LuCI's own widgets and markup, and one stylesheet of the apps' library, which a page's menu entry names, SHALL lay their parts out. It MUST take every color from variables that both LuCI's stock theme and the image's own set. A page MUST NOT carry a style of its own but a progress bar's width; the terminal's page names its emulator's stylesheet instead, which draws the terminal's cells alone.

#### Scenario: The pages' files
- **WHEN** the files of the image's own pages and of their library are searched for a stylesheet, a style element or a style attribute
- **THEN** none is found but the library's one stylesheet and a progress bar's width

#### Scenario: The menu's links
- **WHEN** the menu entries of the image's own pages are read
- **THEN** each names the library's stylesheet, but the terminal's, which names its emulator's

#### Scenario: Colors of both themes
- **WHEN** the stylesheet is compared with those of the image's theme and of LuCI's stock theme, as the router serves them
- **THEN** it names no color, and both themes set every variable it takes from outside

## MODIFIED Requirements

### Requirement: One order on every page
Each of the image's own pages SHALL say its state first, in a sentence, with the operations on the whole beside it, then show each thing it drives with the operations on that thing, then its settings. It SHALL keep its state current while it is open, and its tools' messages folded until the reader opens them or an operation fails for a reason only they hold.

#### Scenario: The pages in a browser
- **WHEN** each page is opened in a browser, in the image's theme and in the stock theme, light and dark, at a desktop's width and at a phone's
- **THEN** it says its state, shows what it drives with the operations on each, and its settings in that order, and its state follows a change made over SSH within ten seconds

## REMOVED Requirements

### Requirement: LuCI's widgets alone
**Reason**: Without any stylesheet a page had one form, a table of names and values, with every operation at its foot.
**Migration**: "One stylesheet in the theme's colors" keeps what it was for: every theme the image carries draws the pages as it draws LuCI's own.
