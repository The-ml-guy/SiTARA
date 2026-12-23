# SiTARA · Voice control for Windows

Say **“Open Calculator and calculate two plus two plus four plus seven plus nine.”** Then say **“Multiply by five.”** SiTARA remembers which window you meant, presses its buttons, and checks that the display reads **120**.

[**Download the Windows source ZIP**](https://github.com/The-ml-guy/SiTARA/archive/refs/heads/main.zip) · [Setup](#get-started) · [34-second demo](docs/sitara-demo.mp4) · [Contribute](CONTRIBUTING.md) · [MIT](LICENSE)

[![SiTARA transcript replay in one Windows Calculator window. The display changes from 24 to 120 to 100 to 25.](docs/demo.gif)](docs/sitara-demo.mp4)

*The silent demo replays command transcripts through SiTARA. The Calculator frames are real captures. The orb illustrates each turn. Microphone recognition is outside this demo.*

## Get started

**Windows desktop preview** · Tested with 64-bit Python 3.14 and Calculator in Standard mode.

1. Install [64-bit Python 3.14](https://www.python.org/downloads/windows/) with the Python launcher and Tcl/Tk. Extract the ZIP into a writable folder.
2. Double-click **Start SiTARA.cmd** as a normal user. It installs dependencies into `.venv` inside that folder and launches SiTARA. Internet access is needed for dependencies and the initial speech model download.
3. Wait for the speech model to load. Tap the floating orb and speak when it says **LISTEN**. If the orb is hidden, choose **Show Floating Orb** from the tray menu.

**No API key or language model is needed for the Calculator demo.** The speech recognition model runs locally. Use the same launcher next time. [Manual setup and troubleshooting](docs/setup.md) cover optional browser and language model features.

## Try five commands

| Say | Check the same window |
| --- | --- |
| Open Calculator and calculate 2 + 2 + 4 + 7 + 9 | 24 |
| Multiply by five | 120 |
| Subtract twenty | 100 |
| Divide by four | 25 |
| What does Calculator show? | 25, with no further key presses |

Speak within six seconds of a reply or tap the orb again. The window context lasts ten minutes after a successful action. If you switch apps, bring Calculator back to the front and say **“Use this window.”** Say **“Forget this task”** to clear the context.

Try **“Calculate negative two plus four in Calculator”** with another result on screen. It starts fresh. **“Subtract two”** continues from the displayed number.

## What runs where?

| Feature | How it works | What you need |
| --- | --- | --- |
| [Speech recognition](src/sitara/audio/stt_engine.py) | Local transcription with faster-whisper or optional Parakeet | Microphone and downloaded weights |
| [Calculator](src/sitara/core/voice_task.py) | Windows UI Automation and a display check | Standard mode and the correct foreground window |
| [Desktop tasks](src/sitara/agents/ui_agent.py) | A model plans actions using accessible controls | A configured model for open-ended tasks |
| [Browser tasks](src/sitara/agents/browser_agent.py) | Playwright controls a browser session | Chromium, network access for websites, and a model for planning |

Right-click the orb for **Reply history**. Hover over a caption to pause it. The [local dashboard](http://127.0.0.1:8000) provides settings and task status.

## Before you automate

SiTARA can type, click, run programs, and interact with signed-in sites. Supervise it and use a test account when experimenting. Double-tap **Esc** to interrupt guarded desktop actions. Keep the server on loopback.

Web requests and cloud models use the network. Configured providers may receive prompts or screen content. History, logs, settings and browser sessions can persist locally. Keep private data out of public reports.

## Help shape the next release

- [ ] Test more Windows languages, decimal separators and Calculator layouts.
- [ ] Add a microphone setup check with input selection.
- [ ] Build a standalone Windows installer that includes Python.

**Found a phrase that tripped it up?** [Share a fictional example](https://github.com/The-ml-guy/SiTARA/issues/new?template=voice-command.yml) with the result you expected. [Contributions](CONTRIBUTING.md) are welcome. If you want to find SiTARA again, star the repository.

[MIT license](LICENSE) for the project code. External models, dependencies and Windows UI retain their respective licenses.
