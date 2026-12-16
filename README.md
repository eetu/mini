# mini

Turns a Mac mini into a server for local AI models, so that the other devices on your
network can use them over HTTP. One command sets the machine up over SSH, and running it
again updates it.

## What you get

| Service | For | Port |
|---|---|---|
| [Ollama](https://ollama.com) | Chat and embeddings | 11434 |
| [ComfyUI](https://github.com/comfyanonymous/ComfyUI) | Making and editing images | 8188 |
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp) | Speech to text | 8190 |
| [Piper](https://github.com/OHF-Voice/piper1-gpl) | Text to speech | 8192 |

The models are downloaded for you. [chat](https://github.com/eetu/chat) is one
app that uses all four.

The setup also makes the Mac behave like a server. It never sleeps, starts again after a
power cut, installs its own updates, and restarts a service that hangs.
[Services](docs/services.md) lists every change that is made.

**By default anyone on your network can use the services without a password.** Each one
can [ask for a key](docs/setup.md#ask-for-a-key) instead.

## Before you start

mini is made for an M4 Pro with 24 GB of memory. It takes over the whole machine, which
includes replacing the SSH configuration, turning the firewall on and changing the power
settings. Don't run it on a Mac that you use for other work.

## Set it up

You need [uv](https://docs.astral.sh/uv/) on the computer you deploy from, and SSH access
to the Mac. Follow [Setup](docs/setup.md) for the first deploy, because two of the
settings can lock you out of the Mac if they are wrong. Afterwards, every deploy is this
command:

```sh
uv run pyinfra inventory.py deploy.py
```

## More

- [Setup](docs/setup.md): the first deploy, keys and monitoring
- [Using the endpoints](docs/using-the-endpoints.md): examples for each service, and how to
  cancel a request
- [Operations](docs/operations.md): updates, new models, rotating keys and finding faults
- [Services](docs/services.md): ports, models, and what changes on the Mac
- [CLAUDE.md](CLAUDE.md): how the code is organised, and how to work on it
