<p align="center">
  <img src="docs/orb.png" width="900" alt="SiTARA — Voice control for Windows. The floating orb shows when SiTARA is listening, thinking, speaking or ready to reply.">
</p>

<p align="center">
  <strong>Control Windows by voice. Follow up in the same window. Keep speech recognition on your PC.</strong>
</p>

<p align="center">
  <a href="https://github.com/The-ml-guy/SiTARA/archive/refs/heads/main.zip"><strong>Download Windows source</strong></a> ·
  <a href="#get-started">Quick start</a> ·
  <a href="docs/sitara-demo.mp4">34-second demo</a> ·
  <a href="docs/benchmarks/README.md">Benchmarks</a> ·
  <a href="#android-to-windows-preview">Android preview</a> ·
  <a href="CONTRIBUTING.md">Contribute</a>
</p>

Tap the floating orb and ask **“What time is it?”** or **“List open windows.”** Save a project detail and ask for it tomorrow. With a language model connected, you can also ask SiTARA to search a website or work through a desktop task.

**The Windows assistant is available now.** The [Android companion](#android-to-windows-preview) is a private prototype. This repository includes the Windows side of the connection.

## Get started

Tested on Windows with 64-bit Python 3.14. **No API key or language model is needed for the first five examples.**

1. Install [Python 3.14 for Windows](https://www.python.org/downloads/windows/) with the Python launcher and Tcl/Tk. [Download the ZIP](https://github.com/The-ml-guy/SiTARA/archive/refs/heads/main.zip) and extract it to a writable folder.
2. Double-click **Start SiTARA.cmd** as a normal user. The first run creates a `.venv`, installs packages and downloads speech recognition weights. Keep an internet connection for setup.
3. Tap the orb, wait for **LISTEN**, then speak. If the orb is hidden, choose **Show Floating Orb** from the tray menu. Right-click the orb for **Reply history**.

[Manual setup and troubleshooting](docs/setup.md) · [Local dashboard](http://127.0.0.1:8000) (on the running PC)

## Try five commands

| Say this on Windows | What to look for |
| --- | --- |
| “What time is it?” | The time from the PC clock. |
| “List open windows.” | Visible window titles and the active window. |
| “Remember that Project Maple uses teal.” | A confirmation that the fact was saved locally. |
| “What do you remember about Maple?” | The saved detail, even after a restart. |
| “What's the weather like right now in New Delhi?” | Current conditions from an online weather service. |

### Follow up without repeating yourself

[![Windows Calculator changing from 24 to 120 to 100 to 25 in one window](docs/demo.gif)](docs/sitara-demo.mp4)

Say **“Open Calculator and calculate 2 + 2 + 4 + 7 + 9.”** SiTARA checks that the display reads **24**. Follow with **“Multiply by five”** to get **120**, then **“Subtract twenty”** and **“Divide by four”** to get **25**. Ask **“What does Calculator show?”** to read the display without pressing another key.

Use Calculator in Standard mode. Speak within six seconds of a reply or tap again. SiTARA remembers the window for ten minutes after a successful action. If you switch apps, focus Calculator and say **“Use this window.”** Say **“Forget this task”** to clear the window context.

<sub>The silent demo uses real Calculator captures and replayed transcripts. The orb illustrates each turn. The demo starts after speech recognition.</sub>

## Android to Windows preview

**One app, two destinations.** In the private Android prototype, the selector on Home and Chat chooses where your next voice or text request goes.

<table>
  <tr>
    <td width="35%" align="center">
      <img src="docs/android-home.png" width="230" alt="SiTARA Android home screen in Laptop mode with a voice orb, Downloads, Tasks and Notes">
    </td>
    <td width="65%" valign="middle">
      <img src="docs/android-selector.png" width="430" alt="Run commands on Phone or Laptop, browse laptop files and tasks, or view the laptop screen">
      <p><strong>Phone</strong> uses the phone’s AI settings for questions, music controls, outgoing calls and personal memory. It can save reminders as notes and answer offline with a downloaded model.</p>
      <p><strong>Laptop</strong> sends requests to the paired Windows PC over Tailscale. Check task results, browse Downloads or view the laptop screen. Switch back to Phone for personal commands.</p>
    </td>
  </tr>
</table>

**What worked on real devices** · We asked for the temperature in a city and received the laptop’s answer on the phone. We also asked the laptop to search Amazon for men’s jackets and verified the search terms in the browser title.

**Calculator verification** · Explicit commands such as “Open Calculator and do 3 + 4 + 8 + 100” use the same display check as Windows voice commands. A [simulated phone client](docs/phone-bridge.md#verify-calculator-on-windows) drove the real Windows Calculator and confirmed **115** for that sum and **24** for `2 + 2 + 4 + 7 + 9`.

The Android app is private. There’s no public phone web app yet. The dashboard URL works only on the PC. Developers can [test the Windows bridge without a phone](docs/phone-bridge.md) or [read the bridge code](src/sitara/api/phone.py).

## What else can it do?

| Capability | How to explore it |
| --- | --- |
| Desktop automation | Connect a local model through LM Studio or Ollama, or configure a cloud provider. The [desktop agent](src/sitara/agents/ui_agent.py) works with accessible Windows controls. |
| Browser automation | [Install Chromium](docs/setup.md#optional-features) and configure a model. Try “Open Amazon and search for jackets for men.” Check the results before continuing. |
| Screen reading | [Windows OCR](src/sitara/vision/ocr_engine.py) read the display correctly in four Calculator captures. Other layouts need testing. |
| Web research | [Search and page retrieval](src/sitara/tools/mcp_web_server.py) can supply sources. Check the links yourself. Some searches return no sources. |
| Memory and scheduling | [Local memory](src/sitara/memory/profile_memory.py) stores facts in Markdown. [Tests](tests/test_local_intelligence.py) cover recall after restart and a retry when the scheduler finds a busy worker. |
| Multi-step tasks | [Agent tests](tests/test_agent_flow.py) use simulated model replies to plan, write and test a small Python file. |

[Face recognition tests](tests/test_face_engine.py) use synthetic data. Live recognition accuracy remains unverified.

## Local benchmarks

On a Windows PC with an RTX 2050, Gemma 4 E2B passed **70 scored checks across two runs** of the same short tasks. Median chat response time was **103 ms**. Live vision processed 30 of 60 frames correctly and skipped the other 30 while busy.

Fast voice recognition returned text **484 ms** after speech ended at the median across 23 replayed clips. Both voice modes made mistakes on mixed Hindi-English speech.

[See the results, per-case timings and commands to run the benchmarks](docs/benchmarks/README.md)

## Privacy and control

- Speech recognition runs locally with [faster-whisper or optional Parakeet](src/sitara/audio/stt_engine.py). Weather and websites use the network. Cloud providers may receive prompts or screen content.
- SiTARA can type, click, launch programs and interact with signed-in sites. Supervise it and use a test account while experimenting. **Double-tap Esc** to interrupt guarded desktop actions.
- Keep the dashboard on loopback. Settings, logs, memory and browser sessions can persist on disk. Keep `data/` and private screenshots out of public reports.

## Help shape the next release

[Report a command](https://github.com/The-ml-guy/SiTARA/issues/new?template=voice-command.yml) using a fictional example, or [run the contributor tests](CONTRIBUTING.md). The most useful reports include the exact words SiTARA heard, the active window and the result you expected.

- [x] Verify explicit phone calculations against the Windows Calculator display.
- [ ] Explore a configurable Android client or a paired mobile web interface.
- [ ] Test more Windows languages, decimal separators and Calculator layouts.
- [ ] Add a microphone setup check and a standalone Windows installer.

If SiTARA saves you a step, **star the repository** to help others find it.

[MIT license](LICENSE) for the project code. External models, dependencies and Windows UI retain their respective licenses.
