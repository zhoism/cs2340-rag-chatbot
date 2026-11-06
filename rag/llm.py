from django.conf import settings

TIMEOUT_MS = 20_000


class GeminiLLM:
    """Wraps the Gemini API so the rest of the code never imports the provider SDK."""

    def __init__(self, api_key: str | None = None, models: list[str] | None = None):
        from google import genai
        from google.genai import types

        # SDK retries off: its own retry loop ignores our timeout and can hang for minutes.
        self.client = genai.Client(api_key=api_key or settings.GEMINI_API_KEY, http_options=types.HttpOptions(
            timeout=TIMEOUT_MS, retry_options=types.HttpRetryOptions(attempts=1)))
        # Free-tier models often return 503 "high demand" or time out; fall through to the next one.
        self.models = models or [settings.GEMINI_MODEL, settings.GEMINI_FALLBACK_MODEL]

    def generate(self, prompt: str) -> str:
        import httpx
        from google.genai import errors

        for i, model in enumerate(self.models):
            try:
                response = self.client.models.generate_content(model=model, contents=prompt)
                return (response.text or "").strip()
            except (errors.ServerError, httpx.TimeoutException):
                if i == len(self.models) - 1:
                    raise
