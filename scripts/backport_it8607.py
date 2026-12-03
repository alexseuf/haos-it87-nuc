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
replace_once("case IT8603E_DEVID:", "case IT8607E_DEVID:\n\t\tsio_data->type = it8607;\n\t\tbreak;\n\tcase IT8603E_DEVID:")
replace_once("} else if (sio_data->type == it8603) {", "} else if (sio_data->type == it8603 || sio_data->type == it8607) {")
p.write_text(s)
print("IT8607E backport applied; hardware operation remains untested")

# Diagnostic A: log initialization writes and snapshots, without changing
# the existing initialization policy. Only IT8607E is instrumented.
def instrument():
    global s
    anchor = "static void it87_init_device(struct platform_device *pdev)"
    helper = r'''
static void it8607_diag_snapshot(struct it87_data *data, const char *phase)
{
    int i, lo, hi;
    if (data->type != it8607)
        return;
    pr_info("it8607-diag %s config=%02x fan_main=%02x fan_ctl=%02x fan_div=%02x fan16=%02x\n",
            phase, it87_read_value(data, IT87_REG_CONFIG),
            it87_read_value(data, IT87_REG_FAN_MAIN_CTRL),
            it87_read_value(data, IT87_REG_FAN_CTL),
            it87_read_value(data, IT87_REG_FAN_DIV),
            it87_read_value(data, IT87_REG_FAN_16BIT));
    for (i = 0; i < 2; i++) {
        lo = it87_read_value(data, IT87_REG_FAN[i]);
        hi = it87_read_value(data, IT87_REG_FANX[i]);
        pr_info("it8607-diag %s fan%d raw=%02x:%02x pwm=%02x\n",
                phase, i + 1, hi, lo,
                it87_read_value(data, IT87_REG_PWM[i]));
    }
}

'''
    replace_once(anchor, helper + anchor)
    for call, phase in (
        ("it87_check_limit_regs(data);", "limits"),
        ("it87_check_voltage_monitors_reset(data);", "voltage"),
        ("it87_check_tachometers_reset(pdev);", "tachometer"),
        ("it87_check_tachometers_16bit_mode(pdev);", "tach16"),
        ("it87_start_monitoring(data);", "monitor"),
    ):
        start = s.index(anchor)
        end = s.index("\n}", start)
        body = s[start:end]
        old = "\t" + call
        if body.count(old) != 1:
            raise SystemExit("Unexpected init layout: " + call)
        body = body.replace(old, '\tit8607_diag_snapshot(data, "before-' + phase + '");\n' + old + '\n\tit8607_diag_snapshot(data, "after-' + phase + '");', 1)
        s = s[:start] + body + s[end:]
    old = "static void it87_write_value(struct it87_data *data, u8 reg, u8 value)\n{"
    replace_once(old, old + r'''
    if (data->type == it8607)
        pr_info("it8607-diag write reg=%02x value=%02x\n", reg, value);
''')
instrument()
p.write_text(s)
print("IT8607E diagnostic A instrumentation applied")
