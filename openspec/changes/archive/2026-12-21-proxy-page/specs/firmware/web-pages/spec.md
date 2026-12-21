# Spec Delta

## MODIFIED Requirements

### Requirement: One LuCI app for each software
The image's own pages SHALL come as LuCI apps built as LuCI's own are: one package for each software they drive, `luci-app-<software>`, with that software's pages alone, one, `luci-app-orbyt`, for Orbyt's own tools, and one, `luci-app-orbyt-proxy`, for the proxy's engine, whichever backend runs the proxy. Each app SHALL hold its own menu entries, access grant, backend, views and Simplified Chinese catalogue, each named after its software, and MUST NOT use another app's module, backend or grant.

#### Scenario: The apps in the feed
- **WHEN** the image's feed of LuCI apps is read
- **THEN** each app is named after one software, its menu entries, access grant, backend, views and catalogue carry that name, and none of its files names another app's module, backend or grant
