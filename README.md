![SiTARA voice control for Windows. The orb changes color as it listens, thinks and replies.](docs/orb.png)

# SiTARA · Voice control for Windows

**“Open Calculator and do two plus two.”** When Windows shows 4, say **“add two.”** SiTARA presses the buttons in the same window, reads the display and shows **6** beside the orb.

SiTARA is a desktop assistant for Windows. Tap a floating orb, give a command, then keep going without repeating the app name. Shortcuts handle common actions directly. A local language model can plan tasks that need more than a shortcut.

**[Quick start](#quick-start) · [Voice commands](#voice-commands) · [How it works](#how-it-works) · [Contribute](#contribute)**

## Voice commands

| Say | What to expect |
| --- | --- |
| “Open Calculator and do two plus two” | A new Windows Calculator window shows 4 in Standard mode. |
| “Add two” → “Multiply by five” → “Subtract ten” → “Divide by four” | The same display updates to 6 → 30 → 20 → 5. |
| “Use this window” | Attach follow-ups to the foreground app, even if you opened it yourself. |
| “Select all” or “Undo that” | Send the shortcut to the remembered window if it still has focus. |
| “Forget this task” | Clear the active voice context. |

Right-click the orb for **Reply history**. Hover over a subtitle to pause it. Click to dismiss. The microphone waits six seconds for a follow-up by default. After silence, tap again to resume. Task context lasts ten minutes after a successful action.

## Quick start

Windows desktop preview. Use a fresh Python environment and a non-administrator account. Development and testing used Python 3.14 on Windows. Run these commands in PowerShell from the repository root.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe scripts\launch_sitara.py
```

Open the [local dashboard](http://127.0.0.1:8000). Allow time for the first speech model download. Enable microphone access for desktop apps. If the orb is hidden, use **Show Floating Orb** in the tray menu.

1. **Try the Calculator sequence first.** These arithmetic commands run without a language model.
2. **For open-ended tasks**, start LM Studio with a loaded chat model or run Ollama. In Settings select the local provider, enter its model ID, save and test the connection. Other integrations require your own credentials.
3. **For faster English recognition**, place the three `*.int8.onnx` files and `tokens.txt` from [Parakeet TDT v2](https://huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8) in `models/parakeet/`. Restart from the tray. Without these files SiTARA uses faster-whisper.

Optional dependencies for wake words, Piper speech and other features are grouped under `.[extras]`. Model weights and personal profiles are excluded. The standalone `automation_agent/` experiment has separate dependencies and is unnecessary for the orb.

## How it works

- [The orb](scripts/sitara_orb.py) displays voice states and subtitles. It leaves keyboard focus with the current app.
- [Intent recognition](src/sitara/core/command_intent.py) handles common hesitations and repeated words. “How do I open Amazon?” and “Open Amazon” take different routes.
- [Task memory](src/sitara/core/voice_task.py) checks the foreground window and process. Calculator uses Windows UI Automation controls and reads the actual display.
- [The desktop agent](src/sitara/agents/ui_agent.py) inspects controls before model-guided actions. Results depend on the model and the accessibility support of each application.

## Privacy and limits

SiTARA can type, click, run programs and interact with signed-in websites. Use a test account for experiments and supervise actions. Double-tap **Esc** during guarded desktop automation to interrupt it. Keep the server on loopback.

Local speech recognition does not make every feature offline. Downloads, web tasks and cloud models use the network. Prompts and screen content may reach a configured provider. Conversation history, logs, settings and browser sessions can persist on disk. Treat those files as private and keep credentials out of issues, commits and screenshots.

## Contribute

Try a natural voice command that SiTARA misunderstands. [Open an issue](../../issues/new) with a fictional example, the expected action, the actual result and the Windows app involved. A small regression test is especially useful.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_command_intent.py tests/test_voice_task.py tests/test_desktop_orb.py
```
