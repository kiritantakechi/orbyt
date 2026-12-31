# sing-box: default transparent proxy backend using TUN + auto_redirect, driven
# by configurations rendered by orbyt-proxy. Replaces the upstream packages
# feed's sing-box with Orbyt's init script, lifecycle wrapper, and fw4 rules.

include $(TOPDIR)/rules.mk

PKG_NAME:=sing-box
PKG_VERSION:=1.14.12
PKG_RELEASE:=3

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://codeload.github.com/SagerNet/sing-box/tar.gz/v$(PKG_VERSION)?
PKG_HASH:=ea288734cd179247ddf340053c51f67b3cab3fec9ef0cd5cc7a4ab16d81f2c12

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=GPL-3.0-or-later
PKG_LICENSE_FILES:=LICENSE
PKG_CPE_ID:=cpe:/a:sagernet:sing-box

PKG_BUILD_DEPENDS:=golang/host
PKG_BUILD_PARALLEL:=1

GO_PKG:=github.com/sagernet/sing-box
GO_PKG_BUILD_PKG:=$(GO_PKG)/cmd/sing-box
# Enable QUIC (Hysteria, Hysteria2, TUIC, DoQ, DoH3) and uTLS (REALITY and TLS
# fingerprints) with upstream linkname flags; use the system TUN stack without
# gVisor or the legacy Clash API.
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

# unfetched.srs stands for a remote rule-set until it is fetched, as its
# initial_path. It is the compiled form of {"version": 1, "rules": [{"domain":
# ["list.invalid"]}]}: a set without a rule would make sing-box skip every rule
# that names it, with the domains and addresses beside it.
# Preserve sing-box's rc.d enablement links across upgrades; its runtime
# configuration is rendered fresh on start from /etc/orbyt-proxy into a 0700
# root-only directory.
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
	printf 'SRS\001x\332bd\140b\140d\140\140\140\140\140\020\140\140d\140\140\140\140\134\265j\025OJfNbY^\246^Iqf\316\177\006\300\000O\367\007\361' \
		>$(1)/usr/share/sing-box/unfetched.srs
	$(INSTALL_BIN) ./files/init $(1)/etc/init.d/sing-box
	$(INSTALL_DATA) ./files/capabilities.json $(1)/etc/capabilities/sing-box.json
	$(INSTALL_BIN) ./files/healthcheck $(1)/etc/healthcheck.d/50-sing-box
	$(INSTALL_DATA) ./files/sing-box.sh $(1)/lib/functions/sing-box.sh
	$(INSTALL_DATA) ./files/fw4-input.nft $(1)/usr/share/nftables.d/chain-pre/input/20-sing-box.nft
	$(INSTALL_DATA) ./files/fw4-forward.nft $(1)/usr/share/nftables.d/chain-pre/forward/20-sing-box.nft
	echo '/etc/rc.d/[SK][0-9][0-9]sing-box' >$(1)/lib/upgrade/keep.d/sing-box
endef

$(eval $(call BuildPackage,sing-box))
