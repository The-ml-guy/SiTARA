# Test the Windows phone bridge

The [Android preview](../README.md#android-to-windows-preview) shows the developer’s private app. You can exercise the public Windows code with a simulated phone. You don’t need an APK, a Tailscale account, a live model or a pairing code.

## Run the tests

From the repository root in Windows PowerShell, follow the [developer setup](../CONTRIBUTING.md#make-a-change), then run

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs tests/test_phone_bridge.py
```

The [test client](../tests/test_phone_bridge.py) connects to an in-process FastAPI app using temporary session files. The suite checks both access levels, expired codes, file boundaries, duplicate submissions and interrupted requests. Two optional cases use real model providers and are skipped by default.

To follow one request through the system, run

```powershell
.\.venv\Scripts\python.exe -m pytest -v tests/test_phone_bridge.py::test_task_retry_and_reconnect
```

This test submits the same task twice with the same ID, retrieves the result and checks that the desktop agent ran only once.

## How a paired request works

1. **Choose access on the PC.** The desktop dashboard issues a one-time pairing code. Downloads-only access permits browsing and retrieving files in the shared folder. Agent access also permits commands, screen viewing and responses to approval requests.
2. **Pair the client.** The [bridge](../src/sitara/api/phone.py) accepts a code from the configured peer over HTTPS. A successful pairing replaces the previous session. Revoking access invalidates the token.
3. **Submit a command.** A client with agent access sends a unique task ID and a goal to `POST /tasks`. An accepted response means Windows received the request. It does not confirm the result.
4. **Check the result.** Poll `GET /tasks/{id}`. After a dropped connection, check the same ID before retrying. The [runtime](../src/sitara/core/runtime.py) keeps recent task results in memory. A restart clears them. Check the desktop before repeating an action whose outcome is unknown.

## Where to contribute

The private app sends commands to the general desktop agent. Windows voice commands have a [Calculator path](../src/sitara/core/voice_task.py) that reads the display. A useful regression case is “Open Calculator and do 3 + 4 + 8 + 100.” The result should only count as verified when the display reads **115**. Keep the phone task ID and cancellation behavior intact.

The desktop dashboard stays on loopback. The separate phone listener requires a configured private network peer and TLS identity. The public project ships no phone credentials, device addresses or private keys. Keep real tokens, pairing codes, device screenshots and personal task history out of issue reports.
