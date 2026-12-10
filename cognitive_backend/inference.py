import asyncio

import httpx

from . import config
from .prompt_builder import build_decision_prompt, build_reflection_prompt
from .schemas import ReflectionResult, VillagerAction, WorldState


class InferenceBusyError(RuntimeError):
    """Raised when another LLM operation is active and this turn should use RL."""


class OllamaRouter:
    def __init__(self):
        self._semaphore = asyncio.Semaphore(1)
        self._lifecycle_lock = asyncio.Lock()
        self._active_model = config.DAY_MODEL

    @property
    def active_model(self):
        return self._active_model

    async def decide(self, state: WorldState, instincts: dict[str, float], memories: list[dict]):
        prompt = build_decision_prompt(state, instincts, memories)
        try:
            await asyncio.wait_for(self._lifecycle_lock.acquire(), timeout=0.1)
        except TimeoutError as exc:
            raise InferenceBusyError("Ollama is busy; use the local learned action.") from exc
        try:
            async with self._semaphore:
                async with httpx.AsyncClient(timeout=config.OLLAMA_TIMEOUT_SECONDS) as client:
                    response = await client.post(
                        f"{config.OLLAMA_URL}/api/chat",
                        json={
                            "model": self._active_model,
                            "stream": False,
                            "format": VillagerAction.model_json_schema(),
                            "options": {"num_ctx": config.MAX_CONTEXT_TOKENS, "num_predict": 180},
                            "messages": [
                                {
                                    "role": "system",
                                    "content": "Select a valid in-world action. Do not output code.",
                                },
                                {
                                    "role": "user",
                                    "content": (
                                        "Choose an action from this bounded simulation state and return only schema-valid JSON: "
                                        + prompt
                                    ),
                                },
                            ],
                        },
                    )
                    response.raise_for_status()
                    content = response.json()["message"]["content"]
                    action = VillagerAction.model_validate_json(content)
                    if action.agent_id != state.agent_id:
                        action.agent_id = state.agent_id
                    return action
        finally:
            self._lifecycle_lock.release()

    async def reflect(
        self,
        context: dict,
        active_laws: list[dict],
        pending_laws: list[dict] | None = None,
    ) -> ReflectionResult:
        async with self._lifecycle_lock:
            return await self._reflect(context, active_laws, pending_laws)

    async def _reflect(
        self,
        context: dict,
        active_laws: list[dict],
        pending_laws: list[dict] | None = None,
    ) -> ReflectionResult:
        async with self._semaphore:
            async with httpx.AsyncClient(timeout=config.OLLAMA_TIMEOUT_SECONDS) as client:
                response = await client.post(
                    f"{config.OLLAMA_URL}/api/chat",
                    json={
                        "model": self._active_model,
                        "stream": False,
                        "format": ReflectionResult.model_json_schema(),
                        "options": {"num_ctx": config.MAX_CONTEXT_TOKENS, "num_predict": 360},
                        "messages": [
                            {
                                "role": "system",
                                "content": (
                                    "Summarize up to three durable beliefs for each villager, "
                                    "suggest non-binding town rules, and vote yes or no on each "
                                    "pending law for each listed villager. Use only provided IDs "
                                    "and return schema-valid JSON."
                                ),
                            },
                            {
                                "role": "user",
                                "content": build_reflection_prompt(
                                    context,
                                    active_laws,
                                    pending_laws,
                                ),
                            },
                        ],
                    },
                )
                response.raise_for_status()
                content = response.json()["message"]["content"]
                return ReflectionResult.model_validate_json(content)

    async def run_nightly(
        self,
        context: dict,
        active_laws: list[dict],
        pending_laws: list[dict] | None = None,
    ):
        async with self._lifecycle_lock:
            try:
                await self._swap(config.NIGHT_MODEL)
                return await self._reflect(context, active_laws, pending_laws)
            finally:
                await self._swap(config.DAY_MODEL)

    async def swap(self, model: str):
        async with self._lifecycle_lock:
            await self._swap(model)

    async def _swap(self, model: str):
        async with self._semaphore:
            async with httpx.AsyncClient(timeout=config.OLLAMA_TIMEOUT_SECONDS) as client:
                unload = await client.post(
                    f"{config.OLLAMA_URL}/api/generate",
                    json={"model": self._active_model, "keep_alive": 0, "stream": False},
                )
                unload.raise_for_status()
                load = await client.post(
                    f"{config.OLLAMA_URL}/api/generate",
                    json={
                        "model": model,
                        "prompt": "",
                        "stream": False,
                        "keep_alive": "5m",
                        "options": {"num_ctx": config.MAX_CONTEXT_TOKENS},
                    },
                )
                load.raise_for_status()
                self._active_model = model


router = OllamaRouter()
