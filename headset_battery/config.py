"""Valores padrão. Para mudar sem editar o código, crie ~/.config/headset-battery/config.toml com as mesmas
chaves em minúsculas (ex.: alert_levels = [30, 15]) e rode: systemctl --user restart headset-battery"""
import logging
import os
import tomllib
from pathlib import Path

DEVICE_NAME = "MCHOSE V9 Pro"
USB_ID = "291d:385d"              # dongle 2.4 GHz
AUDIO_MATCH = "mchose"            # trecho do nome do sink/source no PipeWire

POLL_SECONDS = 60
MAX_GAP = 150                     # s; leituras mais distantes que isso = período desconhecido (tolera 1 falha)
IDLE_AFTER = 600                  # s ligado e sem áudio até ser considerado ocioso
RECHARGE_MIN_RISE = 5             # pontos percentuais de subida que caracterizam recarga
ALERT_LEVELS = (20, 10)           # % (a última é crítica)
ALERT_HYSTERESIS = 5              # % acima do limiar para rearmar o alerta

HALF_LIFE_HOURS = 20              # horas de uso até um dado antigo pesar metade na estimativa
MIN_DROP = 3                      # % consumidos em uso antes de exibir estimativa
MIN_HOURS = 1                     # horas de uso antes de exibir estimativa
SOLID_DROP = 15                   # abaixo disso a estimativa é marcada como preliminar

DATA_DIR = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "headset-battery"
DB_PATH = DATA_DIR / "history.db"
CONFIG_PATH = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "headset-battery" / "config.toml"


def apply(user: dict, defaults: dict) -> list[str]:
    """Sobrepõe os padrões com a configuração do usuário; devolve o que foi ignorado."""
    ignored = []
    for key, value in user.items():
        name = key.upper()
        default = defaults.get(name)
        if isinstance(value, list):
            value = tuple(value)
        if isinstance(default, tuple):
            ok = isinstance(value, tuple) and value and all(type(v) is int and 1 <= v <= 99 for v in value)
        elif isinstance(default, int):
            ok = type(value) in (int, float) and value > 0
        else:
            ok = isinstance(default, str) and isinstance(value, str)
        if key.islower() and ok:
            defaults[name] = value
        else:
            ignored.append(key)
    return ignored


def _load() -> None:
    try:
        with open(CONFIG_PATH, "rb") as f:
            ignored = apply(tomllib.load(f), globals())
        if ignored:
            logging.warning("config.toml: chaves inválidas ignoradas: %s", ", ".join(ignored))
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:      # arquivo malformado não pode impedir o monitor de subir
        logging.warning("config.toml ignorado: %s", e)


_load()
