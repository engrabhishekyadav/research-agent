"""
llm.py - One place to get an LLM, using only FREE API tiers.

Every provider below speaks the OpenAI-compatible format, so we use
LangChain's ChatOpenAI with a different base_url for each.

If one provider hits a rate limit (429) or is down, the next one is tried.

Model names change often on free tiers. If you get a "model not found"
error, check the provider's model list and override it in your .env file,
e.g.  GEMINI_MODEL=...   GROQ_SMART_MODEL=...   GROQ_FAST_MODEL=...
"""
import os
from typing import Type

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

load_dotenv()

# (name, env var for key, base_url, smart model, fast model)
PROVIDERS = [
    (
        "gemini",
        "GEMINI_API_KEY",
        "https://generativelanguage.googleapis.com/v1beta/openai/",
        os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        os.getenv("GEMINI_FAST_MODEL", "gemini-3.1-flash-lite"),
    ),
    (
        "groq",
        "GROQ_API_KEY",
        "https://api.groq.com/openai/v1",
        os.getenv("GROQ_SMART_MODEL", "llama-3.3-70b-versatile"),
        os.getenv("GROQ_FAST_MODEL", "llama-3.1-8b-instant"),
    ),
    (
        "openrouter",
        "OPENROUTER_API_KEY",
        "https://openrouter.ai/api/v1",
        os.getenv("OPENROUTER_MODEL", "openrouter/free"),
        os.getenv("OPENROUTER_MODEL", "openrouter/free"),
    ),
]


def _build_models(role: str = "smart", temperature: float = 0.0) -> list[ChatOpenAI]:
    """Create one ChatOpenAI client per provider that has an API key set."""
    models = []
    for name, key_env, base_url, smart_model, fast_model in PROVIDERS:
        api_key = os.getenv(key_env)
        if not api_key:
            continue  # skip providers you have not set up
        models.append(
            ChatOpenAI(
                model=smart_model if role == "smart" else fast_model,
                api_key=api_key,
                base_url=base_url,
                temperature=temperature,
                max_retries=1,  # fail fast so the fallback kicks in quickly
                timeout=60,
            )
        )
    if not models:
        raise RuntimeError("No API keys found. Add at least one key to your .env file.")
    return models


def get_llm(role: str = "smart", temperature: float = 0.0):
    """
    Plain chat model with automatic fallback.
    role="smart" -> planning, reflection, final report
    role="fast"  -> cheap jobs like summarizing a web page
    """
    models = _build_models(role, temperature)
    return models[0].with_fallbacks(models[1:]) if len(models) > 1 else models[0]


def get_structured_llm(schema: Type[BaseModel], role: str = "smart", temperature: float = 0.0):
    """
    Model that returns a validated Pydantic object.
    Structured output is applied to EACH model before adding fallbacks,
    because with_structured_output() is not available on the fallback wrapper.
    """
    models = [m.with_structured_output(schema) for m in _build_models(role, temperature)]
    return models[0].with_fallbacks(models[1:]) if len(models) > 1 else models[0]


def get_tool_llm(tools: list, role: str = "smart", temperature: float = 0.0):
    """Model with tools bound (for tool-calling agents), also with fallbacks."""
    models = [m.bind_tools(tools) for m in _build_models(role, temperature)]
    return models[0].with_fallbacks(models[1:]) if len(models) > 1 else models[0]


if __name__ == "__main__":
    # Quick test: python llm.py
    from pydantic import Field

    class Plan(BaseModel):
        sub_questions: list[str] = Field(description="3 research sub-questions")

    print("1) Plain call:")
    print(get_llm().invoke("Say hello in one short sentence.").content)

    print("\n2) Structured call:")
    plan = get_structured_llm(Plan).invoke(
        "Break the topic 'Impact of GST on small businesses in India' into 3 sub-questions."
    )
    print(plan)