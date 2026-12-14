"""The pages of LuCI's menu, read from its JSON.

(orbyt_tests.device.browser)

A page is a leaf that is satisfied, titled and drawn; the menu's order
decides, then the name.
"""

from orbyt_tests.device.browser import menu_pages

# LuCI's admin/menu, cut down to the kinds of entries an image of
# 2026-12-11 served: firstchild parents, a template, views, an entry
# without a title (the menu's own JSON), one whose dependency fails, and
# an action that draws nothing.
MENU = {
    "action": {"type": "firstchild"},
    "children": {
        "admin": {
            "title": "Administration",
            "order": 10,
            "satisfied": True,
            "action": {"type": "firstchild", "recurse": True},
            "children": {
                "system": {
                    "title": "System",
                    "order": 20,
                    "action": {"type": "firstchild"},
                    "children": {
                        "reboot": {
                            "title": "Reboot",
                            "order": 90,
                            "action": {"type": "view", "path": "system/reboot"},
                        },
                        "flash": {
                            "title": "Backup / Flash Firmware",
                            "order": 70,
                            "action": {"type": "view", "path": "system/flash"},
                        },
                        "leds": {
                            "title": "LED Configuration",
                            "order": 60,
                            "satisfied": False,
                            "action": {"type": "view", "path": "system/leds"},
                        },
                        "crontab": {
                            "title": "Scheduled Tasks",
                            "order": 70,
                            "action": {"type": "view", "path": "system/crontab"},
                        },
                    },
                },
                "status": {
                    "title": "Status",
                    "order": 10,
                    "action": {"type": "firstchild"},
                    "children": {
                        "overview": {
                            "title": "Overview",
                            "order": 1,
                            "action": {
                                "type": "template",
                                "path": "admin_status/index",
                            },
                        },
                        "logs": {
                            "title": "System Log",
                            "order": 2,
                            "satisfied": False,
                            "children": {
                                "syslog": {
                                    "title": "System Log",
                                    "action": {"type": "view"},
                                }
                            },
                        },
                    },
                },
                "menu": {"action": {"type": "function", "module": "luci.dispatcher"}},
                "logout": {
                    "title": "Log out",
                    "order": 999,
                    "action": {"type": "function", "module": "luci.dispatcher"},
                },
            },
        },
    },
}


def test_the_menu_s_pages_are_its_drawn_leaves_in_its_order() -> None:
    assert menu_pages(MENU) == [
        "admin/status/overview",
        "admin/system/crontab",
        "admin/system/flash",
        "admin/system/reboot",
    ]


def test_an_empty_menu_has_no_page() -> None:
    assert menu_pages({}) == []
