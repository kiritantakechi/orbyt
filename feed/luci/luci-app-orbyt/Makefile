# luci-app-orbyt: web interface pages for Orbyt's system and storage tools:
# boot slots, release updates, the data disk, and containers, served by an rpcd
# backend of fixed operations, plus the web terminal served by orbyt-terminal's
# ubus object. Each menu entry depends on its tool binary so pages appear only
# where their underlying tool is installed.

include $(TOPDIR)/rules.mk

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=Apache-2.0

LUCI_TITLE:=LuCI support for Orbyt's own tools
LUCI_DEPENDS:=+luci-base +luci-lib-page +rpcd-mod-ucode
LUCI_PKGARCH:=all

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
