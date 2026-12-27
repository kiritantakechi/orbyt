# Design

## Context

- The theme, Corona, follows the maintainer's design system, TouhouAsia (orbyt-theme): its tokens, its components, its hard rules. The design canvas behind it showed a sidebar with a dozen entries; LuCI's menu on this image has close on forty, in five groups.
- The image's own pages are seven, over four apps and one library (luci-apps D1, shared-parts D1). They were bound to LuCI's widgets and markup without a style of their own, which kept them right in every theme and gave them one shape.
- LuCI links a stylesheet that a menu entry names (`"css"`), in `<head>`, in its stock theme and in this one. Its stock theme defines a set of variables for its applications' styles (`--background-color-*`, `--text-color-*`, `--border-color-*`, the tones), which this theme defines too.
- Nothing is released, and no router runs a build yet.

## Goals / Non-Goals

**Goals:**
- Any page of the menu found in one or two actions.
- On each of the image's own pages, what is so and what to do about it, read from the first line.
- An operation beside what it acts on.
- The same pages in LuCI's stock theme, light and dark.

**Non-Goals:**
- LuCI's own pages: the theme styles the markup they produce, as before.
- The theme's identity: the colors, the mark, the type, the flat surfaces and the pill buttons are TouhouAsia's and stay.
- What the pages can do: the backends, their operations and the grants are unchanged.

## Decisions

### D1. Cards on a ground

In light, the page was white and its sections a mint tint, so that the ground was the brightest thing on the page and what a section held apart, a field or a code block, had to be white again. The ground is a step darker than the cards now (`#f5f8f7` under `#ffffff`), as it always was in dark, and what a card holds apart is a step darker once more. A section keeps its hairline and its radius and takes no shadow, which TouhouAsia has none of. The accent stays the color of actions and of what is well, and mint is the tint of a hover and of what is chosen, no longer of every surface.

### D2. The shell

The lockup stands over the sidebar, and the header beside it is 56 px high, on the ground's own color: the page's place as a breadcrumb, and LuCI's indicators. The light/dark switch, as three icons, and logout are at the sidebar's foot at every width, in the drawer too, where they were in the header above 800 pixels. The sidebar becomes the drawer below 1200 pixels: beside it, a narrower page has no room for the tables of the overview, which cut addresses and names in the middle.

The menu's groups are `<details>`: they fold without a script, and a browser's own search in the page opens them. The page's own group is open. Another is as the reader left it, kept in that browser (`localStorage`, key `luci-theme-corona-menu`), and closed at first. A group has a line icon, which the closed list needs to be told apart at a glance; the entries have none.

A field over the menu filters it: it shows the entries whose name, or whose group's name, holds what is typed, and opens their groups for as long as it holds anything. Enter opens the first, Escape clears it, and `/` outside a field starts it, on a phone by opening the drawer.

Considered: a menu across the top with a list under each group, as LuCI's stock theme has. It hides the menu's pages behind a second action on every page, and nothing of it stays in view.

### D3. The overview in rows of cards

The overview is what the reader sees first, and LuCI gives it a dozen sections under one another, from five numbers to a table of every lease. They stand in rows, and a row's cards are of one height and reach the page's edges:

1. the system, its nine facts in three columns;
2. the memory beside the storage;
3. the network: the upstreams side by side, the connections' meter under them;
4. the ports beside the shaping;
5. the tables, each in a row of its own: the leases, dynamic DNS, the port mappings.

It is a wrapping flexbox. A section takes a row, and one of the four short kinds half of one; a half whose neighbour is missing, since the router has no shaping or the reader's window is a phone's, grows to the whole row, so no width and no set of sections leaves a hole or a ragged edge. There is no breakpoint: a half stays at least 320 pixels wide.

Within a card, names stand over their values in columns of one width, as `facts` do on the image's own pages (D4), and meters alike. The two upstreams are tiles as those pages' cards are, their facts on one axis and their device at the foot. The leases' tables end in the same two columns.

The theme has to know which section is which, and LuCI does not say. A patch gives each section the name of the file that fills it, for LuCI to take (`data-include`, patches/luci 0011). Telling them by what they hold fails for a section that the reader has collapsed, which holds nothing.

The storage listed every mount but five: on a router that runs containers, three meters or more for each of them, named by paths of a hundred characters. A second patch (0012) leaves out what is in memory or stacked on another filesystem, and lists a disk once.

A card's content is flush with its padding on all four sides: neither a table's outer rows nor a form's outer options bring a padding of their own, and every page of LuCI's gains by that.

Considered: CSS's multi-column layout, the sections in two columns at their own heights. No two cards but the first ever begin at one height, the columns end apart, and with real data one column is twice the other. A grid that packs them (`grid-lanes`) is in no stable browser, and leaves the same ragged edges.

### D4. The library's parts and their stylesheet

`luci-lib-page` draws the parts every page is made of, and `page.css` beside it lays them out:

| Part | What it is |
|---|---|
| `summary` | the state in a sentence, with a dot in its tone, what follows from it, and the operations on the whole |
| `facts` | names and values, as many side by side as fit |
| `cards` | the things a page drives, each with its name, its state, its facts and the operations on it |
| `line` | the parts of one value side by side, such as a state and since when (D7) |
| `table`, `meter`, `list`, `log` | LuCI's table, its progress bar, lines under one another, a tool's messages folded |

A panel is a section of LuCI's form that draws these from the page's state, again whenever a reading differs. What the reader has opened in it stays open.

A page's menu entry names the stylesheet, so the theme links it in `<head>` before anything is drawn. It holds layout alone. Every color is one of LuCI's variables, and only those that the stock theme and this one both set, so that the parts take the look of either and turn dark with it; a test reads both themes' stylesheets as the router serves them. No page has a style element or attribute, but a progress bar's width, as LuCI's own pages set it.

Web-pages D3 allowed no stylesheet, for the same end: a page that looks right in any theme. What that end needs is that no page has a look of its own, and the variables hold it to that.

Considered: the layout in the theme. The pages would then fall apart in LuCI's stock theme, which the image keeps selectable.

### D5. The pages

Each page starts with its summary. The operations on the whole are beside it, and an operation that cannot run now is shown disabled, or is absent where the thing it needs is.

| Page | The summary says | Then |
|---|---|---|
| Boot slots | the slot that runs, confirmed or on trial | both slots as cards, the switch on the other one |
| Release updates | the current release, or why there is none; a sync, the upgrade | the releases kept |
| Containers | how many Pods run; the declarations played again | a card for each Pod: its containers, its address, start, stop, restart, logs, declaration |
| Data disk | whether it is mounted; how full it is | the USB disks as cards, with set-up and take-in; the snapshots, and one now |
| Proxy | whether it runs, and on which backend; start, stop, restart | both backends alike as cards, the switch on the one that does not run; the subscriptions, and an update |
| Full-cone NAT | whether einat translates on the WAN device, or what it waits for | its settings |
| Tailscale | whether the node is connected, and as whom; login, logout, connect, disconnect | the peers; its settings |

A tool's messages are folded, as they matter once something went wrong. When a reboot does not come, the page opens them, as only they say why. What cannot be undone is asked first, as before (web-pages D7).

The terminal's page keeps its one part, the terminal, and its emulator's stylesheet, which its menu entry names now instead of the view.

### D6. The browser tests

The filter, a group left open, the drawer and both modes were looked at by hand for each change. The harness has a browser since general-tests, so they are tests of the suite `web` now, and leave `verified-elsewhere.toml`. How a page looks, and an operation cancelled, stay looked at.

### D7. Where a line breaks

LuCI's pages, and the image's own, put several things in one value: a state and since when, a route and whether it is approved, an interface's device with its two rates. Written as a sentence it breaks wherever the line ends, in Chinese within a word (入/站). Such a value is a row of items instead, each whole, with the break between them, and there is one form of it on every page:

- A name with its value is LuCI's own `ui.itemlist()`, which the interfaces' pages use already. The theme draws the name in the quiet ink, sets items side by side apart by a space, and sends one to the next line whole. The shaping's status and the firmware's version were sentences; two patches (0013, 0014) make them lists.
- A state with what belongs to it is `page.line()` on the image's own pages. Numbers that a sentence counted, the proxy model's, are facts.

On the overview, a fact of several pairs takes the card's whole line, as a wide fact does on the image's own pages.

A table let any cell break between any two characters, to keep many columns within the page. A long command then squeezed the process numbers beside it to a digit a line. The cells break between words now (`word-break: keep-all` for Chinese), so that a column is as wide as its longest word, and a table that is wider than its card scrolls in it. On a phone, where the rows are stacked, a table's key stands over its value, and a row's name has a line of its own.

Considered: `white-space: nowrap` on the items: an address longer than a phone's line then widens the page, which is why LuCI's stock theme excepts them from its own rule. As an inline block an item is whole until the line itself is too short.

## Risks / Trade-offs

- [A page hidden in a folded group is not seen] → the filter over the menu, the page's own group open, and the groups kept as the reader leaves them.
- [A variable of LuCI's stock theme renamed upstream] → the test over both stylesheets fails at the bump that brings it.
- [A stylesheet cached from an earlier image] → LuCI's own resources share that; a page reloaded after an upgrade takes the new one.
