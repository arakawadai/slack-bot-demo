# Slack Bot Demo (FastAPI)

FastAPI で動く Slack Bot の最小構成サンプルです。Events API と Slash Command をサポートします。

## ファイル構成

- `app.py`: FastAPI 本体（Events/Commands のエンドポイント含む）
- `requirements.txt`: 必要ライブラリ
- `.env`: APIキーや Slack シークレットを格納（Git管理対象外推奨）
- `README.md`: 手順メモ

## 事前準備

- Python 3.10+ を推奨
- 仮想環境の作成（任意）
  - `python -m venv .venv`
  - macOS/Linux: `source .venv/bin/activate`
  - Windows: `.venv\\Scripts\\activate`
- ライブラリのインストール
  - `pip install -r requirements.txt`

## 環境変数の設定

`.env` に以下を設定してください。

- `SLACK_SIGNING_SECRET`: Slack App の Signing Secret
- `SLACK_BOT_TOKEN`: Bot Token（例: `xoxb-...`）
- `PORT`: 起動ポート（デフォルト: 8000）

## アプリの起動

- `uvicorn app:app --host 0.0.0.0 --port 8000 --reload`
  - ポートは `.env` の `PORT` で上書き可能
- ヘルスチェック: `GET /healthz`（`{"status":"ok"}` を返します）

## Slack アプリ設定手順（概要）

1. Slack App を作成（https://api.slack.com/apps）
2. OAuth & Permissions
   - Bot Token Scopes に `chat:write` を追加
   - アプリをワークスペースにインストールし、`SLACK_BOT_TOKEN` を取得
3. Basic Information から `Signing Secret` を取得し、`.env` の `SLACK_SIGNING_SECRET` に設定
4. Event Subscriptions を有効化
   - Request URL: `https://<公開URL>/slack/events`
   - URL Verification が成功することを確認
   - Subscribe to bot events に `app_mention` を追加（任意）
5. Slash Commands（任意）
   - 例: コマンド名 `/ping`
   - Request URL: `https://<公開URL>/slack/commands`

ローカル開発時は ngrok などで公開 URL を作り、Slack へ設定してください。

## エンドポイント仕様

- `POST /slack/events`
  - Slack Events API（JSON）用
  - URL Verification に対応（`{"challenge": ...}` を返します）
  - `app_mention` を受け取ると（トークンがあれば）返信します
- `POST /slack/commands`
  - Slash Command（`application/x-www-form-urlencoded`）用
  - 受信内容を簡易エコー（ephemeral）で返します

どちらのエンドポイントも Slack 署名検証（`X-Slack-Signature`）を行います。

## メモ

- 本サンプルは最小限の実装です。リトライや時間のかかる処理はキュー化（非同期処理）をご検討ください。
- `.env` は漏洩しないよう十分注意してください（`.gitignore` に追加推奨）。
- 本番運用では 5 分超のリプレイ攻撃対策や例外処理の強化を行ってください。
