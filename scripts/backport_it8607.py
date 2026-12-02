#!/usr/bin/env python3
"""Backport Ismael Ojeda Perez's IT8607E support (GPL-2.0 kernel code).
Reference: https://lists.openwall.net/linux-kernel/2026/11/02/10
Use the target tree's IT8603E descriptor, including PWM mapping fields
when present. Abort rather than guess if source layout changes.
"""
import pathlib
import re
import sys

p = pathlib.Path(sys.argv[1]) / "drivers/hwmon/it87.c"
s = p.read_text()
if re.search(r"^#define\s+IT8607E_DEVID\s+0x8607\b", s, re.M):
    if not all(x in s for x in ("[it8607]", "case IT8607E_DEVID:", '"IT8607E"')):
        raise SystemExit("Incomplete native IT8607E support")
    print("Native IT8607E support found; review upstream fixes before loading")
    sys.exit(0)

def replace_once(old, new):
    global s
    if s.count(old) != 1:
        raise SystemExit("Unexpected source layout: " + repr(old))
    s = s.replace(old, new, 1)

replace_once("it8792, it8603,", "it8792, it8603, it8607,")
replace_once("#define IT8603E_DEVID 0x8603", "#define IT8603E_DEVID 0x8603\n#define IT8607E_DEVID 0x8607")
m = re.search(r"\[it8603\]\s*=\s*\{[^{}]*\n\s*\},", s)
if not m:
    raise SystemExit("IT8603 descriptor not found")
entry = m.group()
for field in ("FEAT_NEWER_AUTOPWM", "FEAT_12MV_ADC", "FEAT_16BIT_FANS", "FEAT_TEMP_OFFSET", "FEAT_TEMP_PECI", "FEAT_IN7_INTERNAL", "FEAT_AVCC3", "FEAT_PWM_FREQ2", ".peci_mask"):
    if field not in entry:
        raise SystemExit("Unexpected IT8603 descriptor: " + field)
# Newer driver layouts require both these fields (v2 fix).
if ".reg_pwm" in s and ".reg_pwm" not in entry:
    raise SystemExit("PWM register layout requires manual review")
if ".num_temp_map" in s and ".num_temp_map" not in entry:
    raise SystemExit("Temperature mapping requires manual review")
clone = entry.replace("it8603", "it8607").replace("IT8603E", "IT8607E")
replace_once(entry, entry + "\n\t" + clone)
replace_once("case IT8603E_DEVID:\n\t\tsio_data->type = it8603;\n\t\tbreak;", "case IT8603E_DEVID:\n\t\tsio_data->type = it8603;\n\t\tbreak;\n\tcase IT8607E_DEVID:\n\t\tsio_data->type = it8607;\n\t\tbreak;")
replace_once("} else if (sio_data->type == it8603) {", "} else if (sio_data->type == it8603 || sio_data->type == it8607) {")
p.write_text(s)
print("IT8607E backport applied; hardware operation remains untested")
