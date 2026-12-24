# bpf-linker (honk-datapath D2): the linker of Rust's eBPF programs.
# rustc emits such a program as LLVM bitcode; bpf-linker links and optimizes
# it and generates the BPF object with LLVM, which must read rustc's bitcode.
# It therefore links rustc's own shared LLVM, which tools/rust installs with it
# (upstream-rust D4): no second LLVM, and none of another version.

include $(TOPDIR)/rules.mk

PKG_NAME:=bpf-linker
PKG_VERSION:=0.11.0
PKG_RELEASE:=2

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://codeload.github.com/aya-rs/bpf-linker/tar.gz/refs/tags/v$(PKG_VERSION)?
PKG_HASH:=e32948056bd2604cdcc7fb384155feaf52f05512e02f4e8a7368af48e22f30f2

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=MIT Apache-2.0
PKG_LICENSE_FILES:=LICENSE-MIT LICENSE-APACHE

PKG_HOST_ONLY:=1
PKG_FILE_DEPENDS:=$(CURDIR)/../cargo.mk

include $(INCLUDE_DIR)/host-build.mk
include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/rust-host-build.mk
include ../cargo.mk

# LLVM 23, the one rustc links, under the name bpf-linker's build looks for
# it by; it is loaded from where rustc has it. bpf-linker's own cargo
# configuration names clang as the linker on Linux; the host compiler links it,
# as it does the other host tools.
RUST_HOST_FEATURES:=llvm-23
LLVM_DIR:=$(HOST_BUILD_DIR)/llvm
CARGO_HOST_VARS+= \
	LLVM_PREFIX=$(LLVM_DIR) \
	RUSTFLAGS="-Clink-arg=-Wl,-rpath,$(STAGING_DIR_HOST)/lib" \
	CARGO_TARGET_$(subst -,_,$(call toupper,$(RUSTC_HOST_ARCH)))_LINKER=$(HOSTCC_NOCACHE)

define Host/Compile
	$(INSTALL_DIR) $(LLVM_DIR)/lib
	ln -sf $(STAGING_DIR_HOST)/lib/libLLVM.so.*-rust-$(RUST_VERSION)-* $(LLVM_DIR)/lib/libLLVM.so
	$(call Host/Compile/Cargo)
endef

define Package/bpf-linker
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=Linker of eBPF programs written in Rust
  URL:=https://github.com/aya-rs/bpf-linker
  BUILDONLY:=1
endef

define Package/bpf-linker/description
  bpf-linker links eBPF programs that rustc emitted as LLVM bitcode into
  BPF objects, with the LLVM that rustc itself links.
endef

$(eval $(call RustBinHostBuild))
$(eval $(call HostBuild))
$(eval $(call BuildPackage,bpf-linker))
