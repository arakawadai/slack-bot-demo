# app.py
import os, hmac, hashlib, time, json, re, base64
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse
from slack_sdk.web import WebClient
from dotenv import load_dotenv

# OpenAI SDK（新仕様）
from openai import OpenAI
import httpx

# Prefer .env over any pre-exported shell vars during debugging
load_dotenv(override=True)

SLACK_BOT_TOKEN = os.environ["SLACK_BOT_TOKEN"]
SLACK_SIGNING_SECRET = os.environ["SLACK_SIGNING_SECRET"]

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_ORG_ID = os.getenv("OPENAI_ORG_ID")       # org_xxx（プロジェクトキー使用時に推奨）
OPENAI_PROJECT = os.getenv("OPENAI_PROJECT")     # proj_xxx（同上）

app = FastAPI()
slack = WebClient(token=SLACK_BOT_TOKEN)

# OpenAI クライアント（キー未設定でも動くように None 許容）
oaiclient = None
if OPENAI_API_KEY:
    oaiclient = OpenAI(
        api_key=OPENAI_API_KEY,
        organization=OPENAI_ORG_ID if OPENAI_ORG_ID else None,
        project=OPENAI_PROJECT if OPENAI_PROJECT else None,
    )

SYSTEM_PROMPT = "You are a helpful Japanese assistant for Slack users."

@app.get("/")
def health():
    return {"ok": True}

@app.get("/debug/openai")
def debug_openai():
    key = os.getenv("OPENAI_API_KEY", "")
    info = {
        "env_has_key": bool(key),
        "len": len(key),
        "prefix": key[:8] if key else "",
        "suffix": key[-6:] if key else "",
    }
    if not key:
        return info
    try:
        client = OpenAI(api_key=key, organization=os.getenv("OPENAI_ORG_ID") or None, project=os.getenv("OPENAI_PROJECT") or None)
        _ = client.models.list()
        info["auth_ok"] = True
    except Exception as e:
        info["auth_ok"] = False
        info["error"] = str(e)
    return info

def verify_slack_request(req: Request, raw: bytes):
    ts = req.headers.get("X-Slack-Request-Timestamp")
    sig = req.headers.get("X-Slack-Signature")
    if not ts or not sig:
        raise HTTPException(400, "Missing Slack headers")
    # リプレイ対策：5分
    if abs(time.time() - int(ts)) > 60 * 5:
        raise HTTPException(400, "Stale request")
    basestring = f"v0:{ts}:{raw.decode('utf-8')}"
    my_sig = "v0=" + hmac.new(
        SLACK_SIGNING_SECRET.encode(),
        basestring.encode(),
        hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(my_sig, sig):
        raise HTTPException(403, "Bad signature")

def strip_bot_mention(text: str, bot_user_id: str | None) -> str:
    if not text:
        return ""
    if bot_user_id:
        text = re.sub(fr"<@{bot_user_id}>\s*", "", text).strip()
    return text

def _download_slack_private(url: str) -> bytes:
    """Download a Slack private file using the bot token."""
    headers = {"Authorization": f"Bearer {SLACK_BOT_TOKEN}"}
    with httpx.Client(timeout=20.0) as client:
        r = client.get(url, headers=headers)
        r.raise_for_status()
        return r.content

@app.post("/slack/events")
async def slack_events(request: Request):
    raw = await request.body()
    print("=== Slack Request Headers ===")
    print(dict(request.headers))
    print("=== Slack Request Body ===")
    print(raw.decode("utf-8"))

    # 1) URL検証は最優先（署名検証より前）
    try:
        payload = json.loads(raw.decode())
    except Exception:
        payload = {}

    if payload.get("type") == "url_verification":
        return JSONResponse({"challenge": payload.get("challenge")})

    # 2) 通常イベントは署名検証
    verify_slack_request(request, raw)

    if payload.get("type") != "event_callback":
        return JSONResponse({"ignored": True})

    event = payload.get("event", {})
    etype = event.get("type")
    channel = event.get("channel")

    # ボット自身の投稿は無視
    if event.get("bot_id") or event.get("subtype") == "bot_message":
        return JSONResponse({"ok": True})

    bot_user_id = (payload.get("authorizations") or [{}])[0].get("user_id")
    text = event.get("text", "")
    user_query = strip_bot_mention(text, bot_user_id)  # ← ここで初めて user_query を作る

    # 画像付きメッセージ（files 配列に image/* が含まれる）
    files = event.get("files") or []
    image_b64 = None
    image_mime = None
    image_found_error = None
    for f in files:
        mime = (f.get("mimetype") or "").lower()
        if mime.startswith("image/"):
            urlp = f.get("url_private_download") or f.get("url_private")
            if urlp:
                try:
                    data = _download_slack_private(urlp)
                    image_b64 = base64.b64encode(data).decode("ascii")
                    image_mime = mime or "image/png"
                except Exception as e:
                    image_found_error = str(e)
            break

    # まずは「こんにちは」に即応
    if (not image_b64) and (not user_query or "こんにちは" in user_query):
        slack.chat_postMessage(channel=channel, text="こんにちは :wave:")
        return JSONResponse({"ok": True})

    # OpenAI で応答（画像があればマルチモーダル）
    answer = "（OpenAI未設定のため、簡易応答です）"
    if oaiclient:
        try:
            if image_b64:
                prompt_text = user_query or "この画像の内容を説明してください。日本語で簡潔に答えてください。"
                data_url = f"data:{image_mime or 'image/png'};base64,{image_b64}"
                completion = oaiclient.chat.completions.create(
                    model="gpt-4o",
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": [
                            {"type": "text", "text": prompt_text},
                            {"type": "image_url", "image_url": {"url": data_url}},
                        ]},
                    ],
                    temperature=0.3,
                )
            else:
                completion = oaiclient.chat.completions.create(
                    model="gpt-4o",
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": user_query},
                    ],
                    temperature=0.3,
                )
            answer = completion.choices[0].message.content.strip()
        except Exception as e:
            # ダウンロードの失敗原因を補足
            if image_b64 is None and image_found_error:
                answer = f"画像の取得に失敗しました（{image_found_error}）。"
            else:
                answer = f"OpenAI呼び出しでエラー: {e}"

    slack.chat_postMessage(channel=channel, text=answer)
    return JSONResponse({"ok": True})
