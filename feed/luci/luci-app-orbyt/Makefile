# luci-app-orbyt: the web pages of Orbyt's own tools (luci-apps D1): the boot
# slots, release updates, the data disk and the containers, drawn in one order
# by the app's own module and served by its rpcd backend of fixed operations
# (web-pages D3, D4), and the terminal, served by orbyt-terminal's own object
# (rust-daemons D2). Each page's menu entry depends on its tool's file, so a
# page shows only where its tool is installed. Builds on LuCI's luci.mk from
# the luci feed, as LuCI's own apps do.

include $(TOPDIR)/rules.mk

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=Apache-2.0

LUCI_TITLE:=LuCI support for Orbyt's own tools
LUCI_DEPENDS:=+luci-base +rpcd-mod-ucode
LUCI_PKGARCH:=all

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
