# sing-box (sing-box-backend D1): the proxy's default backend, a TUN with
# auto_redirect, run from a configuration orbyt-proxy renders from the proxy's
# model. The packages feed has a sing-box package of its own, of 1.14.0; this
# one replaces it with the firmware's init, its wrapper and its fw4 rules.

include $(TOPDIR)/rules.mk

PKG_NAME:=sing-box
PKG_VERSION:=1.14.11
PKG_RELEASE:=2

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://codeload.github.com/SagerNet/sing-box/tar.gz/v$(PKG_VERSION)?
PKG_HASH:=908c737fe93e1c30c68ab3603cb0967db2b29f87027c072ca5fc26ca607336be

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=GPL-3.0-or-later
PKG_LICENSE_FILES:=LICENSE
PKG_CPE_ID:=cpe:/a:sagernet:sing-box

PKG_BUILD_DEPENDS:=golang/host
PKG_BUILD_PARALLEL:=1

GO_PKG:=github.com/sagernet/sing-box
GO_PKG_BUILD_PKG:=$(GO_PKG)/cmd/sing-box
# QUIC (Hysteria, Hysteria2, TUIC, DNS over QUIC and HTTP/3) and uTLS (REALITY
# and fingerprints), and the link names sing-box's own releases build with. No
# gVisor: the TUN's system stack carries what auto_redirect leaves it. No Clash
# API: the API is sing-box's own, which every build has.
GO_PKG_TAGS:=with_quic,with_utls,badlinkname,tfogo_checklinkname0
GO_PKG_LDFLAGS:=-checklinkname=0
GO_PKG_LDFLAGS_X:=$(GO_PKG)/constant.Version=$(PKG_VERSION)

include $(INCLUDE_DIR)/package.mk
include $(TOPDIR)/feeds/packages/lang/golang/golang-package.mk

define Package/sing-box
  SECTION:=net
  CATEGORY:=Network
  SUBMENU:=Web Servers/Proxies
  TITLE:=Transparent proxy through a TUN, for the LAN and the router
  URL:=https://sing-box.sagernet.org
  USERID:=sing-box=5566:sing-box=5566
  DEPENDS:=$(GO_ARCH_DEPENDS) +ca-bundle +firewall4 +orbyt-proxy +orbyt-run +ip \
    +sing-box-dashboard +kmod-tun +kmod-inet-diag +kmod-nft-queue +kmod-nfnetlink-queue
endef

define Package/sing-box/description
  sing-box splits traffic by rules through a TUN: auto_redirect hands it the
  TCP connections and routes the rest into the TUN, and a rule that sends a
  flow direct by its address, port, process or user keeps it in the kernel.
  Orbyt binds it to br-lan, podman0, tailscale0 and wg0, and to the router's
  own traffic. Its configuration is rendered from the proxy's model by
  orbyt-proxy; the firmware adds its TUN, its DNS listener and the router's
  lifelines.
endef

# empty.srs, what a remote rule-set starts from until it is fetched
# (failure-paths D4), is a rule-set without a rule: what sing-box's rule-set
# compile makes of {"version": 1, "rules": []}.
#
# What an upgrade keeps of sing-box (firmware-hygiene D7): whether it starts at
# boot, which the config push decides: its rc.d links. Its configuration is
# rendered anew at every start, from the proxy's model, which orbyt-proxy's
# list keeps, into a directory of root's alone: it holds the nodes'
# credentials.
define Package/sing-box/install
	$(INSTALL_DIR) $(1)/usr/bin $(1)/usr/libexec $(1)/usr/share/sing-box $(1)/etc/sing-box \
		$(1)/etc/init.d $(1)/etc/capabilities $(1)/etc/healthcheck.d \
		$(1)/lib/functions $(1)/lib/upgrade/keep.d \
		$(1)/usr/share/nftables.d/chain-pre/input $(1)/usr/share/nftables.d/chain-pre/forward
	$(INSTALL_BIN) $(GO_PKG_BUILD_BIN_DIR)/sing-box $(1)/usr/bin/
	chmod 0700 $(1)/etc/sing-box
	$(INSTALL_BIN) ./files/sing-box-start $(1)/usr/libexec/sing-box-start
	$(INSTALL_BIN) ./files/firmware.uc $(1)/usr/libexec/sing-box-firmware
	$(INSTALL_DATA) ./files/private.json $(1)/usr/share/sing-box/
	printf 'SRS\001x\332b\000\014\000\000\001\000\001' >$(1)/usr/share/sing-box/empty.srs
	$(INSTALL_BIN) ./files/init $(1)/etc/init.d/sing-box
	$(INSTALL_DATA) ./files/capabilities.json $(1)/etc/capabilities/sing-box.json
	$(INSTALL_BIN) ./files/healthcheck $(1)/etc/healthcheck.d/50-sing-box
	$(INSTALL_DATA) ./files/sing-box.sh $(1)/lib/functions/sing-box.sh
	$(INSTALL_DATA) ./files/fw4-input.nft $(1)/usr/share/nftables.d/chain-pre/input/20-sing-box.nft
	$(INSTALL_DATA) ./files/fw4-forward.nft $(1)/usr/share/nftables.d/chain-pre/forward/20-sing-box.nft
	echo '/etc/rc.d/[SK][0-9][0-9]sing-box' >$(1)/lib/upgrade/keep.d/sing-box
endef

$(eval $(call BuildPackage,sing-box))
