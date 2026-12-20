# Copy this file to all.py and fill in your values.
# all.py is gitignored — never commit it.

NETWORK = {
    "lan_cidr": "192.168.x.0/24",  # your LAN subnet
    "lan_ip": "192.168.x.y",  # static IP reserved for the Mini (router-pinned)
    "wg_subnet": "10.8.0.0/24",  # raspi WireGuard subnet — clients reaching us via VPN
}

SHELL = "/opt/homebrew/bin/fish"  # /bin/zsh, /bin/bash, /opt/homebrew/bin/fish

SSH = {
    # Public keys appended to ~ssh_user/.ssh/authorized_keys at deploy time.
    # Public keys are not secret — list them directly. Store the matching
    # private keys wherever you keep them (1Password SSH-key items, password
    # manager, etc.). The deploy never reads private keys.
    "authorized_keys": [
        # "ssh-ed25519 AAAAC3... your-comment",
    ],
}

# Base CLI tools installed via Homebrew. Edit `files/Brewfile` for the canonical list.
BREW = {
    "auto_update": True,  # run `brew update && brew upgrade` once per 24h on deploy
}

OLLAMA = {
    # Pin the Ollama.app version downloaded from GitHub releases. The official
    # .app bundles parts of the image-gen runtime that the Homebrew formula
    # omits; we install via tasks/ollama.py from
    # https://github.com/ollama/ollama/releases/<version>/Ollama-darwin.zip
    # and point the LaunchDaemon at the embedded server binary.
    "version": "v0.22.0",
    # Caddy listens on `port` (LAN-facing); ollama listens on `internal_port` (127.0.0.1 only).
    "port": 11434,
    "internal_port": 11435,
    # When True, Caddy enforces `Authorization: Bearer $OLLAMA_API_KEY` on every request.
    # Token comes from the `ollama` 1Password item, field `api_key`.
    # When False, Caddy is a transparent reverse proxy — no auth, LAN trust only.
    "require_api_key": False,
    # Models pulled at deploy time. See https://ollama.com/library/gemma4/tags
    # for sizes — `gemma4:26b` (18 GB, q4_K_M default) is the recommended daily
    # driver on 24 GB unified memory. Tag bare size variants (`26b`, `e4b`); only
    # append a quantization suffix (`-q8_0`, `-bf16`, …) when overriding the default.
    #
    # When `prune_unlisted` is True this list is the SOURCE OF TRUTH — any model
    # present on the box but not in this list is removed on the next deploy.
    # Drop a name here to delete it. Manual `ollama pull` of test models will
    # also be wiped — pin them here if you want them to survive.
    "models": [
        "gemma4:26b",
        "gemma4:e4b",
        # Embedding model for RAG / semantic search via /api/embed.
        # embeddinggemma:300m: 300M params, 768-dim (Matryoshka-truncatable
        # to 512/256/128), ~622 MB, 100+ languages including Finnish.
        # Released Sep 2025; SoTA for sub-500M multilingual embeddings.
        # Requires ollama >= 0.11.10. Replaced the older nomic-embed-text
        # (Apache 2.0, 2023, English-only, 137M).
        "embeddinggemma:300m",
    ],
    # Strict declarative mode for the model set. False (default) leaves
    # ad-hoc-pulled models in place. True turns the deploy into a reconciler
    # that removes anything not listed above.
    "prune_unlisted": False,
    # How long ollama keeps a model resident in RAM after the last request.
    # 15m frees memory between coding sessions; bump if you find yourself waiting through reloads.
    # Per-request override: include `"keep_alive": "1h"` (or `0`) in the JSON body.
    "keep_alive": "15m",
    # Model to warm into RAM at every Mini boot. Fires once after the daemon
    # comes up so the first interactive request doesn't pay the ~5–15 s cold
    # load. Set to None to disable. Must be one of `models` above.
    "warmup_model": "gemma4:26b",
    # Where ollama stores model blobs. Survives `brew uninstall ollama`.
    "models_path": "/Users/Shared/ollama-models",
}

# oMLX + Splash — native Apple Silicon MLX inference server with continuous
# batching and a two-tier RAM + paged SSD KV cache (https://github.com/jundot/omlx).
# Runs side-by-side with Ollama on its own port so you can benchmark before
# retiring Ollama. Set `enabled` to False to tear the daemon down without
# deleting downloaded weights.
OMLX = {
    "enabled": True,
    # Pin the official oMLX.app release from https://github.com/jundot/omlx/releases
    # (pre-compiled with native custom Metal kernels; avoids requiring full Xcode
    # on the Mini, which the Homebrew formula needs for --with-custom-kernel).
    "version": "0.8.7",
    # Caddy listens on `port` (LAN-facing); oMLX listens on `internal_port` (127.0.0.1 only).
    "port": 8194,
    "internal_port": 8195,
    # When True, Caddy enforces `Authorization: Bearer $OMLX_API_KEY` on every request.
    # Token comes from the `omlx` 1Password item, field `api_key`.
    "require_api_key": False,
    # Models live in the two-level `<owner>/<repo>` structure oMLX scans natively;
    # paged SSD KV cache stores evicted prefix blocks as safetensors. Both paths
    # are excluded from Time Machine + Spotlight by tasks/storage.py.
    "models_path": "/Users/Shared/omlx-models",
    "cache_path": "/Users/Shared/omlx-cache",
    "ssd_cache_max_size": "20GB",
    # Unified memory guard ceiling in GB on a 24 GB Mac mini (leaves ~6 GB
    # for macOS + Whisper + Piper). Passed as `--memory-guard-gb`.
    "memory_guard_gb": 18,
    # Idle unload timeout in seconds (900 = 15m, matches OLLAMA["keep_alive"]).
    "default_model_ttl": 900,
    # When True, passes `--headless` (disables oMLX's `/admin` web UI). Leaving
    # False keeps `/admin` reachable on LAN for KV-cache and engine inspection.
    "headless": False,
    # HuggingFace MLX repos downloaded into `<models_path>/<owner>/<repo>`.
    "models": [
        "mlx-community/gemma-4-26b-a4b-4bit",
        "mlx-community/gemma-4-e4b-it-4bit",
        "mlx-community/embeddinggemma-300m-bf16",
    ],
    # Splash external engine (`incoai/tap/splash`) for DFlash 2 speculative
    # decoding on supported GGUF models. Each entry pulls a GGUF quant (either
    # via `allow_patterns` + `model_id` for single-file or sharded repos, or
    # `file` for an exact filename) plus its matching DFlash2 draft repo into
    # `models_path` and marks the model with `"external_engine": "splash"` in
    # oMLX's model_settings.json. Qwen4-35B-A3B (MoE, 3B active, Engram SSD
    # offload) at UD-IQ4_XS fits 24 GB Macs comfortably; swap to Qwen3.8-27B
    # or UD-Q4_K_M as needed.
    "splash": {
        "enabled": True,
        "models": [
            {
                "repo": "unsloth/Qwen4-35B-A3B-GGUF",
                "model_id": "Qwen4-35B-A3B-UD-IQ4_XS",
                "allow_patterns": ["*UD-IQ4_XS*.gguf", "*UD-IQ4_XS*/*", "mmproj*.gguf"],
                "draft_repo": "incoai/Qwen4-35B-A3B-DFlash2",
            },
        ],
    },
}

# Disk space alert threshold (GB). When free space on the volume containing
# /Users/Shared drops below this, tasks/diskalert.py emits a `user.warn`
# entry to the macOS unified log every hour. 20 GB leaves ~2x headroom for a
# Flux model download mid-deploy. Visible via:
#   log show --predicate 'eventMessage contains "mini-diskalert"' --last 1d
DISK_ALERT_GB = 20

CADDY = {
    "version": "2",  # tracks the Homebrew major; pin if you want exact reproducibility
}

# Whisper.cpp — speech-to-text. The Homebrew formula disables the HTTP server
# (`WHISPER_BUILD_SERVER=OFF`), so tasks/whisper.py clones whisper.cpp at this
# tag and builds `whisper-server` from source via cmake. Models come from
# https://huggingface.co/ggerganov/whisper.cpp/tree/main.
WHISPER = {
    "version": "v1.9.3",
    "port": 8190,
    "internal_port": 8191,
    # Large-v3-turbo q8_0 (~874 MB): turbo's decoder-distilled architecture
    # keeps inference fast (~40x realtime on M4 Pro Metal), and q8_0 keeps
    # the language-detection head accurate enough for sub-3-second European
    # utterances. The cheaper q5_0 variant mis-detects Finnish as
    # Russian/Polish too often. The matching .bin lives at
    # https://huggingface.co/ggerganov/whisper.cpp/tree/main.
    "model_filename": "ggml-large-v3-turbo-q8_0.bin",
    # When True, Caddy enforces `Authorization: Bearer $WHISPER_API_KEY`.
    # Token comes from the `whisper` 1Password item, field `api_key`.
    "require_api_key": False,
}

# Scribe-press — Audible AAX/AAXC decrypt + remux worker. Compiled from
# source at the tip of the tracked branch on https://github.com/eetu/scribe.
# Tracks a moving branch (default `main`), same vibe as the raspi-side
# `scribe:main` container image — scribe is too young for proper semver.
# The build step hashes against GH's commit SHA, so a redeploy is a no-op
# when nothing has changed upstream. Flip to a tag once scribe stabilizes.
# Pi-side `scribe` backend sends jobs over Caddy with `Authorization:
# Bearer $SCRIBE_PRESS_API_KEY`; the same value lives in the raspi `scribe`
# 1Password item under `press_token` so both halves agree.
SCRIBE_PRESS = {
    "repo": "eetu/scribe",
    "branch": "main",
    "port": 3005,
    "internal_port": 3015,
    # Concurrent jobs. M4 Pro can handle 2–4 simultaneous ffmpeg remuxes
    # easily; SSD write bandwidth is the limit, not CPU.
    "max_jobs": 2,
    # Bearer required by default — press is on the LAN and would otherwise
    # let any LAN client trigger downloads.
    "require_api_key": True,
}

# Piper TTS — text-to-speech. Pure-Python install via uv venv pulling
# piper-tts from PyPI, served by files/piper-server.py (`POST /`, `GET /voices`).
# Voices download from the rhasspy/piper-voices HF repo. Pin piper-tts version
# to the latest PyPI release that ships an arm64 macOS wheel.
PIPER = {
    "version": "1.8.0",  # piper-tts on PyPI
    "port": 8192,
    "internal_port": 8193,
    # Voice slugs (`<lang>-<voice>-<quality>`) from
    # https://huggingface.co/rhasspy/piper-voices/. List as many as you want;
    # the first seeds the daemon (`-m`), and clients can switch at request
    # time by including `"voice": "<slug>"` in the POST body. Languages
    # catalogued at https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/VOICES.md
    # — 40+ supported (en_US, fi_FI, de_DE, fr_FR, sv_SE, ja_JP, …).
    "voices": [
        "en_US-amy-medium",
        "en_US-ryan-medium",
        "fi_FI-harri-medium",
    ],
    # When True, Caddy enforces `Authorization: Bearer $PIPER_API_KEY`.
    "require_api_key": False,
}

# ComfyUI — opinionated image stack: Flux.1 Kontext [dev] and Flux.1 Fill [dev]
# for editing, Z-Image Turbo for text to image, all as GGUF.
# tasks/comfyui.py installs ComfyUI from the GitHub source tarball for
# COMFYUI["version"] into /Applications/ComfyUI/, builds a `.venv` via `uv`
# from requirements.txt, and pulls a fixed set of weights. Model URLs and
# target subdirs live in tasks/comfyui.py — not here — because the stack is
# intentionally not user-configurable. The
# LaunchDaemon runs `.venv/bin/python main.py` bound to 127.0.0.1, and Caddy
# gates the LAN-facing port the same way it does ollama.
#
# Memory: Flux Kontext needs ~14 GB resident; loading alongside Gemma 26B
# (~18 GB) will OOM. The calling app is expected to coordinate eviction —
# send `"keep_alive": 0` to ollama before invoking ComfyUI, or rely on a short
# OLLAMA["keep_alive"]. ComfyUI keeps the checkpoint in RAM until process exit.
COMFYUI = {
    # Pin a ComfyUI git tag — the deploy downloads
    # https://github.com/comfyanonymous/ComfyUI/archive/refs/tags/<version>.tar.gz
    # and extracts to /Applications/ComfyUI. Bumping this wipes the existing
    # install directory (incl. .venv) and reinstalls. Models live outside
    # the install dir and survive version bumps.
    "version": "v0.34.0",
    # Caddy listens on `port` (LAN-facing); ComfyUI listens on `internal_port` (127.0.0.1 only).
    "port": 8188,
    "internal_port": 8189,
    # When True, Caddy enforces `Authorization: Bearer $COMFYUI_API_KEY` on every request.
    # Token comes from the `comfyui` 1Password item, field `api_key`.
    # When False, Caddy is a transparent reverse proxy — no auth, LAN trust only.
    "require_api_key": False,
}

# Beszel agent — outbound monitoring agent that dials the raspi hub.
# When enabled, requires the 1Password item `mini/beszel-agent` with hidden fields
# `token` (universal token from the hub) and `key` (hub ed25519 public key).
# Both copy from the running raspi: hub UI > Add System, or
# /etc/secrets/beszel-agent.env on the raspi.
BESZEL = {
    "enabled": False,
    # Pin the agent binary to the same major as the raspi hub. Mismatched
    # major versions can break the WS protocol. Releases:
    # https://github.com/henrygd/beszel/releases
    # Agents from v0.19.0 verify the hub's HTTPS certificate. A hub behind a
    # self-signed cert needs CA_CERT_FILE pointing at its CA; a publicly
    # trusted cert (Let's Encrypt via the hub's reverse proxy) needs nothing.
    "version": "v0.20.0",
    # Where the agent dials the hub. The raspi hub binds to 127.0.0.1 only,
    # so this must be a network-reachable address. Pick one:
    #   - Through the raspi Traefik route (TLS): "https://beszel.<your-domain>"
    #   - Direct to raspi LAN IP (only if you expose the hub on the LAN, which
    #     the raspi project does NOT do by default).
    "hub_url": "https://beszel.example.com",
    # Optional temp-sensor filter (agent `SENSORS` env, needs agent >= v0.12.11).
    # Whitelist by default; blacklist with a leading "-". Empty string disables
    # temp monitoring entirely. On Apple Silicon "PMU tcal" is a calibration
    # reference (a fixed ~52 C that ignores load, not a real hotspot) — blacklist
    # it so it stops skewing the dashboard / PRIMARY_SENSOR pick. Omit the key
    # to report every sensor.
    "sensors": "-PMU tcal",
}

# MLflow tracking + model registry for finkeyb (tasks/mlflow.py). require_api_key=True gates
# the Caddy-fronted port on `Authorization: Bearer $MLFLOW_API_KEY` (1Password item `mini/mlflow`,
# field `api_key`). Pin `version` to whatever the finkeyb backend resolves (uv.lock).
MLFLOW = {
    "version": "3.14.0",
    # 5000 is reserved by macOS ControlCenter (AirPlay Receiver) — use 5050 LAN-facing.
    "port": 5050,
    "internal_port": 5001,
    "require_api_key": True,
}

# finkeyb scheduled retrain box (tasks/finkeyb.py). enabled=True clones FINKEYB["repo"], trains
# on MPS nightly at retrain_hour, and pushes a promoted model. Requires 1Password item `mini/finkeyb`
# with hidden fields `gh_token` (fine-grained PAT, contents:write) + `api_token`, and field
# `api_url` (the deployed testbed base URL). enabled=False tears the daemon down.
FINKEYB = {
    "enabled": False,
    "repo": "youruser/finkeyb",
    "branch": "main",
    "retrain_hour": 4,
    "min_new_swipes": 20,
}

# Apple Screen Sharing (VNC on 5900). True bootstraps + enables the
# com.apple.screensharing LaunchDaemon. False (or omitted) tears it down and
# disables it across reboots. pf's LAN+WG perimeter already gates 5900 — no
# extra firewall rule needed. Connect via Finder > Cmd+K > vnc://<lan_ip>.
SCREEN_SHARING = False
