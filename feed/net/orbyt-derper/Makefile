include $(TOPDIR)/rules.mk

PKG_NAME:=orbyt-derper
PKG_VERSION:=1
PKG_RELEASE:=1

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/orbyt-derper
  SECTION:=net
  CATEGORY:=Network
  SUBMENU:=VPN
  TITLE:=Dual-mode TLS, UCI lifecycle, and fw4 sets for derper
  DEPENDS:=+tailscale-derper +openssl-util +ucode +ucode-mod-fs +ucode-mod-ubus +ucode-mod-uci
  PKGARCH:=all
endef

define Package/orbyt-derper/description
  Orbyt lifecycle and security policy for Tailscale's DERP/STUN server and UDP
  Peer Relay: Dual-Mode manual TLS staging (automatic ACME certificate reuse or
  persistent ECDSA P-384 self-signed fallback), least-privilege procd execution,
  port-collision validation, and lock-free dynamic fw4 WAN port sets.
endef

define Package/orbyt-derper/conffiles
/etc/config/derper
/etc/derper/
endef

define Build/Compile
endef

define Package/orbyt-derper/install
	$(CP) ./files/* $(1)/
endef

$(eval $(call BuildPackage,orbyt-derper))
