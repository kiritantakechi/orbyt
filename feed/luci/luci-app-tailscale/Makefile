# luci-app-tailscale: web interface page for Tailscale: node status, tailnet
# peers, interactive or auth-key login, logout, connect/disconnect controls,
# UDP peer relay, native DERP relay server status and configuration snippets,
# and tabbed settings backed by an rpcd backend of fixed operations.

include $(TOPDIR)/rules.mk

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=Apache-2.0

LUCI_TITLE:=LuCI support for Tailscale
LUCI_DEPENDS:=+luci-base +luci-lib-page +orbyt-derper +rpcd-mod-ucode +tailscale
LUCI_PKGARCH:=all

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
