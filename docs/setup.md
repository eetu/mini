# Setup

You need a Mac mini with Apple silicon, a fixed IP address for it in your router, and
[uv](https://docs.astral.sh/uv/) on the computer you deploy from.

## 1. Let SSH in

On the Mac, turn on System Settings → General → Sharing → Remote Login. Recent macOS
versions allow this only in the settings window.

Then copy your public key over from your computer, and check that you can log in with it:

```sh
ssh-copy-id you@192.168.x.y
```

The deploy turns password logins off, so the key must work before you go on.

## 2. Fill in the settings

```sh
cp inventory.example.py inventory.py
cp group_data/all.example.py group_data/all.py
```

Both copies are ignored by git. In `inventory.py`, set the Mac's address, your user name
on it, and the key to log in with.

In `group_data/all.py`, set:

- `NETWORK`: your network's address range, the Mac's address, and the range of your
  WireGuard VPN if you have one. **The firewall blocks everyone outside these ranges, so
  they must include the computer you deploy from.**
- `SSH["authorized_keys"]`: the public key you just copied.
- `SCRIBE_PRESS` and `MLFLOW`: set `require_api_key` to `False` in both, unless you
  [create keys](#ask-for-a-key) for them. They ask for a key by default, and the first
  deploy stops if it can't find one.

## 3. Change the allowed user

**Open `files/sshd_config` and replace `eetu` in `AllowUsers eetu` with your user name on
the Mac.** If you skip this, the deploy locks you out of SSH. You can still undo it with a
keyboard and a screen, by editing `/etc/ssh/sshd_config` on the Mac.

## 4. Deploy

```sh
uv run pyinfra inventory.py deploy.py
```

The first run downloads tens of gigabytes of models. When it has finished, check that you
can still log in over SSH.

If you are sitting at the Mac, you can deploy without SSH. Write an `inventory.local.py`
that uses pyinfra's `@local` connector and pass it instead of `inventory.py`. Git ignores
that file too.

## Ask for a key

A service can require an `Authorization: Bearer …` header. The keys come from
[1Password](https://1password.com), through its `op` command.

1. In 1Password, turn on Settings → Developer → Integrate with 1Password CLI.
2. Create a vault called `mini`, or set `OP_VAULT` to the name of another one.
3. Add an item for the service, named `ollama`, `omlx`, `comfyui`, `whisper`, `piper`,
   `scribe-press` or `mlflow`. Give it a hidden field `api_key` holding the output of
   `openssl rand -hex 32`.
4. Set that service's `require_api_key` to `True` in `group_data/all.py`, and deploy.

1Password asks for Touch ID during the deploy. The path `/health` stays open without a
key on every service, so that a monitor can reach it.

The key travels over plain HTTP, so put a reverse proxy with TLS in front if you don't
trust the network in between.

## Monitor with Beszel

The Mac can report to a [Beszel](https://beszel.dev) hub that you already run.

1. Add a 1Password item `beszel-agent` with hidden fields `token` and `key`. The hub shows
   both under *Add System*.
2. Set `enabled` to `True` and `hub_url` to the hub's address in `BESZEL`, and deploy.

## Use the screen remotely

Set `SCREEN_SHARING = True` in `group_data/all.py` and deploy. The first time, you also
have to switch Screen Sharing on once at the Mac itself, under System Settings → General →
Sharing. macOS accepts that consent only there. Then connect from Finder with ⌘K and
`vnc://192.168.x.y`.
