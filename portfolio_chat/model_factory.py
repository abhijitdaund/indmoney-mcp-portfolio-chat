from typing import Any

from langchain.chat_models import init_chat_model

from .config import load_model_settings


def create_chat_model() -> Any:
  settings = load_model_settings()
  model_options: dict[str, Any] = {
      "model": settings.model,
      "model_provider": settings.provider,
  }
  if settings.temperature is not None:
    model_options["temperature"] = settings.temperature
  if settings.api_key:
    model_options["api_key"] = settings.api_key

  try:
    print(
        f"Initializing chat model {settings.model!r} from provider "
        f"{settings.provider!r}... with temperature {settings.temperature}",
        flush=True,
    )
    return init_chat_model(**model_options)
  except ImportError as exc:
    raise RuntimeError(
        f"LangChain integration for model provider {settings.provider!r} is "
        "not installed. Add the provider's LangChain integration package."
    ) from exc
