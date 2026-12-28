import math
import os
import time

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx


MAX_ATTEMPTS = 3

MAX_RETRY_DELAY = 60

RETRYABLE_STATUS = {
    429,
    500,
    502,
    503,
    504
}


def retry_after_seconds(value):

    if not value:

        return None

    try:

        seconds = float(value)

        if math.isfinite(seconds) and seconds >= 0:

            return seconds

    except (ValueError, TypeError):

        pass

    try:

        target = parsedate_to_datetime(value)

        if target.tzinfo is None:

            target = target.replace(
                tzinfo=timezone.utc
            )

        return max(

            0.0,

            (
                target
                - datetime.now(timezone.utc)
            ).total_seconds()
        )

    except (
        TypeError,
        ValueError,
        OverflowError,
        AttributeError
    ):

        return None


class LLM:

    def __init__(self):

        self.base = os.getenv(
            "AGENTOS_LLM_BASE_URL",
            ""
        ).rstrip("/")

        self.key = os.getenv(
            "AGENTOS_LLM_API_KEY",
            ""
        )

        self.model = os.getenv(
            "AGENTOS_LLM_MODEL",
            ""
        )

        self.enabled = bool(

            self.base

            and self.key

            and self.model
        )

    def complete(self, system, prompt):

        if not self.enabled:

            raise RuntimeError(
                "LLM not configured."
            )

        for attempt in range(MAX_ATTEMPTS):

            try:

                response = httpx.post(

                    self.base + "/chat/completions",

                    headers={

                        "Authorization": (
                            "Bearer " + self.key
                        ),

                        "Content-Type": "application/json"
                    },

                    json={

                        "model": self.model,

                        "messages": [

                            {
                                "role": "system",
                                "content": system
                            },

                            {
                                "role": "user",
                                "content": prompt
                            }
                        ]
                    },

                    timeout=120
                )

                status = response.status_code

                if (

                    status in RETRYABLE_STATUS

                    and attempt < MAX_ATTEMPTS - 1

                ):

                    base_delay = (
                        20 if status == 429 else 10
                    )

                    delay = (
                        base_delay * (2 ** attempt)
                    )

                    advised = retry_after_seconds(

                        response.headers.get(
                            "Retry-After"
                        )
                    )

                    if advised is not None:

                        delay = max(
                            delay,
                            advised
                        )

                    if delay > MAX_RETRY_DELAY:

                        raise RuntimeError(

                            f"Gemini API error: HTTP {status}. "

                            "Provider retry delay exceeds "

                            "the bounded retry window."
                        )

                    time.sleep(delay)

                    continue

                if status != 200:

                    raise RuntimeError(

                        f"Gemini API error: "

                        f"HTTP {status}"
                    )

                data = response.json()

                content = (
                    data["choices"][0]["message"]["content"]
                )

                if (

                    not isinstance(content, str)

                    or not content.strip()

                ):

                    raise RuntimeError(
                        "Gemini returned an empty response."
                    )

                return content

            except httpx.TimeoutException:

                if attempt < MAX_ATTEMPTS - 1:

                    time.sleep(
                        10 * (2 ** attempt)
                    )

                    continue

                raise RuntimeError(
                    "Gemini API request timed out."
                )

            except httpx.RequestError:

                raise RuntimeError(
                    "Unable to connect to Gemini API."
                )

            except (
                KeyError,
                IndexError,
                TypeError,
                ValueError
            ):

                raise RuntimeError(
                    "Unexpected response from Gemini API."
                )

        raise RuntimeError(
            "Gemini API attempts exhausted."
        )