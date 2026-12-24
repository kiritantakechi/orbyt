# luci-lib-page: what the pages of Orbyt's LuCI apps share (shared-parts
# D1), as LuCI's own libraries are packages of their own: the module page,
# which draws a page's state and operations in LuCI's own widgets, page.css,
# which lays them out in any theme (web-redesign D4), and the ucode module
# luci.page, with which the apps' rpcd backends run commands and answer. It
# drives no software and has no page. Builds on LuCI's luci.mk from the luci
# feed, as LuCI's own libraries do.

include $(TOPDIR)/rules.mk

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=Apache-2.0

LUCI_TITLE:=The state and the operations of a page, for LuCI's apps
LUCI_DEPENDS:=+luci-base +rpcd-mod-ucode +ucode-mod-uloop
LUCI_PKGARCH:=all

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
