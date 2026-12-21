from __future__ import annotations

STYLE = """
:root{color-scheme:light;--page:#f6f6f5;--card:#fff;--ink:#191919;--ink2:#5c5c5c;--line:#dededc;--accent:#1d63b8;
--spoke:#dbe9fb;--good:#0a7d1c;--bad:#b92a2b;--badbg:#fbe6e6;--bar:#257de0;--star:#9a5b00;--empty:#f0f0ee}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--page:#101010;--card:#191919;--ink:#efefef;--ink2:#a8a8a8;
--line:#363636;--accent:#7db4f5;--spoke:#1d3553;--good:#4cc75f;--bad:#f58a8a;--badbg:#451f20;--bar:#338ced;--star:#fbb315;--empty:#242424}}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%;scroll-padding-top:3.2rem}
body{margin:0;background:var(--page);color:var(--ink);font:16px/1.7 system-ui,"Hiragino Sans","Noto Sans JP",sans-serif;
overflow-wrap:anywhere}
main{max-width:60rem;margin:auto;padding:0 .75rem 4rem}
h1{font-size:1.25rem;margin:1rem 0 .25rem}h2{font-size:1.15rem;margin:2rem 0 .5rem}h3{font-size:1rem;margin:1.25rem 0 .4rem}
p{margin:.4rem 0}a{color:var(--accent)}
nav{position:sticky;top:0;z-index:2;background:var(--page);border-bottom:1px solid var(--line);display:flex;
justify-content:space-between;max-width:60rem;margin:auto;padding:0 .75rem}
nav a{padding:.6rem .1rem;font-size:.85rem;text-decoration:none}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:.6rem .75rem;margin:.6rem 0}
dt{max-width:11rem}.unwritten{border-style:dashed;color:var(--ink2)}.unwritten b{color:var(--ink)}
.note{color:var(--ink2);font-size:.875rem}.lack{border-left:3px solid var(--bad);padding-left:.6rem}
dl{display:grid;grid-template-columns:auto 1fr;gap:.1rem .9rem;margin:0}dt{color:var(--ink2)}dd{margin:0}
table{border-collapse:collapse;width:100%;font-size:.9rem;font-variant-numeric:tabular-nums}
th,td{border-bottom:1px solid var(--line);padding:.3rem .35rem;text-align:left;vertical-align:top}
th{color:var(--ink2);font-weight:600}
.flow{table-layout:fixed;font-size:.8rem}.flow th,.flow td{padding:2px;text-align:center}
.flow th:first-child{width:2.2rem}.flow thead th{position:sticky;top:2.6rem;background:var(--card);line-height:1.2}
.flow td{height:32px}.flow a{display:inline-block;min-width:26px;height:26px;line-height:24px;border-radius:5px;
text-decoration:none;color:var(--ink);background:var(--empty);border:1px solid transparent;margin:1px;padding:0 2px}
a.spoke{background:var(--spoke)}a.down{border-color:var(--bad);color:var(--bad);font-weight:700}
a.none{background:none;border:1px dashed var(--line);color:var(--ink2)}
.legend{display:flex;flex-wrap:wrap;gap:.15rem .9rem;font-size:.85rem}
details{background:var(--card);border:1px solid var(--line);border-radius:8px;margin:.35rem 0}
details>*{margin-left:.75rem;margin-right:.75rem}summary{margin:0;padding:.45rem .75rem;cursor:pointer}
details>table{width:calc(100% - 1.5rem)}details details{margin:.5rem .75rem}
summary .say{display:block}.down-label{color:var(--bad);font-weight:600}.done-label{color:var(--good)}
.text{white-space:pre-wrap;margin:.3rem .75rem;font-size:.9rem}
.bar{display:block;height:8px;border-radius:0 4px 4px 0;background:var(--bar);margin-top:.35rem;min-width:2px}
.scroll{max-height:70vh;overflow:auto;border-top:1px solid var(--line);padding:.5rem 0}
button{font:inherit;font-size:.9rem;color:var(--accent);background:none;border:1px solid var(--line);border-radius:6px;
padding:.35rem .7rem;margin:.4rem .75rem}
.events td:first-child{width:5.2rem}.events p{margin:0}.star{color:var(--star)}
.flow th a.star{display:block;height:auto;min-width:0;line-height:1.5;font-size:1rem;background:none;color:var(--star)}
.died{font-size:1.1rem}blockquote{margin:.4rem 0;padding-left:.7rem;border-left:3px solid var(--line);font-size:.9rem}
tr:target,details:target{outline:2px solid var(--accent)}:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
"""

SCRIPT = """
const prompts=JSON.parse(document.getElementById('prompts').textContent);
const openTarget=()=>{const at=document.getElementById(decodeURIComponent(location.hash.slice(1)));
if(at&&at.tagName==='DETAILS'){at.open=true;at.scrollIntoView()}};
addEventListener('hashchange',openTarget);openTarget();
document.addEventListener('click',event=>{const button=event.target.closest('button[data-prompt]');if(!button)return;
const shown=button.nextElementSibling;
if(!shown.textContent)shown.textContent=prompts.texts[button.dataset.prompt].map(i=>prompts.lines[i]).join('\\n');
shown.hidden=!shown.hidden;button.setAttribute('aria-expanded',String(!shown.hidden))});
"""
