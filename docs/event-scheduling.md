# イベントの発火方法（MTTH 不使用）

[#5](https://github.com/42misanan/Stellaris_VLP-UtS/issues/5) の移行は [0x1e](https://github.com/42misanan/Stellaris_VLP-UtS/commit/7bf7f8ac814bbd47e9a4c723fad17e7526b7ba9d) で完了しています。旧版で残っていたテト・星界の `mean_time_to_happen`（6か月）を、月次の条件判定に置き換えました。旧版と発火までの時間分布が同じという意味ではありません。

| 入口 | 発火元 |
|---|---|
| テト `.400`、星界（占い） `.699` | `on_monthly_pulse_country` |
| ユニ `.500`、星界（救済） `.600` | `on_colony_5_year_pulse` の抽選 |
| シオン `.701` | `on_entering_system_first_time` |

各入口は `is_triggered_only = yes`。月次のテト・星界は既存の `teto_rolled` / `sekai_rolled` フラグで再発火を防ぎます。既存セーブのため、フラグ名やイベント ID は変更しません。イベント呼び出し側の `days =` / `months =` は一度きりの遅延指定であり、MTTH ではありません。

## 静的チェック

リポジトリ直下で `python3 tests/check_event_schedule.py` を実行します。依存ライブラリは不要です。`events/` と `common/` のスクリプトに MTTH を追加したり、上記5件の登録を外したり、重複登録したりすると失敗します。意図的に発火元を変更した場合はチェックとこの表を一緒に更新してください。

Stellaris 4.6.2 (9281) の定義ファイルで月次・5年周期の発火元と関連国フラグを照合しました。このチェックは起動や旧セーブの読み込みを試験するものではありません。
