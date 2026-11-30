"""BatterySource via HeadsetControl (dongle 2.4 GHz).

Comportamento verificado no V9 Pro: ligado responde em ~40 ms; desligado ou carregando o dongle não
responde (BATTERY_UNAVAILABLE após o timeout); o driver nunca informa que está carregando.
"""
import json
import subprocess

from ..ports import SourceError


class HeadsetControlSource:
    name = "dongle"

    def __init__(self, usb_id: str, binary: str = "headsetcontrol"):
        self.cmd = [binary, "-b", "-d", usb_id, "-o", "json", "--timeout", "1500"]

    def read(self) -> int | None:
        try:
            out = subprocess.run(self.cmd, capture_output=True, text=True, timeout=10).stdout
        except FileNotFoundError:
            raise SourceError("headsetcontrol não está instalado")
        except (subprocess.TimeoutExpired, OSError) as e:
            raise SourceError(f"headsetcontrol falhou: {e}")
        return parse(out)


def parse(out: str) -> int | None:
    try:
        devices = json.loads(out)["devices"]
        if not devices:
            return None                           # dongle desconectado
        battery = devices[0].get("battery") or {}
        status, level = battery.get("status"), battery.get("level")
        errors = " ".join(map(str, (devices[0].get("errors") or {}).values()))
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        raise SourceError("resposta inesperada do headsetcontrol")
    if "ermission" in errors or "open" in errors.lower():
        raise SourceError(f"sem acesso ao dongle: {errors}")
    if status == "BATTERY_AVAILABLE" and isinstance(level, int) and 1 <= level <= 100:
        return level
    return None
