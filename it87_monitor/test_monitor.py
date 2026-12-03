import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import monitor


class MonitorTests(unittest.TestCase):
    def test_kernel_allowlist(self):
        with patch("monitor.platform.machine", return_value="x86_64"), patch("monitor.platform.release", return_value=monitor.KERNEL):
            self.assertTrue(monitor.compatible())
        with patch("monitor.platform.machine", return_value="aarch64"):
            self.assertFalse(monitor.compatible())
        with patch("monitor.platform.machine", return_value="x86_64"), patch("monitor.platform.release", return_value="other"):
            self.assertFalse(monitor.compatible())

    def test_sensor_conversion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            h = root / "hwmon1"
            h.mkdir()
            for name, value in {"name": "it8607", "temp1_input": "69000", "fan2_input": "703", "in8_input": "3072", "pwm1": "128", "temp2_input": "bad"}.items():
                (h / name).write_text(value)
            self.assertEqual({k: v for k, v, _, _ in monitor.sensors(root)}, {"temp1_input": 69, "fan2_input": 703, "in8_input": 3.072, "pwm1": 50.196})

    def test_bad_checksum(self):
        with tempfile.TemporaryDirectory() as tmp, patch("monitor.urllib.request.urlopen", return_value=io.BytesIO(b"bad")), patch("monitor.subprocess.check_output") as command:
            with self.assertRaisesRegex(RuntimeError, "checksum"):
                monitor.prepare(tmp)
            command.assert_not_called()

    def test_discovery(self):
        import json
        client = Mock()
        monitor.publish(client, "temp1_input", 69, "°C", "temperature")
        topic, payload = client.publish.call_args_list[0].args
        self.assertTrue(topic.startswith("homeassistant/sensor/"))
        config = json.loads(payload)
        self.assertEqual(config["device_class"], "temperature")
        self.assertEqual(config["state_class"], "measurement")
        self.assertEqual(config["expire_after"], 180)
        self.assertEqual(client.publish.call_args_list[1].args[1], "69")


if __name__ == "__main__":
    unittest.main()
