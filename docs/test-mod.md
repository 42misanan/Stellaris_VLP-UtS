# ローカルテスト版ZIP

## Actionsから作る

1. このワークフローがリポジトリの既定ブランチにあることを確認します。
2. GitHubの **Actions → Build local Test Mod ZIP → Run workflow** で、検証対象のブランチを選びます。
3. 完了した実行の **Artifacts → VLP-UtS-test.zip** をダウンロードし、ZIP内の **INSTALL.txt** に従います。追加のZIP展開は不要です。Artifactは1日で期限切れになります。

ボタンが出ない場合は [GitHubの手動実行条件](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow) を確認してください。Artifactは[リポジトリを読めるGitHubのログインユーザー](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/download-workflow-artifacts)が取得できます。公開MODの配布場所ではありません。

対象公開リポジトリのみ、[無料対象の標準GitHubホストrunner](https://docs.github.com/en/billing/concepts/product-billing/github-actions)で手動実行します。非公開ならジョブはスキップします。定期実行・有料runner・キャッシュ・外部サービス・ReleaseおよびWorkshopへのアップロードはありません。書き込み権限、PATや課金の設定は不要です。

## PCで同じZIPを作る（Git＋Python 3.9以降）

ワークフローファイルを含むチェックアウトで、次のコマンドを実行します。Windowsでは `python3` の代わりに `py -3` も使えます。

```sh
python3 tools/build_test_mod.py --ref HEAD --output dist/VLP-UtS-test.zip
python3 -m unittest discover -s tests -p test_build_test_mod.py
```

`--ref` はローカルGitのコミットまたはブランチを指定します。コミットされていない修正・未追跡ファイル・ローカル設定は含みません。ZIPは標準ライブラリだけで作成し、同一の入力・実行環境では同じバイト列になります。

## 何が入るか

- ZIPの直下に `VLP-UtS-Test-Local.mod`、`VLP-UtS-Test-Local/`、`INSTALL.txt`。
- 外側のランチャー用 `.mod` と内側の `descriptor.mod` から、WorkshopのIDを取り除きます。既存Workshop版とは別フォルダー・別表示名です。テスト専用プレイセットを作り、Workshop版とは同時に有効化しないでください。
- コミット済みのゲーム用テキストとクレジットだけを読みます。DDSとサムネイルはスクリプトの生成した代替画像のみ。元画像、設定、認証情報、作業用ツールやCIファイルはZIPに入りません。
- `supported_version` は対象コミットの表記を継承します。このZIPの存在は新バージョンでの動作保証ではありません。ランチャー警告、イベント発火、セーブ・再起動、表示は実機で確認してください。
