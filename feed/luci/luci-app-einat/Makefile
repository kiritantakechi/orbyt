# luci-app-einat: web interface page for einat full-cone NAT: live WAN
# interface and tcx attachment status served by an rpcd backend alongside
# einat's UCI configuration form.

include $(TOPDIR)/rules.mk

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=Apache-2.0

LUCI_TITLE:=LuCI support for einat
LUCI_DEPENDS:=+luci-base +luci-lib-page +rpcd-mod-ucode +einat
LUCI_PKGARCH:=all

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
