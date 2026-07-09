import logging

import requests


logger = logging.getLogger(__name__)


class SlackNotifier:
    def __init__(self, webhook_url: str, timeout_seconds: int = 20):
        self.webhook_url = webhook_url
        self.timeout_seconds = timeout_seconds

    def send(self, title: str, repos: list[dict]) -> bool:
        return self.send_text(format_message(title, repos))

    def send_text(self, message: str) -> bool:
        if not self.webhook_url:
            logger.info("SLACK_WEBHOOK_URL is not set. Printing notification instead.")
            print(message)
            return False

        try:
            response = requests.post(
                self.webhook_url,
                json={"text": message},
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            return True
        except requests.RequestException as exc:
            logger.warning("Slack notification failed: %s", exc)
            return False


def format_message(title: str, repos: list[dict]) -> str:
    lines = [title, ""]
    for index, repo in enumerate(repos, start=1):
        topics = ", ".join(repo.get("topics", [])[:8]) or "なし"
        lines.extend(
            [
                f"{index}. {repo['repo_name']}",
                f"   ⭐ {repo['stars']:,}（+{repo['star_growth']:,} / 24h）",
                f"   🍴 {repo['forks']:,}（+{repo['fork_growth']:,} / 24h）",
                f"   言語: {repo.get('language', 'Unknown')}",
                f"   topics: {topics}",
                f"   Buzz Score: {repo['buzz_score']}",
                "",
                "概要:",
                repo.get("ai_summary", "要約なし"),
                "",
                f"URL: {repo['repo_url']}",
                f"README: {repo.get('readme_url') or repo['repo_url'] + '#readme'}",
                "",
            ]
        )
    return "\n".join(lines).strip()
