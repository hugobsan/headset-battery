# 🎧 Headset Battery

[![CI](https://github.com/hugobsan/headset-battery/actions/workflows/ci.yml/badge.svg)](https://github.com/hugobsan/headset-battery/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/hugobsan/headset-battery)](https://github.com/hugobsan/headset-battery/releases/latest)
[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-blue)](LICENSE)

Monitor de bateria para o **MCHOSE V9 Pro** (dongle 2.4 GHz) no Ubuntu. Fica na bandeja, aprende o seu consumo
real e estima quanto tempo de uso ainda resta.

<p align="center"><img src="docs/screenshot.png" width="560" alt="Painel com percentual, tempo de uso, consumo, autonomia, gráfico e histórico"></p>
<p align="center"><sub>Dados de demonstração</sub></p>

- 🔋 Percentual na barra superior
- ⏱️ Tempo de uso, bateria consumida e consumo médio por hora desde a última recarga
- 🔮 Autonomia estimada pelo consumo real, ignorando ociosidade, headset desligado e PC suspenso
- 📈 Gráfico e histórico de recargas, preservados entre reinicializações
- 🔔 Alertas de bateria baixa (20% e 10%)
- 🪶 ~24 MB de RAM, uma leitura por minuto, sem dependências do pip

## Instalação

Requer Ubuntu 24.04 ou mais novo, com GNOME.

**1. HeadsetControl 4.3+** (quem conversa com o dongle):

```bash
sudo add-apt-repository ppa:sapd/headsetcontrol
sudo apt install headsetcontrol
```

Confira se aparece o percentual com `headsetcontrol -b`.

**2. Headset Battery:**

```bash
wget -P /tmp https://github.com/hugobsan/headset-battery/releases/latest/download/headset-battery.deb
sudo apt install /tmp/headset-battery.deb
systemctl --user daemon-reload
systemctl --user start headset-battery
```

Pronto: o ícone aparece na bandeja e volta sozinho a cada login.

**Atualizar:** repita o passo 2, trocando `start` por `restart`.
**Remover:** `sudo apt remove headset-battery`. O histórico fica em `~/.local/share/headset-battery`.

## Uso

| Quero | Faça |
|---|---|
| Ver os números | Clique no ícone da bandeja |
| Abrir o painel | **Abrir painel** no menu, ou clique do meio no ícone |
| Resumo no terminal | `headset-battery status` |
| Parar até o próximo login | **Encerrar** no menu |
| Voltar a monitorar | Abra **Bateria do headset** no menu de aplicativos |

A primeira estimativa aparece após 1 h de uso e 3% consumidos. Até 15% ela é marcada como preliminar.

## Configuração (opcional)

Crie `~/.config/headset-battery/config.toml` só com o que quiser mudar e rode
`systemctl --user restart headset-battery`:

```toml
alert_levels = [30, 15]     # % dos alertas; o menor é o crítico
idle_after = 600            # segundos sem áudio até contar como ocioso
recharge_min_rise = 5       # pontos de subida que caracterizam uma recarga

# Outro headset suportado pelo HeadsetControl (não testado):
device_name = "Meu headset"
usb_id = "1038:12ad"        # veja com lsusb
audio_match = "arctis"      # trecho do nome em: pactl list short sinks
```

Todas as chaves: [`config.py`](headset_battery/config.py).

## Problemas comuns

| Sintoma | Causa provável |
|---|---|
| Nenhum ícone na bandeja | Extensão desativada: `gnome-extensions enable ubuntu-appindicators@ubuntu.com` |
| "Desconectado ou carregando" com o headset ligado | Rode `headsetcontrol -b`. Sem resposta, reconecte o dongle |
| "Sem acesso ao dongle" | Reconecte o dongle após instalar o HeadsetControl (regras udev) |
| Nenhuma recarga registrada | Subidas menores que 5 pontos não abrem um novo ciclo |
| Outra coisa | `journalctl --user -u headset-battery -f` |

**Por que não mostra "carregando"?** Com o cabo conectado, o V9 Pro sai do link 2.4 GHz e fica idêntico a desligado.
A recarga é reconhecida pela subida do nível quando ele volta.

## Desenvolvimento

```bash
git clone https://github.com/hugobsan/headset-battery && cd headset-battery
./install.sh               # roda a partir desta pasta, sem sudo (--uninstall desfaz)
python3 -m unittest        # testes
packaging/build-deb.sh     # gera dist/headset-battery.deb
```

Python, PyGObject e SQLite, em ports e adapters:

    domain.py    regras puras: segmentos, ciclos, taxa, alertas
    ports.py     BatterySource, ActivityProbe, HistoryStore, Notifier
    monitor.py   caso de uso: ler, gravar, alertar
    adapters/    headsetcontrol, pipewire, sqlite_store, notifier | tray e window (interface)
    __main__.py  composição

Para uma nova fonte de leitura, crie um adapter com `name` e `read()` e inclua-o na lista em `__main__.py`.
A taxa é `Σ(peso·queda) / Σ(peso·horas)` dos períodos em uso, com meia-vida de 20 h de uso.

### Publicar uma versão

1. Altere `__version__` em `headset_battery/__init__.py` ([SemVer](https://semver.org/lang/pt-BR/)) e faça commit.
2. `git tag vX.Y.Z && git push origin main vX.Y.Z`

O GitHub Actions confere se a tag bate com a versão, roda os testes e publica o `.deb` com as notas.

## Licença

[MIT](LICENSE). O [HeadsetControl](https://github.com/Sapd/HeadsetControl) é um projeto independente (GPL-3.0).
