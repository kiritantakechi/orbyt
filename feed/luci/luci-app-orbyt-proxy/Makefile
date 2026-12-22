# luci-app-orbyt-proxy: the proxy's page in the web interface (proxy-page D1):
# its backend, sing-box or honk, the model's subscriptions and the nodes each
# backend leaves out, the service's start, stop and start at boot, an update
# of every subscription, and the switch between the backends, through
# orbyt-proxy and an rpcd backend of fixed operations. Each backend's own web
# UI, which its API serves, is linked from the page. Builds on LuCI's luci.mk
# from the luci feed, as LuCI's own apps do.

include $(TOPDIR)/rules.mk

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=Apache-2.0

LUCI_TITLE:=LuCI support for the proxy
LUCI_DEPENDS:=+luci-base +luci-lib-page +rpcd-mod-ucode +orbyt-proxy
LUCI_PKGARCH:=all

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
