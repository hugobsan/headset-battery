"""python3 -m unittest"""
import unittest

from headset_battery.config import apply
from headset_battery.adapters.headsetcontrol import parse
from headset_battery.adapters.sqlite_store import SqliteStore
from headset_battery.domain import alert_for
from headset_battery.monitor import Monitor
from headset_battery.ports import SourceError

H = 3600


class Fake:
    """Simula dongle, áudio e notificações; avança o relógio de minuto em minuto."""
    name = "dongle"

    def __init__(self):
        self.level, self.audio, self.now, self.alerts = 100.0, True, 1_000_000.0, []
        self.store = SqliteStore(":memory:")
        self.restart()

    def restart(self):
        self.monitor = Monitor([self], self, self.store, self)

    def read(self): return None if self.level is None else round(self.level)
    def is_active(self): return self.audio
    def low_battery(self, level, remaining_hours, critical): self.alerts.append((level, critical))

    def run(self, hours, per_hour=0.0):
        for _ in range(round(hours * 60)):
            self.now += 60
            if self.level is not None:
                self.level -= per_hour / 60
            self.report = self.monitor.record(self.monitor.poll(), self.now)
        return self.report

    def off(self, hours):
        level, self.level = self.level, None
        self.run(hours)
        self.level = level


class Scenarios(unittest.TestCase):
    def setUp(self):
        self.f = Fake()

    def test_constant_use(self):
        r = self.f.run(10, per_hour=2)
        self.assertEqual(r.cycle.consumed, 20)
        self.assertAlmostEqual(r.cycle.active_hours, 10, delta=0.1)
        self.assertAlmostEqual(r.rate, 2, delta=0.15)
        self.assertAlmostEqual(r.remaining_hours, 40, delta=3)
        self.assertFalse(r.preliminary)

    def test_not_enough_data(self):
        r = self.f.run(0.9, per_hour=2)
        self.assertIsNone(r.rate)
        self.assertIsNone(r.remaining_hours)

    def test_headset_off_does_not_count(self):
        self.f.run(5, 2); self.f.off(12)
        r = self.f.run(5, 2)
        self.assertAlmostEqual(r.cycle.active_hours, 10, delta=0.2)
        self.assertAlmostEqual(r.rate, 2, delta=0.2)

    def test_computer_off_with_headset_draining(self):
        self.f.run(5, 2)
        self.f.now += 8 * H; self.f.level -= 20      # PC desligado, headset drenou em outro lugar
        self.f.restart()
        r = self.f.run(5, 2)
        self.assertEqual(r.cycle.consumed, 40)
        self.assertEqual(len(r.cycles), 1)
        self.assertAlmostEqual(r.rate, 2, delta=0.2)

    def test_idle_does_not_distort_rate(self):
        self.f.run(5, 2); self.f.audio = False
        self.f.run(10, 0.2); self.f.audio = True
        r = self.f.run(5, 2)
        self.assertAlmostEqual(r.rate, 2, delta=0.2)
        self.assertAlmostEqual(r.cycle.idle_hours, 10, delta=0.3)

    def test_recharge(self):
        self.f.run(10, 3); self.f.off(2); self.f.level = 100
        r = self.f.run(2, 3)
        self.assertEqual(len(r.cycles), 2)
        self.assertEqual((r.cycle.recharged_from, r.cycle.start_level), (70, 100))
        self.assertAlmostEqual(r.cycle.active_hours, 2, delta=0.1)
        self.assertAlmostEqual(r.rate, 3, delta=0.3)     # reaproveita o ciclo anterior
        self.assertAlmostEqual(r.cycles[0].active_hours, 10, delta=0.1)

    def test_recharge_while_computer_off(self):
        self.f.run(10, 3); self.f.now += 9 * H; self.f.level = 95; self.f.restart()
        r = self.f.run(1, 3)
        self.assertEqual((len(r.cycles), r.cycle.recharged_from, r.cycle.start_level), (2, 70, 95))

    def test_recharge_in_two_steps_is_one(self):
        self.f.run(10, 3); self.f.off(1); self.f.level = 80
        self.f.run(0.1); self.f.off(1); self.f.level = 100
        r = self.f.run(1)
        self.assertEqual((len(r.cycles), r.cycle.recharged_from, r.cycle.start_level), (2, 70, 100))

    def test_gradual_rise_while_online(self):            # outra fonte pode continuar visível no cabo
        self.f.run(10, 5)
        self.f.run(1, -40)
        r = self.f.run(0.2)
        self.assertEqual((len(r.cycles), r.cycle.recharged_from, r.cycle.start_level), (2, 50, 90))

    def test_noise_is_not_recharge(self):
        for _ in range(20):
            self.f.run(0.5, 2); self.f.level += 1; self.f.run(0.1); self.f.level -= 1
        self.assertEqual(len(self.f.report.cycles), 1)

    def test_single_missed_read_is_ignored(self):
        self.f.run(1, 2); self.f.off(1 / 60)
        r = self.f.run(1, 2)
        self.assertAlmostEqual(r.cycle.active_hours, 2, delta=0.05)
        self.assertTrue(all(s.level is not None for s in self.f.store.load()))

    def test_suspend(self):
        self.f.run(3, 2); self.f.now += 6 * H
        r = self.f.run(3, 2)
        self.assertAlmostEqual(r.cycle.active_hours, 6, delta=0.1)

    def test_clock_goes_back(self):
        self.f.run(3, 2); self.f.now -= 2 * H
        r = self.f.run(3, 2)
        self.assertAlmostEqual(r.cycle.active_hours, 6, delta=0.1)
        self.assertAlmostEqual(r.rate, 2, delta=0.3)

    def test_rate_follows_recent_usage(self):
        self.f.run(30, 1); self.f.off(1); self.f.level = 100
        r = self.f.run(20, 4)
        self.assertAlmostEqual(r.rate, 2.82, delta=0.15)     # média simples daria 2,2

    def test_jump_without_gap_is_recharge_not_negative_use(self):
        self.f.run(10, 3); self.f.level = 100
        r = self.f.run(10, 3)
        self.assertEqual([c.active_drop for c in r.cycles], [30, 30])
        self.assertAlmostEqual(r.rate, 3, delta=0.2)

    def test_source_change_is_not_consumption(self):     # dongle -> bluetooth, escalas diferentes
        self.f.run(5, 2); self.f.name = "bluetooth"; self.f.level -= 4
        r = self.f.run(5, 2)
        self.assertAlmostEqual(r.rate, 2, delta=0.2)

    def test_source_error_does_not_crash(self):
        def broken(): raise SourceError("x")
        self.f.run(1, 2); self.f.read = broken
        self.f.run(0.5)
        self.assertEqual(self.f.monitor.sample.error, "x")

    def test_alerts_once_each_and_survive_restart(self):
        self.f.level = 25
        self.f.run(2, 5); self.f.restart(); self.f.run(1.4, 5)
        self.assertEqual(self.f.alerts, [(20, False), (10, True)])
        self.f.off(2); self.f.level = 100; self.f.run(1, 5)
        self.assertIsNone(self.f.store.get_alerted())

    def test_alert_first_seen_low(self):
        self.f.level = 8; self.f.run(0.1)
        self.assertEqual(self.f.alerts, [(8, True)])

    def test_alert_hysteresis(self):
        self.assertEqual(alert_for(21, 20), (None, 20))
        self.assertEqual(alert_for(16, 10), (None, 20))
        self.assertEqual(alert_for(25, 20), (None, None))

    def test_storage_is_compact(self):
        self.f.run(24, 2)
        self.assertLess(len(self.f.store.load()), 60)


class Parse(unittest.TestCase):
    """Saídas capturadas do aparelho real."""
    def test_outputs(self):
        wrap = '{"devices":[{"status":"x","battery":{"status":"%s","level":%s}%s}]}'
        self.assertEqual(parse(wrap % ("BATTERY_AVAILABLE", 90, "")), 90)
        self.assertIsNone(parse(wrap % ("BATTERY_UNAVAILABLE", -1, ',"errors":{"battery":"Operation timed out"}')))
        self.assertIsNone(parse(wrap % ("BATTERY_AVAILABLE", 0, "")))
        self.assertIsNone(parse('{"devices":[]}'))
        for bad in ("", "lixo", "[]", '{"devices":[1]}'):
            with self.assertRaises(SourceError):
                parse(bad)


class Config(unittest.TestCase):
    def test_apply(self):
        cfg = {"POLL_SECONDS": 60, "ALERT_LEVELS": (20, 10), "USB_ID": "a:b", "DB_PATH": object()}
        bad = apply({"poll_seconds": -1, "usb_id": 3, "db_path": "x", "nope": 1, "USB_ID": "c:d"}, cfg)
        self.assertEqual(bad, ["poll_seconds", "usb_id", "db_path", "nope", "USB_ID"])
        self.assertEqual(apply({"poll_seconds": 30, "alert_levels": [30, 15], "usb_id": "c:d"}, cfg), [])
        self.assertEqual((cfg["POLL_SECONDS"], cfg["ALERT_LEVELS"], cfg["USB_ID"]), (30, (30, 15), "c:d"))
        self.assertEqual(apply({"alert_levels": []}, cfg), ["alert_levels"])


if __name__ == "__main__":
    unittest.main()
