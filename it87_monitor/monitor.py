import hashlib
import json
import lzma
import os
import platform
import re
import signal
import subprocess
import tempfile
import threading
import urllib.request
from pathlib import Path

import paho.mqtt.client as mqtt

KERNEL = "6.18.58-haos"
BASE = "https://github.com/alexseuf/haos-it87-nuc/releases/download/18.4/"
MODULES = (
    ("hwmon_vid", "hwmon-vid", "7c079e7031c8d4b7cafe37a0cabd5aa32e686cf1f97f685b84017a2ef4b02f9f"),
    ("it87", "it87", "9a11207af460f117a52e5371843f0256aee7fa924d16ad39cd6290d41732a7b5"),
)
STOP = threading.Event()
INTERVAL = 60
PREFIX = "haos_it87"
PATTERN = re.compile(r"(temp|fan|in)([0-9]+)_input|pwm([0-9]+)")


def compatible():
    return platform.machine() == "x86_64" and platform.release() == KERNEL


def loaded(name):
    return Path("/sys/module", name).exists()


def prepare(directory):
    paths = {}
    for name, asset, digest in MODULES:
        url = BASE + asset + "_18.4_generic_x86_64.ko.xz"
        with urllib.request.urlopen(url, timeout=30) as response:
            data = response.read(1024 * 1024 + 1)
        if len(data) > 1024 * 1024 or hashlib.sha256(data).hexdigest() != digest:
            raise RuntimeError("Module checksum mismatch: " + name)
        path = Path(directory, name + ".ko")
        path.write_bytes(lzma.decompress(data))
        magic = subprocess.check_output(["modinfo", "-F", "vermagic", str(path)], text=True).strip()
        if magic != KERNEL + " SMP preempt mod_unload":
            raise RuntimeError("Unexpected vermagic: " + magic)
        paths[name] = path
    return paths


def sensors(root=Path("/sys/class/hwmon")):
    for directory in sorted(root.glob("hwmon*")):
        try:
            if (directory / "name").read_text().strip() != "it8607":
                continue
        except OSError:
            continue
        for path in sorted(directory.iterdir()):
            match = PATTERN.fullmatch(path.name)
            if not match:
                continue
            try:
                raw = int(path.read_text().strip())
            except (OSError, ValueError):
                continue
            kind = match.group(1) or "pwm"
            unit, scale, device_class = {
                "temp": ("°C", 1000, "temperature"),
                "fan": ("rpm", 1, None),
                "in": ("V", 1000, "voltage"),
                "pwm": ("%", 2.55, None),
            }[kind]
            yield path.name, round(raw / scale, 3), unit, device_class


def broker():
    req = urllib.request.Request("http://supervisor/services/mqtt",
        headers={"Authorization": "Bearer " + os.environ["SUPERVISOR_TOKEN"]})
    with urllib.request.urlopen(req, timeout=15) as response:
        return json.load(response)["data"]


def publish_checked(client, topic, payload, retain=False):
    info = client.publish(topic, payload, qos=1, retain=retain)
    if info.rc != mqtt.MQTT_ERR_SUCCESS:
        raise RuntimeError(f"MQTT publish failed: {topic}: {info.rc}")
    info.wait_for_publish(timeout=10)
    if not info.is_published():
        raise RuntimeError(f"MQTT PUBACK timeout: {topic}")


def publish(client, key, value, unit=None, device_class=None):
    topic = PREFIX + "/" + key
    config = {"name": key, "unique_id": PREFIX + "_" + key,
              "state_topic": topic, "availability_topic": PREFIX + "/availability",
              "expire_after": 3 * INTERVAL,
              "device": {"identifiers": [PREFIX], "name": "IT8607E Hardware Monitor"}}
    if unit:
        config.update(unit_of_measurement=unit, state_class="measurement")
    if device_class:
        config["device_class"] = device_class
    publish_checked(client, "homeassistant/sensor/" + PREFIX + "/" + key + "/config",
                    json.dumps(config), retain=True)
    publish_checked(client, topic, str(value))


def main():
    global INTERVAL
    options = json.loads(Path("/data/options.json").read_text())
    INTERVAL = int(options["interval"])
    if not 10 <= INTERVAL <= 3600:
        raise ValueError("Invalid interval")
    owned = []
    client = None
    try:
        if options["enable_module_loading"]:
            if STOP.is_set():
                return
            if not compatible():
                raise RuntimeError("Unsupported kernel or architecture; refusing module load")
            if Path("/proc/sys/kernel/modules_disabled").read_text().strip() != "0":
                raise RuntimeError("Kernel module loading disabled")
            with tempfile.TemporaryDirectory() as directory:
                paths = prepare(directory)
                for name, _, _ in MODULES:
                    if STOP.is_set():
                        return
                    if not loaded(name):
                        subprocess.run(["insmod", str(paths[name])], check=True)
                        owned.append(name)
        settings = ({"host": options["mqtt_host"], "port": options.get("mqtt_port", 1883),
                     "username": options.get("mqtt_username"), "password": options.get("mqtt_password")}
                    if options.get("mqtt_host") else broker())
        print("MQTT broker:", settings["host"], settings["port"])
        modern = hasattr(mqtt, "CallbackAPIVersion")
        client = (mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=PREFIX)
                  if modern else mqtt.Client(client_id=PREFIX))
        if settings.get("username"):
            client.username_pw_set(settings["username"], settings.get("password"))
        client.will_set(PREFIX + "/availability", "offline", qos=1, retain=True)
        connected = threading.Event()
        def on_connect(client, userdata, flags, reason_code, properties=None):
            if reason_code == 0:
                connected.set()
            else:
                print("MQTT connection refused:", reason_code)
        def on_disconnect(client, userdata, *args):
            connected.clear()
        client.on_connect = on_connect
        client.on_disconnect = on_disconnect
        client.connect(settings["host"], int(settings["port"]), 60)
        client.loop_start()
        if not connected.wait(15):
            raise RuntimeError("MQTT connection not acknowledged")
        print("MQTT connected; module loading enabled:", options["enable_module_loading"])
        while not STOP.is_set():
            if not connected.wait(2):
                continue
            publish(client, "kernel", platform.release())
            publish(client, "compatible", str(compatible()).lower())
            publish(client, "driver", "loaded" if loaded("it87") else "not loaded")
            readings = list(sensors())
            if options["enable_module_loading"] and not readings:
                raise RuntimeError("No IT8607 sensor readings after module load")
            for key, value, unit, cls in readings:
                publish(client, key, value, unit, cls)
            publish_checked(client, PREFIX + "/availability", "online", retain=True)
            print("Broker acknowledged discovery and state for", len(readings), "hardware readings")
            STOP.wait(INTERVAL)
    finally:
        if client:
            try:
                client.publish(PREFIX + "/availability", "offline", qos=1, retain=True).wait_for_publish(timeout=5)
                client.disconnect()
                client.loop_stop()
            except Exception as exc:
                print("MQTT cleanup:", exc)
        for name in reversed(owned):
            result = subprocess.run(["rmmod", name], check=False)
            if result.returncode:
                print("WARNING: could not unload", name)


if __name__ == "__main__":
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: STOP.set())
    main()
