#!/bin/bash
set -u

# sandboxの中のghはkeychainを読めないので、tokenを入れたhosts.ymlを
# GH_CONFIG_DIR（settingsのenvで指定）に書いておく。
# コマンドは書き換えない（updatedInputを返すと、auto modeの検査が判定を出せずに止まる）

INPUT=$(cat)
TOOL_NAME=$(printf '%s' "$INPUT" | jq -r '.tool_name // ""')

[ "$TOOL_NAME" = "Bash" ] || exit 0

COMMAND=$(printf '%s' "$INPUT" | jq -r '.tool_input.command // ""')

# gh が単語として現れる位置（行頭・空白・;&|(`の直後）を拾う。gh-pages や /path/gh は拾わない
printf '%s' "$COMMAND" | grep -qE '(^|[[:space:];&|(`])gh([[:space:]]|$)' || exit 0

CONFIG_DIR="${GH_CONFIG_DIR:-}"
[ -n "$CONFIG_DIR" ] || {
  echo "[inject-gh-token] GH_CONFIG_DIR is not set" >&2
  exit 0
}

# 本来の設定（keychain）からtokenを読む。GH_CONFIG_DIRを外さないと、自分が書いたhosts.ymlを読んでしまう
REAL_GH_CONFIG="${HOME}/.config/gh"
GH_TOKEN=$(env -u GH_CONFIG_DIR gh auth token 2>/dev/null) || {
  echo "[inject-gh-token] gh auth token failed" >&2
  exit 0
}
[ -n "$GH_TOKEN" ] || exit 0

GH_USER=$(sed -n 's/^ *user: *//p' "${REAL_GH_CONFIG}/hosts.yml" 2>/dev/null | head -1)

(umask 077
  mkdir -p "$CONFIG_DIR"
  [ -f "${REAL_GH_CONFIG}/config.yml" ] && cp "${REAL_GH_CONFIG}/config.yml" "${CONFIG_DIR}/config.yml"
  TMP="${CONFIG_DIR}/hosts.yml.$$"
  {
    echo "github.com:"
    echo "    oauth_token: ${GH_TOKEN}"
    [ -n "$GH_USER" ] && echo "    user: ${GH_USER}"
    echo "    git_protocol: https"
  } > "$TMP"
  mv -f "$TMP" "${CONFIG_DIR}/hosts.yml"
)

exit 0
