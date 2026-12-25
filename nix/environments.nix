# The build and test environments, in the FHS layout OpenWrt's host tools, and
# the tests' prebuilt wheels, expect. The test environment is a superset of the
# build environment, so scripts that only need the build environment also run
# inside the test one.
{ pkgs, unstable }:
let
  build = import ./build-tools.nix { inherit pkgs; };

  fhs =
    {
      kind,
      packages ? [ ],
      profile ? "",
    }:
    pkgs.buildFHSEnv {
      name = "orbyt-${kind}-fhs";
      targetPkgs = _: build.packages ++ packages;
      profile = ''
        ${build.profile}export ORBYT_BUILD_INPUTS=${build.inputsId}
        export ORBYT_FHS=${kind}
        ${profile}'';
      runScript = "bash";
    };
in
{
  orbyt-build-fhs = fhs { kind = "build"; };

  orbyt-test-fhs = fhs {
    kind = "test";
    inherit (import ./test-tools.nix { inherit pkgs unstable; }) packages;
    # The browser's fonts (general-tests D5). The host's fontconfig looks in the
    # FHS's /usr, which holds none, and Chromium aborts on the first text it
    # finds no font for. DejaVu Sans Mono has Menlo's metrics: a page's monospace
    # is as wide as on a Mac.
    profile = ''
      export FONTCONFIG_FILE=${pkgs.makeFontsConf { fontDirectories = [ pkgs.dejavu_fonts ]; }}
    '';
  };
}
