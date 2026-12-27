"""Builds review/checkpoint-c/index.html, the Checkpoint C release page, from acceptance.csv and the logs' results."""
import csv
import html
from pathlib import Path

HERE = Path(__file__).resolve().parent
e = html.escape
rows = list(csv.DictReader((HERE / "acceptance.csv").open(encoding="utf-8")))
passed = sum(row["Result"] == "Pass" for row in rows)

accept = "".join(
    f'<tr><td class="name"><b>{e(row["ID"])}</b></td><td>{e(row["Scenario"])}<span class="small">{e(row["Area"])}</span></td>'
    f'<td><span class="tag {"ok" if row["Result"] == "Pass" else "part"}">{e(row["Result"])}</span></td>'
    f'<td class="small">{e(row["Evidence link / issue"])}</td><td>{e(row["Owner"])}</td></tr>' for row in rows)

steps = [
    ("Drift", "Someone changed a live file", "go-live stopped, named the file and changed nothing"),
    ("Automatic undo", "A check after the switch failed", "the old code, styles list and folders came back by themselves"),
    ("Go-live", "The real run, debug off", "done in about 25 seconds; the new code served"),
    ("Member work", "Signed in as a test member", "11 new pages loaded with their styles; interests and a portfolio entry saved"),
    ("Undo", "After a later change, then without", "refused first, then undid; the member's work stayed and the old pages showed it"),
    ("Again", "Go live after an undo", "done"),
]
rehearsal = "".join(f"<li><b>{e(a)}.</b> {e(b)}: {e(c)}.</li>" for a, b, c in steps)

todo = [
    ("Phones", "Open a DigiNorth email link from Gmail and from WhatsApp on an Android phone and an iPhone, sign in, and check you land "
               "on the page the link was for (DN-05). While there, type into a form and check the keyboard doesn't hide Submit (DN-02)."),
    ("Week 1 draft on a slow connection", "Start typing, switch the phone to a weak signal, and check the status says Saving… then "
               "Saved or Couldn't save. Retry (DN-15)."),
    ("Reading and contrast", "Turn text up to 200% and try a screen reader on Home and My work (DN-04)."),
    ("Team checks", "Withdrawing a feedback request, a second resubmission's receipt, and counts across midnight WAT were not "
               "re-tested in this release (DN-16, DN-17, DN-23)."),
]
todo_html = "".join(f"<li><b>{e(a)}.</b> {e(b)}</li>" for a, b in todo)

page = f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Member workspace: checkpoint C and go-live</title>
<meta name="claude:search" content="The release record for the DigiNorth member workspace rebuild: what was checked before it went live, the 25-row acceptance sheet with results and evidence, the go-live rehearsal, and what is left to check on real phones. A blue-banded report page with large figures and a results table.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@125,700&family=Onest:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
:root{{color-scheme:light dark;--bg:light-dark(#ffffff,#0d1626);--band:light-dark(#075de1,#0a3f96);--ink:light-dark(#10213e,#e8eefb);--muted:light-dark(#566884,#a3b2ca);--line:light-dark(#dfe6f0,#26354f);--card:light-dark(#f6f8fc,#14213a);--chip:light-dark(#edf4ff,#1b2d4f);--blue:light-dark(#075de1,#7fb2ff);--green:light-dark(#0b7a3e,#6fdc9c);--warn:light-dark(#9a4a00,#ffb366)}}
:root[data-theme=light]{{color-scheme:light}}:root[data-theme=dark]{{color-scheme:dark}}
*{{box-sizing:border-box;min-width:0}}
body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 Onest,system-ui,sans-serif;overflow-x:clip}}
h1,h2,h3{{margin:0;line-height:1.1}}
h1{{font:700 clamp(32px,4.4vw,52px)/1.05 Archivo,Onest,sans-serif;font-stretch:125%;letter-spacing:-.02em;max-width:22ch}}
h2{{font:700 clamp(22px,2.4vw,28px)/1.15 Archivo,Onest,sans-serif;font-stretch:125%;letter-spacing:-.01em;margin-bottom:14px}}
p{{margin:0}}
.wrap{{max-width:1240px;margin:0 auto;padding:0 clamp(16px,3vw,32px)}}
header{{background:var(--band);color:#fff;padding:36px 0 30px}}
header p{{color:#dce9ff;max-width:70ch;margin-top:12px;font-size:17px}}
.status{{display:inline-flex;gap:8px;flex-wrap:wrap;margin-bottom:16px}}
.status span{{background:#ffffff22;border:1px solid #ffffff44;border-radius:99px;padding:3px 12px;font-size:14px;font-weight:600}}
section{{padding:34px 0;border-top:1px solid var(--line)}}
header+section{{border-top:0}}
.facts{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px}}
.fact{{background:var(--card);border-radius:12px;padding:14px 16px}}
.fact b{{display:block;font:700 30px/1.1 Archivo,Onest,sans-serif;font-stretch:125%;color:var(--blue)}}
.fact span{{color:var(--muted);font-size:14px}}
.two{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:28px}}
.ask{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px}}
ol,ul{{margin:0;padding-left:22px}}
li{{margin:8px 0}}
.small{{display:block;font-size:14px;color:var(--muted)}}
td.small{{display:table-cell}}
td.name b{{white-space:nowrap}}
code{{font-size:14px;background:var(--chip);padding:1px 5px;border-radius:5px;overflow-wrap:anywhere}}
.lede{{max-width:75ch;color:var(--muted);margin-bottom:18px}}
table{{border-collapse:collapse;width:100%;font-size:15px}}
th,td{{text-align:left;padding:10px;border-bottom:1px solid var(--line);vertical-align:top}}
th{{font-size:13px;color:var(--muted);font-weight:600}}
.tag{{display:inline-block;border-radius:99px;padding:2px 10px;font-size:13px;font-weight:650;white-space:nowrap}}
.tag.ok{{background:light-dark(#e3f5ea,#123222);color:var(--green)}}
.tag.part{{background:light-dark(#fff1e3,#3a2410);color:var(--warn)}}
@media(max-width:900px){{.two{{grid-template-columns:1fr}}}}
@media(max-width:600px){{table{{font-size:13px}}.stack thead{{display:none}}.stack tr{{display:grid;padding-block:10px}}.stack td{{display:flow-root;border:0;padding:3px 0;padding-inline-start:7em;text-align:start}}.stack td::before{{content:attr(data-l);float:inline-start;width:6.5em;margin-inline-start:-7em;white-space:normal;color:var(--muted);font-size:12px}}.stack td:empty{{display:none}}}}
</style><script>new MutationObserver(()=>{{for(const c of document.querySelectorAll('.stack td:not([data-l])')){{let i=0,p=c;while(p=p.previousElementSibling)i+=p.colSpan;c.dataset.l=c.closest('table').rows[0].cells[i]?.textContent||''}}}}).observe(document,{{childList:true,subtree:true}})</script>
</head>
<body>
<header>
  <div class="wrap">
    <div class="status"><span>Checkpoint C · regression and release</span><span>Live since 23 Dec 2026, 23:05 WAT</span></div>
    <h1>The new member workspace is live on diginorth.net</h1>
    <p>Every member now gets the approved design: Home, My work, Community, Projects, Meetings, Programs, People, Portfolio, Settings and Notifications. Management and ambassadors keep their own pages. Nothing about members' data, email or the database changed, and nothing was sent.</p>
  </div>
</header>

<section>
  <div class="wrap">
    <div class="facts">
      <div class="fact"><b>247</b><span>tests pass: 242 earlier ones and 5 new acceptance checks</span></div>
      <div class="fact"><b>{passed} of {len(rows)}</b><span>acceptance rows pass; the other {len(rows) - passed} need a phone or a person</span></div>
      <div class="fact"><b>0 of 360</b><span>layouts scroll sideways (40 pages, 9 screen sizes from 320 to 1440 px)</span></div>
      <div class="fact"><b>0 errors</b><span>opening 14 pages as each of the 34 active members on live, saved nothing</span></div>
    </div>
  </div>
</section>

<section>
  <div class="wrap two">
    <div>
      <h2>Found and fixed before going live</h2>
      <ul>
        <li><b>Pages slowed down as DigiNorth grows.</b> Home, Projects, People, Community and Meetings looked people and projects up one at a time. With 6 more of each, Home went from 87 to 105 database queries and Projects from 41 to 71. Now each page asks the same number however many records there are.</li>
        <li><b>A cancelled meeting still offered a reply.</b> Opened from an older link, it showed "Confirm attendance", which the server then refused. It now says the meeting was cancelled.</li>
      </ul>
      <h2 style="margin-top:28px">Rehearsed on a copy of the live site</h2>
      <p class="lede">A throwaway copy with its own database and settings, debug off, served the way the live site is.</p>
      <ol>{rehearsal}</ol>
    </div>
    <div class="ask">
      <h2>What's left for you</h2>
      <ul>{todo_html}</ul>
      <h3 style="margin:22px 0 8px;font-size:17px">Also changed on live</h3>
      <p>The welcome tour's Projects stop pointed at the old Innovation link, so members never saw it. It now points at Projects and reads "Projects is where you find a team to join and answer short questions from project leads." You can edit it in Guide manager.</p>
      <h3 style="margin:22px 0 8px;font-size:17px">If something looks wrong</h3>
      <p><code>./rollback.sh</code> in the package puts the previous pages back in under a minute. Members keep everything they did in the new pages, and the old pages show it.</p>
    </div>
  </div>
</section>

<section>
  <div class="wrap">
    <h2>Acceptance checklist results</h2>
    <p class="lede">Your developer kit's 25 checks, with the test or measurement behind each result. Partly means the automated part passed and the named person still has something to try.</p>
    <table class="stack">
      <thead><tr><th>Check</th><th>Scenario</th><th>Result</th><th>Evidence</th><th>Who</th></tr></thead>
      <tbody>{accept}</tbody>
    </table>
  </div>
</section>

<section>
  <div class="wrap">
    <h2>Choices that stand</h2>
    <p class="lede">You approved checkpoints A and B without answering their questions, so these defaults went live. Any of them can change later.</p>
    <ul>
      <li>The welcome pop-up stays off member Home; the tour starts from Help.</li>
      <li>Projects use the illustrated covers; there's no picture upload.</li>
      <li>The getting-started checklist lives on My profile.</li>
      <li>Meeting replies stay Going, Maybe or Unable to attend, with no in-person or online split.</li>
      <li>The welcome page with goals and interests opens from Settings, not by itself.</li>
      <li>The sign-in page stays as it is, plus a line saying where an email link will take you.</li>
    </ul>
  </div>
</section>
</body>
</html>
'''
(HERE / "index.html").write_text(page, encoding="utf-8")
print("index.html", len(page))
