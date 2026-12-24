// push.services.pods: the Pods' declarations.
'use strict';

import { basename, glob } from 'fs';
import { NEW, dropped, files, put } from 'push.files';
import { fail, failed, output, quoted, run } from 'push.shell';

// The program that makes what runs what is declared, and where it takes the
// declarations from, on the data disk.
const CONTAINERS = '/usr/sbin/orbyt-containers';
const PODS = '/mnt/data/containers/pods';
const MOUNTED = '. /lib/functions/orbyt-data.sh && orbyt_data_mounted';

// pods_running(): every declared Pod runs.
function pods_running() {
	for (let declaration in glob(`${PODS}/*.yaml`)) {
		let pod = replace(basename(declaration), /\.yaml$/, '');

		if (output(`podman pod inspect --format '{{.State}}' ${quoted(pod)}`).text != 'Running')
			return false;
	}

	return true;
}

export default {
	check: () => run(MOUNTED) || fail('pods: the data disk, which holds the Pods, is not mounted'),

	paths: () => map([ ...files('pods'), ...dropped('pods') ], (file) => `${PODS}/${file}`),

	// A declaration that left the repository leaves the disk, and its Pod goes
	// when the declarations are applied.
	write: function() {
		let written = run(`mkdir -p ${PODS}`);

		for (let file in files('pods'))
			written = written && put(`${PODS}/${file}`,
				(made) => run(`cp ${quoted(`${NEW}/pods/${file}`)} ${quoted(made)}`));

		for (let file in dropped('pods'))
			written = written && run(`rm -f ${quoted(`${PODS}/${file}`)}`);

		return written || failed('pods: cannot write the declarations');
	},

	// The images are pulled meanwhile, for as long as that takes; the Pods whose
	// declaration did not change run on.
	reload: () => run(`${CONTAINERS} apply`),
	back: pods_running
};
