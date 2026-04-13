# 添付資料をもとに自動で文章を精査・推敲し続けるプログラムの作り方

この仕組みは、次の 4 ステップで作るのが実装しやすいです。

1. **資料を受け取る**（PDF/TXT/DOCX など）
2. **資料の内容を抽出する**（テキスト化）
3. **文章を評価する**（改善点を箇条書きで出す）
4. **推敲ループを回す**（改善が小さくなるまで繰り返す）

---

## 1) 全体アーキテクチャ

- フロントエンド: ファイル添付 + 実行ボタン
- バックエンド API:
  - `/upload`: 添付資料を保存
  - `/revise`: 推敲ジョブを開始
  - `/revise_with_file`: 添付ファイル付きで推敲開始（multipart）
  - `/revise_from_chat`: チャットUI添付と連携して推敲開始（JSON）
  - `/status/{job_id}`: 進捗と途中結果を返す
- ワーカー:
  - 添付資料をテキスト化
  - LLM で評価→改善→再評価を繰り返す
  - 各反復のログを保存

---

## 2) 推敲ループの設計（要点）

毎回同じ順序で実行すると品質が安定します。

1. **評価**: 誤字脱字、論理の飛躍、冗長表現、語調不一致、根拠不足を検出
2. **改善案作成**: どこをどう直すかを項目化
3. **改稿**: 改善案を反映して本文を更新
4. **停止判定**: スコア改善がしきい値未満なら終了

### 停止条件の例

- 最大反復回数: 5〜8 回
- 直近 2 回の品質スコア差が 1 点未満
- 重大な指摘（致命的な誤り）が 0 件

---

## 3) 最小実装（Python / FastAPI 例）

以下は「仕組みの骨格」です。まずは単一テキスト入力で動かし、その後に PDF や DOCX を追加してください。

```python
from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI()

class ReviseRequest(BaseModel):
    source_material: str   # 添付資料から抽出したテキスト
    draft: str             # 推敲対象の文章
    max_iters: int = 5


def llm_eval(material: str, text: str) -> dict:
    # LLM に「改善点・スコア・根拠」を JSON で返させる
    # 例: {"score": 73, "issues": [...], "must_fix_count": 2}
    ...


def llm_rewrite(material: str, text: str, issues: list) -> str:
    # issues を反映して改稿本文を返す
    ...


@app.post("/revise")
def revise(req: ReviseRequest):
    current = req.draft
    history = []

    prev_score = -1
    for i in range(req.max_iters):
        report = llm_eval(req.source_material, current)
        score = report["score"]
        issues = report["issues"]

        history.append({
            "iter": i + 1,
            "score": score,
            "issues": issues,
            "text": current,
        })

        # 停止判定
        if prev_score >= 0 and (score - prev_score) < 1 and report.get("must_fix_count", 0) == 0:
            break

        revised = llm_rewrite(req.source_material, current, issues)
        if revised.strip() == current.strip():
            break

        prev_score = score
        current = revised

    return {
        "final_text": current,
        "history": history,
    }
```

---

## 4) 添付資料対応の実装ポイント

- PDF: `pypdf` などでテキスト抽出
- DOCX: `python-docx` で段落抽出
- 画像/PDF スキャン: OCR（Tesseract など）

抽出後は、以下を行います。

- 不要な改行やヘッダー・フッター除去
- 章立てを保ったままチャンク分割
- チャンクごとに埋め込み（必要なら RAG）

---

## 5) 品質を上げるプロンプト設計

### 評価プロンプト（例）

- 入力: 添付資料要約 + 本文
- 出力: JSON（`score`, `issues`, `must_fix_count`, `reason`）
- 観点:
  - 正確性（資料と矛盾していないか）
  - 明瞭性（読みやすさ、曖昧語の少なさ）
  - 簡潔性（冗長な言い回し）
  - 一貫性（用語統一、語尾統一）

### 改稿プロンプト（例）

- 制約:
  - 元の主張を変えない
  - 事実は添付資料からのみ補強
  - 修正箇所を明示（差分コメント）

---

## 6) 実運用で重要なこと

- **ログ保存**: 各反復のスコア・指摘・改稿文を保存
- **再現性**: モデル・温度・プロンプトバージョンを記録
- **コスト制御**: 長文は先に要約してから推敲
- **安全性**: 機密資料は暗号化保存、アクセス制御

---

## 7) 最短で作る手順（おすすめ）

1. 単一テキスト入力で推敲ループを実装
2. PDF 添付を追加
3. 反復履歴 UI（改善点とスコア推移）を追加
4. 停止条件を調整して品質とコストを最適化

これで「添付して実行」→「自動精査」→「継続推敲」の基本機能が作れます。
