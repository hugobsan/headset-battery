"""ActivityProbe via pactl (PipeWire/PulseAudio). Casa pelo nome, então serve também para Bluetooth."""
import json
import os
import subprocess


class PipeWireActivity:
    def __init__(self, match: str):
        self.match = match.lower()

    def is_active(self) -> bool:
        """Na dúvida (pactl falhou), considera em uso: com o headset ligado é o caso comum."""
        try:
            return any(self._running(kind) for kind in ("sinks", "sources"))
        except (OSError, ValueError, subprocess.SubprocessError):
            return True

    def _running(self, kind: str) -> bool:
        out = subprocess.run(["pactl", "-f", "json", "list", kind], capture_output=True, check=True,
                             timeout=5, env={**os.environ, "LC_ALL": "C"}).stdout
        for node in json.loads(out.decode(errors="replace")):
            name = node.get("name") or ""
            if name.endswith(".monitor") or node.get("state") != "RUNNING":
                continue
            if self.match in f"{name} {node.get('description')}".lower():
                return True
        return False
