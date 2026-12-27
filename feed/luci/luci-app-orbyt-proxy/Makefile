# luci-app-orbyt-proxy: web interface page for the transparent proxy engine:
# active backend (sing-box or honk), model subscriptions, incompatible nodes
# omitted per backend, service lifecycle and boot state, subscription refresh,
# backend switching, and links to the active backend's own web UI.

include $(TOPDIR)/rules.mk

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=Apache-2.0

LUCI_TITLE:=LuCI support for the proxy
LUCI_DEPENDS:=+luci-base +luci-lib-page +rpcd-mod-ucode +orbyt-proxy
LUCI_PKGARCH:=all

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
