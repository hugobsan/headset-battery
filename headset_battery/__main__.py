"""Composição: liga adapters às ports.  Uso: python3 -m headset_battery [daemon|window|status|version]"""
import logging
import sys
import time

from . import __version__
from . import config as cfg
from .domain import analyze, contiguous
from .format import summary


def daemon() -> None:
    import signal
    import threading

    from gi.repository import Gio, GLib

    from .adapters.headsetcontrol import HeadsetControlSource
    from .adapters.notifier import DesktopNotifier
    from .adapters.pipewire import PipeWireActivity
    from .adapters.sqlite_store import SqliteStore
    from .adapters.tray import Tray
    from .monitor import Monitor

    loop = GLib.MainLoop()
    failed = []

    def quit_(*_):
        loop.quit()
        return False

    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    # Nome no D-Bus = instância única: o segundo processo sai sem tocar no banco.
    reply = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                          GLib.Variant("(su)", ("io.github.HeadsetBattery.Daemon", 4)), None, 0, -1, None)
    if reply[0] != 1:
        sys.exit("headset-battery já está em execução")

    # Próxima fonte (ex.: BluezSource) entra nesta lista, em ordem de prioridade.
    monitor = Monitor([HeadsetControlSource(cfg.USB_ID)], PipeWireActivity(cfg.AUDIO_MATCH),
                      SqliteStore(cfg.DB_PATH), DesktopNotifier())

    def open_window():
        Gio.Subprocess.new([sys.executable, "-m", "headset_battery", "window"], 0)

    tray = Tray(bus, [("Abrir painel", open_window), ("Encerrar", quit_)])
    busy = threading.Lock()

    def tick():
        # A leitura bloqueia até ~2 s com o headset desligado; fora da thread principal o menu não trava.
        if busy.acquire(blocking=False):
            threading.Thread(target=work, daemon=True).start()
        return True

    def work():
        try:
            sample = monitor.poll()
            GLib.idle_add(done, sample)
        except Exception:
            logging.exception("leitura falhou")
        finally:
            busy.release()

    def done(sample):
        try:
            report = monitor.record(sample, time.time())
        except Exception:                       # ex.: disco cheio; tenta de novo no próximo tick
            logging.exception("gravação falhou")
            return False
        lines = [f"{title}: {value}" for title, value, _ in summary(report)]
        if sample.level is not None:
            head = f"{cfg.DEVICE_NAME}: {sample.level}%"
        else:
            last = f" (último: {report.cycle.level}%)" if report.cycle else ""
            head = sample.error or f"Desconectado ou carregando{last}"
        low = sample.level is not None and sample.level <= max(cfg.ALERT_LEVELS)
        tray.update(f"{sample.level}%" if sample.level is not None else "", [head, *lines], low)
        return False

    for sig in (signal.SIGTERM, signal.SIGINT):
        GLib.unix_signal_add(GLib.PRIORITY_HIGH, sig, quit_)
    # Encerra com a sessão; systemd reinicia só em caso de falha.
    bus.connect("closed", lambda *_: (failed.append(1), loop.quit()))
    bus.set_exit_on_close(False)
    tick()
    GLib.timeout_add_seconds(cfg.POLL_SECONDS, tick)
    loop.run()
    sys.exit(1 if failed else 0)


def status() -> None:
    from .adapters.sqlite_store import SqliteStore
    if not cfg.DB_PATH.exists():
        sys.exit("Sem dados ainda: o monitor já rodou?")
    segments = SqliteStore(cfg.DB_PATH, readonly=True).load()
    last = segments[-1] if segments else None
    if not last or not contiguous(last.end, time.time()):
        print("Monitor sem leituras recentes")
    elif last.level is None:
        print("Desconectado ou carregando")
    else:
        print(f"{cfg.DEVICE_NAME}: {last.level}% ({'em uso' if last.active else 'ocioso'})")
    for title, value, detail in summary(analyze(segments)):
        print(f"{title + ':':<20} {value}  ({detail})")


def window() -> None:
    from .adapters.window import run
    run()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    commands = {"daemon": daemon, "window": window, "status": status, "version": lambda: print(__version__)}
    command = sys.argv[1] if len(sys.argv) > 1 else "window"
    if command not in commands:
        sys.exit(__doc__)
    commands[command]()
