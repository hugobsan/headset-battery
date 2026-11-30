"""Painel GTK4/libadwaita. Processo separado, só lê o banco: fechado, não consome nada."""
import sqlite3
import time
from datetime import datetime

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Graphene, Gtk, Pango  # noqa: E402

from .. import config as cfg  # noqa: E402
from ..domain import Report, Segment, analyze, contiguous  # noqa: E402
from ..format import duration, pct_per_hour, summary  # noqa: E402
from .sqlite_store import SqliteStore  # noqa: E402

RANGES = [("24 h", 86400), ("7 dias", 7 * 86400), ("30 dias", 30 * 86400), ("Ciclo atual", 0)]
CSS = ".hero { font-size: 44pt; font-weight: 300; } .value { font-size: 17pt; font-weight: 600; }"


def rgba(text: str) -> Gdk.RGBA:
    color = Gdk.RGBA()
    color.parse(text)
    return color


def when(ts: float, fmt: str = "%d/%m %H:%M") -> str:
    return datetime.fromtimestamp(ts).strftime(fmt)


class Chart(Gtk.Widget):
    """Nível ao longo do tempo, em degraus. Lacunas (desligado, carregando, PC desligado) ficam vazias."""
    L, R, T, B = 40, 10, 12, 24     # margens

    def __init__(self):
        super().__init__(hexpand=True, height_request=220)
        self.segments: list[Segment] = []
        self.recharges: list[float] = []
        self.t0 = self.t1 = 0.0
        self.mouse: float | None = None
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", lambda _c, x, _y: self._hover(x))
        motion.connect("leave", lambda _c: self._hover(None))
        self.add_controller(motion)
        self.update_property([Gtk.AccessibleProperty.LABEL], ["Gráfico do nível da bateria ao longo do tempo"])

    def set_data(self, segments, recharges, t0, t1):
        self.segments = [s for s in segments if s.level is not None and s.end >= t0]
        self.recharges = [t for t in recharges if t >= t0]
        self.t0, self.t1 = t0, max(t1, t0 + 60)
        self.queue_draw()

    def _hover(self, x):
        self.mouse = x
        self.queue_draw()

    def _x(self, ts, width):
        return self.L + (ts - self.t0) / (self.t1 - self.t0) * (width - self.L - self.R)

    def _y(self, level, height):
        return self.T + (100 - level) / 100 * (height - self.T - self.B)

    def _segment_at(self, ts) -> Segment | None:
        hit = None
        for s in self.segments:
            if s.start > ts:
                break
            hit = s
        if hit is None:
            return None
        i = self.segments.index(hit)
        nxt = self.segments[i + 1] if i + 1 < len(self.segments) else None
        end = nxt.start if nxt and contiguous(hit.end, nxt.start) else hit.end
        slack = (self.t1 - self.t0) / 200          # segmentos curtos continuam fáceis de apontar
        return hit if ts <= end + slack else None

    def do_snapshot(self, snap):
        w, h = self.get_width(), self.get_height()
        dark = Adw.StyleManager.get_default().get_dark()
        ink = self.get_color()
        muted, grid = ink.copy(), ink.copy()
        muted.alpha, grid.alpha = 0.65, 0.12
        line = rgba("#78aeed" if dark else "#1c71d8")
        green = rgba("#57e389" if dark else "#1a7f4b")
        surface = rgba("#3a3a3e" if dark else "#ffffff")

        def rect(x, y, rw, rh, color):
            snap.append_color(color, Graphene.Rect().init(x, y, rw, rh))

        def text(string, x, y, color, align=0.0):
            layout = self.create_pango_layout(string)
            layout.set_font_description(Pango.FontDescription("8.5"))
            tw, th = layout.get_pixel_size()
            x = min(max(x - tw * align, 0), w - tw)
            snap.save()
            snap.translate(Graphene.Point().init(x, y - th / 2))
            snap.append_layout(layout, color)
            snap.restore()
            return tw, th

        for level in (0, 25, 50, 75, 100):
            y = self._y(level, h)
            rect(self.L, y, w - self.L - self.R, 1, grid)
            text(f"{level}%", self.L - 6, y, muted, 1)
        span = self.t1 - self.t0
        for i in range(5):
            ts = self.t0 + span * i / 4
            text(when(ts, "%H:%M" if span <= 86400 else "%d/%m %Hh" if span <= 5 * 86400 else "%d/%m"),
                 self._x(ts, w), h - self.B / 2, muted, (0, .5, .5, .5, 1)[i])
        if not self.segments:
            text("Sem leituras neste período", w / 2, h / 2, muted, 0.5)
            return

        for ts in self.recharges:
            x = self._x(ts, w)
            rect(x, self.T, 1, h - self.T - self.B, green)
            text("⚡", x, self.T - 4, green, 0.5)
        for s, nxt in zip(self.segments, [*self.segments[1:], None]):
            joined = nxt is not None and contiguous(s.end, nxt.start)
            x0, x1 = self._x(max(s.start, self.t0), w), self._x(nxt.start if joined else s.end, w)
            y = self._y(s.level, h)
            color = line.copy()
            color.alpha = 1 if s.active else 0.45      # ocioso: mais claro e mais fino
            rect(x0, y - 1, max(x1 - x0, 2), 2 if s.active else 1, color)
            if joined and nxt.level != s.level:
                y2 = self._y(nxt.level, h)
                rect(x1 - 1, min(y, y2) - 1, 2, abs(y2 - y) + 2, line)

        if self.mouse is not None and self.L <= self.mouse <= w - self.R:
            ts = self.t0 + (self.mouse - self.L) / (w - self.L - self.R) * span
            s = self._segment_at(ts)
            rect(self.mouse, self.T, 1, h - self.T - self.B, muted)
            if s:
                rect(self.mouse - 4, self._y(s.level, h) - 4, 8, 8, line)
            label = f"{when(ts)} · " + (f"{s.level}% · {'em uso' if s.active else 'ocioso'}" if s else "sem leitura")
            layout = self.create_pango_layout(label)
            layout.set_font_description(Pango.FontDescription("9"))
            tw, th = layout.get_pixel_size()
            x = min(max(self.mouse + 10, 0), w - tw - 14)
            if self.mouse + tw + 24 > w:
                x = self.mouse - tw - 24
            rect(x, self.T + 2, tw + 14, th + 8, surface)
            snap.save()
            snap.translate(Graphene.Point().init(x + 7, self.T + 6))
            snap.append_layout(layout, ink)
            snap.restore()


class Panel(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Bateria do headset", default_width=680, default_height=760)
        self.store: SqliteStore | None = None
        self.range = RANGES[0][1]
        self.hero = Gtk.Label(css_classes=["hero", "numeric"])
        self.state = Gtk.Label(css_classes=["dim-label"], wrap=True)
        self.grid = Gtk.Grid(column_spacing=12, row_spacing=12, column_homogeneous=True)
        self.chart = Chart()
        self.history = Adw.PreferencesGroup(title="Histórico de consumo e recargas")
        self.rows: list[Gtk.Widget] = []
        self.shown: list[tuple] | None = None

        buttons = Gtk.Box(css_classes=["linked"], halign=Gtk.Align.CENTER)
        first = None
        for name, seconds in RANGES:
            b = Gtk.ToggleButton(label=name, group=first, active=first is None)
            b.connect("toggled", self._set_range, seconds)
            first = first or b
            buttons.append(b)
        legend = Gtk.Label(label="Traço forte: em uso · traço claro: ocioso · vazio: desligado ou carregando · ⚡ recarga",
                           css_classes=["caption", "dim-label"], wrap=True)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin_top=6, margin_bottom=24,
                      margin_start=18, margin_end=18)
        for child in (self.hero, self.state, self.grid, buttons, self.chart, legend, self.history):
            box.append(child)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(
            child=Adw.Clamp(child=box, maximum_size=820), hscrollbar_policy=Gtk.PolicyType.NEVER))
        view.add_top_bar(Adw.HeaderBar())
        self.set_content(view)
        self.refresh()
        timer = GLib.timeout_add_seconds(20, self.refresh)
        self.connect("close-request", lambda *_: GLib.source_remove(timer) and False)

    def _set_range(self, button, seconds):
        if button.get_active():
            self.range = seconds
            self.refresh()

    def refresh(self):
        try:
            self.store = self.store or SqliteStore(cfg.DB_PATH, readonly=True)
            segments = self.store.load()
        except sqlite3.Error:
            segments = []           # monitor ainda não criou o banco
        self._show(segments, analyze(segments), time.time())
        return True

    def _show(self, segments: list[Segment], report: Report, now: float):
        last, cycle = (segments[-1] if segments else None), report.cycle
        self.hero.set_label(f"{cycle.level}%" if cycle else "—")
        if not last or not contiguous(last.end, now):
            state = "Monitor parado" if segments else "Aguardando a primeira leitura"
        elif last.level is None:
            state = "Desligado, carregando ou fora de alcance"
        else:
            state = "Em uso" if last.active else "Ligado, sem áudio"
        if cycle and (last.level is None or not contiguous(last.end, now)):
            state += f" · última leitura {when(cycle.end)}"
        self.state.set_label(f"{cfg.DEVICE_NAME} · {state}")

        while child := self.grid.get_first_child():
            self.grid.remove(child)
        for i, (title, value, detail) in enumerate(summary(report)):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, css_classes=["card"])
            for text, css in ((title, "caption-heading"), (value, "value"), (detail, "caption")):
                card.append(Gtk.Label(label=text, css_classes=[css] + (["dim-label"] if css == "caption" else []),
                                      xalign=0, wrap=True, margin_start=14, margin_end=14,
                                      margin_top=10 if css == "caption-heading" else 0,
                                      margin_bottom=10 if css == "caption" else 0))
            self.grid.attach(card, i % 2, i // 2, 1, 1)

        recharges = [c.start for c in report.cycles if c.recharged_from is not None]
        t0 = now - self.range if self.range else (cycle.start if cycle else now - 3600)
        self.chart.set_data(segments, recharges, t0, now)
        self._show_history(report)

    def _show_history(self, report: Report):
        data = []
        for c in report.cycles[::-1][:50]:
            title = (f"Recarga: {c.recharged_from}% → {c.start_level}%" if c.recharged_from is not None
                     else f"Início do monitoramento: {c.start_level}%")
            data.append((title, f"{when(c.start, '%d/%m/%Y %H:%M')} · consumiu {c.consumed}% até {c.level}%",
                         f"{duration(c.active_hours)} de uso", pct_per_hour(c.rate)))
        if data == self.shown:
            return
        self.shown = data
        for row in self.rows:
            self.history.remove(row)
        self.rows = []
        for title, subtitle, used, rate in data:
            row = Adw.ActionRow(title=title, subtitle=subtitle)
            end = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
            end.append(Gtk.Label(label=used, xalign=1, css_classes=["numeric"]))
            end.append(Gtk.Label(label=rate, xalign=1, css_classes=["caption", "dim-label"]))
            row.add_suffix(end)
            self.history.add(row)
            self.rows.append(row)


def run() -> None:
    app = Adw.Application(application_id="io.github.HeadsetBattery")   # instância única

    def activate(app):
        (app.get_active_window() or Panel(app)).present()

    def startup(_app):
        css = Gtk.CssProvider()
        css.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, 600)

    app.connect("startup", startup)
    app.connect("activate", activate)
    app.run(None)
