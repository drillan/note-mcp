---
name: refactor-scan
description: similarity-py で src/note_mcp 全体の重複コードを探し、直す価値のある重複を報告します。重複の調査やリファクタリングの候補を頼まれたときに使います。変更した範囲だけの見直しには使いません。
argument-hint: "[対象のパス]"
---

# 重複コードの調査

ソースコードは変更しません。`similarity-py` がなければ、`cargo install similarity-py` を案内して止まります。

1. 調べる。パスの指定がなければ `src/note_mcp` を対象にする

   ```bash
   similarity-py src/note_mcp --threshold 0.85 --min-lines 15
   ```

2. 出力の候補を、コードを読んで確かめる。似ているのは構文の形だけで、別の処理のことが多い。同じ知識が 2 か所にあり、片方だけ直すと不具合になる組み合わせを残す
3. `ai_working/duplication-analysis-<日付>.md`（git の管理外）に書く。残した候補ごとに、場所（`ファイル:行`）、類似度、重複している内容、直し方の案、対応するテストの有無を書く。除いた候補は件数と理由を書く

類似度と件数は、`similarity-py` の出力の値だけを使います。直すときは、憲法の Article 7（重複の禁止）と Article 8（リファクタリングの方針）に従い、先に計画の承認を得ます。
