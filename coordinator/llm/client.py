"""
Ollama LLM client for agent decision-making.

Uses synchronous requests to avoid httpx+OpenSSL 3.x segfault issues.
Each call runs in a worker thread (asyncio.to_thread) so the event loop is
never blocked: one agent's LLM call must not stall every other agent's tick.
"""

import requests
from typing import List, Optional, Tuple
import logging
import asyncio

logger = logging.getLogger(__name__)


class OllamaClient:
    """Sync client for Ollama LLM inference (async-compatible wrapper)."""

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        fast_model: str = "qwen2.5:0.5b-instruct",
        smart_model: str = "qwen2.5:1.5b-instruct",
        timeout: float = 30.0,  # seconds
        prompt_mode: str = "ollama",
        max_concurrent: int = 2,
    ):
        """
        prompt_mode:
          "ollama"         Send the prompt as-is; Ollama renders the model's
                           chat template around it. Cue lines ("ACTION:")
                           sit at the end of the user message.
          "chatml_prefill" Render ChatML ourselves (raw=true) and put the
                           cue at the START of the assistant turn, after an
                           empty think block. Qwen3 needs this: with the cue
                           in the user message it narrates its reasoning as
                           the answer; continuing from the cue it emits the
                           verb. Measured 0/8 usable -> 8/8.
        """
        self.base_url = base_url.rstrip("/")
        self.fast_model = fast_model
        self.smart_model = smart_model
        self.timeout = timeout
        if prompt_mode not in ("ollama", "chatml_prefill"):
            raise ValueError(f"unknown prompt_mode {prompt_mode!r}")
        self.prompt_mode = prompt_mode
        # CPU generation throughput is fixed; four concurrent 40-token calls
        # just share it and all crawl past the timeout (measured: a 4-NPC
        # burst took 10s and every reply degraded to WAIT). Queue instead.
        self._sem = asyncio.Semaphore(max(1, max_concurrent))

        # Track model availability
        self._available_models: set = set()
        self._checked_availability = False

    async def check_availability(self) -> bool:
        """Check if Ollama is running and models are available."""
        try:
            response = await asyncio.to_thread(
                requests.get, f"{self.base_url}/api/tags", timeout=5.0
            )
            if response.status_code == 200:
                data = response.json()
                self._available_models = {
                    m["name"] for m in data.get("models", [])
                }
                self._checked_availability = True

                logger.info(f"Ollama available with models: {self._available_models}")

                # Check if our models are there
                fast_ok = any(self.fast_model in m for m in self._available_models)
                smart_ok = any(self.smart_model in m for m in self._available_models)

                if not fast_ok:
                    logger.warning(f"Fast model '{self.fast_model}' not found. Run: ollama pull {self.fast_model}")
                if not smart_ok:
                    logger.warning(f"Smart model '{self.smart_model}' not found. Run: ollama pull {self.smart_model}")

                return True
        except requests.exceptions.RequestException as e:
            logger.error(f"Ollama not available: {e}")
            return False

        return False

    def render(self, prompt: str, prefill: Optional[str]) -> Tuple[str, bool]:
        """
        Turn (prompt, prefill) into the text sent to Ollama.

        Returns (text, raw). In "ollama" mode the prefill is simply appended
        as the last line, which reproduces the pre-existing prompts byte for
        byte. In "chatml_prefill" mode the prompt is the user turn and the
        prefill opens the assistant turn.
        """
        if self.prompt_mode == "chatml_prefill":
            return (
                f"<|im_start|>user\n{prompt}<|im_end|>\n"
                f"<|im_start|>assistant\n<think>\n\n</think>\n\n{prefill or ''}",
                True,
            )
        return (f"{prompt}\n\n{prefill}" if prefill else prompt), False

    async def generate(
        self,
        prompt: str,
        model: Optional[str] = None,
        use_smart: bool = False,
        max_tokens: int = 100,
        stop: Optional[List[str]] = None,
        prefill: Optional[str] = None,
    ) -> str:
        """
        Generate a response from the LLM.

        Args:
            prompt: The prompt to send (the user turn in chatml_prefill mode)
            prefill: Cue the model continues from; see prompt_mode.
            model: Specific model to use (overrides use_smart)
            use_smart: If True, use the smart model instead of fast
            max_tokens: Maximum tokens to generate. Every prompt here wants
                a single line, so callers pass a tight cap: measured, a
                verbose persona would otherwise narrate ~80 tokens after
                "WAIT |" that the parser then discards (3.3s of generation
                for a 5-token answer).
            stop: Stop sequences; ["\n"] ends generation at the first line.

        Returns:
            The generated text response
        """
        # Select model
        if model:
            selected_model = model
        elif use_smart:
            selected_model = self.smart_model
        else:
            selected_model = self.fast_model

        text, raw = self.render(prompt, prefill)

        try:
          async with self._sem:
            # Measured: a blocking post here stalled the whole loop ~1.8s per
            # call (4 heartbeats in a call vs 72 once threaded).
            response = await asyncio.to_thread(
                requests.post,
                f"{self.base_url}/api/generate",
                json={
                    "model": selected_model,
                    "prompt": text,
                    "raw": raw,
                    "stream": False,
                    # Keep the model resident. The default unloads after 5
                    # idle minutes and the next call pays a ~5.7s cold load.
                    "keep_alive": -1,
                    "options": {
                        "num_predict": max_tokens,
                        "temperature": 0.7,
                        "top_p": 0.9,
                        **({"stop": stop} if stop else {}),
                    }
                },
                timeout=self.timeout,
            )

            if response.status_code == 200:
                data = response.json()
                return data.get("response", "").strip()
            else:
                logger.error(f"Ollama error {response.status_code}: {response.text}")
                return "ACTION: WAIT | thinking..."

        except requests.exceptions.Timeout:
            logger.warning(f"LLM timeout after {self.timeout}s")
            return "ACTION: WAIT | still thinking..."

        except requests.exceptions.RequestException as e:
            logger.error(f"LLM error: {e}")
            return "ACTION: WAIT | confused..."

    async def generate_with_retry(
        self,
        prompt: str,
        max_retries: int = 2,
        **kwargs
    ) -> str:
        """Generate with automatic retry on failure."""
        for attempt in range(max_retries):
            result = await self.generate(prompt, **kwargs)
            if "WAIT | confused" not in result and "WAIT | thinking" not in result:
                return result
            if attempt < max_retries - 1:
                await asyncio.sleep(0.5)

        return result
