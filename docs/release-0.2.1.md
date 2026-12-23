# SiTARA 0.2.1 · Windows desktop preview

[Download the source ZIP](https://github.com/The-ml-guy/SiTARA/archive/refs/tags/v0.2.1.zip) · [Setup](setup.md) · [Watch the demo](sitara-demo.mp4)

Install 64-bit Python 3.14, extract the ZIP and double-click **Start SiTARA.cmd**. The first launch installs packages and downloads a speech model. Browser automation and external language models are optional.

## Try it

Ask SiTARA to calculate 2 + 2 + 4 + 7 + 9 in Windows Calculator. Follow with “multiply by five” and “what does Calculator show?” The final display should read 120.

## Changes

- Reuse a verified foreground Calculator or focus the new window. Check the display before reporting a result.
- Understand multi-step arithmetic, negative starting values and polite command openings. Ask for clarification when a calculation is incomplete.
- Read back the display without repeating the calculation. Keep unrelated requests out of the Calculator window.
- Show a caption when Windows reports a muted default microphone. Leave microphone settings unchanged.
- Add an MIT license, a double-click setup script and a regression reporting form.

The demonstration uses command transcripts and real Calculator captures. Voice accuracy depends on the microphone, speech model and surroundings. Calculator is tested in Standard mode with English controls.
