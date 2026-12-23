# chatsite-quote-feed

`chatsite-feed` に載った紹介ポストへの **アフィリエイト / 宣伝の引用リポスト** を集め、1 つの JSON と閲覧ページに置きます。一般の人の引用は残しません。引用元ポストと引用ポストを並べて見られます。

**フィード**

https://raw.githubusercontent.com/zeichi126-dot/chatsite-quote-feed/main/data/chatsite-quote-feed.json

**画面**（GitHub Pages。`main` のルート）

https://zeichi126-dot.github.io/chatsite-quote-feed/

`index.html` が同じ場所の `data/chatsite-quote-feed.json` を読みます。ログイン情報、トークン、Cookie は置いていません。スクリプトは X を呼ばず、紹介されているサイトも開きません。引用元の一覧は chatsite-feed の JSON から読みます。

閲覧ページは引用ポストを **テキスト引用** と **画像引用** に分けます。判定は引用ポスト自身の本文に残っている `https://x.com/…/status/{引用id}/photo/N` または `/video/N` です。引用元ポスト側の画像・動画は数えません。動画と GIF は保存データ上どちらも `/video/` なので、画像引用に入れます。最初に開くタブはテキスト引用です。

## 何を残すか

引用ポストのうち、次のどれかに当たるものです。当たった理由は `signals` に入ります。

- `promo_hashtag`: `config.json` の宣伝ハッシュタグ
- `external_link`: 引用ポスト自身に、X 以外の外部 URL がある（引用している X の URL は数えない）
- `repeat_quoter`: 同じアカウントが chatsite-feed の投稿を 2 件以上引用している
- `promo_burst`: 同じ引用元へ 30 分以内に 2 アカウント以上、または 2 時間以内に 3 アカウント以上が引用している（ハッシュタグや記号だけの表示名は不要）
- `promo_profile`: プロフィール文またはプロフィール URL が宣伝の語句に当たる
- `promo_phrase`: `config.json` の宣伝フレーズが引用本文に含まれる
- `bot_handle_jp`: 自動生成っぽいハンドルで、日本語の引用をチャットサイト紹介ポストへ付けている

どれにも当たらない引用は `ordinary` として件数だけ残します。リポスト、自分の投稿への引用、日本語が無い引用も捨てます。

## フィードの中身

`data/chatsite-quote-feed.json`（UTF-8）。毎回ファイル全体を書き直します。取り込みが新しい順です。

- `generated_at`: 書き出した日時（日本時間 `+09:00`）
- `quoteCount` / `sourceCount` / `accountCount`
- `quotes`: 1 引用につき 1 つ
  - `id`, `url`, `handle`, `name`, `posted_at`, `ingested_at`
  - `impressions`, `likes`, `reposts`, `replies`, `quotes`, `bookmarks`
  - `text`, `hashtags`, `signals`, `gone`
  - `source`: 引用元の `id`, `url`, `handle`, `name`, `posted_at`, `impressions`, `quotes`, `text`, `sites`

## 読み取りをどう節約しているか

X の上限は他のツールと共用です。この収集の上限は **1 日 150 回**、1 回の実行は **15 回**、同時に出すのは **15 回** です。1 呼び出しの結果は **25 件** です。アカウントの「今日の残り」が **300 未満** の呼び出しは出しません。

引用数が 0 の引用元には X を呼びません。新しく現れた引用元と、引用数が増えた引用元を先に取り、残りは新しい順に埋めます。1 つの引用元につき、既定では 1 ページだけ取ります。

## 設定

条件は [`config.json`](config.json) です。

| キー | 初期値 | 意味 |
| --- | --- | --- |
| `source_feed_path` | `/workspace/chatsite-feed/data/chatsite-feed.json` | 引用元一覧のローカルファイル |
| `source_feed_url` | chatsite-feed の raw JSON | ローカルファイルが無いときの取得先 |
| `promo_hashtags` | 裏アカ女子 など | 宣伝ハッシュタグ |
| `promo_profile_keywords` | 裏垢 など | プロフィールの宣伝語句 |
| `promo_phrases` | マッチした など | 引用本文の宣伝フレーズ |
| `require_japanese` | `true` | 日本語が無い引用を除く |
| `exclude_self_quotes` | `true` | 引用元と同じ作者の引用を除く |
| `max_results` | `25` | 1 呼び出しの上限 |
| `max_pages_per_post` | `1` | 1 引用元あたりのページ数 |
| `budget.daily_calls` | `150` | この収集が 1 日に使う上限 |
| `budget.max_calls_per_round` | `15` | 同時に出す数 |
| `budget.max_calls_per_run` | `15` | 1 回の実行の上限 |
| `budget.account_reserve` | `300` | 「今日の残り」がこれを下回る呼び出しはしない |

次の語はコードに固定してあり、設定では外せません。

- 未成年: 炉、ロリ、制服、学校、高校、中学、小学、未成年、JK、JC、loli、underage、child、単独の `07`
- 盗撮: 逆さ、盗撮、upskirt、hidden cam

## ファイル

- `bin/plan.py`: 次に出す X の呼び出しを JSON で 1 行出す。X は呼ばない
- `bin/ingest.py`: 結果ファイルを取り込んでフィードを書き、次の計画を出す
- `bin/publish.sh`: フィードを書き直し、検証し、変わっていれば commit して push する
- `bin/validate.py`: フィードが仕様どおりか調べる
- `bin/muse.py`: JavaScript を動かさない読み手向けの出力
- `data/chatsite-quote-feed.json`: 公開するフィード
- `state/sources.json`: 引用元ごとの確認状況
- `index.html`, `app.js`, `styles.css`: 閲覧ページ

手順は [RUNBOOK.md](RUNBOOK.md) です。テストは `python3 -m unittest discover -s tests -v` です。
