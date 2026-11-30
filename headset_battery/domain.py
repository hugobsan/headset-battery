"""Regras de negócio puras: sem I/O, sem relógio, sem GTK.

O histórico é uma lista de segmentos (leituras consecutivas iguais, comprimidas). Tudo o que a
interface mostra é recalculado a partir dela, portanto não há contador a corromper num desligamento.

Como cada período é tratado:
  em uso      ligado e com áudio             -> conta no tempo de uso e na taxa de consumo
  ocioso      ligado, sem áudio há IDLE_AFTER -> tempo e queda à parte, fora da taxa
  desligado   level None (inclui carregando: no cabo, o V9 Pro sai do link 2.4 GHz)
  sem registro lacuna > MAX_GAP (PC desligado/suspenso, app parado) -> fora da taxa
"""
from dataclasses import dataclass, field
from itertools import zip_longest

from . import config as cfg


@dataclass
class Segment:
    start: float
    end: float
    level: int | None          # None = headset inacessível
    active: bool = False
    source: str = ""


@dataclass
class Cycle:
    """Período entre duas recargas."""
    start: float
    start_level: int
    recharged_from: int | None  # None no primeiro ciclo (não vimos a recarga)
    level: int
    end: float
    low: int                    # menor nível do ciclo
    active_hours: float = 0
    idle_hours: float = 0
    active_drop: int = 0
    discharging: bool = False   # já houve queda desde a recarga

    @property
    def consumed(self) -> int:
        return max(0, self.start_level - self.level)

    @property
    def rate(self) -> float | None:
        if self.active_hours >= cfg.MIN_HOURS and self.active_drop >= cfg.MIN_DROP:
            return self.active_drop / self.active_hours
        return None


@dataclass
class Report:
    cycles: list[Cycle] = field(default_factory=list)
    rate: float | None = None       # %/h de uso, ponderada pelo uso recente
    preliminary: bool = True

    @property
    def cycle(self) -> Cycle | None:
        return self.cycles[-1] if self.cycles else None

    @property
    def remaining_hours(self) -> float | None:
        return self.cycle.level / self.rate if self.cycle and self.rate else None


def contiguous(end: float, start: float) -> bool:
    """Falso também quando o relógio andou para trás."""
    return 0 <= start - end <= cfg.MAX_GAP


def analyze(segments: list[Segment]) -> Report:
    report = Report()
    cycle: Cycle | None = None
    usage: list[tuple[float, int]] = []    # (horas, queda) de cada intervalo em uso

    for seg, nxt in zip_longest(segments, segments[1:]):
        if seg.level is None:
            continue
        if cycle is None or seg.level - cycle.low >= cfg.RECHARGE_MIN_RISE:
            recharged_from = cycle.low if cycle else None
            # Subida que continua logo após a recarga (ex.: 50→55→60) é a mesma recarga.
            if cycle and not cycle.discharging and cycle.recharged_from is not None and cycle.active_hours < 0.5:
                recharged_from = cycle.recharged_from
                report.cycles.pop()
            cycle = Cycle(seg.start, seg.level, recharged_from, seg.level, seg.end, seg.level)
            report.cycles.append(cycle)
        elif seg.level > cycle.start_level:
            cycle.start_level = seg.level            # acomodação logo após recarga
            if not cycle.discharging:
                cycle.low = seg.level
        if seg.level < cycle.start_level:
            cycle.discharging = True
        cycle.level, cycle.end = seg.level, seg.end
        cycle.low = min(cycle.low, seg.level)

        end, drop = seg.end, 0
        # O intervalo até a próxima leitura pertence a este segmento se não houve lacuna.
        if nxt and nxt.level is not None and contiguous(seg.end, nxt.start):
            # Troca de fonte (dongle/bluetooth): escalas podem diferir, a diferença não é consumo.
            step = seg.level - nxt.level if nxt.source == seg.source else 0
            if nxt.level - cycle.low < cfg.RECHARGE_MIN_RISE:
                end, drop = nxt.start, step
        hours = max(0.0, end - seg.start) / 3600
        if seg.active:
            cycle.active_hours += hours
            cycle.active_drop += drop
            usage.append((hours, drop))
        else:
            cycle.idle_hours += hours

    report.rate, report.preliminary = _rate(usage)
    return report


def _rate(usage: list[tuple[float, int]]) -> tuple[float | None, bool]:
    """Σ(peso·queda) / Σ(peso·tempo), com peso decaindo por horas de uso, não por horas de relógio."""
    age = total_drop = w_hours = w_drop = 0.0
    for hours, drop in reversed(usage):
        weight = 0.5 ** ((age + hours / 2) / cfg.HALF_LIFE_HOURS)
        w_hours += weight * hours
        w_drop += weight * drop
        age += hours
        total_drop += drop
    if age < cfg.MIN_HOURS or total_drop < cfg.MIN_DROP or w_drop <= 0:
        return None, True
    return w_drop / w_hours, total_drop < cfg.SOLID_DROP


def alert_for(level: int, alerted: int | None) -> tuple[int | None, int | None]:
    """(limiar a notificar agora ou None, novo estado 'já alertado')."""
    if alerted is not None and level >= alerted + cfg.ALERT_HYSTERESIS:
        alerted = next((t for t in sorted(cfg.ALERT_LEVELS) if t > alerted and level < t + cfg.ALERT_HYSTERESIS), None)
    crossed = min((t for t in cfg.ALERT_LEVELS if level <= t), default=None)
    if crossed is not None and (alerted is None or crossed < alerted):
        return crossed, crossed
    return None, alerted
