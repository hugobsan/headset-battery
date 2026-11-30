"""Ícone na bandeja: StatusNotifierItem + dbusmenu direto em D-Bus.

Evita carregar GTK no daemon (e a dependência gir1.2-ayatanaappindicator3).
"""
import logging
import os

from gi.repository import Gio, GLib

log = logging.getLogger(__name__)
WATCHER = "org.kde.StatusNotifierWatcher"
ITEM_PATH, MENU_PATH = "/StatusNotifierItem", "/MenuBar"

XML = """<node>
<interface name="org.kde.StatusNotifierItem">
  <property name="Category" type="s" access="read"/><property name="Id" type="s" access="read"/>
  <property name="Title" type="s" access="read"/><property name="Status" type="s" access="read"/>
  <property name="IconName" type="s" access="read"/><property name="Menu" type="o" access="read"/>
  <property name="ItemIsMenu" type="b" access="read"/>
  <property name="XAyatanaLabel" type="s" access="read"/>
  <property name="XAyatanaLabelGuide" type="s" access="read"/>
  <method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <signal name="NewIcon"/>
  <signal name="XAyatanaNewLabel"><arg type="s"/><arg type="s"/></signal>
</interface>
<interface name="com.canonical.dbusmenu">
  <property name="Version" type="u" access="read"/><property name="Status" type="s" access="read"/>
  <property name="TextDirection" type="s" access="read"/><property name="IconThemePath" type="as" access="read"/>
  <method name="GetLayout"><arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="as" direction="in"/>
    <arg type="u" direction="out"/><arg type="(ia{sv}av)" direction="out"/></method>
  <method name="GetGroupProperties"><arg type="ai" direction="in"/><arg type="as" direction="in"/>
    <arg type="a(ia{sv})" direction="out"/></method>
  <method name="GetProperty"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/></method>
  <method name="Event"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/>
    <arg type="u" direction="in"/></method>
  <method name="EventGroup"><arg type="a(isvu)" direction="in"/><arg type="ai" direction="out"/></method>
  <method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
  <method name="AboutToShowGroup"><arg type="ai" direction="in"/><arg type="ai" direction="out"/>
    <arg type="ai" direction="out"/></method>
  <signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal>
</interface></node>"""


class Tray:
    def __init__(self, bus: Gio.DBusConnection, actions: list[tuple[str, callable]]):
        self.bus, self.actions = bus, actions
        self.icon, self.label, self.lines = "audio-headset-symbolic", "", ["Iniciando…"]
        self.revision = 1
        for iface in Gio.DBusNodeInfo.new_for_xml(XML).interfaces:
            path = ITEM_PATH if iface.name == "org.kde.StatusNotifierItem" else MENU_PATH
            bus.register_object(path, iface, self._call, self._get, None)
        self.name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
        Gio.bus_own_name_on_connection(bus, self.name, 0, None, None)
        # Registra quando o watcher aparecer e de novo se o GNOME Shell reiniciar.
        Gio.bus_watch_name_on_connection(bus, WATCHER, 0, self._register, None)

    def _register(self, *_):
        self.bus.call(WATCHER, "/StatusNotifierWatcher", WATCHER, "RegisterStatusNotifierItem",
                      GLib.Variant("(s)", (self.name,)), None, 0, -1, None, None)

    def update(self, label: str, lines: list[str], low: bool) -> None:
        icon = "battery-caution-symbolic" if low else "audio-headset-symbolic"
        if icon != self.icon:
            self.icon = icon
            self._emit(ITEM_PATH, "org.kde.StatusNotifierItem", "NewIcon", None)
        if label != self.label:
            self.label = label
            self._emit(ITEM_PATH, "org.kde.StatusNotifierItem", "XAyatanaNewLabel", GLib.Variant("(ss)", (label, "100%")))
        if lines != self.lines:
            self.lines = lines
            self.revision += 1
            self._emit(MENU_PATH, "com.canonical.dbusmenu", "LayoutUpdated", GLib.Variant("(ui)", (self.revision, 0)))

    def _emit(self, path, iface, signal, args):
        self.bus.emit_signal(None, path, iface, signal, args)

    # -- menu: linhas informativas (ids 1..), separador (99), ações (100..)

    def _items(self) -> dict[int, dict]:
        items = {i: {"label": GLib.Variant("s", text.replace("_", "__")), "enabled": GLib.Variant("b", False)}
                 for i, text in enumerate(self.lines, 1)}
        items[99] = {"type": GLib.Variant("s", "separator")}
        for i, (text, _) in enumerate(self.actions, 100):
            items[i] = {"label": GLib.Variant("s", text)}
        return items

    def _layout(self, item_id: int) -> tuple:
        items = self._items()
        if item_id:
            return (item_id, items.get(item_id, {}), [])
        children = [GLib.Variant("(ia{sv}av)", (i, p, [])) for i, p in items.items()]
        return (0, {"children-display": GLib.Variant("s", "submenu")}, children)

    def _click(self, item_id: int, event: str) -> None:
        if event == "clicked" and 0 <= item_id - 100 < len(self.actions):
            self.actions[item_id - 100][1]()

    def _call(self, _bus, _sender, _path, _iface, method, params, invocation):
        a = params.unpack()
        reply = None
        if method == "GetLayout":
            reply = GLib.Variant("(u(ia{sv}av))", (self.revision, self._layout(a[0])))
        elif method == "GetGroupProperties":
            items = self._items()
            reply = GLib.Variant("(a(ia{sv}))", ([(i, p) for i, p in items.items() if not a[0] or i in a[0]],))
        elif method == "GetProperty":
            reply = GLib.Variant("(v)", (self._items().get(a[0], {}).get(a[1], GLib.Variant("s", "")),))
        elif method == "Event":
            self._click(a[0], a[1])
        elif method == "EventGroup":
            for item_id, event, *_ in a[0]:
                self._click(item_id, event)
            reply = GLib.Variant("(ai)", ([],))
        elif method == "AboutToShow":
            reply = GLib.Variant("(b)", (False,))
        elif method == "AboutToShowGroup":
            reply = GLib.Variant("(aiai)", ([], []))
        elif method == "SecondaryActivate":     # clique do meio
            self.actions[0][1]()
        invocation.return_value(reply)

    def _get(self, _bus, _sender, _path, _iface, prop):
        return {
            "Category": GLib.Variant("s", "Hardware"), "Id": GLib.Variant("s", "headset-battery"),
            "Title": GLib.Variant("s", "Headset Battery"),
            "Status": GLib.Variant("s", "normal" if _iface == "com.canonical.dbusmenu" else "Active"),
            "IconName": GLib.Variant("s", self.icon), "Menu": GLib.Variant("o", MENU_PATH),
            "ItemIsMenu": GLib.Variant("b", True), "XAyatanaLabel": GLib.Variant("s", self.label),
            "XAyatanaLabelGuide": GLib.Variant("s", "100%"), "Version": GLib.Variant("u", 3),
            "TextDirection": GLib.Variant("s", "ltr"), "IconThemePath": GLib.Variant("as", []),
        }.get(prop)
