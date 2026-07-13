# GitHub Buzz Bot

昨日まで目立っていなかったのに、今日急に伸び始めたGitHubリポジトリを探してSlackへ通知するMVPです。

## できること

- GitHub REST APIでAI、Web、Rust、Python、Developer Tools、自動化ツール系のリポジトリを検索
- stars、forks、open issues、language、topics、contributors、最近のcommits、README冒頭を取得
- SQLiteに毎日のスナップショットを保存
- 前回スナップショットとの差分から `buzz_score` を計算
- OpenAI APIで日本語の短い要約を作成
- Slack Incoming Webhookへ上位リポジトリだけ通知
- 候補がない日も、監視が正常に完了したことをSlackへ通知
- GitHub Actions scheduleで毎朝8時30分ごろ自動実行
- SQLite DBをActions artifactとして保存し、次回実行時に復元

## ファイル構成

```text
github-buzz-bot/
  README.md
  requirements.txt
  config.yaml
  main.py
  src/
    github_client.py
    db.py
    scorer.py
    summarizer.py
    notifier.py
  data/
    buzz.db
  .github/
    workflows/
      daily.yml
```

## セットアップ

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

環境変数を設定します。

```bash
export GITHUB_TOKEN="your_github_token"
export SLACK_WEBHOOK_URL="https://hooks.slack.com/services/..."
export OPENAI_API_KEY="your_openai_api_key"
```

Windows PowerShellの場合:

```powershell
$env:GITHUB_TOKEN="your_github_token"
$env:SLACK_WEBHOOK_URL="https://hooks.slack.com/services/..."
$env:OPENAI_API_KEY="your_openai_api_key"
```

## GitHub Tokenの作り方

1. GitHubのSettingsを開く
2. Developer settingsを開く
3. Personal access tokensを作成する
4. public repositoryだけを見るなら、細かい権限なしのfine-grained tokenでも動きます
5. private repositoryも対象にするなら、必要なRepository accessを追加してください

GitHub Actionsでは標準の `secrets.GITHUB_TOKEN` を使います。公開リポジトリ検索中心ならこれで十分です。

## Slack Webhookの設定

1. Slack APIのIncoming Webhooksを有効にする
2. 通知したいチャンネルを選ぶ
3. Webhook URLをコピーする
4. ローカルでは `SLACK_WEBHOOK_URL` に設定する
5. GitHub ActionsではRepository secretsに `SLACK_WEBHOOK_URL` として保存する

## OpenAI API Key

OpenAI APIキーを作成し、ローカルでは `OPENAI_API_KEY`、GitHub ActionsではRepository secretsに同じ名前で保存します。

APIキーが未設定でもBotは動きます。その場合はAI要約の代わりに簡易要約を通知します。

## ローカル実行

```bash
python main.py
```

初回実行では前回データがないので、SQLiteにベースラインを保存するだけです。2回目以降、前回との差分が条件を満たしたリポジトリだけSlackへ通知します。

Slack Webhookを設定していない場合、通知文はコンソールに表示されます。

## カスタマイズ

`config.yaml` を編集してください。

- `github.queries`: 検索クエリ
- `github.per_page`: 1ページあたりの検索件数
- `github.max_pages_per_query`: クエリごとの取得ページ数
- `github.max_repos_to_enrich`: contributors数やrecent commitsを追加取得する最大件数
- `github.readme_max_repos`: README冒頭を取得する最大件数
- `filters.min_star_growth`: 最低star増加数
- `filters.min_buzz_score`: 最低buzz score
- `filters.cooldown_days`: 同じリポジトリを再通知しない日数
- `notifications.top_n`: Slackに通知する件数
- `notifications.notify_when_empty`: 候補がない日の通知を有効にするか
- `notifications.empty_message`: 候補がない日に送るメッセージ
- `notifications.include_near_misses_when_empty`: 候補がない日にフィルタ前の上位候補を添えるか
- `notifications.near_misses_n`: フィルタ前の上位候補を何件表示するか
- `openai.model`: 要約に使うOpenAIモデル
- `database.path`: SQLite DBの保存先

GitHub Search APIはレート制限があります。最初は `per_page: 20`、`max_pages_per_query: 1` くらいで試すのがおすすめです。
ローカルで `GITHUB_TOKEN` なしに実行すると詳細取得で制限に当たりやすいので、まずはtokenを設定してください。制限を検知した場合、Botは落ちずに残りの詳細API呼び出しを控えます。

候補なし通知が何日も続く場合は、まず `filters.min_star_growth` と `filters.min_buzz_score` を下げてください。MVPでは検出感度を優先して、初期値を `min_star_growth: 1`、`min_buzz_score: 5` にしています。候補が多すぎる場合は、この2つを少しずつ上げて調整します。

## Buzz Scoreの考え方

`buzz_score` は以下を組み合わせています。

- star増加数
- star増加率
- fork増加数
- fork増加率
- 最近のcommit数
- contributor数
- issue増加数
- 作成日の新しさ

古くから有名な巨大リポジトリが毎日少し伸びるだけで上位を占めないように、star数がかなり大きいリポジトリには軽いペナルティを入れています。

## GitHub Actionsで毎朝実行

`.github/workflows/daily.yml` は毎日 23:30 UTC、つまり日本時間08:30ごろに実行されます。`workflow_dispatch` も有効なので、Actions画面から手動実行できます。

Repository secretsに以下を設定してください。

- `SLACK_WEBHOOK_URL`
- `OPENAI_API_KEY`

`GITHUB_TOKEN` はGitHub Actionsが自動で用意する `secrets.GITHUB_TOKEN` を使っています。

## SQLite DBの永続化

### MVP採用案: artifact保存

このMVPでは、実行後に `data/buzz.db` を `buzz-db` というartifactとして保存します。次回実行時には直近の同名artifactをダウンロードしてからBotを実行します。

メリット:

- リポジトリにDBをコミットしなくてよい
- 実装がシンプル
- MVPとして試しやすい

注意点:

- artifactには保存期限があります。この設定では30日です
- 長期の履歴を残したい場合は、別ストレージかDBコミット方式を検討してください

### 代替案: data/buzz.dbを自動コミット

長期保存したい場合は、Actionsの最後で `data/buzz.db` をコミットしてpushする方式も使えます。

必要な変更:

```yaml
permissions:
  contents: write
```

最後に以下のようなstepを追加します。

```yaml
- name: Commit updated DB
  run: |
    git config user.name "github-actions[bot]"
    git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
    git add data/buzz.db
    git commit -m "Update buzz database" || echo "No DB changes"
    git push
```

この方式は履歴が残る一方で、DBファイルがリポジトリに増えていきます。最初はartifact方式で十分です。

## Slack通知例

```text
🔥 今日急に伸びたGitHubリポジトリ

1. owner/repo-name
   ⭐ 1,240（+860 / 24h）
   🍴 210（+95 / 24h）
   言語: Python
   topics: ai, browser-automation
   Buzz Score: 92

概要:
AIエージェント向けのブラウザ自動操作ツール。

なぜ伸びてる？:
最近のAIエージェント需要と相性がよく、開発者が試しやすい。

URL: https://github.com/owner/repo-name
README: https://github.com/owner/repo-name#readme
```

## 次に改善すべき点

- GitHub TrendingやHacker Newsなど、GitHub Search以外の発見元を追加する
- contributor数とcommit数の取得をGraphQL APIに寄せてAPI回数を減らす
- README全文ではなく見出し単位で要約対象を整える
- スコア計算を実データで調整する
- Slack Block Kitで見た目を整える
- SQLiteを外部DBやS3などに移して長期保存する
