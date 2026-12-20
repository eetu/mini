# Mini IaC

Agentless infrastructure-as-code for a Mac mini M4 Pro (24 GB) running a small constellation of local AI services as LAN-facing endpoints: Ollama (chat LLM + embeddings), ComfyUI (image generation and editing), Whisper.cpp (speech-to-text), and Piper (text-to-speech), plus scribe-press (audiobook worker for `../scribe`) and MLflow. Uses **pyinfra** (Python, SSH-only, no agents). Sibling project to `../raspi`.

## Deploy

```fish
uv run pyinfra inventory.py deploy.py
```

Secrets come from the `mini` 1Password vault via the `op` CLI (desktop-app
integration). The first `op` call in a deploy triggers Touch ID — no session
env var to set. Needed whenever a service's `require_api_key` flag is True or
`BESZEL["enabled"]` is True; a deploy that touches no secrets never calls `op`.

Idempotent — safe to re-run at any time.

## Validate before commit

```fish
uv run ruff check .
uv run ruff format .
```

Linting + a careful read is the pre-commit check. `pyinfra --dry` lists the steps a deploy would run, but it connects to the Mini to do so.

## Key files

| File | Purpose |
|---|---|
| `deploy.py` | Entry point — ordered list of `local.include()` task files |
| `inventory.py` | SSH target (Mini IP, user, key) — gitignored |
| `group_data/all.py` | Service config (ports, models, flags) — gitignored |
| `group_data/all.example.py` | Template for `all.py` — keep in sync when adding config |
| `vault.py` | 1Password CLI helpers — secrets fetched at deploy time |
| `tasks/` | One file per concern (bootstrap, ssh, firewall, …) |
| `files/` | Static config files copied to the Mini verbatim |
| `docs/` | User docs: setup, using the endpoints, operations, services. Update them with the config. |

## Service / task patterns

### LaunchDaemon (Caddy, Ollama, ComfyUI, Whisper, Piper, healthcheck, …)

1. Render plist + any inline config (Caddyfile, wrapper script) as Python strings
2. `files.put` the plist into `/Library/LaunchDaemons/{label}.plist`
3. `tasks.util.kickstart_if_changed(label, hash, env_files=...)` — bootstraps on first run, kickstarts when the hashed inputs change
4. Stamp file at `/var/db/.{label}-stamp` records the last-applied hash

### Hash-based restart

The same pattern as raspi systemd, swapped for launchd:
- raspi: `systemctl restart svc` + `/etc/systemd/system/.{svc}-stamp`
- mini: `launchctl kickstart -k system/{label}` + `/var/db/.{label}-stamp`

`env_files` lets a service detect rotated secrets written by `tasks/secrets.py` without the service task itself reading the secret value.

## Architecture

```
LAN client  ─►  http://192.168.1.155:11434  ─►  Caddy  ─►  127.0.0.1:11435  ─►  Ollama
LAN client  ─►  http://192.168.1.155:8194   ─►  Caddy  ─►  127.0.0.1:8195   ─►  oMLX (+ Splash)
LAN client  ─►  http://192.168.1.155:8188   ─►  Caddy  ─►  127.0.0.1:8189   ─►  ComfyUI
LAN client  ─►  http://192.168.1.155:8190   ─►  Caddy  ─►  127.0.0.1:8191   ─►  Whisper.cpp
LAN client  ─►  http://192.168.1.155:8192   ─►  Caddy  ─►  127.0.0.1:8193   ─►  Piper
WG client   ─►  (same, via raspi WG → LAN routing)
ai.<domain> ─►  raspi Traefik (TLS termination)  ─►  http://192.168.1.155:11434  ─►  same chain
```

- **Caddy** owns every LAN-facing port via one daemon. `tasks/caddy.py` iterates over a `SERVICES` tuple — adding a service is a one-line append. Each site block gates on `Authorization: Bearer` independently when its `require_api_key` flag is True. Adds `X-Forwarded-For` upstream so service logs record the originating LAN client. Access log auto-rotates via `roll_size`/`roll_keep`.
- **Ollama** binds to `127.0.0.1:{OLLAMA["internal_port"]}` — never reachable except through Caddy. Installed from the official `Ollama.app` zip (not Homebrew — that build omits parts of the image-gen runtime). Optional boot-time warmup via `OLLAMA["warmup_model"]` so the first request after reboot doesn't pay the cold-load.
- **oMLX + Splash** (`tasks/omlx.py`, optional via `OMLX["enabled"]`) binds to `127.0.0.1:{OMLX["internal_port"]}` behind Caddy `:8194`, running side-by-side with Ollama for benchmarking. Installed from the official `oMLX-<version>-<macos>.dmg` GitHub release into `/Applications/oMLX.app` (ships pre-compiled native custom Metal kernels without needing full Xcode on the Mini, matching Ollama's `.app` pattern), with Splash installed via Homebrew (`incoai/tap/splash`). Native MLX serving with continuous batching, a paged SSD KV cache under `/Users/Shared/omlx-cache`, OpenAI (`/v1/*`) + Anthropic (`/v1/messages`) APIs, and Splash as an external Metal engine for DFlash 2 speculative decoding on GGUF models (e.g. `Qwen4-35B-A3B-UD-IQ4_XS` + `incoai/Qwen4-35B-A3B-DFlash2`). Loopback bind allows `skip_api_key_verification: true` in `/Users/Shared/omlx-home/.omlx/settings.json` so Caddy owns LAN auth and `../chat` can unload models via `POST /admin/api/models/{id}/unload` before ComfyUI runs or when switching large models. oMLX also enforces `default_model_ttl` (15m idle unload) and `max_model_memory` (18 GB LRU eviction) across both MLX and Splash subprocesses while keeping the SSD KV cache intact.
- **ComfyUI** binds to `127.0.0.1:{COMFYUI["internal_port"]}`. Opinionated stack: Flux.1 Kontext [dev] GGUF for edit-by-reference img2img + Flux.1 Fill [dev] GGUF for masked inpaint/outpaint + Z-Image Turbo GGUF for pure txt2img, all on MPS (FP8 unsupported on the MPS backend), weights pulled from HuggingFace by `tasks/comfyui.py`. Only one diffusion model is resident per request — workflow selects which. Z-Image txt2img replaces Ollama's experimental MLX imagegen runner, which panics on z-image-turbo / flux2-klein (ollama/ollama#16079, still open as of v0.24); ComfyUI runs the same model cleanly. Z-Image loads via the same city96 `UnetLoaderGGUF` / `CLIPLoaderGGUF` nodes; its Qwen3-4B encoder auto-detects to the z_image text encoder (CLIPLoader type left non-flux), and it reuses the Flux `ae.safetensors` VAE — no new VAE download. PyTorch nightly overrides the stable torch from `requirements.txt`. Memory: ~14 GB resident; coexisting with Gemma 26B (~18 GB) overflows 24 GB — calling app evicts ollama (`"keep_alive": 0`) before invoking ComfyUI. Workflow JSONs under `files/comfyui-workflows/` sync to the install dir.
- **Whisper.cpp** binds to `127.0.0.1:{WHISPER["internal_port"]}`. Built from source via cmake (the Homebrew formula ships with `-DWHISPER_BUILD_SERVER=OFF`, so brew is not an option). Metal-accelerated; default model `ggml-large-v3-turbo-q8_0.bin` (~874 MB) is ~40x realtime on M4 Pro. POST WAV to `/inference` for transcription. Other formats supported only when whisper-server runs with `--convert` + ffmpeg on the host (currently disabled — clients re-encode to WAV first).
- **Piper** binds to `127.0.0.1:{PIPER["internal_port"]}`. Pure-Python via `piper-tts[http]` in a uv venv, fronted by a small custom Flask wrapper at `files/piper-server.py` that emits chunked-WAV (default) or chunked-Ogg/Opus (`?format=opus`, ~11x bandwidth reduction, ffmpeg from the Brewfile). `PIPER["voices"]` is a list of slugs (`<lang>-<voice>-<quality>`); all live in the same `/Users/Shared/piper-voices/` dir, daemon serves all of them, and clients pick at request time via `"voice": "<slug>"` in the POST body. `/voices` shape preserved verbatim from upstream so existing clients (../chat) don't have to change. 40+ languages supported upstream.
- **pf** trusts LAN + WG fully (`pass in quick from $lan/$wg keep state`); no per-port rules needed for new services.
- **Pi-side** (separate repo) handles `ai.<domain>` DNS + Traefik routing + TLS — no work on the Mini for that.
- **Beszel agent** (optional, `BESZEL["enabled"]`) — native LaunchDaemon dialing the raspi hub via WebSocket using `BESZEL["hub_url"]` + a TOKEN/KEY pair from 1Password. No inbound port; nothing for pf to allow.
- **Healthcheck** (`tasks/healthcheck.py`) — 60s poll of each upstream's loopback port. Three consecutive failures kicks the daemon via `launchctl kickstart -k` and emits a `user.warn` syslog entry. Catches hangs that `KeepAlive=true` doesn't.
- **Disk alert** (`tasks/diskalert.py`) — hourly `df` on `/Users/Shared`. Below `DISK_ALERT_GB`, emits `user.warn` to the unified log.
- **SSH users** — `files/sshd_config` names the allowed user (`AllowUsers eetu`) and is copied verbatim, so it does not follow `ssh_user` in the inventory. Anyone else deploying this repo has to edit it first or is locked out.
- **Log rotation** (`tasks/logrotate.py`) — daily copytruncate of launchd-captured logs at 10 MiB threshold. Caddy's access log self-rotates via the Caddyfile `roll_size`/`roll_keep` directives. A service that logs through launchd needs an entry in `ROTATIONS`; scribe-press and MLflow have none.

## Secrets handling — AI assistants read this

**Do NOT read secret values into your context.** All live credentials are in `/etc/secrets/*` on the Mini (env files written by `tasks/secrets.py`) and in the `mini` 1Password vault. `group_data/all.py` itself contains only non-secret config — it is safe to read and to edit when mirroring additions made to `group_data/all.example.py`.

**Banned operations** (these dump plaintext into the conversation transcript):
- `ssh mini sudo cat /etc/secrets/...`
- `ssh mini sudo grep ... /etc/secrets/...`
- Reading raw values from `op item get ...` / `op read ...` (item names, field *labels*, and `op item list`/membership checks are fine — values are not)

**Allowed operations** (secret stays inside the shell, never echoed):
- `ssh mini sudo launchctl kickstart -k system/com.eetu.caddy` / `print system/com.eetu.caddy` / log file tails (provided the service doesn't log its own secrets)
- `ssh mini sudo ls -la /etc/secrets/` (filenames only, no contents)
- `ssh mini sudo stat /etc/secrets/ollama.env` (size/mode/mtime, no contents)
- `ssh mini sudo shasum -a 256 /etc/secrets/ollama.env` (hash for change detection)

Rule of thumb: it's fine to *use* a secret in a remote command, never to *transport* it into the assistant's context.

## SSH access

Public keys for the deploy/admin user are listed in `SSH["authorized_keys"]` in `group_data/all.py`. They're managed idempotently — added if missing, never removed by IaC. Private keys are stored in 1Password (SSH-key item type) for the user's personal use; the deploy never reads them.

## 1Password

Items live in a 1Password vault named `mini`. See `vault.py` docstring for the full item list. Secrets are fetched locally at deploy time via the `op` CLI (desktop-app integration — first call triggers Touch ID, no session env var) and written to `/etc/secrets/` on the Mini (never committed to git). `op` is only called when a service flag enables auth.

### Rotating a service API key

```fish
# generate a new token
openssl rand -hex 32
# paste it into the `api_key` hidden field on the matching 1Password item:
#   mini/ollama, mini/omlx, mini/comfyui, mini/whisper, mini/piper, mini/scribe-press, or mini/mlflow
uv run pyinfra inventory.py tasks/secrets.py tasks/caddy.py
```

`tasks/caddy.py` hashes every `/etc/secrets/<service>.env` at run time, so a rotated secret triggers a kickstart without any plist change.

### Enabling / disabling auth

Flip the matching `require_api_key` flag on `OLLAMA`, `OMLX`, `COMFYUI`, `WHISPER`, `PIPER`, `SCRIBE_PRESS`, or `MLFLOW` in `group_data/all.py`, then redeploy. Going from True → False removes the matching `/etc/secrets/<service>.env` and switches that site block to a transparent reverse proxy. False → True requires the 1Password item to exist with `api_key` populated, or the matching `vault.<service>_api_key()` getter raises before any file is written.

### Bumping ComfyUI

```fish
# edit COMFYUI["version"] in group_data/all.py to a new git tag from
# https://github.com/comfyanonymous/ComfyUI/tags
uv run pyinfra inventory.py tasks/comfyui.py
```

Wipes `/Applications/ComfyUI/` (incl. `.venv`), re-extracts the source tarball, and rebuilds the venv from the bundled `requirements.txt`. Weights under `/Users/Shared/comfyui-models/` are untouched. Custom nodes are NOT preserved across version bumps — the stack is intentionally vanilla.

### Bumping Whisper.cpp

```fish
# edit WHISPER["version"] in group_data/all.py to a new tag from
# https://github.com/ggml-org/whisper.cpp/tags
uv run pyinfra inventory.py tasks/whisper.py
```

Wipes `/Applications/whisper.cpp/`, re-downloads the source tarball, and rebuilds `whisper-server` via cmake. Model files under `/Users/Shared/whisper-models/` survive. Bumping `WHISPER["model_filename"]` triggers a fresh model download from `https://huggingface.co/ggerganov/whisper.cpp/tree/main` on the next deploy.

### Bumping Piper / adding voices

```fish
# edit PIPER["version"] to a new piper-tts release from
# https://pypi.org/project/piper-tts/, or append slugs to PIPER["voices"]:
#   "voices": ["en_US-amy-medium", "fi_FI-harri-medium", "de_DE-thorsten-high"]
uv run pyinfra inventory.py tasks/piper.py
```

Bumping `PIPER["version"]` wipes `/Applications/piper/.venv` and rebuilds it. Voice files under `/Users/Shared/piper-voices/` survive. Adding a slug to `voices` pulls it on the next deploy and exposes it at request time via the JSON `"voice"` field — no daemon restart cost beyond the kickstart triggered by the list change. The first slug seeds the daemon's `-m` default. Voice catalogue: https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/VOICES.md.

### Enabling / disabling the Beszel agent

Flip `BESZEL["enabled"]` in `group_data/all.py`, then redeploy. False → True needs 1Password item `mini/beszel-agent` populated with hidden fields `token` (universal token) and `key` (hub ed25519 pubkey) — both copied from the running raspi (hub UI Add System dialog, or `/etc/secrets/beszel-agent.env` on the raspi). True → False boots the daemon out and removes the binary, wrapper, plist, stamp, and env file.

## Ports in use

| Port  | Service |
|---|---|
| 22    | SSH (LAN + WG only) |
| 3005  | Caddy → scribe-press (LAN-facing) |
| 3015  | scribe-press (loopback only) |
| 5001  | MLflow (loopback only) |
| 5050  | Caddy → MLflow (LAN-facing) |
| 5900  | Apple Screen Sharing (when `SCREEN_SHARING = True`) |
| 8188  | Caddy → ComfyUI (LAN-facing) |
| 8189  | ComfyUI (loopback only) |
| 8190  | Caddy → Whisper.cpp (LAN-facing) |
| 8191  | Whisper.cpp (loopback only) |
| 8192  | Caddy → Piper (LAN-facing) |
| 8193  | Piper (loopback only) |
| 8194  | Caddy → oMLX + Splash (LAN-facing, when `OMLX["enabled"]`) |
| 8195  | oMLX (loopback only) |
| 11434 | Caddy → Ollama (LAN-facing) |
| 11435 | Ollama (loopback only) |

## Memory budget (24 GB unified)

- macOS + apps: keep ~6 GB free for browser/IDE.
- Gemma4 26B q4_K_M: ~18 GB resident when loaded.
- Flux Kontext Q6_K (+ T5 Q5_K_M + CLIP-L + VAE + LoRA): ~14 GB resident when loaded. Flux Fill Q6_K is a drop-in alternative (~9.86 GB diffusion weight vs Kontext's 9.17 GB → ~14.7 GB total resident); only one diffusion model is loaded per request, so on-disk coexistence has no RAM cost.
- Z-Image Turbo Q8_0 (~6.5 GB) + Qwen3-4B encoder Q5_K_XL (~3 GB) + reused Flux VAE: ~11 GB peak resident — the lightest of the three diffusion workflows and the fastest (8 steps, distilled). The all-GGUF path was chosen over the official bf16 weights specifically for 24 GB: bf16 (`z_image_turbo_bf16` ~12 GB + `qwen_3_4b` ~8 GB) peaks ~20 GB, too tight here. If outputs ever show colour/decode artifacts, the Flux VAE may diverge from Z-Image's own `ae.safetensors` — swap to Z-Image's copy then.
- Whisper.cpp large-v3-turbo-q8_0: ~1.0 GB resident continuously. The model loads at daemon start (whisper-server's `--model` flag is eager, not lazy) and stays mapped for the daemon's lifetime; idle RSS stays ~1 GB rather than dropping. Bouncing the daemon (`launchctl kickstart -k system/com.eetu.whisper`) frees it. Earlier q5_0 quant was ~600 MB but mis-detected Finnish too often — q8_0 buys language-ID accuracy at the memory cost.
- Piper voice + onnx runtime: ~150 MB resident per voice + ~200 MB Python overhead. Always loaded while the daemon is up.
- 18 + 14 = 32 GB > 24 GB — Ollama and ComfyUI **cannot both hold a model resident**. The calling app (`../chat`) coordinates eviction by issuing `"keep_alive": 0` to ollama before invoking ComfyUI, then a normal request reloads the LLM after the image job. ComfyUI itself keeps the checkpoint resident until process exit; bouncing the daemon (`launchctl kickstart -k system/com.eetu.comfyui`) frees its RAM.
- Whisper + Piper coexist with Gemma (18 + 1 + 0.4 + ~3 macOS base ≈ 22.4 GB) but the headroom is now ~1.5 GB rather than the ~5 GB before the q8 swap. Mixed Gemma + Whisper + Flux is firmly out — the calling app still has to evict Gemma before invoking Flux. Watch `vm.swapusage` if you start running embedding + chat + STT bursts back-to-back.
- `OLLAMA["keep_alive"] = "15m"` — model unloads between sessions; first request after idle takes ~5–15 s to reload from NVMe. `OLLAMA["warmup_model"]` (if set) loads the named model into RAM once at every boot so the first interactive request after a reboot doesn't pay the cold-load.
- Per-request `keep_alive` override wins: agents that hammer the model can pin it for the duration of their run with `"keep_alive": "1h"` in the JSON body.
