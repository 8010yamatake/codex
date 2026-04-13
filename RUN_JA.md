# 実行する要領（最短）

以下の手順で、ローカルで「添付資料テキスト + 下書き文章」の自動推敲 API を実行できます。

## 1. 依存関係をインストール

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 2. サーバー起動

```bash
uvicorn app.main:app --reload --port 8000
```

起動後、ヘルスチェック:

```bash
curl http://127.0.0.1:8000/health
```

`{"ok":true}` が返ればOKです。

## 3. 推敲 API を実行

```bash
curl -X POST http://127.0.0.1:8000/revise \
  -H "Content-Type: application/json" \
  -d '{
    "source_material": "この資料では、導入目的、想定読者、期待成果を明確にすることが重要と述べる。",
    "draft": "この提案は  とても有効です。です。",
    "max_iters": 5
  }'
```

返却される `history` に、反復ごとの `score` / `issues` / `text` が入ります。

### 「ここに資料を添付すればいいの？」への答え

- **このリポジトリのAPIとしては**、チャット添付ではなく、`/revise_with_file` へファイルを multipart で送ります。
- まずは `txt` ファイル添付を推奨します（最小実装では UTF-8 テキスト読込）。

`draft` を省略すると、添付資料の冒頭から下書きを自動生成して推敲します（= 添付だけで動作）。

```bash
curl -X POST http://127.0.0.1:8000/revise_with_file \
  -F "file=@./sample_material.txt" \
  -F 'draft=この提案は  とても有効です。です。' \
  -F "max_iters=5"
```

**添付だけで実行する例（draftなし）**

```bash
curl -X POST http://127.0.0.1:8000/revise_with_file \
  -F "file=@./sample_material.txt" \
  -F "max_iters=5"
```

チャットUIに添付した資料をそのまま自動連携するには、別途そのUIのアップロード機能と本APIを接続する実装が必要です。

## 3.1 チャット添付と連携する（新規）

`/revise_from_chat` を使うと、チャットUI側の添付データを JSON で受け取って推敲できます。

### A) UI側でテキスト抽出済みの場合（推奨）

```bash
curl -X POST http://127.0.0.1:8000/revise_from_chat \
  -H "Content-Type: application/json" \
  -d '{
    "attachment": {
      "filename": "material.txt",
      "mime_type": "text/plain",
      "text_content": "添付資料の抽出テキスト"
    },
    "draft": "この提案は  とても有効です。です。",
    "max_iters": 5
  }'
```

### B) UI側が base64 でファイルを渡す場合

`attachment.base64_content` に本文を入れて送信します。

```bash
BASE64=$(base64 -w 0 sample_material.txt)

curl -X POST http://127.0.0.1:8000/revise_from_chat \
  -H "Content-Type: application/json" \
  -d "{\"attachment\":{\"filename\":\"sample_material.txt\",\"mime_type\":\"text/plain\",\"base64_content\":\"${BASE64}\"},\"draft\":\"この提案は  とても有効です。です。\",\"max_iters\":5}"
```

**チャット連携で添付だけ実行する例（draftなし）**

```bash
curl -X POST http://127.0.0.1:8000/revise_from_chat \
  -H "Content-Type: application/json" \
  -d '{
    "attachment": {
      "filename": "material.txt",
      "mime_type": "text/plain",
      "text_content": "添付資料の抽出テキスト"
    },
    "max_iters": 5
  }'
```

### 補足: 「添付イベント → /revise_from_chat 呼び出し」とは？

- ユーザーがチャットUIで資料を添付した瞬間（イベント）に、
- あなたのバックエンドがその添付を受け取り、
- このAPIの `/revise_from_chat` をPOSTで呼ぶ、という意味です。

実装手順をもう少し丁寧に書いたものは `CHAT_INTEGRATION_JA.md` を参照してください。

## 4. 添付ファイルを扱う場合

このサンプルは `source_material` に「抽出済みテキスト」を渡す構成です。実運用では次を追加してください。

- PDF抽出: `pypdf`
- DOCX抽出: `python-docx`
- スキャンPDF: OCR（Tesseractなど）

抽出テキストを `/revise` の `source_material` に渡せば同じ処理系で動きます。

## 5. LLMに差し替える場所

`app/main.py` の以下2関数を置き換えます。

- `llm_eval(material, text)`
- `llm_rewrite(material, text, issues)`

現状は「ローカルで必ず動く簡易実装」です。OpenAI等に接続する際は、JSON出力を固定し、停止条件は今のまま流用できます。
