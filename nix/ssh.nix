# ssh and scp with a fixed configuration instead of the host's: the router's
# host key changes with every fresh image, and inside the test sandbox the
# host's configuration files may belong to an unmapped user, which OpenSSH
# refuses to read. OpenSSH's other tools, ssh-keygen for the harness's key and
# the configuration push tests' keys among them, come as they are, below the two
# wrappers.
{ pkgs }:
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
++ [ (pkgs.lib.lowPrio pkgs.openssh) ]
