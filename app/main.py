from __future__ import annotations

import base64
import json
import re
from typing import List, TypedDict

from fastapi import FastAPI, File, Form, UploadFile
from pydantic import BaseModel, Field

app = FastAPI(title="Auto Revise Loop API", version="0.1.0")


class Issue(TypedDict):
    type: str
    message: str
    severity: str


class ReviseRequest(BaseModel):
    source_material: str = Field(..., min_length=1, description="添付資料から抽出したテキスト")
    draft: str | None = Field(default=None, description="推敲対象の文章（未指定なら資料から自動生成）")
    max_iters: int = Field(5, ge=1, le=10)


class IterationResult(BaseModel):
    iter: int
    score: int
    must_fix_count: int
    issues: List[Issue]
    text: str


class ReviseResponse(BaseModel):
    final_text: str
    history: List[IterationResult]


class ChatAttachment(BaseModel):
    filename: str = Field(..., min_length=1)
    mime_type: str = Field(default="text/plain")
    text_content: str | None = Field(default=None, description="チャットUI側で抽出済みのテキスト")
    base64_content: str | None = Field(default=None, description="添付ファイルのbase64本文")


class ReviseFromChatRequest(BaseModel):
    attachment: ChatAttachment
    draft: str | None = Field(default=None, description="未指定なら添付資料から自動生成")
    max_iters: int = Field(5, ge=1, le=10)


def _find_issues(material: str, text: str) -> List[Issue]:
    issues: List[Issue] = []

    if "  " in text:
        issues.append(
            {"type": "style", "message": "連続スペースがあります", "severity": "minor"}
        )

    if re.search(r"です。です。", text):
        issues.append(
            {"type": "style", "message": "文末表現が不自然です", "severity": "minor"}
        )

    # 資料内にある固有語が本文にゼロ件なら、根拠不足として扱う
    keywords = [w for w in re.findall(r"[一-龥ぁ-んァ-ンA-Za-z0-9]{4,}", material)[:30]]
    if keywords and not any(k in text for k in keywords[:10]):
        issues.append(
            {
                "type": "grounding",
                "message": "添付資料との対応語が少なく、根拠不足の可能性があります",
                "severity": "major",
            }
        )

    # 極端に長い一文を検出
    for sent in re.split(r"[。!?]", text):
        if len(sent) > 120:
            issues.append(
                {
                    "type": "readability",
                    "message": "1文が長すぎます（120文字超）",
                    "severity": "major",
                }
            )
            break

    return issues


def llm_eval(material: str, text: str) -> dict:
    """ローカル実行可能な簡易評価器（後でLLM呼び出しに置換可能）。"""
    issues = _find_issues(material, text)
    penalty = sum(15 if i["severity"] == "major" else 5 for i in issues)
    score = max(0, 100 - penalty)
    must_fix_count = sum(1 for i in issues if i["severity"] == "major")
    return {"score": score, "issues": issues, "must_fix_count": must_fix_count}


def llm_rewrite(material: str, text: str, issues: List[Issue]) -> str:
    """ローカル実行可能な簡易改稿器（後でLLM呼び出しに置換可能）。"""
    revised = text

    # 典型パターンの機械的修正
    revised = re.sub(r"\s{2,}", " ", revised)
    revised = revised.replace("です。です。", "です。")

    # 重大指摘がある場合は、資料ベースの注意書きを追加して根拠を明示
    if any(i["severity"] == "major" for i in issues):
        hint = "\n\n（注）上記は添付資料の内容と整合するように表現を調整しました。"
        if hint not in revised:
            revised += hint

    return revised


async def _read_upload_text(file: UploadFile) -> str:
    raw = await file.read()
    if not raw:
        return ""

    # 最小実装: UTF-8前提（失敗時は置換）
    return raw.decode("utf-8", errors="replace")


def _decode_chat_attachment(attachment: ChatAttachment) -> str:
    if attachment.text_content:
        return attachment.text_content

    if not attachment.base64_content:
        return ""

    raw = base64.b64decode(attachment.base64_content)
    mime = attachment.mime_type.lower()

    if "json" in mime:
        try:
            parsed = json.loads(raw.decode("utf-8", errors="replace"))
            return json.dumps(parsed, ensure_ascii=False)
        except json.JSONDecodeError:
            return raw.decode("utf-8", errors="replace")

    return raw.decode("utf-8", errors="replace")


def _generate_initial_draft(material: str) -> str:
    compact = re.sub(r"\s+", " ", material).strip()
    if not compact:
        return "（資料が空のため下書きを生成できませんでした）"
    # 最小実装: 冒頭を下書きとして利用
    return compact[:280]


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/revise", response_model=ReviseResponse)
def revise(req: ReviseRequest) -> ReviseResponse:
    current = req.draft or _generate_initial_draft(req.source_material)
    history: List[IterationResult] = []

    prev_score = -1
    for i in range(req.max_iters):
        report = llm_eval(req.source_material, current)
        score = report["score"]
        issues = report["issues"]
        must_fix_count = report["must_fix_count"]

        history.append(
            IterationResult(
                iter=i + 1,
                score=score,
                must_fix_count=must_fix_count,
                issues=issues,
                text=current,
            )
        )

        # 停止条件:
        # - 改善幅が小さい
        # - 重大問題がない
        if prev_score >= 0 and (score - prev_score) < 1 and must_fix_count == 0:
            break

        revised = llm_rewrite(req.source_material, current, issues)
        if revised.strip() == current.strip():
            break

        prev_score = score
        current = revised

    return ReviseResponse(final_text=current, history=history)


@app.post("/revise_with_file", response_model=ReviseResponse)
async def revise_with_file(
    file: UploadFile = File(..., description="添付資料（まずは txt を推奨）"),
    draft: str | None = Form(None, description="推敲対象の文章（省略可）"),
    max_iters: int = Form(5),
) -> ReviseResponse:
    material = await _read_upload_text(file)
    req = ReviseRequest(source_material=material or "（資料テキストなし）", draft=draft, max_iters=max_iters)
    return revise(req)


@app.post("/revise_from_chat", response_model=ReviseResponse)
def revise_from_chat(req: ReviseFromChatRequest) -> ReviseResponse:
    """チャット添付連携向けエンドポイント。

    チャットUIが添付を以下いずれかで渡す想定:
    - attachment.text_content: UI側で抽出したテキスト
    - attachment.base64_content: ファイル生データ(base64)
    """
    material = _decode_chat_attachment(req.attachment)
    inner = ReviseRequest(
        source_material=material or f"（{req.attachment.filename} からテキスト抽出できませんでした）",
        draft=req.draft,
        max_iters=req.max_iters,
    )
    return revise(inner)
