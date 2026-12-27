# Spec Delta

## MODIFIED Requirements

### Requirement: Every page of the menu drawn in a browser
Every page that LuCI's menu shows a logged-in administrator SHALL draw in the image's theme without a script error, and SHALL be no wider than the window, with every button within its card and with its whole label, at a desktop's width in light and at a phone's width in dark.

#### Scenario: Every page of the menu in a browser
- **WHEN** each page the menu shows is opened in a browser at 1280 pixels in light and at 375 pixels in dark
- **THEN** each draws its view, raises no script error, is no wider than the window and cuts no button
