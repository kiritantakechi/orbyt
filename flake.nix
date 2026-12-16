{
  description = "Orbyt: reproducible OpenWrt build environment for the boards of boards/";

  inputs = {
    # Stable base for the build environment: the host tools behind the cached toolchain.
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";
    # Newest uv and emulator tools (qemu, dtc, u-boot-tools); never part of the build.
    nixpkgs-unstable.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
  };

  outputs =
    { nixpkgs, nixpkgs-unstable, ... }:
    let
      linuxSystems = [
        "x86_64-linux"
        "aarch64-linux"
      ];
      # Nixpkgs builds nothing for Intel Macs since 26.11.
      darwinSystems = [ "aarch64-darwin" ];
      forSystems =
        systems: f:
        nixpkgs.lib.genAttrs systems (
          system: f nixpkgs.legacyPackages.${system} nixpkgs-unstable.legacyPackages.${system}
        );

      # The ucode the `ucode` check compiles the device's ucode with
      # (static-checks D3): the commit OpenWrt's package/utils/ucode pins
      # (2026-12-13), as nixpkgs' of 2025-05 refuses what the image's takes.
      # nixpkgs builds no ucode for macOS, so the check runs on Linux alone.
      checkUcode =
        pkgs:
        pkgs.ucode.overrideAttrs {
          version = "0-unstable-2026-12-13";
          src = pkgs.fetchFromGitHub {
            owner = "ucode-lang";
            repo = "ucode";
            rev = "fda347dd78e9e5be0bc52ec64ee8b99103ee4cbe";
            hash = "sha256-8cHwhVO5I0QOkOYFXcAJZTCr+Bpzwg8Vhsr423vaI/g=";
          };
          # nixpkgs' backports, which this commit already has.
          patches = [ ];
        };

      # Orchestration and code standards (just check / just fmt), on every host.
      qualityTools =
        pkgs: unstable:
        with pkgs;
        [
          just
          git
          jq
          # the build workflow's path list, which scripts/lib/runs.sh reads
          yq-go
          shellcheck
          shfmt
          nixfmt
          actionlint
          editorconfig-checker
          gitleaks
          # releases and the checks of the repository's GitHub settings
          gh
          # the host stage's toolchain in the registry (scripts/toolchain-pull.sh)
          oras
          # the release keys (scripts/release-keys.sh), on Linux and macOS
          openssl
          # the private configuration: secrets encrypted to an age key
          sops
          age
          unstable.uv
          # the LuCI apps' JavaScript, the workflows' security and the specs
          # (static-checks D2, D4, D5)
          eslint
          zizmor
          unstable.openspec
          # Orbyt's Rust daemons, at their minimum supported Rust
          # (crates/Cargo.toml; rust-daemons D6)
          rustc
          cargo
          clippy
          rustfmt
        ]
        ++ lib.optional stdenv.hostPlatform.isLinux (checkUcode pkgs);

      # Everything OpenWrt's include/prereq-build.mk checks for, plus what U-Boot,
      # the kernel (BTF via the in-tree pahole) and the BPF host toolchain need.
      buildPackages =
        pkgs:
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
        in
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

      buildProfile = ''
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

      # The emulator: QEMU for aarch64 guests only, without the display, audio and
      # storage backends the tests never use, and with the fixes in patches/qemu
      # (sdhci-pci lost its BAR on loadvm, which the tests do between every two).
      emulatorQemu =
        unstable:
        (unstable.qemu.override {
          minimal = true;
          enableTools = true;
          # option ROMs, which PCI devices such as virtio-net-pci load
          enableBlobs = true;
          hostCpuTargets = [ "aarch64-softmmu" ];
        }).overrideAttrs
          (old: {
            patches = (old.patches or [ ]) ++ nixpkgs.lib.filesystem.listFilesRecursive ./patches/qemu;
          });

      # The tests' ACME server: Pebble with the fixes in patches/pebble (at
      # PEBBLE_AUTHZREUSE=0 it reused one valid authorization in 100, so an
      # order went without its challenge; an ARI renewal of a certificate
      # whose serial has its top bit set found no certificate to replace, so
      # one renewal in 256 failed).
      testPebble =
        pkgs:
        pkgs.pebble.overrideAttrs (old: {
          patches = (old.patches or [ ]) ++ nixpkgs.lib.filesystem.listFilesRecursive ./patches/pebble;
        });

      # The release signing tools (r4s-release-pipeline D2), which the sign job
      # runs and the tests sign with.
      signTools = pkgs: import ./nix/sign-tools.nix { inherit pkgs; };

      # System tests: emulator, image extraction, network sandbox peers (the
      # emulated ISP and internet, the services' peers), and the shared libraries
      # that uv-managed Python and manylinux wheels expect in an FHS layout. The
      # test environment holds the build's packages as well (environmentsFor).
      testPackages =
        pkgs: unstable:
        [
          unstable.uv
          (emulatorQemu unstable)
          unstable.dtc
          unstable.ubootTools
          # The images' EROFS is written by the tree's mkfs.erofs (1.9.4); the
          # reader is at least as new: 26.05's 1.9.1 cannot extract its packed
          # fragments (nixpkgs-2605 D3).
          unstable.erofs-utils
        ]
        ++ (with pkgs; [
          stdenv.cc.cc.lib
          # the build workflow's path list, which scripts/lib/runs.sh reads for
          # the release and cache scripts the tests run
          yq-go
          # boot partition reading (debugfs) and the network sandbox
          e2fsprogs
          iproute2
          iputils
          procps
          tcpdump
          dnsmasq
          # LAN clients take their address over DHCP; only this applet of
          # busybox, which would otherwise shadow coreutils in the FHS.
          (writeShellScriptBin "udhcpc" ''exec ${busybox}/bin/busybox udhcpc "$@"'')
          # the ISP: PPPoE in user mode, router advertisements, prefix delegation
          rp-pppoe
          ppp
          radvd
          kea
          # the internet: a socks5 exit and bulk transfers
          microsocks
          iperf3
          # the services' peers (r4s-services D10): a container registry and its
          # image tools, a tailnet's control server and a node, the WireGuard
          # peer's tools (its tunnel is the host kernel's) and an SMB client; the
          # registry's and headscale's test CA is the build's openssl
          distribution
          skopeo
          headscale
          tailscale
          wireguard-tools
          samba
          # an ACME certificate authority (acme-certificates D8): Let's Encrypt's
          # test server
          (testPebble pkgs)
          # the release pipeline (r4s-release-pipeline D7): the signing tools the
          # sign job uses, the tests signing with keys of their own; the private
          # configuration's tools, and a secret scanner for its history
          (signTools pkgs)
          sops
          age
          gitleaks
          # the web pages drawn in a browser (general-tests D5): Playwright, a
          # Python dependency of the tests, drives it by its path
          chromium
        ])
        ++ testSsh pkgs;

      # ssh and scp with a fixed configuration instead of the host's: the router's
      # host key changes with every fresh image, and inside the test sandbox the
      # host's configuration files may belong to an unmapped user, which OpenSSH
      # refuses to read. OpenSSH's other tools, ssh-keygen for the harness's key
      # and the configuration push tests' keys among them, come as they are,
      # below the two wrappers.
      testSsh =
        pkgs:
        let
          config = pkgs.writeText "orbyt-test-ssh-config" ''
            Host *
              StrictHostKeyChecking no
              UserKnownHostsFile /dev/null
              LogLevel ERROR
          '';
        in
        map (tool: pkgs.writeShellScriptBin tool ''exec ${pkgs.openssh}/bin/${tool} -F ${config} "$@"'') [
          "ssh"
          "scp"
        ]
        ++ [ (pkgs.lib.lowPrio pkgs.openssh) ];

      # Fingerprint of everything that shapes host-built tools and the cross
      # toolchain: the build package set and the build profile. The toolchain
      # cache key uses it, so editing test or quality tooling never invalidates
      # the cached toolchain.
      buildInputsId =
        pkgs:
        pkgs.writeText "orbyt-build-inputs" (
          nixpkgs.lib.concatLines (map toString (buildPackages pkgs)) + buildProfile
        );

      fhsFor =
        pkgs:
        {
          name,
          kind,
          packages,
          profile ? "",
        }:
        pkgs.buildFHSEnv {
          inherit name;
          targetPkgs = _: packages;
          profile =
            buildProfile
            + ''
              export ORBYT_BUILD_INPUTS=${buildInputsId pkgs}
              export ORBYT_FHS=${kind}
            ''
            + profile;
          runScript = "bash";
        };

      # quality: code standards only (just check / just fmt), identical on every host.
      qualityShell = pkgs: unstable: pkgs.mkShellNoCC { packages = qualityTools pkgs unstable; };

      # The test environment is a superset of the build environment, so scripts
      # that only need the build environment also run inside the test one.
      environmentsFor = pkgs: unstable: {
        orbyt-build-fhs = fhsFor pkgs {
          name = "orbyt-build-fhs";
          kind = "build";
          packages = buildPackages pkgs;
        };
        orbyt-test-fhs = fhsFor pkgs {
          name = "orbyt-test-fhs";
          kind = "test";
          packages = buildPackages pkgs ++ testPackages pkgs unstable;
          # The browser's fonts (general-tests D5). The host's fontconfig looks in
          # the FHS's /usr, which holds none, and Chromium aborts on the first text
          # it finds no font for. DejaVu Sans Mono has Menlo's metrics: a page's
          # monospace is as wide as on a Mac.
          profile = ''
            export FONTCONFIG_FILE=${pkgs.makeFontsConf { fontDirectories = [ pkgs.dejavu_fonts ]; }}
          '';
        };
      };
    in
    {
      packages = forSystems linuxSystems (
        pkgs: unstable:
        let
          environments = environmentsFor pkgs unstable;
        in
        environments
        // {
          default = environments.orbyt-build-fhs;
          # `nix run .#sign-tools`
          sign-tools = signTools pkgs;
          # What the jobs that emulate take and no binary cache holds, the tests'
          # patched QEMU and Pebble: CI builds it once per run and hands it to
          # them (tooling-hygiene D3).
          emulator = pkgs.linkFarmFromDrvs "orbyt-emulator" [
            (emulatorQemu unstable)
            (testPebble pkgs)
          ];
        }
      );

      # quality:  the code standards (qualityShell).
      # build:    quality plus, on Linux, the build environment; CI's build jobs,
      #           which then never build the emulator.
      # default:  quality plus, on Linux, the build and test environments.
      devShells =
        forSystems linuxSystems (
          pkgs: unstable:
          let
            quality = qualityShell pkgs unstable;
            environments = environmentsFor pkgs unstable;
          in
          {
            inherit quality;
            build = pkgs.mkShellNoCC {
              inputsFrom = [ quality ];
              packages = [ environments.orbyt-build-fhs ];
            };
            default = pkgs.mkShellNoCC {
              inputsFrom = [ quality ];
              packages = builtins.attrValues environments;
            };
          }
        )
        // forSystems darwinSystems (
          pkgs: unstable:
          let
            quality = qualityShell pkgs unstable;
          in
          {
            # macOS runs the code standards and orchestration, never a build or a test.
            inherit quality;
            default = quality;
          }
        );

      formatter = forSystems (linuxSystems ++ darwinSystems) (pkgs: _: pkgs.nixfmt);
    };
}
