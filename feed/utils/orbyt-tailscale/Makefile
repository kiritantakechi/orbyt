include $(TOPDIR)/rules.mk

PKG_NAME:=orbyt-tailscale
PKG_VERSION:=1
PKG_RELEASE:=2

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/orbyt-tailscale
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=Relays for the router's tailnet: DERP server and Peer Relay
  DEPENDS:=+firewall4 +openssl-util +tailscale +tailscale-derper +ucode +ucode-mod-fs \
	+ucode-mod-socket +ucode-mod-ubus +ucode-mod-uci
  PKGARCH:=all
endef

define Package/orbyt-tailscale/description
  The two relays that the router offers to its tailnet: derper, a DERP and STUN
  server that runs unprivileged from /etc/config/derper, with an ACME certificate
  or one that it signs itself, and tailscaled's Peer Relay. The WAN admits the
  ports of both as procd's firewall data, for as long as they serve.
endef

define Package/orbyt-tailscale/conffiles
/etc/config/derper
endef

define Build/Compile
endef

define Package/orbyt-tailscale/install
	$(CP) ./files/* $(1)/
endef

$(eval $(call BuildPackage,orbyt-tailscale))
