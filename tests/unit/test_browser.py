"""Unit tests of LuCI menu leaf page extraction.

Renderable pages are satisfied, titled leaf nodes whose action draws a
view, template or form, sorted by ``order`` and then entry name.
"""

from typing import Any

from orbyt_tests.device.browser import menu_pages

# Representative LuCI admin/menu tree: firstchild containers, a
# template, views, an untitled JSON endpoint, an unsatisfied entry, and
# a non-rendering dispatcher function.
MENU: frozendict[str, Any] = frozendict(
    {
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
                    "menu": {
                        "action": {"type": "function", "module": "luci.dispatcher"}
                    },
                    "logout": {
                        "title": "Log out",
                        "order": 999,
                        "action": {"type": "function", "module": "luci.dispatcher"},
                    },
                },
            },
        },
    }
)


def test_the_menu_s_pages_are_its_drawn_leaves_in_its_order() -> None:
    assert menu_pages(dict(MENU)) == [
        "admin/status/overview",
        "admin/system/crontab",
        "admin/system/flash",
        "admin/system/reboot",
    ]


def test_an_empty_menu_has_no_page() -> None:
    assert menu_pages({}) == []
