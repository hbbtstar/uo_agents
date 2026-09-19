"""
Ollama LLM client for agent decision-making.

Uses synchronous requests to avoid httpx+OpenSSL 3.x segfault issues.
Each call runs in a worker thread (asyncio.to_thread) so the event loop is
never blocked: one agent's LLM call must not stall every other agent's tick.
"""

import requests
from typing import List, Optional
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
    ):
        self.base_url = base_url.rstrip("/")
        self.fast_model = fast_model
        self.smart_model = smart_model
        self.timeout = timeout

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

    async def generate(
        self,
        prompt: str,
        model: Optional[str] = None,
        use_smart: bool = False,
        max_tokens: int = 100,
        stop: Optional[List[str]] = None,
    ) -> str:
        """
        Generate a response from the LLM.

        Args:
            prompt: The prompt to send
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

        try:
            # Measured: a blocking post here stalled the whole loop ~1.8s per
            # call (4 heartbeats in a call vs 72 once threaded).
            response = await asyncio.to_thread(
                requests.post,
                f"{self.base_url}/api/generate",
                json={
                    "model": selected_model,
                    "prompt": prompt,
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
