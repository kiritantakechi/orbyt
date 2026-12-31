// Hardware thermal sensor metrics from /sys/class/hwmon under standard
// node_exporter metric names. A host without registered sensors emits no series.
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
	let chip_name = oneline(dir + 'name');

	if (chip_name != null)
		m_chip({ chip, chip_name }, 1);

	for (let input in (fs.lsdir(dir, 'temp*_input') ?? [])) {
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
