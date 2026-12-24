# honk (honk-datapath D1-D8, honk-router-traffic): the eBPF transparent proxy,
# bound to the LAN side and the WAN, built from source. Its eBPF objects are
# built first, with the host rustc (build-std, admitted by RUSTC_BOOTSTRAP) and
# bpf-linker, which links the same LLVM; honk-core embeds them (patch 001) and
# doona, the web UI (D3).

include $(TOPDIR)/rules.mk

PKG_NAME:=honk
# apk spells the beta prerelease with _beta; HONK_TAG is the upstream tag.
PKG_VERSION:=0.1.0_beta8
PKG_RELEASE:=1
HONK_TAG:=v0.1.0-beta.8
HONK_COMMIT:=a0d602b353ab565babcc724d18dbaa9d49783c53

PKG_SOURCE:=$(PKG_NAME)-$(patsubst v%,%,$(HONK_TAG)).tar.gz
PKG_SOURCE_URL:=https://codeload.github.com/daeuniverse/honk/tar.gz/refs/tags/$(HONK_TAG)?
PKG_HASH:=4733b6840d6d28dec85d8842e269af0a1652f8ce7bdd0c693434e28c25039647
PKG_BUILD_DIR:=$(BUILD_DIR)/$(PKG_NAME)-$(patsubst v%,%,$(HONK_TAG))

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=GPL-3.0-only
PKG_LICENSE_FILES:=LICENSE

PKG_BUILD_DEPENDS:=bpf-linker/host doona/host
PKG_BUILD_PARALLEL:=1
# honk-core embeds what they build, the eBPF objects bpf-linker links and doona:
# honk is built again when their packages change.
PKG_FILE_DEPENDS:=$(CURDIR)/../../devel/cargo.mk $(CURDIR)/../../devel/bpf-linker $(CURDIR)/../doona

# The Clash API is left out (D8); jemalloc and REALITY (rprx) are honk's own
# defaults.
RUST_PKG_FEATURES:=ebpf,native-ui,jemalloc,rprx

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/rust-package.mk
include ../../devel/cargo.mk

define Package/honk
  SECTION:=net
  CATEGORY:=Network
  SUBMENU:=Web Servers/Proxies
  TITLE:=Transparent proxy in eBPF, for the LAN and the router
  URL:=https://github.com/daeuniverse/honk
  DEPENDS:=@(aarch64||x86_64) $(RUST_PKG_DEPENDS) +libstdcpp +orbyt-proxy +bpftool \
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

# honk's own script builds the eBPF objects and writes the receipts that
# honk-core's build checks before it embeds them: both read which Rust built
# them from HONK_EBPF_TOOLCHAIN (patch 001).
HONK_EBPF_OBJECTS:=$(PKG_BUILD_DIR)/crates/honk-ebpf/target/bpfel-unknown-none/release/prebuilt
HONK_EBPF_VARS:=HONK_EBPF_TOOLCHAIN=$(RUST_VERSION)

# Apart from the target build: the objects take the host builds' variables
# (sccache, the crates cargo keeps) and none of rust-package.mk's, which would
# override crates/honk-ebpf's own. The crate uses no unstable feature;
# RUSTC_BOOTSTRAP only admits build-std.
define Build/Compile/Ebpf
	$(CARGO_HOST_CONFIG_VARS) $(HONK_EBPF_VARS) RUSTC_BOOTSTRAP=1 \
		sh $(PKG_BUILD_DIR)/ci/ebpf-objects.sh build legacy-tc
endef

# bindgen (boring-sys) reads the target's headers through the host libclang,
# with the include directories of the target's C++ compiler, which it names
# once it is built: these expand when honk compiles, not when this file is read.
HONK_CXX_INCLUDES=$(shell $(TARGET_CXX_NOCACHE) -E -x c++ -v /dev/null 2>&1 | \
	sed -n '/search starts here:/,/End of search list/{/^ /s/^ */-isystem /p}')
HONK_BINDGEN_ARGS=--target=$(REAL_GNU_TARGET_NAME) --sysroot=$(TOOLCHAIN_DIR) \
	$(or $(strip $(HONK_CXX_INCLUDES)),$(error $(TARGET_CXX_NOCACHE) names no include directories for bindgen))

# honk names the tag and the commit it is built from, not the commit of the git
# checkout around the build directory.
CARGO_PKG_VARS+= \
	TARGET_CXX=$(TARGET_CXX_NOCACHE) \
	BINDGEN_EXTRA_CLANG_ARGS="$(HONK_BINDGEN_ARGS)" \
	$(HONK_EBPF_VARS) \
	HONK_EBPF_PREBUILT_DIR=$(HONK_EBPF_OBJECTS) \
	HONK_DOONA_DIR=$(STAGING_DIR_HOSTPKG)/share/doona/doona \
	HONK_SOURCE_SHA=$(HONK_COMMIT) \
	GITHUB_REF=refs/tags/$(HONK_TAG) \
	GIT_CEILING_DIRECTORIES=$(BUILD_DIR)

define Build/Compile
	$(call Build/Compile/Ebpf)
	$(call Build/Compile/Cargo,crates/honk-core,--no-default-features)
endef

# What an upgrade keeps of honk (firmware-hygiene D7): whether it starts at
# boot, which the config push decides: its rc.d links. Its configuration is
# rendered anew at every start, from the proxy's model, which orbyt-proxy's
# list keeps, into a directory of root's alone: it holds the nodes'
# credentials.
define Package/honk/install
	$(INSTALL_DIR) $(1)/usr/bin $(1)/usr/libexec $(1)/etc/config $(1)/etc/honk \
		$(1)/etc/init.d $(1)/etc/capabilities $(1)/etc/healthcheck.d $(1)/etc/sysctl.d \
		$(1)/lib/functions $(1)/lib/upgrade/keep.d
	chmod 0700 $(1)/etc/honk
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/bin/honk-core $(1)/usr/bin/
	$(INSTALL_BIN) ./files/honk-start $(1)/usr/libexec/honk-start
	$(INSTALL_CONF) ./files/uci-config $(1)/etc/config/honk
	$(INSTALL_BIN) ./files/init $(1)/etc/init.d/honk
	$(INSTALL_DATA) ./files/capabilities.json $(1)/etc/capabilities/honk.json
	$(INSTALL_BIN) ./files/healthcheck $(1)/etc/healthcheck.d/50-honk
	$(INSTALL_DATA) ./files/sysctl.conf $(1)/etc/sysctl.d/20-honk.conf
	$(INSTALL_DATA) ./files/honk.sh $(1)/lib/functions/honk.sh
	echo '/etc/rc.d/[SK][0-9][0-9]honk' >$(1)/lib/upgrade/keep.d/honk
endef

$(eval $(call BuildPackage,honk))
