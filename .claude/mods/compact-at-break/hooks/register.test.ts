import { expect, mock, test } from 'claude-code/testing'

const TOOL = 'mcp__compact-at-break__request_compact'

test('request_compactのあと、ターンの終わりにcompactionして再開を送る', async ($, on) => {
  const compacts: (string | undefined)[] = []
  const prompts: string[] = []
  on('tool.register', (_, e) => ({ value: { tool: `mcp__compact-at-break__${e.name}` } }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('fs.exists', () => ({ value: true }))
  on('session.info', () => ({ value: { transcriptPath: '/t.jsonl' } }))
  on('command.run', (_, e) => {
    if (e.command === 'compact') compacts.push(e.args)
    return { text: '' } as never
  })
  on('prompt.submit', (_, e) => {
    prompts.push(e.text)
    return { text: e.text }
  })
  on('turn.complete', (_, e) => ({ text: e.answer }))
  on('ui.status', () => ({ value: undefined }))
  on('ui.toast', () => ({ value: undefined }))
  const clock = mock.clock(on)

  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ran = await $.tool.run({ tool: TOOL, memo: '/memo.md' } as never)
  expect(ran.deny).toBe(undefined)
  expect(compacts.length).toBe(0)

  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, turnId: 't', reason: 'completed' } as never)
  await clock.settle()

  expect(compacts.length).toBe(1)
  expect(compacts[0]).toContain('/memo.md')
  expect(prompts.length).toBe(1)
  expect(prompts[0]).toContain('再開して')
  expect(prompts[0]).toContain('/t.jsonl')
})

test('再開メモが無ければ断る', async ($, on) => {
  on('ui.status', () => ({ value: undefined }))
  on('fs.exists', () => ({ value: false }))
  const ran = await $.tool.run({ tool: TOOL, memo: '/none.md' } as never)
  expect(ran.deny).toContain('見つからない')
})

test('自動compactionの手前で一度だけ知らせる', async ($, on) => {
  // 1Mの窓では、400Kの75%＝300Kで知らせる
  let tokens = 290_000
  on('session.usage', () => ({ value: { startedAt: 0, context: { window: 1_000_000, tokens }, rateLimits: [] } as never }))
  on('tool.call', () => ({ result: {} }))
  const session = mock.session(on)

  await $.tool.call({ tool: 'Bash', command: 'ls' })
  expect(session.appended().length).toBe(0)

  tokens = 310_000
  await $.tool.call({ tool: 'Bash', command: 'ls' })
  await $.tool.call({ tool: 'Bash', command: 'ls' })
  expect(session.appended().length).toBe(1)

  // compactionで下がったら、次に超えたときにもう一度知らせる
  tokens = 50_000
  await $.tool.call({ tool: 'Bash', command: 'ls' })
  tokens = 320_000
  await $.tool.call({ tool: 'Bash', command: 'ls' })
  expect(session.appended().length).toBe(2)
})
