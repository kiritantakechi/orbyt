# luci-app-orbyt-pages: the web pages of the image's own tools (web-pages D1):
# the boot slots, release updates, the data disk, the containers, the full-cone
# NAT and Tailscale's state, drawn in one order by one module, served by one
# rpcd backend of fixed operations (web-pages D4). Each page's menu entry
# depends on its tool's file, so a page shows only where its tool is installed.
# Builds on LuCI's luci.mk from the luci feed, as the theme does.

include $(TOPDIR)/rules.mk

PKG_MAINTAINER:=kiritantakechi <kiritantakechi@gmail.com>
PKG_LICENSE:=Apache-2.0

LUCI_TITLE:=Pages of orbyt's own tools
LUCI_DEPENDS:=+luci-base +rpcd-mod-ucode
LUCI_PKGARCH:=all

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
