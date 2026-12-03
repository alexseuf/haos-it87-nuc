# IT8607E hardware validation

2026-12-03: HAOS 18.4 generic_x86_64, kernel 6.18.58-haos, Intel DN2820FYK, Celeron N2830. Build b3157752ad56cb8d3aa2c4b82da4945a988856fe.

Both modules loaded without parameters in the existing unconfined Core container. Supervisor loading returned EPERM. Chip IT8607E revision 2 at 0xa00 detected. Temperatures 69/64/0 °C, fan2 703 RPM, fan1 0 RPM, PWM1 128, PWM2 0. Voltage labels 3VSB 3.312 V, Vbat 3.072 V, +3.3V 3.336 V. Channel mapping not verified. Both modules unloaded, taint remained 4, no reboot. Watchdog devices remained present; functional watchdog test not performed. No PWM writes. Long-term stability pending.

Release 18.4 compressed SHA256:
- hwmon-vid: 7c079e7031c8d4b7cafe37a0cabd5aa32e686cf1f97f685b84017a2ef4b02f9f
- it87: 9a11207af460f117a52e5371843f0256aee7fa924d16ad39cd6290d41732a7b5
