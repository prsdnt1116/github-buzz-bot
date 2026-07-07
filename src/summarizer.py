import logging

from openai import OpenAI


logger = logging.getLogger(__name__)


class Summarizer:
    def __init__(self, api_key: str, model: str):
        self.enabled = bool(api_key)
        self.model = model
        self.client = OpenAI(api_key=api_key) if api_key else None

    def summarize(self, repo: dict) -> str:
        if not self.enabled:
            return _fallback_summary(repo)

        prompt = f"""
以下のGitHubリポジトリを日本語で短く要約してください。
各項目は1〜2文にしてください。

リポジトリ: {repo["repo_name"]}
説明: {repo.get("description", "")}
言語: {repo.get("language", "Unknown")}
topics: {", ".join(repo.get("topics", []))}
stars: {repo.get("stars", 0)} (+{repo.get("star_growth", 0)} / 24h)
forks: {repo.get("forks", 0)} (+{repo.get("fork_growth", 0)} / 24h)
recent commits: {repo.get("commits_count_recent", 0)}
contributors: {repo.get("contributors_count", 0)}

README冒頭:
{repo.get("readme_excerpt", "")}

出力形式:
概要:
なぜ伸びてる？:
誰に役立つ？:
5分で試す価値:
""".strip()

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": "あなたは技術トレンドを短く分かりやすく説明するアナリストです。",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.3,
            )
            return response.choices[0].message.content.strip()
        except Exception as exc:
            logger.warning("OpenAI summary failed for %s: %s", repo["repo_name"], exc)
            return _fallback_summary(repo)


def _fallback_summary(repo: dict) -> str:
    description = repo.get("description") or "READMEとdescriptionから詳しい用途を確認してください。"
    topics = ", ".join(repo.get("topics", [])[:5]) or "topicsなし"
    return (
        f"概要:\n{description}\n\n"
        f"なぜ伸びてる？:\nstarsが24時間で+{repo.get('star_growth', 0)}増えています。"
        f"topicsは{topics}です。\n\n"
        "誰に役立つ？:\n関連分野の開発者や、新しいツールを早めに試したい人に役立つ可能性があります。\n\n"
        "5分で試す価値:\nREADMEを見てインストール手順が短ければ試す価値があります。"
    )
