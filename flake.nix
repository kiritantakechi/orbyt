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
          system:
          f {
            pkgs = nixpkgs.legacyPackages.${system};
            unstable = nixpkgs-unstable.legacyPackages.${system};
          }
        );

      # The code standards alone (just check / just fmt), identical on every host.
      qualityShell =
        { pkgs, unstable }:
        pkgs.mkShellNoCC { packages = import ./nix/quality-tools.nix { inherit pkgs unstable; }; };
    in
    {
      packages = forSystems linuxSystems (
        { pkgs, unstable }:
        let
          environments = import ./nix/environments.nix { inherit pkgs unstable; };
        in
        environments
        // {
          default = environments.orbyt-build-fhs;
          # `nix run .#sign-tools`
          sign-tools = import ./nix/sign-tools.nix { inherit pkgs; };
          # What the jobs that emulate take and no binary cache holds, the tests'
          # patched QEMU and Pebble: CI builds it once per run and hands it to
          # them (tooling-hygiene D3).
          emulator = pkgs.linkFarmFromDrvs "orbyt-emulator" [
            (import ./nix/qemu.nix { pkgs = unstable; })
            (import ./nix/pebble.nix { inherit pkgs; })
          ];
        }
      );

      # quality:  the code standards (qualityShell).
      # build:    quality plus, on Linux, the build environment; CI's build jobs,
      #           which then never build the emulator.
      # default:  quality plus, on Linux, the build and test environments.
      devShells =
        forSystems linuxSystems (
          { pkgs, unstable }:
          let
            quality = qualityShell { inherit pkgs unstable; };
            environments = import ./nix/environments.nix { inherit pkgs unstable; };
            shellWith =
              packages:
              pkgs.mkShellNoCC {
                inputsFrom = [ quality ];
                inherit packages;
              };
          in
          {
            inherit quality;
            build = shellWith [ environments.orbyt-build-fhs ];
            default = shellWith (builtins.attrValues environments);
          }
        )
        // forSystems darwinSystems (
          { pkgs, unstable }:
          let
            quality = qualityShell { inherit pkgs unstable; };
          in
          {
            # macOS runs the code standards and orchestration, never a build or a test.
            inherit quality;
            default = quality;
          }
        );

      formatter = forSystems (linuxSystems ++ darwinSystems) ({ pkgs, ... }: pkgs.nixfmt);
    };
}
