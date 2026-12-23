# luci-theme-corona: the image's own LuCI theme (orbyt-theme D7, web-redesign D1
# to D3): LuCI's menu in a sidebar under the lockup, with a filter, the light/dark
# switch and logout; a header with the page's place and LuCI's indicators; and the
# page's sections as flat cards; light and dark by LuCI's data-darkmode.
# Corona is the theme's own name, which every part of it takes as a LuCI theme's
# do, luci.mk's translations package luci-i18n-corona-* too (luci-apps D5).
# Builds on LuCI's luci.mk from the luci feed, as LuCI's own apps do.

include $(TOPDIR)/rules.mk

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=Apache-2.0

LUCI_TITLE:=Corona theme
LUCI_DEPENDS:=+luci-base
LUCI_PKGARCH:=all
# The stylesheet ships as written: luci.mk minifies CSS with csstidy, whose
# CSS 2.1 rules do not know color-mix(), :is() or media features of today.
LUCI_MINIFY_CSS:=0

# The stylesheet's parts, styles/<part>.css, in the order they join: at equal
# weight a later rule wins, so what adapts the others, to a page, a narrow screen
# or the reader's settings, comes last.
STYLES:=tokens base shell panels fields dynlists dropdowns buttons tabs tables \
	pairs alerts modal tooltips progress interfaces icons changes file-browser \
	helpers pages overview login narrow preferences

# The browser loads them as one file.
define Build/Prepare/luci-theme-corona
	cat $(STYLES:%=./styles/%.css) \
		>$(PKG_BUILD_DIR)/htdocs/luci-static/corona/cascade.css
endef

define Package/luci-theme-corona/postrm
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] || {
	uci -q delete luci.themes.Corona
	uci commit luci
}
endef

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
