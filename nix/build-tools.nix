# The build environment's packages and the profile that goes with them:
# everything OpenWrt's include/prereq-build.mk checks for, plus what U-Boot, the
# kernel (BTF via the in-tree pahole) and the BPF host toolchain need.
{ pkgs }:
let
  # Host LLVM for BPF objects (CONFIG_BPF_TOOLCHAIN_HOST). Unwrapped clang:
  # the Nix cc-wrapper would inject hardening flags invalid for -target bpf.
  llvm = pkgs.llvmPackages_23;
  # Host packages built with LTO into static libraries (package/system/apk
  # uses meson -Db_lto=true) need an LTO-aware archiver. Distribution
  # binutils load GCC's LTO plugin automatically; the Nix binutils does
  # not, and the gcc wrapper does not ship gcc-ar/gcc-nm/gcc-ranlib, so
  # expose the unwrapped ones without shadowing the wrapped gcc.
  gccLtoTools =
    map (tool: pkgs.writeShellScriptBin "gcc-${tool}" ''exec ${pkgs.gcc.cc}/bin/gcc-${tool} "$@"'')
      [
        "ar"
        "nm"
        "ranlib"
      ];

  packages =
    with pkgs;
    [
      bash
      coreutils
      findutils
      diffutils
      gnugrep
      gnused
      gawk
      gnutar
      gnumake
      gnupatch
      util-linux
      which
      file
      time
      bc
      cpio
      rsync
      wget
      curl
      git
      unzip
      zip
      gzip
      bzip2
      xz
      zstd
      perl
      (python3.withPackages (ps: [
        ps.setuptools
        ps.pyelftools
      ]))
      gcc
      # The gcc wrapper finds libc headers through -isystem, but configure
      # scripts that search the filesystem (CMake find_path for iconv.h in
      # tools/cmake) need them in /usr/include.
      glibc.dev
      binutils
      pkg-config
      bison
      flex
      gettext
      swig
      quilt
      ncurses
      ncurses.dev
      zlib
      zlib.dev
      openssl
      openssl.dev
      just
      jq
      llvm.clang-unwrapped
      llvm.llvm
      # Bootstraps OpenWrt's host Go (CONFIG_GOLANG_EXTERNAL_BOOTSTRAP_ROOT,
      # its GOROOT is /usr/share/go in the FHS), on every host architecture.
      go
      # The compiler cache of Rust packages (CONFIG_RUST_SCCACHE), as ccache is
      # C's and Go's own build cache Go's (build-acceleration D6).
      sccache
      # doona, honk's web UI, built from source (honk-datapath D3): Node runs
      # the pnpm its package fetches, hash-verified, and brotli precompresses
      # its assets as doona's own packaging does.
      nodejs_26
      brotli
    ]
    ++ gccLtoTools;

  profile = ''
    # OpenWrt host tools do not build cleanly with the Nix hardening flags.
    export NIX_HARDENING_ENABLE=
    # LTO-aware archiver for host builds (see gccLtoTools); target builds
    # set their own AR/NM/RANLIB from the cross toolchain.
    export AR=gcc-ar NM=gcc-nm RANLIB=gcc-ranlib
    # bubblewrap runs us in a user namespace where chown to an unmapped
    # uid fails with EINVAL. fakeroot tries the real chown first and only
    # ignores EPERM, so rootfs installation (apk under fakeroot) failed
    # with "failed to preserve owner". Make fakeroot skip the real chown.
    export FAKEROOTDONTTRYCHOWN=1
  '';
in
{
  inherit packages profile;

  # Fingerprint of everything that shapes host-built tools and the cross
  # toolchain: the packages and the profile. The toolchain cache key uses it, so
  # editing test or quality tooling never invalidates the cached toolchain.
  inputsId = pkgs.writeText "orbyt-build-inputs" (
    pkgs.lib.concatLines (map toString packages) + profile
  );
}
