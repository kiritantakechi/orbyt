// push.services.pods: the Pods' declarations.
'use strict';

import { glob, stat } from 'fs';
import { NEW } from 'push.files';
import { basename, failed, output, quoted, run } from 'push.shell';

// Where orbyt-containers takes the declarations from.
const PODS = '/mnt/data/containers/pods';

// pods_running(): every declared Pod runs.
function pods_running() {
	for (let declaration in glob(`${PODS}/*.yaml`) ?? []) {
		let pod = replace(basename(declaration), /\.yaml$/, '');

		if (output(`podman pod inspect --format '{{.State}}' ${quoted(pod)}`).text != 'Running')
			return false;
	}

	return true;
}

export default {
	paths: () => [ PODS ],
	write: () => run(`mkdir -p ${PODS} && cp ${NEW}/pods/* ${PODS}/`) || failed('pods: cannot write the Pods'),
	reload: () => !stat(PODS) || run('/etc/init.d/orbyt-containers restart'),
	back: pods_running
};
