// Temperatures of the hwmon devices, named as node_exporter names them
// (r4s-services D8). On every board, rockchip-thermal registers the SoC's thermal
// zones there; a system without sensors has no series, which is no failure.
const ROOT = '/sys/class/hwmon/';
let chips = fs.lsdir(ROOT);

if (chips == null)
	return false;

let m_chip = gauge('node_hwmon_chip_names');
let m_temp = gauge('node_hwmon_temp_celsius');
let m_crit = gauge('node_hwmon_temp_crit_celsius');
let m_max = gauge('node_hwmon_temp_max_celsius');

for (let chip in chips) {
	let dir = ROOT + chip + '/';

	m_chip({ chip, chip_name: oneline(dir + 'name') }, 1);

	for (let input in fs.lsdir(dir, 'temp*_input')) {
		let sensor = substr(input, 0, -6);

		let temp = oneline(dir + input);

		if (temp != null)
			m_temp({ chip, sensor }, int(temp) / 1000.0);

		let crit = oneline(dir + sensor + '_crit');

		if (crit != null)
			m_crit({ chip, sensor }, int(crit) / 1000.0);

		let max = oneline(dir + sensor + '_max');

		if (max != null)
			m_max({ chip, sensor }, int(max) / 1000.0);
	}
}
