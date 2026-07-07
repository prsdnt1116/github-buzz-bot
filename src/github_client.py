import base64
import logging
from datetime import datetime, timedelta, timezone

import requests


logger = logging.getLogger(__name__)


class GitHubClient:
    def __init__(self, token: str, timeout_seconds: int = 20):
        self.timeout_seconds = timeout_seconds
        self.rate_limited = False
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "github-buzz-bot",
            }
        )
        if token:
            self.session.headers["Authorization"] = f"Bearer {token}"

    def search_repositories(self, queries: list[str], per_page: int, max_pages: int) -> list[dict]:
        repos_by_full_name: dict[str, dict] = {}
        for query in queries:
            for page in range(1, max_pages + 1):
                try:
                    response = self.session.get(
                        "https://api.github.com/search/repositories",
                        params={
                            "q": query,
                            "sort": "updated",
                            "order": "desc",
                            "per_page": per_page,
                            "page": page,
                        },
                        timeout=self.timeout_seconds,
                    )
                    response.raise_for_status()
                except requests.RequestException as exc:
                    logger.warning("GitHub search failed for query=%s page=%s: %s", query, page, exc)
                    continue

                for item in response.json().get("items", []):
                    repos_by_full_name[item["full_name"]] = item

        return list(repos_by_full_name.values())

    def enrich_repositories(
        self,
        repos: list[dict],
        max_repos_to_enrich: int,
        readme_max_repos: int,
        recent_commits_days: int,
        max_readme_chars: int,
    ) -> list[dict]:
        enriched = []
        for index, repo in enumerate(repos):
            full_name = repo["full_name"]
            include_details = index < max_repos_to_enrich and not self.rate_limited
            include_readme = include_details and index < readme_max_repos
            readme_excerpt, readme_url = ("", f"https://github.com/{full_name}#readme")

            if include_readme:
                readme_excerpt = self.fetch_readme_excerpt(full_name, max_readme_chars)

            enriched.append(
                {
                    "repo_name": full_name,
                    "repo_url": repo["html_url"],
                    "description": repo.get("description") or "",
                    "stars": repo.get("stargazers_count", 0),
                    "forks": repo.get("forks_count", 0),
                    "open_issues": repo.get("open_issues_count", 0),
                    "language": repo.get("language") or "Unknown",
                    "topics": repo.get("topics", []),
                    "contributors_count": self.fetch_contributors_count(full_name) if include_details else 0,
                    "commits_count_recent": self.fetch_recent_commits_count(full_name, recent_commits_days)
                    if include_details
                    else 0,
                    "created_at": repo.get("created_at"),
                    "updated_at": repo.get("updated_at"),
                    "readme_url": readme_url,
                    "readme_excerpt": readme_excerpt,
                }
            )
        return enriched

    def fetch_contributors_count(self, full_name: str) -> int:
        try:
            response = self.session.get(
                f"https://api.github.com/repos/{full_name}/contributors",
                params={"per_page": 1, "anon": "false"},
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            link = response.headers.get("Link", "")
            last_page = _last_page_from_link_header(link)
            return last_page or len(response.json())
        except requests.RequestException as exc:
            self._mark_rate_limited(exc)
            logger.warning("Could not fetch contributors for %s: %s", full_name, exc)
            return 0

    def fetch_recent_commits_count(self, full_name: str, days: int) -> int:
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
        try:
            response = self.session.get(
                f"https://api.github.com/repos/{full_name}/commits",
                params={"since": since, "per_page": 1},
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            link = response.headers.get("Link", "")
            last_page = _last_page_from_link_header(link)
            return last_page or len(response.json())
        except requests.RequestException as exc:
            self._mark_rate_limited(exc)
            logger.warning("Could not fetch recent commits for %s: %s", full_name, exc)
            return 0

    def fetch_readme_excerpt(self, full_name: str, max_chars: int) -> str:
        try:
            response = self.session.get(
                f"https://api.github.com/repos/{full_name}/readme",
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            data = response.json()
            content = data.get("content", "")
            encoding = data.get("encoding")
            if encoding != "base64" or not content:
                return ""
            decoded = base64.b64decode(content).decode("utf-8", errors="replace")
            return decoded[:max_chars].strip()
        except requests.RequestException as exc:
            self._mark_rate_limited(exc)
            logger.warning("Could not fetch README for %s: %s", full_name, exc)
            return ""

    def _mark_rate_limited(self, exc: requests.RequestException) -> None:
        response = getattr(exc, "response", None)
        if response is not None and response.status_code in {403, 429}:
            self.rate_limited = True
            logger.warning("GitHub rate limit detected. Skipping remaining detail API calls.")


def _last_page_from_link_header(link_header: str) -> int:
    if not link_header:
        return 0

    for part in link_header.split(","):
        if 'rel="last"' not in part:
            continue
        segments = part.split(";")
        url = segments[0].strip(" <>")
        marker = "page="
        if marker in url:
            try:
                return int(url.split(marker)[-1].split("&")[0])
            except ValueError:
                return 0
    return 0
