# luci-theme-corona: Orbyt's default LuCI theme: collapsible sidebar navigation
# under the brand lockup with live search filtering, light/dark appearance
# toggle, and logout; sticky header with breadcrumbs and status indicators; and
# flat surface cards adapting to LuCI's data-darkmode attribute.

include $(TOPDIR)/rules.mk

PKG_RELEASE:=2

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
