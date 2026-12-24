# SiTARA local benchmarks

**24 December 2026 · Windows · NVIDIA GeForce RTX 2050 · Python 3.14**

The local Gemma model answered all 24 short chat prompts correctly across two runs. The browser agent reached the requested book and captured the page in all 10 attempts. Live vision kept up with half the rendered frames.

## Gemma 4 E2B

| Workload | Passed | Run 1 median | Run 2 median | Pooled median |
| --- | ---: | ---: | ---: | ---: |
| Short chat turns | 24/24 | 102.5 ms | 103 ms | 102.5 ms |
| Browser navigation through screenshot capture | 10/10 | 1,841 ms | 1,600 ms | 1,720.5 ms |
| Reading book title, price and stock | 6/6 | 881 ms | 907 ms | 894 ms |
| Reading an order number and background color | 30/30 processed | 504 ms | 521 ms | 512 ms |

[Per-case results and timings in CSV](gemma-2026-12-24.csv)

Both runs used the same cases. The pooled medians use all individual timings. Chat scoring checks expected words and numbers. Median time to first visible chat text was 53 ms. Model timings start at the request and end when streaming finishes. Browser timings include the full task through capture.

The browser used a fresh Chromium profile for each run and visited [Books to Scrape](https://books.toscrape.com/). The vision checks used screenshots from that run. An earlier run that reused old screenshots is excluded.

The live test rendered 30 numbered frames per run at 350 ms intervals. It allowed one request at a time. In each run, the model read 15 frames correctly and the script skipped 15 while waiting for the previous response. This test uses a generated browser page and a local streaming endpoint. It does not exercise desktop sharing or LM Studio’s native Live API.

## Speech recognition

| Mode | Local CPU model | Clips returning text | Median delay after speech |
| --- | --- | ---: | ---: |
| Fast | Parakeet TDT v2 INT8 | 23/23 | 484 ms |
| Standard | faster-whisper small INT8 | 23/23 | 5,460 ms |

[Paired timings for all 23 clips in CSV](voice-2026-12-24.csv)

Both modes replayed the same saved WAV clips at real-time speed. The timer starts at the estimated end of speech and includes the wait for silence. It excludes model startup. Both recognizers made errors on mixed Hindi-English phrases. No independent reference transcripts were available to calculate word error rate.

## Run the benchmarks

Follow the [Windows setup guide](../setup.md) first. Run the commands from the repository root in PowerShell.

### Chat, browser and vision

The measured runs used llama.cpp with Gemma 4 E2B IT Q3_K_M, its BF16 vision projector, a 4,096-token context, one server slot and reasoning disabled. The script uses temperature zero and sends a warm-up request before timing. Start a local vision model with an OpenAI-compatible streaming endpoint and substitute its port and model ID below.

```powershell
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe scripts\benchmark_e2b.py standalone --port 17943 --model gemma_e2b
.\.venv\Scripts\python.exe scripts\benchmark_e2b.py standalone-repeat --port 17943 --model gemma_e2b
```

The script opens a visible browser and needs internet access for the bookstore. Each run creates a timestamped directory under `data/e2b-benchmark/` containing `summary.json`, `results.json`, screenshots and an isolated browser profile. Missing captures fail the corresponding checks. Any failed check produces a nonzero exit code.

### Voice replay

Cache the faster-whisper model first. Install Parakeet for a comparison with the Fast model used above. Without Parakeet, Fast mode falls back to Whisper. Supply your own mono 16-bit PCM WAV files to [the voice benchmark](../../scripts/benchmark_voice.py).

```powershell
.\.venv\Scripts\python.exe scripts\benchmark_voice.py --wav one.wav two.wav
```

The script resamples to 16 kHz and estimates speech end from the last sample with absolute amplitude above 160. It excludes empty transcripts and early cutoffs from the median. Without WAV arguments it uses five synthesized commands and requires a local Piper voice. Replay neither opens the microphone nor executes the commands.

The published CSV files include timings and case identifiers only. Keep recordings, transcripts, profiles and local settings private.
