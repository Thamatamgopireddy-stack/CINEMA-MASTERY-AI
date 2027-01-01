import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass

import requests


@dataclass(frozen=True)
class ResearchResult:
    title: str
    url: str
    snippet: str
    author: str | None = None
    organisation: str | None = None
    publisher: str | None = None


class ResearchProvider(ABC):
    @abstractmethod
    def search(self, query: str, limit: int = 10) -> list[ResearchResult]:
        raise NotImplementedError


class NoProvider(ResearchProvider):
    def search(self, query: str, limit: int = 10) -> list[ResearchResult]:
        raise RuntimeError(
            "No external research provider is configured. Add SEARCH_PROVIDER and "
            "SEARCH_API_KEY in .env, or use the manual Antigravity browser workflow."
        )


class ExternalSearchProvider(ResearchProvider):
    def __init__(self, provider: str, api_key: str, api_url: str) -> None:
        self.provider = provider
        self.api_key = api_key
        self.api_url = api_url

    def search(self, query: str, limit: int = 10) -> list[ResearchResult]:
        if not self.api_url.strip():
            raise RuntimeError(
                f"SEARCH_API_URL is required for configured provider '{self.provider}'."
            )
        try:
            response = requests.get(
                self.api_url,
                params={"q": query, "limit": limit},
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=(5, 20),
            )
            response.raise_for_status()
            payload = response.json()
        except requests.RequestException as error:
            raise RuntimeError(
                f"External search provider '{self.provider}' request failed: {error}"
            ) from error
        except ValueError as error:
            raise RuntimeError("Search provider returned invalid JSON.") from error

        results = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(results, list):
            raise RuntimeError(
                "Search provider response must be JSON with a 'results' list. "
                "Each result needs title, url and snippet."
            )
        parsed: list[ResearchResult] = []
        for item in results[:limit]:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title", "")).strip()
            url = str(item.get("url", "")).strip()
            snippet = str(item.get("snippet", "")).strip()
            if not (title and url.startswith(("https://", "http://")) and snippet):
                continue
            parsed.append(
                ResearchResult(
                    title=title,
                    url=url,
                    snippet=snippet,
                    author=item.get("author"),
                    organisation=item.get("organisation"),
                    publisher=item.get("publisher"),
                )
            )
        return parsed


def source_fingerprint(title: str, url: str) -> str:
    value = f"{title.strip().lower()}|{url.strip().lower()}".encode()
    return hashlib.sha256(value).hexdigest()
