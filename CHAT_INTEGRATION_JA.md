# 「添付イベント → /revise_from_chat 呼び出し」の意味と、あなたがやること

## この文の意味

「添付イベント」とは、あなたのチャット画面でユーザーがファイルを添付したときに発生する通知（フック）のことです。  
そのイベントを受け取ったサーバー側で、添付内容を本APIの `/revise_from_chat` に渡せば、推敲処理が自動で走ります。

つまり、次の流れを作る、という意味です。

1. ユーザーがチャットUIで資料を添付
2. あなたのバックエンドが添付データを受け取る（イベント）
3. バックエンドが `/revise_from_chat` を呼ぶ
4. 返ってきた `final_text` / `history` をチャット画面に表示

※ `draft` は省略可能です。省略時は添付資料から下書きを自動生成します。

---

## あなたが最初に決めること（3点）

1. **どのチャット基盤か**（例: 自作Web、Slack、Teams など）
2. **添付をどの形で取得できるか**
   - テキスト抽出済み (`text_content`) か
   - ファイル本体（base64 or バイナリ）か
3. **どこで `/revise_from_chat` を呼ぶか**
   - チャット受信Webhook内
   - 非同期ジョブワーカー内

---

## 最短の実装手順

### 手順1: まずは手動でAPI確認

`RUN_JA.md` の `curl` 例で `/revise_from_chat` が動くことを確認。

### 手順2: チャット受信ハンドラに1本追加

チャット基盤の受信処理で、添付を見つけたら下記JSONをPOSTする。

```json
{
  "attachment": {
    "filename": "material.txt",
    "mime_type": "text/plain",
    "text_content": "添付から抽出した本文"
  },
  "max_iters": 5
}
```

### 手順3: 返却を画面に表示

- `final_text` を本文として表示
- `history` を「改善ログ」として折りたたみ表示

---

## バックエンドの最小サンプル（疑似コード）

```python
# webhook handler (pseudo)
def on_chat_message(event):
    draft = event.get("message_text")  # なくてもOK
    file = event.get("attachment")

    payload = {
        "attachment": {
            "filename": file["name"],
            "mime_type": file.get("mime", "text/plain"),
            "text_content": file.get("extracted_text"),
            "base64_content": file.get("base64"),
        },
        "max_iters": 5,
    }

    if draft:
        payload["draft"] = draft

    result = http_post("http://127.0.0.1:8000/revise_from_chat", json=payload)
    post_back_to_chat(text=result["final_text"], meta=result["history"])
```

---

## あなたが今すぐやること（チェックリスト）

- [ ] あなたのチャット基盤名を決める
- [ ] 添付データ形式（抽出済みテキスト or base64）を確認する
- [ ] 受信Webhookに `/revise_from_chat` 呼び出しを追加する
- [ ] 返却された `final_text` をチャットに返信する

この4つが終われば、添付連携は動きます。
