# Using the endpoints

Replace `192.168.x.y` with the Mac's address. If a service
[asks for a key](setup.md#ask-for-a-key), add this to every request:

```sh
-H "Authorization: Bearer $OLLAMA_API_KEY"
```

## Chat

### oMLX + Splash (OpenAI / Anthropic API, port 8194)

oMLX runs side-by-side with Ollama and exposes OpenAI (`/v1/*`) and Anthropic (`/v1/messages`)
endpoints, with a paged SSD KV cache and Splash DFlash 2 speculative decoding on GGUF models:

```sh
export OPENAI_BASE_URL=http://192.168.x.y:8194/v1
export OPENAI_API_KEY="$(op read "op://mini/omlx/api_key")"   # or any dummy value if auth is off

curl http://192.168.x.y:8194/v1/models
curl http://192.168.x.y:8194/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model": "gemma-4-26b-a4b-4bit", "messages": [{"role": "user", "content": "hello"}]}'
```

oMLX's admin UI is at `http://192.168.x.y:8194/admin` (unless `OMLX["headless"]` is `True`).
To unload a model before running ComfyUI:

```sh
curl -X POST http://192.168.x.y:8194/admin/api/models/<url-encoded-model-id>/unload
```

### Ollama (port 11434)

```sh
curl http://192.168.x.y:11434/api/generate \
  -d '{"model": "gemma4:26b", "prompt": "hello", "stream": false}'
```

Tools that expect OpenAI's API can use Ollama's compatible one:

```sh
export OPENAI_BASE_URL=http://192.168.x.y:11434/v1
export OPENAI_API_KEY="$(op read "op://mini/ollama/api_key")"
```

Without a key on the service, any value for `OPENAI_API_KEY` will do.

A model leaves memory 15 minutes after its last request, and the next request then waits
for it to load. Send `"keep_alive": "1h"` with a request to keep it longer.

## Embeddings

```sh
# oMLX (OpenAI-compatible)
curl http://192.168.x.y:8194/v1/embeddings \
  -H "Content-Type: application/json" \
  -d '{"model": "embeddinggemma-300m-bf16", "input": "hello world"}'

# Ollama
curl http://192.168.x.y:11434/api/embed \
  -d '{"model": "embeddinggemma:300m", "input": "hello world"}'
```

## Images

A chat model and an image model don't fit in 24 GB together. Unload the chat model first:

```sh
curl http://192.168.x.y:11434/api/generate \
  -d '{"model": "gemma4:26b", "prompt": "", "keep_alive": 0}'
```

ComfyUI then takes a workflow. This repo has two:
[`z-image-turbo-txt2img.json`](../files/comfyui-workflows/z-image-turbo-txt2img.json)
makes an image from text, and
[`flux-fill-inpaint.json`](../files/comfyui-workflows/flux-fill-inpaint.json) repaints
part of one.

```sh
jq '.["4"].inputs.prompt = "a red door" | .["7"].inputs.seed = 42 | {prompt: .}' \
  files/comfyui-workflows/z-image-turbo-txt2img.json |
  curl http://192.168.x.y:8188/prompt -H "Content-Type: application/json" -d @-
```

To repaint, upload the image and a mask of the same size first. White parts of the mask
are repainted and black parts are kept.

```sh
curl -F "image=@input.png" http://192.168.x.y:8188/upload/image
curl -F "image=@mask.png" http://192.168.x.y:8188/upload/image

jq '.["6"].inputs.text = "a red door" | .["9"].inputs.seed = 42 | {prompt: .}' \
  files/comfyui-workflows/flux-fill-inpaint.json |
  curl http://192.168.x.y:8188/prompt -H "Content-Type: application/json" -d @-
```

Nodes `4` and `5` of that workflow hold the two file names, in case yours differ.

ComfyUI answers at once with a `prompt_id` and works in the background. Ask
`/history/<prompt_id>` for the result, or follow `/ws` for progress and previews.

## Speech to text

```sh
curl -F file=@audio.wav -F response_format=json http://192.168.x.y:8190/inference
```

Only WAV is accepted, so convert other files first (`ffmpeg -i in.m4a out.wav`). The
language is detected, and `-F language=fi` sets it instead.

## Text to speech

```sh
curl -H "Content-Type: application/json" \
  -d '{"text": "hello world", "voice": "en_US-amy-medium"}' \
  -o out.wav http://192.168.x.y:8192/
```

Add `?format=opus` to the address to get Ogg/Opus, which is about a tenth of the size and
starts playing sooner in a browser. The first voice in the settings is used when you don't
name one, and `GET /voices` lists them all.

## Cancel a request

**Ollama** stops when the connection closes, so interrupt `curl`, abort the `fetch`, or
leave the stream:

```js
const ctrl = new AbortController();
fetch("http://192.168.x.y:11434/api/chat", {
  method: "POST",
  body: JSON.stringify(body),
  signal: ctrl.signal,
});
ctrl.abort();
```

```python
with httpx.Client() as client, client.stream("POST", url, json=body) as response:
    for line in response.iter_lines():
        if should_stop:
            break
```

**ComfyUI** works in the background, so closing the connection does nothing. Tell it to
stop:

```sh
# Stop the image being made, after its current step
curl -X POST http://192.168.x.y:8188/interrupt

# Drop everything that is waiting
curl -X POST http://192.168.x.y:8188/queue -d '{"clear": true}'

# Drop one that is waiting
curl -X POST http://192.168.x.y:8188/queue -d '{"delete": ["<prompt_id>"]}'
```

`/interrupt` stops whatever is running, even if another client started it.

**whisper.cpp and Piper** finish in seconds, so there is nothing to cancel. If you close
the connection, the work completes and the result is thrown away.
