"""Caso de uso: a cada tick, lê as fontes, grava o histórico e dispara alertas."""
import logging
from dataclasses import dataclass

from . import config as cfg
from .domain import Report, Segment, alert_for, analyze, contiguous
from .ports import ActivityProbe, BatterySource, HistoryStore, Notifier, SourceError

log = logging.getLogger(__name__)


@dataclass
class Sample:
    level: int | None
    source: str = ""
    audio: bool = False
    error: str | None = None


class Monitor:
    def __init__(self, sources: list[BatterySource], activity: ActivityProbe, store: HistoryStore, notifier: Notifier):
        self.sources, self.activity, self.store, self.notifier = sources, activity, store, notifier
        self.sample = Sample(None)
        self._misses = 0
        self._last_audio = float("-inf")

    def poll(self) -> Sample:
        """Só I/O de dispositivo; pode rodar fora da thread principal. A primeira fonte que responde vence."""
        error = None
        for source in self.sources:
            try:
                level = source.read()
            except SourceError as e:
                error = str(e)
                continue
            if level is not None:
                return Sample(level, source.name, self.activity.is_active())
        return Sample(None, error=error)

    def record(self, sample: Sample, now: float) -> Report:
        if sample.error and sample.error != self.sample.error:
            log.warning(sample.error)
        self._misses = 0 if sample.level is not None else self._misses + 1
        self.sample = sample
        if sample.audio:
            self._last_audio = now
        if sample.level is not None or self._misses > 1:   # uma falha isolada não é desligamento
            active = sample.level is not None and 0 <= now - self._last_audio < cfg.IDLE_AFTER
            self._save(Segment(now, now, sample.level, active, sample.source))
        report = analyze(self.store.load())
        if sample.level is not None:
            self._alert(sample.level, report)
        return report

    def _save(self, seg: Segment) -> None:
        last = self.store.last()
        same = last and (last.level, last.active, last.source) == (seg.level, seg.active, seg.source)
        if same and contiguous(last.end, seg.start):
            self.store.extend(seg.end)
        else:
            self.store.append(seg)

    def _alert(self, level: int, report: Report) -> None:
        before = self.store.get_alerted()
        fire, alerted = alert_for(level, before)
        if alerted != before:
            self.store.set_alerted(alerted)
        if fire is not None:
            self.notifier.low_battery(level, report.remaining_hours, critical=fire == min(cfg.ALERT_LEVELS))
