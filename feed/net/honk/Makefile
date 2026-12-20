# honk (honk-datapath D1-D8, honk-router-traffic): the eBPF transparent proxy,
# bound to the LAN side and the WAN, built from source. Its eBPF object is built
# first, with the host rustc (build-std, admitted by RUSTC_BOOTSTRAP) and
# bpf-linker, which links the same LLVM; honk-core embeds it (patch 001) and
# doona, the web UI (D3).
# daeuniverse's feed has a honk package of its own; this one replaces it.

include $(TOPDIR)/rules.mk

PKG_NAME:=honk
# apk spells the beta prerelease with _beta; HONK_TAG is the upstream tag.
PKG_VERSION:=0.1.0_beta7
PKG_RELEASE:=13
HONK_TAG:=v0.1.0-beta.7

PKG_SOURCE:=$(PKG_NAME)-$(patsubst v%,%,$(HONK_TAG)).tar.gz
PKG_SOURCE_URL:=https://codeload.github.com/daeuniverse/honk/tar.gz/refs/tags/$(HONK_TAG)?
PKG_HASH:=0b262b2021b8de2f2bf69359e1184c6d8f279a55f3d076cc9acfd94d05f194e9
PKG_BUILD_DIR:=$(BUILD_DIR)/$(PKG_NAME)-$(patsubst v%,%,$(HONK_TAG))

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=GPL-3.0-only
PKG_LICENSE_FILES:=LICENSE

PKG_BUILD_DEPENDS:=rust/host bpf-linker/host doona/host
PKG_BUILD_PARALLEL:=1
# honk-core embeds what they build, the eBPF object bpf-linker links and doona:
# honk is built again when their packages change.
PKG_FILE_DEPENDS:=$(CURDIR)/../../devel/bpf-linker $(CURDIR)/../doona

# The Clash API is left out (D8); jemalloc and REALITY (rprx) are honk's own
# defaults.
RUST_PKG_FEATURES:=ebpf,native-ui,jemalloc,rprx

include $(INCLUDE_DIR)/package.mk
include $(TOPDIR)/feeds/packages/lang/rust/rust-package.mk

define Package/honk
  SECTION:=net
  CATEGORY:=Network
  SUBMENU:=Web Servers/Proxies
  TITLE:=Transparent proxy in eBPF, for the LAN and the router
  URL:=https://github.com/daeuniverse/honk
  DEPENDS:=@(aarch64||x86_64) $(RUST_ARCH_DEPENDS) +libstdcpp +orbyt-data +orbyt-proxy \
    +flock +bpftool \
    +kmod-veth +kmod-sched-core +kmod-sched-bpf \
    +kmod-nft-core +kmod-nft-queue +kmod-nfnetlink-queue +kmod-nf-conntrack \
    +@KERNEL_DEBUG_INFO_BTF +@KERNEL_CGROUP_BPF
endef

define Package/honk/description
  honk splits traffic by rules in the kernel with eBPF: direct traffic never
  leaves the kernel, proxied traffic goes to its nodes. Orbyt binds it to
  br-lan, podman0, tailscale0 and wg0, and to the WAN that carries the default
  route, so that the router's own traffic goes by its rules too. It is one of
  the proxy's backends; its configuration is rendered from the proxy's model
  by orbyt-proxy. Its web UI, doona, is served by its native API once the
  model enables it.
endef

define Package/honk/conffiles
/etc/config/honk
endef

EBPF_OBJECT:=$(PKG_BUILD_DIR)/target-ebpf/bpfel-unknown-none/release/honk-ebpf

# The eBPF object, apart from the target build: none of rust-package.mk's
# variables (the target, RUSTFLAGS, the release profile) may reach it, or they
# would override crates/honk-ebpf's own (.cargo/config.toml, Cargo.toml); it
# takes the host builds' instead (sccache, the host linker for its build
# scripts). Its crate uses no unstable feature; RUSTC_BOOTSTRAP only admits
# build-std.
define Build/Compile/Ebpf
	cd $(PKG_BUILD_DIR)/crates/honk-ebpf && \
	env -u RUSTFLAGS -u CARGO_BUILD_TARGET -u CARGO_ENCODED_RUSTFLAGS \
		$(CARGO_HOST_CONFIG_VARS) \
		CARGO_TARGET_DIR=$(PKG_BUILD_DIR)/target-ebpf \
		RUSTC_BOOTSTRAP=1 \
		cargo build -v --locked --release \
			-Zbuild-std=core --target bpfel-unknown-none
endef

# bindgen (boring-sys) reads the target's headers through the host libclang,
# with the include directories of the target's C++ compiler, which it names
# once it is built: these expand when honk compiles, not when this file is read.
HONK_CXX_INCLUDES=$(shell $(TARGET_CXX_NOCACHE) -E -x c++ -v /dev/null 2>&1 | \
	sed -n '/search starts here:/,/End of search list/{/^ /s/^ */-isystem /p}')
HONK_BINDGEN_ARGS=--target=$(REAL_GNU_TARGET_NAME) --sysroot=$(TOOLCHAIN_DIR) \
	$(or $(strip $(HONK_CXX_INCLUDES)),$(error $(TARGET_CXX_NOCACHE) names no include directories for bindgen))

CARGO_PKG_VARS+= \
	TARGET_CXX=$(TARGET_CXX_NOCACHE) \
	BINDGEN_EXTRA_CLANG_ARGS="$(HONK_BINDGEN_ARGS)" \
	HONK_PREBUILT_EBPF_OBJECT=$(EBPF_OBJECT) \
	HONK_DOONA_DIR=$(STAGING_DIR_HOSTPKG)/share/doona/doona \
	GITHUB_REF=refs/tags/$(HONK_TAG)

define Build/Compile
	$(call Build/Compile/Ebpf)
	$(call Build/Compile/Cargo,crates/honk-core,--no-default-features)
endef

# What an upgrade keeps of honk (firmware-hygiene D7): whether it starts at
# boot, which the config push decides: the rc.d links, as its init's START and
# STOP name them. Its configuration is rendered anew at every start, from the
# proxy's model, which orbyt-proxy's list keeps, into a directory of root's
# alone: it holds the nodes' credentials.
HONK_START:=$(shell sed -n 's/^START=//p' ./files/init)
HONK_STOP:=$(shell sed -n 's/^STOP=//p' ./files/init)

define Package/honk/install
	$(INSTALL_DIR) $(1)/usr/bin $(1)/usr/libexec $(1)/etc/config $(1)/etc/honk $(1)/etc/init.d $(1)/etc/capabilities $(1)/etc/healthcheck.d $(1)/etc/sysctl.d $(1)/lib/functions $(1)/lib/upgrade/keep.d
	chmod 0700 $(1)/etc/honk
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/bin/honk-core $(1)/usr/bin/
	$(INSTALL_BIN) ./files/honk-start $(1)/usr/libexec/honk-start
	$(INSTALL_CONF) ./files/uci-config $(1)/etc/config/honk
	$(INSTALL_BIN) ./files/init $(1)/etc/init.d/honk
	$(INSTALL_DATA) ./files/capabilities.json $(1)/etc/capabilities/honk.json
	$(INSTALL_BIN) ./files/healthcheck $(1)/etc/healthcheck.d/50-honk
	$(INSTALL_DATA) ./files/sysctl.conf $(1)/etc/sysctl.d/20-honk.conf
	$(INSTALL_DATA) ./files/honk.sh $(1)/lib/functions/honk.sh
	printf '%s\n' /etc/rc.d/S$(HONK_START)honk /etc/rc.d/K$(HONK_STOP)honk \
		>$(1)/lib/upgrade/keep.d/honk
endef

$(eval $(call BuildPackage,honk))
