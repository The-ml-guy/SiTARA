# SiTARA · Voice control and automation for Windows

Tap the floating orb to ask about the weather, search the web, or control a Windows app. SiTARA transcribes speech locally and remembers the active window for follow-ups.

Say **“Open Calculator and calculate two plus two plus four plus seven plus nine.”** Then say **“Multiply by five.”** SiTARA presses the buttons in the same window and checks that the display reads **120**. You can try this without an API key or language model.

[**Download the Windows source ZIP**](https://github.com/The-ml-guy/SiTARA/archive/refs/heads/main.zip) · [Setup](#get-started) · [Phone preview](#android-to-windows-preview) · [34-second demo](docs/sitara-demo.mp4) · [Contribute](CONTRIBUTING.md) · [MIT](LICENSE)

## Android to Windows preview

> **Personal prototype.** The developer built the Android companion for personal use. The public download includes the Windows assistant and [bridge code](src/sitara/api/phone.py). The Android app is private. The dashboard URL works only on the Windows PC, and there is no public phone web app yet.

In a live test, a paired Android phone sent a request to search Amazon for men's jackets. The search results opened on the Windows laptop and the phone retrieved the task result.

```mermaid
flowchart LR
    A["Private Android app"] -->|"Request over Tailscale"| B["SiTARA on Windows"]
    B --> C["Weather lookup"]
    B --> D["Browser automation"]
    C --> E["Answer or task result"]
    D --> E
    E -->|"Retrieved by task ID"| A
```

| Live phone test | What we observed |
| --- | --- |
| Ask for the temperature in a city | The laptop fetched current conditions and the phone retrieved the reply. |
| Search Amazon for men's jackets | We confirmed the requested search terms in the laptop's browser title. |
| Calculate `3 + 4 + 8 + 100` | **Known issue.** The phone received a success status after only `3 + 4` had been entered. The expected result was 115. |

Phone arithmetic currently goes through the general desktop agent, which can report success after a partial sequence. The Windows voice shortcut checks Calculator's display directly. [Bridge tests](tests/test_phone_bridge.py) cover pairing, permissions and reconnection.

## Get started

**Windows desktop preview** · Tested with 64-bit Python 3.14 and Calculator in Standard mode.

1. Install [64-bit Python 3.14](https://www.python.org/downloads/windows/) with the Python launcher and Tcl/Tk. Extract the ZIP into a writable folder.
2. Double-click **Start SiTARA.cmd** as a normal user. It installs dependencies into `.venv` inside that folder and launches SiTARA. Internet access is needed for dependencies and the initial speech model download.
3. Wait for the speech model to load. Tap the floating orb and speak when it says **LISTEN**. If the orb is hidden, choose **Show Floating Orb** from the tray menu.

**No API key or language model is needed for the Calculator demo.** The speech recognition model runs locally. Use the same launcher next time. [Manual setup and troubleshooting](docs/setup.md) cover optional browser and language model features.

## Try five commands

[![SiTARA transcript replay in one Windows Calculator window. The display changes from 24 to 120 to 100 to 25.](docs/demo.gif)](docs/sitara-demo.mp4)

*The silent demo replays command transcripts through SiTARA. The Calculator frames are real captures. The orb illustrates each turn. Microphone recognition is outside this demo.*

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

## Beyond voice commands

| Capability | What we tested |
| --- | --- |
| [Screen text recognition](src/sitara/vision/ocr_engine.py) | Windows OCR read the correct display value in four Calculator captures. |
| [Web research](src/sitara/tools/mcp_web_server.py) | A live search retrieved two pages for a Python query. A more specific query returned no sources. |
| [Memory](src/sitara/memory/profile_memory.py) and [scheduling](src/sitara/scheduler/scheduler.py) | [Automated tests](tests/test_local_intelligence.py) checked recall after restart and a scheduled task retry when the worker was busy. |
| [Agent coordination](tests/test_agent_flow.py) | A test with simulated model replies exercised planning, writing a small Python file and testing it. |
| [Face recognition](tests/test_face_engine.py) | Model loading and similarity checks passed with synthetic test data. Live recognition accuracy remains unverified. |

## Before you automate

SiTARA can type, click, run programs, and interact with signed-in sites. Supervise it and use a test account when experimenting. Double-tap **Esc** to interrupt guarded desktop actions. Keep the server on loopback.

Web requests and cloud models use the network. Configured providers may receive prompts or screen content. History, logs, settings and browser sessions can persist locally. Keep private data out of public reports.

## Help shape the next release

- [ ] Route phone arithmetic through the same display checks as Windows voice commands.
- [ ] Explore a paired phone browser interface or a configurable Android companion for public use.
- [ ] Test more Windows languages, decimal separators and Calculator layouts.
- [ ] Add a microphone setup check with input selection.
- [ ] Build a standalone Windows installer that includes Python.

**Found a phrase that tripped it up?** [Share a fictional example](https://github.com/The-ml-guy/SiTARA/issues/new?template=voice-command.yml) with the result you expected. [Contributions](CONTRIBUTING.md) are welcome. If you want to find SiTARA again, star the repository.

[MIT license](LICENSE) for the project code. External models, dependencies and Windows UI retain their respective licenses.
