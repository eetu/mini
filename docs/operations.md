# Operations

## Deploy a change

Edit `group_data/all.py`, then deploy everything. A deploy that finds nothing to change
leaves the services alone.

```sh
uv run pyinfra inventory.py deploy.py
```

Add `--dry` to see which steps would run. pyinfra still connects to the Mac for that.

To deploy one part only, name its file in [`tasks/`](../tasks):

```sh
uv run pyinfra inventory.py tasks/caddy.py
```

**Rotate a key** by changing it in 1Password and then running the two tasks that use it:

```sh
uv run pyinfra inventory.py tasks/secrets.py tasks/caddy.py
```

To stop asking for a key, set `require_api_key` to `False` and deploy. The key file is
then removed from the Mac.

## Update a service

Set the new `version` for the service in `group_data/all.py` and deploy its task.
**An update deletes the program's folder and installs it again.** Models and voices are
stored elsewhere and stay.

| Service | Setting | Deleted by an update |
|---|---|---|
| Ollama | `OLLAMA["version"]` | `/Applications/Ollama.app` |
| oMLX | `OMLX["version"]` | `/Applications/oMLX.app` |
| ComfyUI | `COMFYUI["version"]` | `/Applications/ComfyUI`, including custom nodes and the images in its `input` and `output` folders |
| whisper.cpp | `WHISPER["version"]` | `/Applications/whisper.cpp` |
| Piper | `PIPER["version"]` | `/Applications/piper` |

Homebrew packages, Caddy among them, are upgraded during a deploy, at most once a day. Set
`BREW["auto_update"]` to `False` to stop that. Keep the Beszel agent on the same major
version as its hub.

## Add or remove models

| To change | Edit |
|---|---|
| Chat and embedding models (Ollama) | `OLLAMA["models"]`, with names from [ollama.com](https://ollama.com/library) |
| Chat, embedding and Splash models (oMLX) | `OMLX["models"]` (HuggingFace MLX repos) and `OMLX["splash"]["models"]` (GGUF + DFlash2 draft pairs) |
| Speech recognition | `WHISPER["model_filename"]`, from [this list](https://huggingface.co/ggerganov/whisper.cpp/tree/main) |
| Voices | `PIPER["voices"]`, from [this list](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/VOICES.md). The first one is the default. |

The image models are fixed in [`tasks/comfyui.py`](../tasks/comfyui.py).

Removing an Ollama model from the list leaves it on the Mac. **If you set
`OLLAMA["prune_unlisted"]` to `True`, every deploy deletes all models that aren't in the
list, including ones you pulled by hand.**

`OLLAMA["warmup_model"]` is loaded when the Mac starts, so that the first request after a
restart doesn't wait. `OLLAMA["keep_alive"]` sets how long a model stays in memory.

## Find out what is wrong

The services log to `/opt/homebrew/var/log`, each in a file of its own, such as
`ollama.log`. Caddy's `caddy/access.log` there shows every request, with the address it
came from.

A service that stops answering is restarted after three failed checks, about three
minutes later. To find such restarts, and warnings that the disk is filling up, run this
on the Mac:

```sh
log show --predicate 'process == "logger"' --last 1d
```

To restart a service yourself, and free the memory its model holds:

```sh
sudo launchctl kickstart -k system/com.eetu.comfyui
```

The other names are `com.eetu.ollama`, `com.eetu.omlx`, `com.eetu.whisper`, `com.eetu.piper` and
`com.eetu.caddy`.

**Screen Sharing refuses to connect** ("cannot share screen"): switch it off and on once at
the Mac, under System Settings → General → Sharing.
