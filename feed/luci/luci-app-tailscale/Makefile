# luci-app-tailscale: Tailscale's page in the web interface (luci-apps D1,
# web-pages D9): the node and its peers, a login and a logout, a connect and a
# disconnect, and the node's settings, through Tailscale's own CLI and an rpcd
# backend of fixed operations. It leaves the firewall and dnsmasq as the image
# has them. Builds on LuCI's luci.mk from the luci feed, as LuCI's own apps do.

include $(TOPDIR)/rules.mk

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=Apache-2.0

LUCI_TITLE:=LuCI support for Tailscale
LUCI_DEPENDS:=+luci-base +luci-lib-page +rpcd-mod-ucode +tailscale
LUCI_PKGARCH:=all

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
