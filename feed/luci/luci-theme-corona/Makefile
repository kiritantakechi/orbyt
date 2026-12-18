# luci-theme-corona: the image's own LuCI theme (orbyt-theme D7): a
# header with the lockup, LuCI's indicators and a light/dark switch, a sidebar of
# LuCI's menu, and the page's sections as flat panels; light and dark by LuCI's
# data-darkmode. Corona is the theme's own name, which every part of it takes as a
# LuCI theme's do, luci.mk's translations package luci-i18n-corona-* too
# (luci-apps D5).
# Builds on LuCI's luci.mk from the luci feed, as luci-app-honk does.

include $(TOPDIR)/rules.mk

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=Apache-2.0

LUCI_TITLE:=Corona theme
LUCI_DEPENDS:=+luci-base
LUCI_PKGARCH:=all
# The stylesheet ships as written: luci.mk minifies CSS with csstidy, whose
# CSS 2.1 rules do not know color-mix(), :is() or media features of today.
LUCI_MINIFY_CSS:=0

define Package/luci-theme-corona/postrm
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] || {
	uci -q delete luci.themes.Corona
	uci commit luci
}
endef

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
