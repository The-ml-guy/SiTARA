import os
import json
import re
import logging
import httpx
from typing import Dict, Any, List, Optional

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("GemmaClient")

class BrowserModelError(RuntimeError):
    """A rejected request cannot be recovered by asking for different JSON."""


class GemmaClient:
    def __init__(
        self,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout: Optional[float] = None
    ):
        self.timeout = timeout if timeout is not None else float(os.environ.get("LLM_TIMEOUT", "120.0"))
        self.provider = "gemini" # gemini, groq, lmstudio, ollama, custom
        self.base_url = base_url or ""
        self.model = model or ""
        self.api_key = ""
        self.client = httpx.Client(timeout=self.timeout)

        self._auto_detect_provider()

    def update_config(
        self,
        provider: str,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        base_url: Optional[str] = None,
    ):
        """Dynamically reconfigures LLM provider on-the-fly."""
        self.provider = provider
        if provider in {"lmstudio", "ollama"}:
            self.api_key = ""
        elif api_key is not None:
            self.api_key = api_key.strip()
        if model is not None:
            self.model = model.strip()

        if provider == "vertex":
            self.base_url = "https://aiplatform.googleapis.com/v1/publishers/google/models"
            self.model = self.model or "gemini-3.5-flash-lite"
        elif provider == "gemini":
            self.base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
            if not self.model:
                self.model = "gemini-3.5-flash-lite"
        elif provider == "groq":
            self.base_url = "https://api.groq.com/openai/v1"
            if not self.model:
                self.model = "llama-3.3-70b-versatile"
        elif provider == "lmstudio":
            self.base_url = base_url or "http://localhost:1234/v1"
        elif provider == "ollama":
            self.base_url = base_url or "http://localhost:11434/v1"
        elif base_url:
            self.base_url = base_url

        logger.info(f"GemmaClient switched to provider='{self.provider}', model='{self.model}' ({self.base_url})")

    def test_connection(self) -> Dict[str, Any]:
        """Sends a quick probe request to verify the configured provider and measure latency."""
        import time
        start = time.time()
        test_msg = [{"role": "user", "content": "Hello, respond with 1 word: Ready"}]
        try:
            res = self.generate_chat(test_msg, max_tokens=10)
            latency = int((time.time() - start) * 1000)
            if res and res != "{}":
                return {"status": "success", "latency_ms": latency, "reply": res, "provider": self.provider, "model": self.model}
            return {"status": "error", "message": "Empty response from provider", "provider": self.provider}
        except Exception as e:
            return {"status": "error", "message": str(e), "provider": self.provider}

    def _auto_detect_provider(self):
        """Auto-detects provider using persistent settings or environment variables."""
        try:
            from sitara.core.settings_manager import SettingsManager
            cfg = SettingsManager.get_instance().settings
            provider = cfg.get("llm_provider", "gemini")
            if provider == "vertex":
                self.update_config(provider, cfg.get("vertex_api_key") or os.getenv("VERTEX_API_KEY", ""),
                                   cfg.get("vertex_model", ""))
                return
            gemini_key = cfg.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY", "")

            # 1. Prefer Gemini API if key is present or configured
            if provider == "gemini" and gemini_key:
                self.provider = "gemini"
                self.base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
                self.api_key = gemini_key
                self.model = cfg.get("gemini_model") or "gemini-3.5-flash-lite"
                logger.info(f"Using Google Gemini Fast Cloud API with model: {self.model}")
                return

            # 2. Check Groq
            groq_key = cfg.get("groq_api_key") or os.environ.get("GROQ_API_KEY", "")
            if provider == "groq" and groq_key:
                self.provider = "groq"
                self.base_url = "https://api.groq.com/openai/v1"
                self.api_key = groq_key
                self.model = cfg.get("groq_model") or "llama-3.3-70b-versatile"
                logger.info(f"Using Groq Cloud API with model: {self.model}")
                return

            # 3. Check LM Studio (explicit setting)
            if provider == "lmstudio":
                self.provider = "lmstudio"
                self.base_url = cfg.get("lmstudio_url") or "http://localhost:1234/v1"
                self.model = cfg.get("lmstudio_model") or ""
                self.api_key = ""  # Local, no key needed
                # If no model specified in settings, auto-detect from LM Studio
                if not self.model:
                    try:
                        r = self.client.get(f"{self.base_url.rstrip('/')}/models", timeout=2.0)
                        if r.status_code == 200:
                            data = r.json()
                            if "data" in data and len(data["data"]) > 0:
                                self.model = data["data"][0]["id"]
                    except Exception:
                        pass
                if self.model:
                    logger.info(f"Using LM Studio local server: model '{self.model}' ({self.base_url})")
                    return
                logger.warning("No LM Studio model available. Select one in Settings.")
                return

            # 4. Check Ollama (explicit setting)
            if provider == "ollama":
                self.provider = "ollama"
                self.base_url = cfg.get("ollama_url") or "http://localhost:11434/v1"
                self.model = cfg.get("ollama_model") or ""
                self.api_key = ""  # Local, no key needed
                # If no model specified in settings, auto-detect from Ollama
                if not self.model:
                    try:
                        r = self.client.get("http://localhost:11434/api/tags", timeout=2.0)
                        if r.status_code == 200:
                            data = r.json()
                            models = data.get("models", [])
                            if models:
                                self.model = models[0]["name"]
                    except Exception:
                        pass
                logger.info(f"Using Ollama local server: model '{self.model}' ({self.base_url})")
                return

        except Exception as e:
            logger.debug(f"Settings auto-detect fallback: {e}")

        # Fallback env checks
        if os.environ.get("GEMINI_API_KEY"):
            self.provider = "gemini"
            self.base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
            self.api_key = os.environ["GEMINI_API_KEY"]
            self.model = self.model or "gemini-3.5-flash-lite"
            logger.info(f"Using Google Gemini API via env: {self.model}")
            return

        if os.environ.get("GROQ_API_KEY"):
            self.provider = "groq"
            self.base_url = "https://api.groq.com/openai/v1"
            self.api_key = os.environ["GROQ_API_KEY"]
            self.model = self.model or "llama-3.3-70b-versatile"
            logger.info(f"Using Groq Ultra-Fast Cloud API with model: {self.model}")
            return

        # Check Local LM Studio (port 1234)
        try:
            r = self.client.get("http://localhost:1234/v1/models", timeout=1.2)
            if r.status_code == 200:
                data = r.json()
                if "data" in data and len(data["data"]) > 0:
                    self.provider = "lmstudio"
                    self.base_url = "http://localhost:1234/v1"
                    self.model = data["data"][0]["id"]
                    logger.info(f"Connected to LM Studio: model '{self.model}'")
                    return
        except Exception:
            pass

        # Check Local Ollama (port 11434)
        try:
            r = self.client.get("http://localhost:11434/api/tags", timeout=1.2)
            if r.status_code == 200:
                data = r.json()
                models = data.get("models", [])
                if models:
                    self.provider = "ollama"
                    self.base_url = "http://localhost:11434/v1"
                    model_names = [m["name"] for m in models]
                    preferred = next((m for m in model_names if "0.8b" in m or "1.5b" in m or "3b" in m or "gemma" in m or "qwen" in m), model_names[0])
                    self.model = preferred
                    logger.info(f"Connected to Ollama: model '{self.model}'")
                    return
        except Exception:
            pass

        # Default fallback
        self.provider = "gemini"
        self.base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
        self.model = self.model or "gemini-2.5-flash"

    def select_link(self, messages):
        # Gemma's default reasoning can consume the entire short selection budget.
        if self.provider == "lmstudio" and self.model in {"google/gemma-4-e4b", "gemma_e2b"}:
            root = self.base_url.rstrip("/").removesuffix("/v1")
            try:
                response = self.client.post(root + "/api/v1/chat", json={
                    "model": self.model, "store": False, "reasoning": "off",
                    "system_prompt": messages[0]["content"], "input": messages[1]["content"],
                    "max_output_tokens": 6, "temperature": 0,
                }, timeout=self.timeout)
                response.raise_for_status()
                return next((item["content"] for item in response.json()["output"]
                             if item.get("type") == "message"), "")
            except (httpx.HTTPError, ValueError, KeyError):
                logger.warning("Local link selection failed")
                return ""
        return self.generate_chat(messages, temperature=0, max_tokens=6)

    def _vertex_chat(self, messages, temperature, max_tokens, schema=None, stream=False):
        if not self.api_key:
            raise ValueError("Enter a Vertex AI Express Mode API key in Settings.")
        if not re.fullmatch(r"[A-Za-z0-9._-]+", self.model):
            raise ValueError("Enter a Vertex model ID.")
        system, contents = [], []
        for message in messages:
            part = {"text": message["content"]}
            if message["role"] == "system":
                system.append(part)
            else:
                role = "model" if message["role"] == "assistant" else "user"
                contents.append({"role": role, "parts": [part]})
        config = {"temperature": temperature, "maxOutputTokens": max_tokens}
        if schema:
            config.update(responseMimeType="application/json", responseJsonSchema=schema)
        body = {"contents": contents, "generationConfig": config}
        if system:
            body["systemInstruction"] = {"parts": system}
        method = "streamGenerateContent?alt=sse" if stream else "generateContent"
        url = f"{self.base_url}/{self.model}:{method}"
        with self.client.stream("POST", url, json=body, headers={"x-goog-api-key": self.api_key},
                                timeout=self.timeout) as response:
            response.raise_for_status()
            if stream:
                events = (json.loads(line[5:]) for line in response.iter_lines()
                          if line.startswith("data:") and line[5:].strip() not in {"", "[DONE]"})
            else:
                events = [json.loads(response.read())]
            for event in events:
                for candidate in event.get("candidates", [])[:1]:
                    for part in candidate.get("content", {}).get("parts", []):
                        if part.get("text") and not part.get("thought"):
                            yield part["text"]

    def generate_chat(self, messages: List[Dict[str, str]], temperature: float = 0.2, max_tokens: int = 512,
                      *, schema: Optional[dict] = None, browser_decision: bool = False,
                      quick_reply: bool = False) -> str:
        """Sends a chat completion request to the active local or cloud provider."""
        if self.provider == "vertex":
            return "".join(self._vertex_chat(messages, temperature, max_tokens, schema))
        url = f"{self.base_url.rstrip('/')}/chat/completions"
        headers = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens
        }

        try:
            if (browser_decision or quick_reply) and self.provider == "lmstudio" and self.model == "gemma_e2b":
                payload["reasoning_effort"] = "none"
            if schema and self.provider in {"lmstudio", "ollama"}:
                payload["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {"name": "plan", "strict": True, "schema": schema},
                }
            response = self.client.post(url, json=payload, headers=headers, timeout=self.timeout)
            if (browser_decision and self.provider == "lmstudio" and response.status_code >= 400
                    and "no models loaded" in response.text.lower()):
                raise BrowserModelError(f"LM Studio has no model loaded. Load {self.model} and retry.")
            if "response_format" in payload and response.status_code in (400, 422):
                payload.pop("response_format")
                response = self.client.post(url, json=payload, headers=headers, timeout=self.timeout)
            response.raise_for_status()
            result = response.json()
            msg = result["choices"][0]["message"]
            # Never interpret private reasoning or unfinished thoughts as actions.
            content = re.sub(r"<think>.*?(?:</think>|$)", "", msg.get("content") or "",
                             flags=re.DOTALL | re.IGNORECASE).strip()
            return content
        except BrowserModelError:
            raise
        except Exception as e:
            if browser_decision and isinstance(e, httpx.HTTPStatusError):
                raise BrowserModelError(
                    f"{self.provider} rejected the browser request (HTTP {e.response.status_code}). "
                    "Check the selected model and server log."
                ) from e
            logger.warning(f"Chat request failed on {self.provider} ({url}): {e}")
            logger.debug("Keeping the selected provider after request failure.")
            return "{}"

    def stream_chat(self, messages: List[Dict[str, str]], temperature: float = 0.2, max_tokens: int = 512):
        """Streams tokens in real-time using SSE from LM Studio or cloud provider."""
        if self.provider == "vertex":
            yield from self._vertex_chat(messages, temperature, max_tokens, stream=True)
            return
        url = f"{self.base_url.rstrip('/')}/chat/completions"
        headers = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True
        }

        try:
            with self.client.stream("POST", url, json=payload, headers=headers, timeout=self.timeout) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    line = line.strip()
                    if line.startswith("data: ") and line != "data: [DONE]":
                        try:
                            chunk_data = json.loads(line[6:])
                            choices = chunk_data.get("choices", [])
                            if choices:
                                delta = choices[0].get("delta", {})
                                content = delta.get("content") or ""
                                if content:
                                    yield content
                        except Exception:
                            pass
        except Exception as e:
            logger.warning(f"Stream chat error on {self.provider}: {e}")


    def extract_json(self, text: str) -> Dict[str, Any]:
        """Extracts and parses structured JSON from the model response."""
        if not text:
            return {}
        
        text = text.strip()
        # Remove <think>...</think> reasoning blocks if present
        text = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL).strip()

        def clean_and_parse(s: str) -> Optional[Dict[str, Any]]:
            s = s.strip()
            s = re.sub(r',\s*([\]}])', r'\1', s)
            try:
                return json.loads(s, strict=False)
            except json.JSONDecodeError:
                pass

            try:
                # Fix unescaped newlines in multiline JSON string values
                fixed = re.sub(r'(?<=: ")(.*?)(?="(\s*[,}]))', lambda m: m.group(1).replace('\n', '\\n').replace('\r', '\\r'), s, flags=re.DOTALL)
                return json.loads(fixed, strict=False)
            except Exception:
                pass
            return None

        # 1. Direct parse
        res = clean_and_parse(text)
        if res is not None:
            return res

        # 2. Extract from ```json ``` block
        match = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL)
        if match:
            res = clean_and_parse(match.group(1))
            if res is not None:
                return res
            text = match.group(1).strip()

        # 3. Extract bracket enclosed block
        match_braces = re.search(r"(\{.*\})", text, re.DOTALL)
        if match_braces:
            res = clean_and_parse(match_braces.group(1))
            if res is not None:
                return res

        # 4. Fallback: parse XML-style <tool_call>name<arg_key>k</arg_key><arg_value>v</arg_value></tool_call>
        # emitted by some local fine-tunes (e.g. Gemma/Qwen tool-call models).
        xml_match = re.search(r"<tool_call>(.*?)</tool_call>", text, re.DOTALL | re.IGNORECASE)
        if xml_match:
            inner = xml_match.group(1).strip()
            inner_json = clean_and_parse(inner)
            if isinstance(inner_json, dict) and "name" in inner_json:
                return {
                    "thought": "",
                    "tool_call": {
                        "name": inner_json["name"],
                        "args": inner_json.get("args") or inner_json.get("arguments") or {},
                    },
                    "finished": False,
                }
            name_match = re.match(r"^\s*([a-zA-Z0-9_.\-]+)", inner)
            if name_match:
                tool_name = name_match.group(1).strip()
                args: Dict[str, Any] = {}
                for k, v in re.findall(
                    r"<arg_key>(.*?)</arg_key>\s*<arg_value>(.*?)</arg_value>",
                    inner,
                    re.DOTALL | re.IGNORECASE,
                ):
                    key = k.strip()
                    val_str = v.strip()
                    if val_str.lower() == "true":
                        args[key] = True
                    elif val_str.lower() == "false":
                        args[key] = False
                    elif re.fullmatch(r"-?\d+", val_str):
                        args[key] = int(val_str)
                    else:
                        args[key] = val_str
                return {
                    "thought": "",
                    "tool_call": {"name": tool_name, "args": args},
                    "finished": False,
                }

        return {}

    def generate_structured(self, messages: List[Dict[str, str]], temperature: float = 0.1, max_tokens: int = 512,
                            *, schema: Optional[dict] = None, browser_decision: bool = False) -> Dict[str, Any]:
        """Generates structured JSON decision from the model."""
        raw_output = self.generate_chat(messages, temperature=temperature, max_tokens=max_tokens, schema=schema,
                                        browser_decision=browser_decision)
        parsed = self.extract_json(raw_output)
        if not parsed and raw_output and raw_output.strip() != "{}":
            logger.warning(f"[{self.model}] Failed to parse structured output from response")
        return parsed
