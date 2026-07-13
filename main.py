import logging
import os
import sys

import yaml

from src.db import Database, utc_now_iso
from src.github_client import GitHubClient
from src.notifier import SlackNotifier
from src.scorer import rank_repositories, score_repositories
from src.summarizer import Summarizer


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
)
logger = logging.getLogger("github-buzz-bot")


def load_config(path: str = "config.yaml") -> dict:
    with open(path, "r", encoding="utf-8") as file:
        return yaml.safe_load(file)


def clean_env_value(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        return ""

    placeholder_markers = ("your_", "実際", "ここに", "...")
    if any(marker in value for marker in placeholder_markers):
        logger.warning("%s looks like a placeholder. Ignoring it.", name)
        return ""

    try:
        value.encode("ascii")
    except UnicodeEncodeError:
        logger.warning("%s contains non-ASCII characters. Ignoring it.", name)
        return ""

    return value


def build_empty_notification(base_message: str, near_misses: list[dict]) -> str:
    if not near_misses:
        return base_message

    lines = [
        base_message,
        "",
        "参考: フィルタ前の上位候補",
    ]
    for index, repo in enumerate(near_misses, start=1):
        lines.extend(
            [
                f"{index}. {repo['repo_name']}",
                f"   ⭐ {repo['stars']:,}（+{repo['star_growth']:,} / 24h）",
                f"   🍴 {repo['forks']:,}（+{repo['fork_growth']:,} / 24h）",
                f"   Buzz Score: {repo['buzz_score']}",
                f"   URL: {repo['repo_url']}",
            ]
        )
    return "\n".join(lines)


def main() -> int:
    config = load_config()
    github_token = clean_env_value("GITHUB_TOKEN")
    slack_webhook_url = clean_env_value("SLACK_WEBHOOK_URL")
    openai_api_key = clean_env_value("OPENAI_API_KEY")

    db = Database(config["database"]["path"])
    db.init()

    fetched_at = utc_now_iso()
    github = GitHubClient(
        token=github_token,
        timeout_seconds=config["github"].get("request_timeout_seconds", 20),
    )

    logger.info("Searching GitHub repositories...")
    raw_repos = github.search_repositories(
        queries=config["github"]["queries"],
        per_page=config["github"].get("per_page", 20),
        max_pages=config["github"].get("max_pages_per_query", 1),
    )
    logger.info("Found %s unique repositories.", len(raw_repos))

    enriched_repos = github.enrich_repositories(
        raw_repos,
        max_repos_to_enrich=config["github"].get("max_repos_to_enrich", 40),
        readme_max_repos=config["github"].get("readme_max_repos", 15),
        recent_commits_days=config["github"].get("recent_commits_days", 7),
        max_readme_chars=config["openai"].get("max_readme_chars", 3500),
    )
    db.save_snapshots(enriched_repos, fetched_at)
    logger.info("Saved today's snapshots.")

    if not db.has_previous_snapshots(fetched_at):
        logger.info("No previous snapshots found. Baseline saved only.")
        db.close()
        return 0

    current_snapshots = db.latest_current_snapshots(fetched_at)
    scored = score_repositories(
        current_snapshots=current_snapshots,
        previous_lookup=lambda repo_name: db.latest_previous_snapshot(repo_name, fetched_at),
        scoring_config=config.get("scoring", {}),
    )
    ranked = rank_repositories(
        current_snapshots=current_snapshots,
        previous_lookup=lambda repo_name: db.latest_previous_snapshot(repo_name, fetched_at),
        db=db,
        filters_config=config.get("filters", {}),
        scoring_config=config.get("scoring", {}),
    )

    top_n = config["notifications"].get("top_n", 5)
    selected = ranked[:top_n]
    notifier = SlackNotifier(
        webhook_url=slack_webhook_url,
        timeout_seconds=config["github"].get("request_timeout_seconds", 20),
    )

    if not selected:
        logger.info("No repositories passed the growth filters today.")
        notifications_config = config.get("notifications", {})
        if notifications_config.get("notify_when_empty", True):
            near_misses = []
            if notifications_config.get("include_near_misses_when_empty", True):
                near_misses = scored[: notifications_config.get("near_misses_n", 5)]

            message = build_empty_notification(
                notifications_config.get(
                    "empty_message",
                    "本日のバズ候補はありませんでした。監視は正常に完了しました。",
                ),
                near_misses,
            )
            sent = notifier.send_text(message)
            if sent:
                logger.info("Slack notification sent for no buzz candidates.")
            else:
                logger.info("No-candidate notification was not sent to Slack.")
        db.close()
        return 0

    summarizer = Summarizer(
        api_key=openai_api_key,
        model=config["openai"].get("model", "gpt-4o-mini"),
    )
    for repo in selected:
        repo["ai_summary"] = summarizer.summarize(repo)

    sent = notifier.send(config["notifications"]["slack_title"], selected)
    if sent:
        db.save_notifications(selected)
        logger.info("Slack notification sent for %s repositories.", len(selected))
    else:
        logger.info("Notification was not sent to Slack. History was not updated.")

    db.close()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        logger.exception("Unexpected error")
        sys.exit(1)
