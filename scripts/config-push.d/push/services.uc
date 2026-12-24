// push.services: the services a push knows, each by what is its own:
//   check()     fails, naming why, unless the router would take its new files as
//               they are, which it tries without touching the configuration; a
//               service without one has nothing to check;
//   paths()     the paths its push changes, files or directories;
//   write()     puts its new files in place: false, having said why, when one
//               could not be written, which is put back as a failed reload is; a
//               service without one has its files read where the push has them;
//   reload()    has it take its configuration: false when the command that does
//               so fails. Whether the service came back is for settle to tell
//               (push.daemons);
//   off()       what its new files switched off, whose daemons may have stopped
//               (push.daemons, staying); a service without one switches none off;
//   back()      whether its own check passes after its reload;
//   restored()  has it take back its saved files, where reload() would not do;
//   finished()  what follows a push it came back from, if anything does.
'use strict';

import { uci_service } from 'push.uci';
import network from 'push.services.network';
import pods from 'push.services.pods';
import proxy from 'push.services.proxy';
import smb from 'push.services.smb';
import tailscale from 'push.services.tailscale';

const SERVICES = { network, pods, proxy, smb, tailscale };

// service_of(name): the service of that name; one without an entry of its own is
// the uci configuration of that name.
export function service_of(name) {
	return SERVICES[name] ?? uci_service(name);
}
