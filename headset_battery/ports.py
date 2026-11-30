"""Ports: o que a aplicação precisa do mundo externo. Implementações em adapters/."""
from typing import Protocol

from .domain import Segment


class SourceError(Exception):
    """A fonte está com defeito (binário ausente, sem permissão...). Diferente de headset desligado."""


class BatterySource(Protocol):
    name: str  # identifica a fonte no histórico, ex.: "dongle", "bluetooth"

    def read(self) -> int | None:
        """Percentual 1-100, ou None se o headset não está acessível por esta fonte."""


class ActivityProbe(Protocol):
    def is_active(self) -> bool:
        """Há áudio tocando ou sendo capturado pelo headset?"""


class HistoryStore(Protocol):
    def last(self) -> Segment | None: ...
    def extend(self, end: float) -> None:
        """Estende o fim do último segmento."""
    def append(self, segment: Segment) -> None: ...
    def load(self, since: float = 0) -> list[Segment]: ...
    def get_alerted(self) -> int | None: ...
    def set_alerted(self, level: int | None) -> None: ...


class Notifier(Protocol):
    def low_battery(self, level: int, remaining_hours: float | None, critical: bool) -> None: ...
