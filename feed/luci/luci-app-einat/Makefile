# luci-app-einat: einat's page in the web interface (luci-apps D1): its state
# on the WAN device, read by an rpcd backend, and its uci configuration in
# LuCI's form. Builds on LuCI's luci.mk from the luci feed, as LuCI's own apps
# do.

include $(TOPDIR)/rules.mk

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=Apache-2.0

LUCI_TITLE:=LuCI support for einat
LUCI_DEPENDS:=+luci-base +luci-lib-page +rpcd-mod-ucode +einat
LUCI_PKGARCH:=all

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
