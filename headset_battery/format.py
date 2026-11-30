"""Textos compartilhados por bandeja, janela, notificação e CLI."""
from .domain import Report


def duration(hours: float | None) -> str:
    if hours is None:
        return "—"
    minutes = round(hours * 60)
    if minutes < 60:
        return f"{minutes} min"
    if minutes < 48 * 60:
        return f"{minutes // 60} h {minutes % 60:02d} min"
    return f"{round(minutes / 60)} h"


def pct_per_hour(rate: float | None) -> str:
    return "—" if rate is None else f"{rate:.1f}%/h".replace(".", ",")


def summary(r: Report) -> list[tuple[str, str, str]]:
    """(título, valor, detalhe) dos indicadores do ciclo atual."""
    c = r.cycle
    if not c:
        return []
    since = "desde a última recarga" if c.recharged_from is not None else "desde o início do monitoramento"
    rest = c.consumed - c.active_drop
    return [
        ("Tempo de uso", duration(c.active_hours),
         since + (f" · mais {duration(c.idle_hours)} ocioso" if c.idle_hours >= 1 / 60 else "")),
        ("Bateria consumida", f"{c.consumed}%",
         f"de {c.start_level}% para {c.level}%" + (f" · {rest}% fora de uso" if rest > 0 else "")),
        ("Consumo médio", pct_per_hour(c.rate), "por hora de uso neste ciclo" if c.rate else "coletando dados"),
        ("Autonomia restante", ("≈ " if r.rate else "") + duration(r.remaining_hours),
         "coletando dados" if not r.rate else
         f"a {pct_per_hour(r.rate)}" + (" · estimativa preliminar" if r.preliminary else "")),
    ]
