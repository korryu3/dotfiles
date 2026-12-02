## 進め方

- 開発の土台は`/grill-with-docs`と`/pstack:poteto-mode`。`/grill-with-docs`で設計を詰めて合意してから、`/pstack:poteto-mode`で実装に移る。以下はそれらに上書きする自分の規則
- 実装の依頼を受けたとき、設計の判断（データモデル、外部の挙動、方式の選択、進めるかどうかの基準など）が残っていて、その会話でまだgrillしていなければ、着手前に`/grilling`を`/domain-modeling`付きで始める。poteto-modeの中でも同じ。判断が残っていない小さな修正はそのまま着手する
- ユーザーの決定を記録するときは、発言を逐語で引用する。引用できる明示的な発言が無ければ、未決として書く
- skill・プロンプト・運用ルールを新しく作るときは、核となる原理と最小の仕組みだけの版から出し、実際に使って見えた失敗から育てる
- 外した仕組み（自作のskillや規則）が無くて困ったら、`~/.claude/context/self/harness-misses.md`に日付付きで1行書く

## poteto-modeへの上書き

- Pause safelyでは、メインのチェックアウトで`wip:`のcommitをしない。再開メモは`/tmp`ではなく`~/.claude/context/<PROJECT_ID>/notes/`に置く
- PR本文はpoteto-modeの見出しの順で、日本語で書く

## 書き方

- 日本語で書く。日本語と英語の間にスペースを入れない（例: ✕「React を使用」→ ○「Reactを使用」）
- commit messageはConventional Commitsに従い、日本語で書く
- 設計・仕組み・選択肢の比較・判断の材料をユーザーに説明するときは、図解中心のartifactで見せる。会話の中の小さな図はshow_widgetで描画し、mermaidのソースは貼らない。短い答えや状況の報告は会話の文章でよい

## 記録と操作

- memoや残しておきたいことは`~/.claude/context/<PROJECT_ID>/notes/`配下に保存する。PROJECT_IDは`~/.claude/scripts/project-id.sh`で取得する
- worktree内の作業を委譲するときはpromptでcwdを明示する（既定はメインリポジトリのため、意図しないブランチに変更が入る）
- ユーザーの指示や許可がない限りサーバー起動は自力でやらない
