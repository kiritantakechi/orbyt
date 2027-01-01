# luci-app-tailscale: web interface page for Tailscale: the node's state, peers,
# login and settings, its Peer Relay, and the router's DERP server with what the
# tailnet's control server needs to know of both, backed by an rpcd backend of
# fixed operations.

include $(TOPDIR)/rules.mk

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=Apache-2.0

LUCI_TITLE:=LuCI support for Tailscale
LUCI_DEPENDS:=+luci-base +luci-lib-page +orbyt-tailscale +rpcd-mod-ucode +tailscale
LUCI_PKGARCH:=all

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
