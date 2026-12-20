"""oMLX + Splash: native Apple Silicon MLX inference server with paged SSD KV cache.

We do NOT use the Homebrew omlx formula — building it with custom Metal kernels
requires full Xcode (~15 GB) + MetalToolchain on the Mini, and installing
without custom kernels prompts interactively and drops Qwen/GLM/MiniMax onto
slow generic paths. Instead (matching tasks/ollama.py) we download the official
`oMLX-<version>-<macos>.dmg` from GitHub releases, copy `oMLX.app` into
`/Applications/oMLX.app`, strip Gatekeeper quarantine, and run the bundled CLI
binary (`/Applications/oMLX.app/Contents/MacOS/omlx-cli serve`) headlessly via
LaunchDaemon bound strictly to 127.0.0.1.

Splash (`incoai/tap/splash`) is installed via Homebrew and discovered on PATH
by oMLX as an external Metal engine for DFlash 2 speculative decoding on GGUF
models (e.g. Qwen4-35B-A3B).

Models live under `OMLX["models_path"]` (`/Users/Shared/omlx-models`) in the
two-level `<owner>/<repo>` layout oMLX scans natively, and the paged SSD KV cache
lives under `OMLX["cache_path"]` (`/Users/Shared/omlx-cache`). Both are excluded
from Time Machine and Spotlight by `tasks/storage.py`.

Setting `OMLX["enabled"] = False` boots the daemon out and removes the plist,
wrapper, and stamp without deleting downloaded weights.
"""

import hashlib
import io
import json
import os
import textwrap

from pyinfra import host
from pyinfra.operations import files, server

from group_data.all import OMLX
from tasks.util import kickstart_if_changed

CLI_SYMLINK = "/usr/local/bin/omlx"

LABEL = "com.eetu.omlx"
PLIST_PATH = f"/Library/LaunchDaemons/{LABEL}.plist"
WRAPPER_PATH = "/usr/local/bin/omlx-run.sh"
APP_PATH = "/Applications/oMLX.app"
BIN_PATH = f"{APP_PATH}/Contents/MacOS/omlx-cli"
VERSION_STAMP = f"{APP_PATH}.version"
HOME_PATH = "/Users/Shared/omlx-home"
CONFIG_DIR = f"{HOME_PATH}/.omlx"
SETTINGS_PATH = f"{CONFIG_DIR}/settings.json"
MODEL_SETTINGS_PATH = f"{CONFIG_DIR}/model_settings.json"
LOG_PATH = "/opt/homebrew/var/log/omlx.log"

_user = host.data.get("ssh_user")
_enabled = bool(OMLX.get("enabled", False))


def _hf_snapshot_cmd(
    repo_id: str, dest: str, allow_patterns: list[str] | None = None, stamp_tag: str = "all"
) -> str:
    """Idempotent HuggingFace repo (or pattern-filtered) download via uv + huggingface_hub."""
    stamp = f"{dest}/.mini-download-{stamp_tag}.complete"
    if allow_patterns:
        call = (
            f"snapshot_download(repo_id={repo_id!r}, local_dir={dest!r}, "
            f"allow_patterns={allow_patterns!r})"
        )
    else:
        call = f"snapshot_download(repo_id={repo_id!r}, local_dir={dest!r})"
    return textwrap.dedent(f"""
        set -e
        if [ -f "{stamp}" ] && [ -d "{dest}" ]; then
          exit 0
        fi
        mkdir -p "{dest}"
        /opt/homebrew/bin/uv run --with huggingface_hub python - <<'PYEOF'
from huggingface_hub import snapshot_download
{call}
PYEOF
        touch "{stamp}"
    """).strip()


def _hf_file_cmd(repo_id: str, filename: str, dest: str) -> str:
    """Idempotent single-file HuggingFace download (e.g. a specific GGUF quant)."""
    target = f"{dest}/{filename}"
    stamp = f"{dest}/.{filename}.mini-complete"
    return textwrap.dedent(f"""
        set -e
        if [ -f "{stamp}" ] && [ -f "{target}" ]; then
          exit 0
        fi
        mkdir -p "{dest}"
        /opt/homebrew/bin/uv run --with huggingface_hub python - <<'PYEOF'
from huggingface_hub import hf_hub_download
hf_hub_download(repo_id={repo_id!r}, filename={filename!r}, local_dir={dest!r})
PYEOF
        touch "{stamp}"
    """).strip()


if not _enabled:
    server.shell(
        name="Tear down oMLX daemon (disabled)",
        commands=[
            f"""
            if launchctl print system/{LABEL} >/dev/null 2>&1; then
              launchctl bootout system/{LABEL} || true
            fi
            rm -f {PLIST_PATH} /var/db/.{LABEL}-stamp {WRAPPER_PATH}
            """,
        ],
    )
else:
    VERSION = OMLX["version"].lstrip("v")
    INTERNAL_PORT = OMLX["internal_port"]
    MODELS_PATH = OMLX["models_path"]
    CACHE_PATH = OMLX["cache_path"]
    SSD_CACHE_MAX_SIZE = OMLX.get("ssd_cache_max_size", "20GB")
    _raw_mem = OMLX.get("memory_guard_gb", OMLX.get("max_model_memory", 18))
    MEMORY_GUARD_GB = float(str(_raw_mem).upper().removesuffix("GB").strip())
    DEFAULT_MODEL_TTL = int(OMLX.get("default_model_ttl", 900))
    HEADLESS = bool(OMLX.get("headless", False))
    SPLASH_CFG = OMLX.get("splash") or {}
    SPLASH_ENABLED = bool(SPLASH_CFG.get("enabled", False))

    # --- Drop Homebrew omlx if present (replaced by official oMLX.app DMG) ---
    server.shell(
        name="Uninstall Homebrew omlx if present (replaced by oMLX.app)",
        commands=[
            f"""
            if /opt/homebrew/bin/brew list --formula omlx >/dev/null 2>&1; then
              sudo -u {_user} -H /opt/homebrew/bin/brew uninstall --ignore-dependencies omlx
            fi
            """,
        ],
    )

    # --- Install oMLX.app from official GitHub release DMG (pre-compiled custom kernels) ---
    # Auto-selects the matching macOS build (`macos26-27` vs `macos15-sequoia`)
    # from the host's `sw_vers -productVersion`. `ditto` preserves frameworks,
    # symlinks, and code signatures cleanly; quarantine xattr is stripped so
    # launchd never hits Gatekeeper.
    server.shell(
        name=f"Install oMLX.app v{VERSION}",
        commands=[
            textwrap.dedent(f"""
            set -e
            STAMP={VERSION_STAMP}
            if [ "$(cat "$STAMP" 2>/dev/null)" = "{VERSION}" ] && [ -x "{BIN_PATH}" ]; then
              exit 0
            fi
            MAJOR=$(sw_vers -productVersion | cut -d. -f1)
            if [ "$MAJOR" -ge 26 ]; then
              VARIANT="macos26-27"
            else
              VARIANT="macos15-sequoia"
            fi
            URL="https://github.com/jundot/omlx/releases/download/v{VERSION}/oMLX-{VERSION}-${{VARIANT}}.dmg"
            TMP=$(mktemp -d)
            MNT="$TMP/mnt"
            mkdir -p "$MNT"
            trap 'hdiutil detach "$MNT" -force >/dev/null 2>&1 || true; rm -rf "$TMP"' EXIT
            curl -fsSL -o "$TMP/oMLX.dmg" "$URL"
            hdiutil attach -nobrowse -readonly -noverify -mountpoint "$MNT" "$TMP/oMLX.dmg" >/dev/null
            rm -rf {APP_PATH}
            ditto "$MNT/oMLX.app" {APP_PATH}
            xattr -dr com.apple.quarantine {APP_PATH} 2>/dev/null || true
            if [ ! -x "{BIN_PATH}" ]; then
              echo "Expected CLI binary missing at {BIN_PATH}; contents:" >&2
              ls -la {APP_PATH}/Contents/MacOS/ >&2
              exit 1
            fi
            echo '{VERSION}' > "$STAMP"
            """).strip(),
        ],
    )

    # --- CLI symlink on PATH ---
    files.link(
        name=f"Symlink {CLI_SYMLINK} -> embedded omlx-cli",
        path=CLI_SYMLINK,
        target=BIN_PATH,
        user="root",
        group="wheel",
        present=True,
    )

    # --- Install Splash external engine via Homebrew tap ---
    if SPLASH_ENABLED:
        server.shell(
            name="Install Splash via Homebrew (incoai/tap)",
            commands=[
                f"""
                set -e
                if ! /opt/homebrew/bin/brew list --formula splash >/dev/null 2>&1; then
                  sudo -u {_user} -H /opt/homebrew/bin/brew tap incoai/tap
                  sudo -u {_user} -H /opt/homebrew/bin/brew install incoai/tap/splash
                fi
                """,
            ],
        )

    # --- Directories ---
    for _dir in (MODELS_PATH, CACHE_PATH, HOME_PATH, CONFIG_DIR):
        files.directory(
            name=f"Create {_dir}",
            path=_dir,
            user="root",
            group="wheel",
            mode="755",
            present=True,
        )

    # --- Pull MLX models (one op per repo so progress is clear and resumable) ---
    for _repo in OMLX.get("models", []):
        _dest = f"{MODELS_PATH}/{_repo}"
        server.shell(
            name=f"Download oMLX model {_repo}",
            commands=[_hf_snapshot_cmd(_repo, _dest)],
        )

    # --- Pull Splash GGUF models + matching DFlash2 draft repos ---
    _splash_model_settings: dict[str, dict] = {}
    if SPLASH_ENABLED:
        for _entry in SPLASH_CFG.get("models", []):
            _repo = _entry["repo"]
            _dest = f"{MODELS_PATH}/{_repo}"
            if "allow_patterns" in _entry:
                _patterns = list(_entry["allow_patterns"])
                _model_id = _entry["model_id"]
                server.shell(
                    name=f"Download Splash GGUF {_repo} ({_model_id})",
                    commands=[
                        _hf_snapshot_cmd(
                            _repo,
                            _dest,
                            allow_patterns=_patterns,
                            stamp_tag=_model_id,
                        ),
                    ],
                )
                _splash_model_settings[_model_id] = {"external_engine": "splash"}
            else:
                _fname = _entry["file"]
                server.shell(
                    name=f"Download Splash GGUF {_repo}/{_fname}",
                    commands=[_hf_file_cmd(_repo, _fname, _dest)],
                )
                _stem = _entry.get("model_id") or os.path.splitext(os.path.basename(_fname))[0]
                _splash_model_settings[_stem] = {"external_engine": "splash"}

            _draft = _entry.get("draft_repo")
            if _draft:
                _draft_dest = f"{MODELS_PATH}/{_draft}"
                server.shell(
                    name=f"Download Splash DFlash2 draft {_draft}",
                    commands=[_hf_snapshot_cmd(_draft, _draft_dest)],
                )
                # Hide the draft repo from /v1/models so OpenAI clients don't
                # list it as a standalone chat model (Splash still loads it).
                _draft_id = os.path.basename(_draft.rstrip("/"))
                _splash_model_settings[_draft_id] = {"is_hidden": True}

    # --- Global oMLX settings.json ---
    # Matches oMLX v0.8.7 nested section schema (omlx/settings.py).
    # Loopback-only bind (`127.0.0.1`) allows `skip_api_key_verification: true`
    # so Caddy owns LAN auth (Bearer token when require_api_key=True) and
    # clients like ../chat can invoke `/admin/api/models/{id}/unload` cleanly
    # before ComfyUI image runs or when switching large models.
    _settings_patch: dict = {
        "auth": {
            "skip_api_key_verification": True,
            "allow_unauthenticated_inference": True,
        },
        "idle_timeout": {
            "idle_timeout_seconds": DEFAULT_MODEL_TTL,
        },
        "memory": {
            "memory_guard_tier": "custom",
            "memory_guard_custom_ceiling_gb": MEMORY_GUARD_GB,
        },
    }
    if SPLASH_ENABLED:
        _settings_patch["integrations"] = {
            "splash_path": "/opt/homebrew/bin/splash",
        }
    _settings_json = json.dumps(_settings_patch, indent=2) + "\n"

    server.shell(
        name="Merge managed settings into oMLX settings.json",
        commands=[
            textwrap.dedent(f"""
            set -e
            /usr/bin/python3 - <<'PYEOF'
import json, pathlib
path = pathlib.Path({SETTINGS_PATH!r})
patch = json.loads({json.dumps(_settings_patch)!r})
current = json.loads(path.read_text()) if path.exists() else {{}}
for stale in (
    "model_dir",
    "paged_ssd_cache_dir",
    "paged_ssd_cache_max_size",
    "max_model_memory",
    "default_model_ttl",
    "skip_api_key_verification",
):
    current.pop(stale, None)
for section, values in patch.items():
    existing = current.get(section, {{}})
    if not isinstance(existing, dict):
        existing = {{}}
    existing.update(values)
    current[section] = existing
path.write_text(json.dumps(current, indent=2) + "\\n")
PYEOF
            chmod 644 {SETTINGS_PATH}
            """).strip(),
        ],
    )

    # --- Per-model settings (Splash external engine mapping) ---
    # Seed/merge so any manual tweaks made in `/admin` survive while declared
    # Splash GGUF entries always carry `"external_engine": "splash"`.
    _model_settings_json = json.dumps(_splash_model_settings, indent=2) + "\n"
    if _splash_model_settings:
        server.shell(
            name="Ensure Splash entries in oMLX model_settings.json",
            commands=[
                textwrap.dedent(f"""
                set -e
                /usr/bin/python3 - <<'PYEOF'
import json, pathlib
path = pathlib.Path({MODEL_SETTINGS_PATH!r})
desired = json.loads({json.dumps(_splash_model_settings)!r})
current = json.loads(path.read_text()) if path.exists() else {{}}
for k, v in desired.items():
    entry = current.get(k, {{}})
    if not isinstance(entry, dict):
        entry = {{}}
    entry.update(v)
    current[k] = entry
path.write_text(json.dumps(current, indent=2) + "\\n")
PYEOF
                chmod 644 {MODEL_SETTINGS_PATH}
                """).strip(),
            ],
        )

    # --- Wrapper script ---
    # Explicitly set HOME + PATH so oMLX reads our managed settings dir and
    # locates `/opt/homebrew/bin/splash` when spawning the external engine.
    # PYTHONUNBUFFERED=1 avoids stdout buffering stalls under launchd.
    _headless_flag = " \\\n    --headless" if HEADLESS else ""
    _mem_guard_arg = f"{MEMORY_GUARD_GB:g}"
    _wrapper = textwrap.dedent(f"""
    #!/bin/sh
    set -e
    export HOME={HOME_PATH}
    export PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin
    export PYTHONUNBUFFERED=1
    exec {BIN_PATH} serve \\
        --base-path {CONFIG_DIR} \\
        --host 127.0.0.1 \\
        --port {INTERNAL_PORT} \\
        --model-dir {MODELS_PATH} \\
        --paged-ssd-cache-dir {CACHE_PATH} \\
        --paged-ssd-cache-max-size {SSD_CACHE_MAX_SIZE} \\
        --memory-guard-gb {_mem_guard_arg}{_headless_flag}
    """).lstrip()

    files.put(
        name="Write oMLX wrapper",
        src=io.BytesIO(_wrapper.encode()),
        dest=WRAPPER_PATH,
        user="root",
        group="wheel",
        mode="755",
    )

    # --- LaunchDaemon plist ---
    _plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyLists/1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>{LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>{WRAPPER_PATH}</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>HOME</key>
    <string>{HOME_PATH}</string>
    <key>PATH</key>
    <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
  </dict>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>StandardOutPath</key>
  <string>{LOG_PATH}</string>
  <key>StandardErrorPath</key>
  <string>{LOG_PATH}</string>
</dict>
</plist>
"""

    files.put(
        name="Write oMLX plist",
        src=io.BytesIO(_plist.encode()),
        dest=PLIST_PATH,
        user="root",
        group="wheel",
        mode="644",
    )

    _static_hash = hashlib.sha256(
        (_plist + _wrapper + _settings_json + _model_settings_json + VERSION).encode(),
    ).hexdigest()

    server.shell(
        name="Bootstrap oMLX + kickstart on change",
        commands=[kickstart_if_changed(LABEL, _static_hash)],
    )

    # --- Wait for oMLX to accept requests ---
    server.shell(
        name="Wait for oMLX to accept requests",
        commands=[
            f"""
            for i in $(seq 1 30); do
              if curl -fsS http://127.0.0.1:{INTERNAL_PORT}/health >/dev/null 2>&1 \\
                 || curl -fsS http://127.0.0.1:{INTERNAL_PORT}/v1/models >/dev/null 2>&1; then
                exit 0
              fi
              sleep 1
            done
            echo "oMLX not answering on 127.0.0.1:{INTERNAL_PORT}" >&2
            exit 1
            """,
        ],
    )
