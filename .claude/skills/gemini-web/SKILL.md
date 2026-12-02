---
name: gemini-web
description: ユーザーのChromeで開いているGemini（gemini.google.com）に、Claude in Chromeで文章やファイルを送り、回答を受け取るときの手順とコツ。「Geminiに投げて」「Geminiに貼り付けて」「Geminiで添削・校正させて」「Geminiの回答を取ってきて」など、Web版のGeminiを操作するときに使う。
---

# gemini-web

Web版のGeminiを、Claude in Chrome（`mcp__claude-in-chrome__*`）で操作する。画面を目で追う操作より、ページ内のJSで入力・送信・回答の取り出しを行うほうが速く、崩れにくい。

## 送る前に

- 思考レベルを確かめる。モード選択ボタン（aria-label「モード選択ツールを開く…」）→「思考レベル」→ 低・標準・高。既定が「低」のことがある。ユーザーの指定がなければ聞く。選んだ値は新しいチャットにも残る（ボタンの表示が「Hydrogen 標準」のようになる）
- 複数の文章を別々に頼むときは、1件 = 1チャットにする。前の会話に引きずられないため。チャットのURLを記録しておけば、回答は後から読み直せる

## 入力と送信

- 入力欄は`rich-textarea .ql-editor`。合成の貼り付けイベントで入れると改行が保たれる
- 送信ボタンはaria-label「プロンプトを送信」
- 新しいチャットは「チャットを新規作成」のリンクをJSで押す。`navigate`でページを開き直すと、ページに定義した関数が消える
- `javascript_tool`は45秒でタイムアウトする。送信と完了待ちは別の呼び出しに分け、待ちは何回かに分けて呼ぶ

```js
window.__S = async (s) => {
  const body = s.replaceAll('¦','`').replaceAll('¤','$');
  const sleep = ms => new Promise(r=>setTimeout(r,ms));
  [...document.querySelectorAll('a,button')].find(e => /チャットを新規作成|New chat/.test((e.getAttribute('aria-label')||'') + e.innerText)).click();
  for (let i=0;i<40 && /\/app\/[0-9a-f]+/.test(location.href);i++) await sleep(250);
  await sleep(800);
  const ed = document.querySelector('rich-textarea .ql-editor');
  ed.focus(); const dt=new DataTransfer(); dt.setData('text/plain', body);
  ed.dispatchEvent(new ClipboardEvent('paste',{clipboardData:dt,bubbles:true,cancelable:true}));
  await sleep(800); document.querySelector('button[aria-label="プロンプトを送信"]').click();
  await sleep(3000); return 'sent';
};
window.__W = async () => { const sleep = ms => new Promise(r=>setTimeout(r,ms));
  for (let i=0;i<38;i++){ const stop=document.querySelector('button[aria-label*="停止"]'); const rs=document.querySelectorAll('model-response');
    if(!stop && rs.length===1 && rs[0].innerText.length>20 && /\/app\/[0-9a-f]+/.test(location.href)) return [true, location.href]; await sleep(1000);} return [false, location.href]; };
```

- 本文はJSの`String.raw`テンプレートに埋める。本文中のバッククォートは`¦`、`$`は`¤`に置き換えて書く（`${`が展開されないように）。上の`__S`が元に戻す
- 送信 → `__W()`を2〜3回、をbrowser_batchにまとめると速い

## 完了の見きわめ

- 「停止」ボタンが消えても、画面への描画はしばらく続く（長い回答で約8秒）。長い回答は、少し待ってから末尾を読み、途中で切れていないか確かめる
- Geminiが本文を出さず、説明だけを返すことがある。その場合はチャットを開いて確かめ、送り直すかユーザーに伝える

## 回答の取り出し

- `innerText`ではバッククォートや太字の記号が落ちる。元のmarkdownが要るときは、回答の「コピー」ボタン（aria-label「コピー」）を押し、クリップボードへの書き込みを横取りする

```js
window.__clip=null;
navigator.clipboard.writeText = async t => { window.__clip=t; };
navigator.clipboard.write = async items => { for (const it of items) for (const ty of it.types) if (ty==='text/plain') window.__clip = await (await it.getType(ty)).text(); };
[...document.querySelectorAll('model-response button')].find(b=>b.getAttribute('aria-label')==='コピー').click();
```

- ツールの出力は1000〜1400文字ほどで切られる。`window.__clip.slice(a, b)`で分けて読む
- `=`や`&`を含む部分は、Cookie・クエリ文字列に見えるとして伏せられることがある。読むときだけ全角（`＝`・`＆`）に置き換える
- 回答の中のコードブロックが入れ子だと、Geminiのmarkdownが崩れる。そのファイルは手で組み直す前提で扱う

## 環境の罠

- sandbox内からはクリップボード（`pbcopy`/`pbpaste`）が使えない。中身はツール経由で渡すしかない
- 件数が多いときは、セッションを分けて並列に送れる。セッションごとにChromeのタブグループが分かれるので、互いに干渉しない
