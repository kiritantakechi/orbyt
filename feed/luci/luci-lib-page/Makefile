# luci-lib-page: shared frontend and backend library for Orbyt's LuCI apps:
# the client module page, which renders status panels and operations with LuCI
# widgets, page.css, which lays those panels out across themes, and the ucode
# module luci.page, with which rpcd backends run commands and reply. Carries no
# standalone view or rpcd object of its own.

include $(TOPDIR)/rules.mk

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=Apache-2.0

LUCI_TITLE:=The state and the operations of a page, for LuCI's apps
LUCI_DEPENDS:=+luci-base +rpcd-mod-ucode +ucode-mod-uloop
LUCI_PKGARCH:=all

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
