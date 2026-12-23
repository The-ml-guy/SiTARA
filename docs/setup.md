# Windows setup

Extract the repository to a short, writable path. Use a normal Windows account. The launcher creates an editable install, so keep the source folder in place. Run one copy at a time.

## Manual installation

With Python 3.14 installed, run these commands in PowerShell from the extracted folder.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe scripts\launch_sitara.py
```

To check setup without launching, run `& '.\Start SiTARA.cmd' --install-only`. To recheck packages and imports after an interrupted installation, add `--repair`.

## Optional features

- **Browser automation** requires `.\.venv\Scripts\python.exe -m playwright install chromium`.
- **Open-ended tasks** use a configured language model. Start LM Studio with a chat model loaded or run Ollama. In the [dashboard](http://127.0.0.1:8000), choose the provider, enter the model ID and test the connection. Cloud providers need your own credentials.
- **Faster English recognition** uses the three `*.int8.onnx` files and `tokens.txt` from [Parakeet TDT v2](https://huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8) in `models/parakeet/`. Restart from the tray after changing models.
- **Speech output** falls back to Windows speech if Piper is unavailable. Additional packages for Piper, wake words and other optional integrations are grouped in `.[extras]`. Optional weights and a wake-word model are separate. Background wake-word listening is off by default.

## Troubleshooting

| Symptom | What to try |
| --- | --- |
| Setup cannot find Python | Check `py -3.14 --version` and confirm the 64-bit installer included Tcl/Tk. |
| Orb is missing | Check the tray menu and the local dashboard. Make sure another app has not taken port 8000. |
| No transcript | Allow desktop microphone access, check your default input and unmute it. Wait for LISTEN before speaking. A chime is optional. |
| Recognition is still loading | Check internet access on first launch. Check `stt_loaded` in [voice status](http://127.0.0.1:8000/voice/status). Keep the response private. |
| Wrong window or no verified result | Switch Windows Calculator to Standard mode, focus it and say “Use this window.” Read the display before retrying. |
| Reply appears without sound | Check Windows output settings and installed voices. Read the orb caption or open Reply history. |

Quit through the tray before moving or removing the folder. Keep `data/` private. It may contain credentials, profiles, saved conversations and logs. Downloaded models may also live in your user cache.
