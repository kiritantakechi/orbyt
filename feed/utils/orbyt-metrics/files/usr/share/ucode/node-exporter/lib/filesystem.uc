// Host filesystem capacity and usage metrics under standard node_exporter names,
// queried over ubus from rpcd outside the exporter's mount-isolated jail.
let reply = ubus.call('orbyt-metrics', 'filesystems');

if (type(reply?.filesystems) != 'array')
	return false;

let m_size = gauge('node_filesystem_size_bytes');
let m_free = gauge('node_filesystem_free_bytes');
let m_avail = gauge('node_filesystem_avail_bytes');
let m_files = gauge('node_filesystem_files');
let m_files_free = gauge('node_filesystem_files_free');
let m_readonly = gauge('node_filesystem_readonly');

for (let fs in reply.filesystems) {
	let labels = { device: fs.device, mountpoint: fs.mountpoint, fstype: fs.fstype };

	m_size(labels, fs.size);
	m_free(labels, fs.free);
	m_avail(labels, fs.avail);
	if (fs.files != null)
		m_files(labels, fs.files);
	if (fs.files_free != null)
		m_files_free(labels, fs.files_free);
	m_readonly(labels, fs.readonly);
}
