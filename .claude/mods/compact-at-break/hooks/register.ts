import type { EngineInterface, Register } from 'claude-code'

// 自動compactionは窓と500Kの小さい方の近くで動く（/autocompactで500Kにしている）。
// その80%（1Mの窓なら400K）を超えたら、次の区切りでPause safelyするようモデルに伝える
const AUTO_COMPACT_TOKENS = 500_000
const NUDGE_RATIO = 0.8
const TOOL = 'request_compact'

const KEEP = [
  'ゴール',
  'ユーザーの決定（発言の逐語の引用）と未決の点',
  '任せている作業とそのセッションID・エージェントID',
  'ブランチとworktree',
  '次の一手',
].join('、')

// compactを頼まれた再開メモのパス（ターンの終わりに使う）と、今のcompactionの周期で知らせたか
const st: { pendingMemo?: string; isNudged: boolean } = { isNudged: false }

async function maybeNudge($: EngineInterface) {
  if (st.pendingMemo !== undefined) return
  const { context } = await $.session.usage()
  const nudgeAt = Math.min(context.window, AUTO_COMPACT_TOKENS) * NUDGE_RATIO
  // 閾値を下回ったら（どの理由のcompactionのあとでも）知らせる周期をやり直す。
  // session.compactのhookは前段のpluginに飛ばされることがあるので使わない
  if ((context.tokens ?? 0) < nudgeAt) {
    st.isNudged = false
    return
  }
  if (st.isNudged) return
  st.isNudged = true
  await $.session.append({
    message: {
      type: 'user',
      content: [
        {
          type: 'text',
          text:
            `文脈の使用量が${Math.round((context.tokens ?? 0) / 1000)}Kトークンに達し、自動compactionが近い。次の区切り（作業の単位が終わったところ）で、` +
            `poteto-modeのPause safelyをして再開メモを~/.claude/context/<PROJECT_ID>/notes/に書き、` +
            `mcp__compact-at-break__${TOOL}をそのパスで呼んでターンを終えること。区切りの途中で止めないこと。`,
        },
      ],
    },
  })
}


async function compactAndResume($: EngineInterface, memo: string) {
  const { transcriptPath } = await $.session.info()
  const instructions = `再開メモ ${memo} の場所と、${KEEP}を要約に残すこと。`
  try {
    // /compactと同じ。セッションが空いてから実行されるので、ターンの後処理を待たなくてよい
    await $.command.run({ command: 'compact', args: instructions })
  } catch (err) {
    $.ui.status(undefined)
    $.ui.toast(`compact-at-break: compactionできなかった（${String(err)}）。手で/compactしてください`)
    return
  }
  $.ui.status(undefined)
  await $.prompt.submit({
    text:
      `再開して。poteto-modeのSession pickupで、再開メモ ${memo} を読み、` +
      `必要ならトランスクリプト ${transcriptPath} の境目より前も読んでから続けること。`,
  })
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    await $.tool.register({
      name: TOOL,
      isDeferred: false,
      description:
        'Pause safelyを済ませて再開メモを書いたあとに呼ぶ。このターンが終わったらmodが会話をcompactionし、' +
        '「再開して」を自動で送る。呼んだら新しい作業を始めずにターンを終えること。',
      inputSchema: {
        type: 'object',
        properties: {
          memo: { type: 'string', description: '再開メモの絶対パス' },
        },
        required: ['memo'],
      },
    })
    return started
  })

  on('tool.run', { tool: `mcp__compact-at-break__${TOOL}` }, async ($, e) => {
    const memo = (e as { memo?: unknown }).memo
    if (typeof memo !== 'string' || memo === '') {
      return { deny: 'memoに再開メモの絶対パスを渡すこと' }
    }
    if (!(await $.fs.exists(memo))) {
      return { deny: `再開メモが見つからない: ${memo}。先にPause safelyで書くこと` }
    }
    st.pendingMemo = memo
    $.ui.status('compact-at-break: ターンの終わりにcompactionする')
    return { result: 'ターンの終わりにcompactionする。新しい作業を始めず、このターンを終えること。' }
  })

  // ツールを使うたびに使用量を見る（長いターンの途中でも知らせるため）
  on('tool.call', async ($, e, next) => {
    const ran = await next(e)
    if (e.agentId === undefined) await maybeNudge($).catch(() => {})
    return ran
  })

  on('session.measure', async ($, e, next) => {
    const r = await next(e)
    if (e.changed.includes('context')) await maybeNudge($).catch(() => {})
    return r
  })

  on('turn.complete', async ($, e, next) => {
    const r = await next(e)
    if (e.agentId !== undefined || st.pendingMemo === undefined) return r
    if (e.isAborted) {
      st.pendingMemo = undefined
      $.ui.status(undefined)
      return r
    }
    const memo = st.pendingMemo
    st.pendingMemo = undefined
    void compactAndResume($, memo)
    return r
  })

}
