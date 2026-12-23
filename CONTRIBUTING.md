# Help SiTARA understand more people

A useful first contribution is a command you expected to work. You can [report a voice command](https://github.com/The-ml-guy/SiTARA/issues/new?template=voice-command.yml) without recording your voice or sharing your desktop.

## Reproduce it safely

1. Use an example without personal information. Give the app name, Windows display language and the command SiTARA heard.
2. Describe the previous turn, which window had focus and the result you expected.
3. Include the actual result. A missing transcript and a recognized command that did nothing are different problems.

Avoid posting raw audio, logs, credentials, desktop captures or private conversation history. For a security issue, use GitHub's private vulnerability reporting option if available. Keep sensitive details out of public issues.

## Make a change

Fork the project, create a topic branch and run the following in PowerShell on Windows with Python 3.14.

```powershell
& '.\Start SiTARA.cmd' --install-only
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest -q tests/test_command_intent.py tests/test_voice_task.py tests/test_desktop_orb.py tests/test_realtime.py
```

- Start with a failing test. [Command intent](src/sitara/core/command_intent.py) handles opening words. [Voice tasks](src/sitara/core/voice_task.py) parse arithmetic and identify the active window. [Runtime](src/sitara/core/runtime.py) chooses a route.
- Include a case where the user negates an action or switches apps. Keep desktop actions, speech and online services mocked in routine tests.
- Keep the pull request focused. Explain what changed, which tests passed and what you verified on a real Windows desktop.

For a manual check, use Calculator in Standard mode. Start with 24 on the display, request negative two plus four, then say “multiply by five.” Expect 2 followed by 10. Switch away from Calculator and confirm that “add two” does not type in the other app.

## Run the wider suite

After the developer install above, run `.\.venv\Scripts\python.exe -m pytest -q -rs`. This includes the [phone bridge tests](docs/phone-bridge.md) and mocked SDK requests. Some tests use Windows APIs or visit example.com. The `-rs` flag explains which integrations were skipped.

The default voice status test checks the wake word setting and both speech backends with simulated engines. To test installed voice engines, configure the optional dependencies, the Hey Tara model, Piper voice and speech recognition weights first. The integration tests load models and write a temporary speech file.

```powershell
$env:SITARA_TEST_VOICE = "1"
try {
    .\.venv\Scripts\python.exe -m pytest -q tests/test_voice_system.py
} finally {
    Remove-Item Env:SITARA_TEST_VOICE
}
```
