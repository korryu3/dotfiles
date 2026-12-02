#!/bin/bash
#
# PreToolUse hook: PRへの書き込み（コメント・返信・レビュー・submit）を、PRの作者を問わずユーザーに確認する (ask)
# 対象: gh pr comment, gh pr review, gh api .../pulls/.../(reviews|comments) の書き込み,
#       PRレビュー系のgh api graphql mutation
# 読み取りと対象外のコマンドは素通しする
#

# jqが無ければスキップ
if ! command -v jq &>/dev/null; then
  exit 0
fi

# stdinからJSON入力を読み取る
input=$(cat)
COMMAND=$(echo "$input" | jq -r '.tool_input.command // empty' 2>/dev/null) || exit 0

# --help等の情報取得系はスキップ（-hは単語境界で判定。GraphQLのnode ID等が偶然含む文字列を誤検出しない）
if [[ "$COMMAND" == *"--help"* ]] || [[ "$COMMAND" =~ (^|[[:space:]])-h($|[[:space:]]) ]]; then
  exit 0
fi

ask() {
  jq -n --arg reason "$1" '{
    hookSpecificOutput: {
      hookEventName: "PreToolUse",
      permissionDecision: "ask",
      permissionDecisionReason: $reason
    }
  }'
  exit 0
}

# PRレビュー系のGraphQL mutation
if [[ "$COMMAND" == *"gh api graphql"* ]]; then
  if [[ "$COMMAND" == *"addPullRequestReviewThread"* || "$COMMAND" == *"updatePullRequestReviewComment"* || "$COMMAND" == *"deletePullRequestReviewComment"* || "$COMMAND" == *"createPullRequestReview"* || "$COMMAND" == *"submitPullRequestReview"* ]]; then
    ask "PRレビュー系のGraphQL mutationです"
  fi
  exit 0
fi

if [[ "$COMMAND" == *"gh pr comment"* ]]; then
  ask "PRへのコメントです"
fi

if [[ "$COMMAND" == *"gh pr review"* ]]; then
  ask "PRへのレビューです"
fi

# gh apiでのレビュー・コメントへの書き込み。--method/-XのPOST/PATCH/DELETE/PUTのほか、
# --inputやフィールド（-f/-F/--field/--raw-field）は--method無しでもPOSTになる。明示のGETだけ読み取りとみなす
if [[ "$COMMAND" =~ gh\ api.*/pulls/[^[:space:]/]+/(reviews|comments) ]]; then
  if [[ "$COMMAND" =~ (--method|-X)[[:space:]]+GET([[:space:]]|$) ]]; then
    exit 0
  fi
  if [[ "$COMMAND" =~ (--method|-X)[[:space:]]+(POST|PATCH|DELETE|PUT) ]] \
    || [[ "$COMMAND" =~ (^|[[:space:]])(--input|-f|-F|--field|--raw-field)([[:space:]=]|$) ]]; then
    ask "PRのレビュー・コメントへの書き込みです"
  fi
fi

exit 0
