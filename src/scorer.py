import math
from datetime import datetime, timezone


def calculate_growth(current: dict, previous: dict) -> dict:
    star_growth = current["stars"] - previous["stars"]
    fork_growth = current["forks"] - previous["forks"]
    issue_growth = current["open_issues"] - previous["open_issues"]

    return {
        **current,
        "previous_stars": previous["stars"],
        "previous_forks": previous["forks"],
        "star_growth": star_growth,
        "fork_growth": fork_growth,
        "issue_growth": issue_growth,
        "star_growth_rate": star_growth / max(previous["stars"], 1),
        "fork_growth_rate": fork_growth / max(previous["forks"], 1),
    }


def calculate_buzz_score(repo: dict, scoring_config: dict) -> float:
    star_growth = max(repo["star_growth"], 0)
    fork_growth = max(repo["fork_growth"], 0)
    issue_growth = max(repo["issue_growth"], 0)
    commits_recent = max(repo.get("commits_count_recent", 0), 0)
    contributors = max(repo.get("contributors_count", 0), 0)

    score = 0.0
    score += min(star_growth, 1000) * 0.11
    score += min(repo["star_growth_rate"], 5.0) * 22
    score += min(fork_growth, 300) * 0.13
    score += min(repo["fork_growth_rate"], 5.0) * 10
    score += min(commits_recent, 200) * 0.08
    score += min(contributors, 80) * 0.15
    score += min(issue_growth, 80) * 0.1

    age_days = _repo_age_days(repo.get("created_at"))
    if age_days <= scoring_config.get("new_repo_boost_days", 90):
        score *= 1.35
    elif age_days <= scoring_config.get("young_repo_boost_days", 365):
        score *= 1.15

    # Huge repositories can grow every day just because they are already famous.
    # This penalty lets newly discovered projects win when their growth is sharp.
    if repo["stars"] >= scoring_config.get("giant_repo_star_threshold", 20000):
        score *= 0.65

    return round(score, 2)


def rank_repositories(
    current_snapshots: list[dict],
    previous_lookup,
    db,
    filters_config: dict,
    scoring_config: dict,
) -> list[dict]:
    scored = score_repositories(
        current_snapshots=current_snapshots,
        previous_lookup=previous_lookup,
        scoring_config=scoring_config,
    )

    ranked = []
    for repo in scored:
        if repo["star_growth"] < filters_config.get("min_star_growth", 0):
            continue
        if repo["buzz_score"] < filters_config.get("min_buzz_score", 0):
            continue
        if db.was_notified_recently(repo["repo_name"], filters_config.get("cooldown_days", 7)):
            continue

        ranked.append(repo)

    return sorted(ranked, key=lambda item: item["buzz_score"], reverse=True)


def score_repositories(
    current_snapshots: list[dict],
    previous_lookup,
    scoring_config: dict,
) -> list[dict]:
    scored = []
    for current in current_snapshots:
        previous = previous_lookup(current["repo_name"])
        if not previous:
            continue

        repo = calculate_growth(current, previous)
        repo["buzz_score"] = calculate_buzz_score(repo, scoring_config)
        scored.append(repo)

    return sorted(scored, key=lambda item: item["buzz_score"], reverse=True)


def _repo_age_days(created_at: str | None) -> int:
    if not created_at:
        return 9999
    created = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    return max((datetime.now(timezone.utc) - created).days, 0)
