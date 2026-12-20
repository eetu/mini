# Services

## Ports

Caddy listens on the ports that other devices use and passes requests on to the services,
which listen only on the Mac itself.

| Service | Port | Port on the Mac itself |
|---|---|---|
| Ollama | 11434 | 11435 |
| oMLX (+ Splash) | 8194 | 8195 |
| ComfyUI | 8188 | 8189 |
| whisper.cpp | 8190 | 8191 |
| Piper | 8192 | 8193 |
| scribe-press | 3005 | 3015 |
| MLflow | 5050 | 5001 |
| SSH | 22 | |
| Screen Sharing, if turned on | 5900 | |

The firewall lets in everything from your network and your VPN, and nothing from anywhere
else. It doesn't limit which ports they can reach.

scribe-press converts audiobooks for [scribe](https://github.com/eetu/scribe), and
[MLflow](https://mlflow.org) keeps track of machine-learning experiments. Both are always
installed, and both ask for a key by default.

## Models

| Service | Model | Memory while loaded |
|---|---|---|
| Ollama | `gemma4:26b` | 18 GB |
| Ollama | `gemma4:e4b` | Not measured |
| Ollama | `embeddinggemma:300m`, for embeddings | Not measured |
| oMLX | `mlx-community/gemma-4-26b-a4b-4bit` | ~16–18 GB |
| oMLX | `mlx-community/gemma-4-e4b-it-4bit` | ~5 GB |
| oMLX | `mlx-community/embeddinggemma-300m-bf16` | ~0.6 GB |
| oMLX (Splash) | `Qwen4-35B-A3B-UD-IQ4_XS` + `DFlash2` draft | ~16–18 GB (with Engram offload) |
| ComfyUI | Flux.1 Kontext, edits an image as instructed | 14 GB |
| ComfyUI | Flux.1 Fill, repaints a masked part of an image | 15 GB |
| ComfyUI | Z-Image Turbo, makes an image from text | 11 GB |
| whisper.cpp | `ggml-large-v3-turbo-q8_0.bin` | 1 GB, always |
| Piper | Two English voices and a Finnish one | 0.2 GB, and 0.15 GB per voice, always |

These are the maintainer's figures for an M4 Pro with 24 GB. The larger chat model and an
image model don't fit together, so a program that uses both must
[unload the chat model first](using-the-endpoints.md#images). ComfyUI keeps its model in
memory until it is told to free it or is restarted.

## What changes on the Mac

| Area | Change |
|---|---|
| SSH | `/etc/ssh/sshd_config` is replaced. Only keys work, only the users in `AllowUsers` can log in, and root can't. Public keys are added but never removed. |
| Firewall | pf blocks incoming connections from outside your network and VPN |
| Power | Never sleeps, wakes over the network, and starts again after a power cut |
| Updates | macOS and App Store updates are downloaded and installed automatically |
| Software | Homebrew, the tools in [`files/Brewfile`](../files/Brewfile), and the services above |
| Shell | fish becomes the login shell, unless `SHELL` names another |
| Backup and search | Time Machine and Spotlight skip the Ollama, oMLX (models + KV cache), ComfyUI, whisper.cpp and Piper models |

Models are stored under `/Users/Shared`, and keys in `/etc/secrets`, which only root can
read.

## What runs in the background

| Job | Runs | Does |
|---|---|---|
| Health check | Every minute | Restarts Ollama, oMLX, ComfyUI, whisper.cpp or Piper after three failed checks in a row |
| Disk check | Every hour | Logs a warning when less than `DISK_ALERT_GB` (20) is free |
| Log rotation | Every day | Compresses logs larger than 10 MB and keeps the latest few. Caddy rotates its access log itself and keeps 30 days at most. The logs of scribe-press and MLflow aren't rotated. |
| Beszel agent, if turned on | Always | Sends measurements to your Beszel hub. It opens no port. |
