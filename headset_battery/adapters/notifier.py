"""Notifier via notificações do desktop (D-Bus, sem GTK)."""
import logging

from gi.repository import Gio, GLib

from ..format import duration

log = logging.getLogger(__name__)


class DesktopNotifier:
    def __init__(self):
        self._id = 0

    def low_battery(self, level: int, remaining_hours: float | None, critical: bool) -> None:
        title = f"Bateria do headset {'crítica' if critical else 'baixa'}: {level}%"
        body = f"Cerca de {duration(remaining_hours)} de uso restantes." if remaining_hours else "Conecte o cabo em breve."
        hints = {"urgency": GLib.Variant("y", 2 if critical else 1)}
        args = GLib.Variant("(susssasa{sv}i)", ("Headset Battery", self._id, "audio-headset-symbolic",
                                                 title, body, [], hints, -1))
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION)
            reply = bus.call_sync("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                                  "org.freedesktop.Notifications", "Notify", args, None, 0, 5000, None)
            self._id = reply[0]        # a próxima substitui esta
        except GLib.Error as e:
            log.warning("notificação falhou: %s", e.message)
