import os
import time
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

load_dotenv()

MODEL_FALLBACK_CHAIN = [
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
]


def generate_with_retry(
    contents: str,
    system_instruction: str | None = None,
    response_schema=None,
    temperature: float = 0.0,
    max_retries: int = 4,
):
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not found in environment.")

    client = genai.Client(api_key=api_key)
    config_kwargs = {"temperature": temperature}
    if system_instruction:
        config_kwargs["system_instruction"] = system_instruction
    if response_schema is not None:
        config_kwargs["response_mime_type"] = "application/json"
        config_kwargs["response_schema"] = response_schema

    config = types.GenerateContentConfig(**config_kwargs)

    last_err = None
    for model_name in MODEL_FALLBACK_CHAIN:
        for attempt in range(max_retries):
            try:
                return client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=config,
                )
            except (errors.ServerError, errors.ClientError) as e:
                last_err = e
                code = getattr(e, "code", None)
                if code == 404:
                    break  # Skip unavailable model immediately
                if code in (429, 500, 502, 503, 504):
                    wait = min(15.0, (2 ** attempt) * 1.5)
                    print(f"      [Retry] {model_name} HTTP {code}, waiting {wait:.1f}s...", flush=True)
                    time.sleep(wait)
                else:
                    raise
    raise RuntimeError(f"All Gemini models failed after retries: {last_err}")