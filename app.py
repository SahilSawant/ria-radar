#!/usr/bin/env python3
"""Local UI for New RIA Radar (Pravar Chalk · Glass v2).  python app.py -> http://127.0.0.1:8765

Standard library only. Binds to localhost, no login.
"""
import csv
import json
import os
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "out")
CFG = os.path.join(HERE, "config.json")
PORT = int(os.environ.get("PORT", 8765))
job = {"name": "", "running": False, "log": "", "step": "", "error": ""}
lock = threading.Lock()
EMAIL = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")   # also keeps the User-Agent header clean
FETCH_JOBS = ("fetch", "all_fast")
FACTORS = [("firm_age", "Firm age"), ("team_size", "Team size"), ("breakaway", "Breakaway"),
           ("aum_band", "AUM band"), ("custodian", "Custodian"), ("contactable", "Contactable")]


# ----------------------------------------------------------------------------- data
def run_job(name, cmds):
    def go():
        for c in cmds:
            with lock:
                job["step"] = c[0]
                job["log"] += "$ python %s\n" % " ".join(c)
            with subprocess.Popen([sys.executable] + c, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as p:
                for line in p.stdout:
                    if line.startswith("  enriched"):
                        line = line.rstrip() + "\n"
                    with lock:
                        job["log"] += line
            if p.returncode:   # a failed fetch must not feed stale files into scoring
                with lock:
                    job["error"] = "%s failed (exit %d)" % (c[0], p.returncode)
                    job["log"] += "-- %s --\n" % job["error"]
                break
        with lock:
            job["running"], job["step"] = False, ""
            if not job["error"]:
                job["log"] += "-- finished --\n"
    with lock:
        if job["running"]:
            return False
        job.update(name=name, running=True, log="", step="", error="")
    threading.Thread(target=go, daemon=True).start()
    return True


def read_csv(name):
    p = os.path.join(OUT, name)
    return list(csv.DictReader(open(p, encoding="utf-8"))) if os.path.exists(p) else []


def save_rows(rs):
    fields = list(rs[0].keys())
    for r in rs:
        for k in r:
            if k not in fields:
                fields.append(k)
    with open(os.path.join(OUT, "05_ranked_with_drafts.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rs:
            w.writerow({k: r.get(k, "") for k in fields})


def jdump(o):
    return json.dumps(o).replace("</", "<\\/")


# ----------------------------------------------------------------------------- design system
# Pravar Chalk · Glass v2. Every colour is a token (R1); components follow the Cp* boards.
CSS = r"""
:root,:root[data-theme=light]{
--ground:#fafbfd;--card:#fff;--ink:#09090b;--muted:#3f3f46;--faint:#6b6b76;--hair:#e4e5ea;--hairS:#d0d2da;--sunken:#eef0f5;
--accent:#1b5c36;--accentText:#1b5c36;--onAccent:#fff;--hov:#185130;--quiet:#d6e8d8;--success:#3d9a6b;--warning:#b08636;--warnInk:#7b5e26;
--danger:#b85147;--dangerInk:#813932;--dangerTint:#fbeceb;--focus:#1b5c36;--icon:#52525b;--glow:rgba(61,154,107,.4);
--glass:rgba(255,255,255,.72);--scrim:rgba(250,251,253,.45);--edge:#8a8d99;--edgeH:#6b6b76;
--ring:0 0 0 1px rgba(16,18,27,.06),0 12px 28px -10px rgba(16,18,27,.1);
--float:0 0 0 1px rgba(16,18,27,.07),inset 0 1px 0 rgba(255,255,255,.9),0 14px 28px -12px rgba(16,18,27,.22);
--shell:#0f1714;--invRaised:#1d2723;--invInk:#fff;--invMuted:#a7b4af;--invHair:#1f2b27;--invActive:#1f2b27;--invIcon:#7f8f89;--invAccent:#b5fa59;--focusInv:#cee770;
--bloomA:#297345;--bloomB:#b5fa59;--bloomC:#fff;--oA:.07;--oB:.07;--oC:.6}
:root[data-theme=dark]{
--ground:#0c0d10;--card:#15161a;--ink:#fafafa;--muted:#d4d4d8;--faint:#a1a1aa;--hair:rgba(255,255,255,.08);--hairS:#27292e;--sunken:#1d1e24;
--accent:#237045;--accentText:#4fb07f;--onAccent:#fff;--hov:#1f633d;--quiet:#1b2e24;--success:#4fb07f;--warning:#c9a052;--warnInk:#b0925a;
--danger:#d06b60;--dangerInk:#e29086;--dangerTint:#2a1715;--focus:#4fb07f;--icon:#9b9ca3;--glow:rgba(79,176,127,.4);
--glass:rgba(21,22,26,.6);--scrim:rgba(12,13,16,.55);--edge:#646772;--edgeH:#a1a1aa;
--ring:0 0 0 1px rgba(255,255,255,.08),0 12px 28px -10px rgba(0,0,0,.5);
--float:0 0 0 1px rgba(255,255,255,.1),0 14px 32px -10px rgba(0,0,0,.6);
--shell:#0a0b0d;--invRaised:#16171a;--invMuted:#9b9ca3;--invHair:#27292e;--invActive:#1a1c20;--invIcon:#8a8b92;
--bloomA:#237045;--bloomB:#b5fa59;--bloomC:#237045;--oA:.1;--oB:.04;--oC:.05}
*{box-sizing:border-box}
html{color-scheme:light}html[data-theme=dark]{color-scheme:dark}
body{margin:0;background:var(--ground);color:var(--ink);font:400 14px/20px 'Geist','Inter',system-ui,sans-serif;-webkit-font-smoothing:antialiased;font-variant-numeric:tabular-nums}
h1,h2,h3,p{margin:0}
button,input,select,textarea{font:inherit;color:inherit}
a{color:var(--accentText);text-decoration:none}
:focus-visible{outline:2px solid var(--focus);outline-offset:2px}
.i{flex:none;display:block}
.fig{font-family:'Urbanist','Geist',system-ui,sans-serif;font-weight:300;font-variant-numeric:tabular-nums}
.sp{flex:1}
.hide{display:none!important}
/* blooms (D20) */
.bloom{position:fixed;width:520px;height:520px;border-radius:50%;filter:blur(140px);pointer-events:none;z-index:0}
.bloom.a{left:120px;top:-160px;background:var(--bloomA);opacity:var(--oA)}
.bloom.b{right:-80px;top:120px;background:var(--bloomB);opacity:var(--oB)}
.bloom.c{left:40%;bottom:-260px;background:var(--bloomC);opacity:var(--oC)}
/* rail */
.rail{position:fixed;left:0;top:0;bottom:0;width:var(--rw,232px);background:var(--shell);padding:18px 14px;display:flex;flex-direction:column;gap:22px;z-index:5;overflow:hidden}
.brand{display:flex;align-items:center;gap:10px;height:36px;padding:0 6px;color:var(--invInk);font:600 16px/20px 'Geist',sans-serif;letter-spacing:-.01em;white-space:nowrap}
.tile{width:32px;height:32px;border-radius:6px;background:var(--invRaised);display:grid;place-items:center;flex:none;font:600 15px/1 'Geist',sans-serif}
.nav{position:relative;display:flex;align-items:center;gap:12px;height:36px;padding:0 10px;border-radius:6px;color:var(--invMuted);font:500 14px/20px 'Geist',sans-serif;white-space:nowrap;background:transparent;border:0;cursor:pointer;width:100%;text-align:left}
.nav .i{color:var(--invIcon)}
.nav:hover{background:var(--invActive)}
.nav[aria-current=page]{background:var(--invActive);color:var(--invInk)}
.nav[aria-current=page] .i{color:var(--invInk)}
.nav .bar{position:absolute;left:-14px;top:9px;bottom:9px;width:3px;border-radius:0 3px 3px 0;background:var(--invAccent);transform:scaleY(0);transform-origin:center}
.nav[aria-current=page] .bar{transform:scaleY(1)}
.rail :focus-visible{outline-color:var(--focusInv)}
.rail .foot{margin-top:auto;padding-top:12px;box-shadow:inset 0 1px 0 var(--invHair)}
body.slim{--rw:64px}body.slim .lb{display:none}body.slim .nav{justify-content:center;padding:0}body.slim .brand{justify-content:center;padding:0}
@media(max-width:1280px){body{--rw:64px}body .lb{display:none}body .nav{justify-content:center;padding:0}body .brand{justify-content:center;padding:0}body .colbtn{display:none}}
/* top bar */
.main{margin-left:var(--rw,232px);position:relative;z-index:1;min-height:100vh}
.top{position:sticky;top:0;z-index:4;height:56px;display:flex;align-items:center;gap:16px;padding:0 32px;background:var(--card);box-shadow:inset 0 -1px 0 var(--hair),var(--ring)}
.top h1{font:600 16px/24px 'Geist',sans-serif;display:flex;align-items:center;gap:10px;white-space:nowrap}
.top h1 .i{color:var(--icon)}
.sbox{flex:1;max-width:400px;height:36px;border-radius:6px;display:flex;align-items:center;gap:8px;padding:0 8px 0 12px;box-shadow:inset 0 0 0 1px var(--edge);color:var(--faint)}
.sbox:hover{box-shadow:inset 0 0 0 1px var(--edgeH)}
.sbox input{flex:1;min-width:0;height:34px;border:0;background:transparent;outline:0;color:var(--ink);padding:0}
.sbox input::placeholder{color:var(--faint)}
.sbox:focus-within{outline:2px solid var(--focus);outline-offset:2px}
kbd{font:500 12px/16px 'Geist',sans-serif;color:var(--faint);background:var(--sunken);box-shadow:inset 0 0 0 1px var(--edge);border-radius:4px;padding:0 4px}
.prog{position:absolute;left:0;right:0;bottom:0;height:2px;overflow:hidden;opacity:0}
.prog.on{opacity:1}.prog i{display:block;height:100%;width:30%;background:var(--accent)}
.content{max-width:1120px;margin:0 auto;padding:32px;display:flex;flex-direction:column;gap:24px}
/* controls (D12, D13) */
.btn{height:44px;min-width:44px;padding:0 18px;border:0;border-radius:8px;font:500 14px/20px 'Geist',sans-serif;display:inline-flex;align-items:center;justify-content:center;gap:8px;cursor:pointer;background:var(--card);color:var(--ink);box-shadow:inset 0 0 0 1px var(--edge);white-space:nowrap}
.btn:hover{box-shadow:inset 0 0 0 1px var(--edgeH)}
.btn.pri{background:var(--accent);color:var(--onAccent);box-shadow:none}.btn.pri:hover{background:var(--hov)}
.btn.ghost{background:transparent}
.btn.ico{padding:0;width:44px}
.btn.sm{height:36px;min-width:36px;padding:0 12px}
.btn[disabled]{background:var(--sunken);color:var(--faint);box-shadow:none;cursor:default}
.field{display:flex;flex-direction:column;gap:6px;min-width:0}
.field>label,.lbl{font:500 12px/16px 'Geist',sans-serif;color:var(--muted)}
.inp,.field input,.field select,.field textarea{width:100%;height:44px;border:0;border-radius:8px;padding:0 14px;background:var(--card);color:var(--ink);box-shadow:inset 0 0 0 1px var(--edge);font:400 14px/20px 'Geist',sans-serif;outline-offset:2px}
.field textarea{height:auto;min-height:160px;padding:12px 14px;resize:vertical}
.field input::placeholder,.field textarea::placeholder{color:var(--faint)}
.field input:hover,.field select:hover,.field textarea:hover{box-shadow:inset 0 0 0 1px var(--edgeH)}
.field select{appearance:none;-webkit-appearance:none;font-weight:500;cursor:pointer}
.field select:focus{box-shadow:inset 0 0 0 1px var(--accent),0 0 0 3px var(--glow);outline:0}
.sel{position:relative;display:block}.sel .i{position:absolute;right:12px;top:14px;color:var(--muted);pointer-events:none}
.chip{display:inline-flex;align-items:center;gap:4px;height:24px;padding:0 8px;border-radius:6px;font:500 12px/16px 'Geist',sans-serif;white-space:nowrap;background:var(--sunken);color:var(--faint)}
.chip.ok{background:var(--quiet);color:var(--accentText)}.chip.warn{background:var(--sunken);color:var(--warnInk)}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;flex:none;background:var(--faint)}
.dot.new{background:transparent;box-shadow:inset 0 0 0 1.5px var(--accentText)}
.dot.done{background:var(--success)}.dot.off{background:transparent;box-shadow:inset 0 0 0 1.5px var(--faint)}
.dot.live{background:var(--accentText)}
.meter{display:flex;width:96px;height:6px;border-radius:3px;overflow:hidden;box-shadow:inset 0 0 0 1px var(--hairS);flex:none}
.meter i{display:block;height:100%;background:var(--success)}
/* cards */
.card{background:var(--card);border-radius:16px;box-shadow:var(--ring);padding:24px}
.glass{background:var(--glass);backdrop-filter:blur(20px) saturate(140%);-webkit-backdrop-filter:blur(20px) saturate(140%);border-radius:16px;box-shadow:var(--ring)}
.figs{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
.figc{padding:20px;display:flex;flex-direction:column;gap:8px}
.figc .l{font:500 12px/16px 'Geist',sans-serif;color:var(--faint);display:flex;align-items:center;gap:8px}
.figc .n{font-size:48px;line-height:1.1;letter-spacing:-.02em;color:var(--ink)}
.figc .s{color:var(--muted)}
/* filter tabs (CpFilterTabs) */
.tabs{display:flex;gap:6px;flex-wrap:wrap}
.tab{height:36px;padding:0 12px;border:0;border-radius:8px;display:inline-flex;align-items:center;gap:6px;background:var(--card);color:var(--ink);font:500 14px/20px 'Geist',sans-serif;cursor:pointer;box-shadow:inset 0 0 0 1px var(--edge)}
.tab .i{color:var(--icon)}
.tab:hover{box-shadow:inset 0 0 0 1px var(--edgeH)}
.tab[aria-pressed=true]{font-weight:600;box-shadow:inset 0 0 0 1px var(--muted)}
.tab em{font-style:normal;font-size:13px;color:var(--faint)}
/* list rows (CpListRow) */
.list{display:flex;flex-direction:column;gap:2px}
.lrow{display:grid;grid-template-columns:32px minmax(0,1fr) 220px 150px 116px 16px;column-gap:12px;align-items:center;height:52px;margin:0 -12px;padding:0 12px;border-radius:8px;cursor:pointer;background:transparent}
.lrow:hover,.lrow:focus-visible{background:var(--card);box-shadow:var(--ring)}
.lrow[aria-selected=true]{background:var(--card);box-shadow:var(--ring)}
.lrow .rk{color:var(--faint)}
.lrow .nm{min-width:0}.lrow .nm b{display:block;font-weight:500;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.lrow .nm span{display:block;font-size:13px;line-height:16px;color:var(--faint);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.lrow .sg{display:flex;gap:6px;align-items:center;color:var(--icon)}
.lrow .sg .ok{color:var(--accentText)}.lrow .sg .wn{color:var(--warning)}
.lrow .sc{display:flex;align-items:center;gap:10px;font-weight:500;color:var(--muted)}
.lrow .sc span{width:24px;text-align:right}
.lrow .st{display:flex;align-items:center;gap:8px;font-weight:500;white-space:nowrap}
.lrow .st.off{color:var(--faint)}
.lrow>.i{color:var(--faint)}
.empty{display:flex;flex-direction:column;align-items:center;gap:12px;padding:56px 24px;text-align:center}
.empty .tile{width:48px;height:48px;border-radius:12px;background:var(--quiet);color:var(--accentText)}
.empty h2{font:600 22px/30px 'Geist',sans-serif;letter-spacing:-.015em}
/* dialog (CpDialog, D14 D16) */
.scrim{position:fixed;inset:0;z-index:20;background:var(--scrim);backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px);opacity:0;pointer-events:none}
.scrim.on{opacity:1;pointer-events:auto}
.dlg{position:fixed;z-index:21;left:50%;top:50%;width:640px;max-width:calc(100vw - 32px);max-height:calc(100vh - 48px);overflow:auto;padding:24px;border-radius:20px;background:var(--glass);backdrop-filter:blur(24px) saturate(140%);-webkit-backdrop-filter:blur(24px) saturate(140%);box-shadow:var(--float);transform:translate(-50%,-48%) scale(.98);opacity:0;pointer-events:none}
.dlg.on{transform:translate(-50%,-50%);opacity:1;pointer-events:auto}
.dlg h2{font:600 22px/30px 'Geist',sans-serif;letter-spacing:-.015em}
.dh{display:flex;align-items:flex-start;gap:16px}
.dh .big{font-size:48px;line-height:1.1;letter-spacing:-.02em;text-align:right}
.dh .big small{display:block;font:500 12px/16px 'Geist',sans-serif;color:var(--faint);letter-spacing:0}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
.facts{display:grid;grid-template-columns:1fr 1fr;gap:4px 24px;margin-top:20px}
.fact{display:flex;align-items:center;gap:12px;min-height:36px;color:var(--ink);min-width:0}
.fact .i{color:var(--icon)}.fact u{color:var(--accentText);text-decoration:none}a.fact:hover u{text-decoration:underline}.fact span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.fact.mut{color:var(--faint)}
.parts{display:grid;grid-template-columns:1fr 1fr;gap:10px 24px;margin-top:20px}
.part{display:flex;align-items:center;gap:10px;color:var(--muted);font-size:13px}.part em{font-style:normal;color:var(--faint);width:36px;text-align:right}.part .meter{margin-left:auto}
.stack{display:flex;flex-direction:column;gap:16px}.row{display:flex;align-items:center;gap:12px}
.g2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.note{display:flex;gap:8px;align-items:center;font-size:12px;line-height:16px;color:var(--faint)}
.foot2{display:flex;align-items:center;gap:12px;margin-top:24px}
/* step bar (run) */
.steps{display:grid;grid-template-columns:1fr 1fr 1fr;gap:16px;position:relative}
.step{display:flex;flex-direction:column;gap:16px;padding:20px;border-radius:16px;background:var(--card);box-shadow:var(--ring)}
.step[data-on=true]{box-shadow:inset 0 0 0 1px var(--accent),0 0 0 3px var(--glow)}
.step .hd{display:flex;align-items:center;gap:12px}
.step .tile{background:var(--quiet);color:var(--accentText);border-radius:10px;width:40px;height:40px}
.step h2{font:600 16px/24px 'Geist',sans-serif}.step p{color:var(--muted);font-size:13px;line-height:20px;min-height:40px}
.step .n{margin-left:auto;color:var(--faint);font-weight:500}
.state{display:flex;align-items:center;gap:8px;font-weight:500}
.log{margin:0;padding:16px;border-radius:8px;background:var(--sunken);color:var(--muted);font:12px/18px ui-monospace,Menlo,monospace;white-space:pre-wrap;max-height:300px;overflow:auto}
details summary{display:flex;align-items:center;gap:8px;cursor:pointer;font-weight:500;list-style:none;height:36px}
details summary::-webkit-details-marker{display:none}
details[open] summary .i{transform:rotate(180deg)}
/* settings */
.wrow{display:grid;grid-template-columns:minmax(0,1fr) 96px 96px;gap:16px;align-items:center}
.wrow label{color:var(--muted);font-weight:500}
.hd2{display:flex;align-items:center;gap:12px;margin-bottom:16px}.hd2 .i{color:var(--accentText)}.hd2 h2{font:600 16px/24px 'Geist',sans-serif}
.toast{position:fixed;left:50%;bottom:24px;z-index:30;display:flex;align-items:center;gap:10px;height:44px;padding:0 16px;border-radius:12px;background:var(--card);box-shadow:var(--float);font-weight:500;transform:translate(-50%,16px);opacity:0;pointer-events:none}
.toast.on{transform:translate(-50%,0);opacity:1}.toast .i{color:var(--success)}.toast.err .i{color:var(--danger)}
/* motion (D? R8): inside no-preference only */
@media (prefers-reduced-motion:no-preference){
.btn,.tab,.lrow,.field input,.field select,.field textarea,.nav,.sbox,.step{transition:background-color 200ms cubic-bezier(.2,.8,.2,1),box-shadow 200ms cubic-bezier(.2,.8,.2,1),color 200ms cubic-bezier(.2,.8,.2,1),transform 220ms cubic-bezier(.2,.8,.2,1)}
.btn:hover,.figc:hover{transform:translateY(-1px)}
.figc{transition:transform 220ms cubic-bezier(.2,.8,.2,1)}
.rail{transition:width 220ms cubic-bezier(.2,.8,.2,1)}.main{transition:margin 220ms cubic-bezier(.2,.8,.2,1)}
.nav .bar{transition:transform 220ms cubic-bezier(.2,.8,.2,1)}
.scrim{transition:opacity 220ms cubic-bezier(.2,.8,.2,1)}
.dlg{transition:opacity 220ms cubic-bezier(.2,.8,.2,1),transform 220ms cubic-bezier(.2,.8,.2,1)}
.toast{transition:opacity 220ms cubic-bezier(.2,.8,.2,1),transform 220ms cubic-bezier(.2,.8,.2,1)}
.meter i{transition:width 240ms cubic-bezier(.2,.8,.2,1)}
details summary .i{transition:transform 200ms cubic-bezier(.2,.8,.2,1)}
.lrow,.figc,.step,.card{animation:rise 240ms cubic-bezier(.2,.8,.2,1) both;animation-delay:var(--d,0ms)}
.prog.on i{animation:slide 1.4s cubic-bezier(.2,.8,.2,1) infinite}
.dot.live{animation:pulse 1.2s cubic-bezier(.2,.8,.2,1) infinite}
@keyframes rise{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
@keyframes slide{from{transform:translateX(-100%)}to{transform:translateX(430%)}}
@keyframes pulse{50%{box-shadow:0 0 0 4px var(--glow)}}
}
@media (max-width:900px){.figs,.steps{grid-template-columns:1fr}.lrow{grid-template-columns:32px minmax(0,1fr) 96px 16px}.lrow .sg,.lrow .st{display:none}.g2,.facts,.parts{grid-template-columns:1fr}.top{padding:0 16px}.content{padding:16px}}
"""

_I = {
    "list": '<path d="M4 6h16M4 12h16M4 18h10"/>',
    "play": '<path d="M8 5l11 7-11 7z"/>',
    "sliders": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4-4"/>',
    "moon": '<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"/>',
    "download": '<path d="M12 4v11M7.5 10.5 12 15l4.5-4.5M5 19h14"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "user": '<circle cx="12" cy="8.5" r="3.5"/><path d="M5 20a7 7 0 0 1 14 0"/>',
    "phone": '<path d="M6.5 4h3l1.5 4-2 1.5a10 10 0 0 0 5.5 5.5l1.5-2 4 1.5v3a2 2 0 0 1-2 2A15 15 0 0 1 4.5 6a2 2 0 0 1 2-2z"/>',
    "pin": '<path d="M12 21s6.5-5.5 6.5-11a6.5 6.5 0 0 0-13 0C5.5 15.5 12 21 12 21z"/><circle cx="12" cy="10" r="2.3"/>',
    "cal": '<rect x="4" y="5.5" width="16" height="14.5" rx="3"/><path d="M4 10h16M8.5 3.5v4M15.5 3.5v4"/>',
    "people": '<circle cx="9" cy="8.5" r="3.5"/><path d="M3 19.5a6 6 0 0 1 12 0"/><path d="M16 5.5a3.5 3.5 0 0 1 0 6.5M18 15a6 6 0 0 1 3 4.5"/>',
    "coin": '<circle cx="12" cy="12" r="8.5"/><path d="M14.5 9.5c-.5-1-1.5-1.5-2.5-1.5-1.4 0-2.5.8-2.5 2s1.1 1.7 2.5 2 2.5.8 2.5 2-1.1 2-2.5 2c-1.1 0-2-.5-2.5-1.5M12 6.5V8M12 16v1.5"/>',
    "globe": '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.5 2.5 3.5 5.5 3.5 8.5s-1 6-3.5 8.5c-2.5-2.5-3.5-5.5-3.5-8.5s1-6 3.5-8.5z"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    "swap": '<path d="M4 8h13M13 4l4 4-4 4M20 16H7M11 12l-4 4 4 4"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "copy": '<rect x="8.5" y="8.5" width="11" height="11" rx="2.5"/><path d="M15.5 8.5v-1a2 2 0 0 0-2-2h-6a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h1"/>',
    "x": '<path d="M6 6l12 12M18 6 6 18"/>',
    "chev": '<path d="m9 6 6 6-6 6"/>',
    "down": '<path d="m7 10 5 5 5-5"/>',
    "mail": '<rect x="3.5" y="5.5" width="17" height="13" rx="3"/><path d="m4 8 8 5.5L20 8"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.01"/>',
    "bolt": '<path d="M13 3 5 13.5h6L10 21l8-10.5h-6z"/>',
    "bars": '<path d="M5 20V10M12 20V4M19 20v-7"/>',
    "panel": '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="M9 5v14"/>',
    "target": '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="4"/>',
    "building": '<path d="M4 20V9l8-5 8 5v11"/><path d="M9 20v-6h6v6"/>',
    "scale": '<path d="M12 4v16M6 20h12M5 8h14M5 8l-2.5 6a3 3 0 0 0 5 0zM19 8l-2.5 6a3 3 0 0 0 5 0z"/>',
    "LinkedIn": '<path d="M16 8a6 6 0 0 1 6 6v7h-4v-7a2 2 0 0 0-4 0v7h-4v-7a6 6 0 0 1 6-6z"/><rect x="2" y="9" width="4" height="12"/><circle cx="4" cy="4" r="2"/>',
    "Facebook": '<path d="M18 2h-3a5 5 0 0 0-5 5v3H7v4h3v8h4v-8h3l1-4h-4V7a1 1 0 0 1 1-1h3z"/>',
    "X": '<path d="M4 4l11.7 16H20L8.3 4z"/><path d="M4 20l6.8-6.8M13.2 10.8 20 4"/>',
    "Instagram": '<rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><path d="M17.5 6.5h.01"/>',
    "YouTube": '<path d="M2.5 17a24 24 0 0 1 0-10 2 2 0 0 1 1.4-1.4 50 50 0 0 1 16.2 0A2 2 0 0 1 21.5 7a24 24 0 0 1 0 10 2 2 0 0 1-1.4 1.4 50 50 0 0 1-16.2 0A2 2 0 0 1 2.5 17"/><path d="m10 15 5-3-5-3z"/>',
    "TikTok": '<path d="M21 7.9V12a10 10 0 0 1-5-2v4.5a6.5 6.5 0 1 1-8-6.3v4.3a2.5 2.5 0 1 0 4 2V3h4.1A6 6 0 0 0 21 7.9z"/>',
}


def svg(n, s=16):
    return ('<svg class="i" width="%d" height="%d" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" '
            'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">%s</svg>' % (s, s, _I[n]))


BASE_JS = r"""
const I=window.__I__;
const ic=(n,s)=>`<svg class="i" width="${s||16}" height="${s||16}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${I[n]}</svg>`;
const $=id=>document.getElementById(id);
const esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const safeUrl=u=>{u=String(u||'').trim();if(!u)return '';if(!/^https?:\/\//i.test(u)){if(/^[a-z][a-z0-9+.-]*:/i.test(u))return '';u='http://'+u}return u};
const motion=matchMedia('(prefers-reduced-motion: no-preference)').matches;
const toast=(m,bad)=>{const t=$('toast');t.innerHTML=ic(bad?'info':'check')+esc(m);t.classList.toggle('err',!!bad);t.classList.add('on');clearTimeout(t._h);t._h=setTimeout(()=>t.classList.remove('on'),2200)};
(function(){const k='radar-theme',r=document.documentElement;
 const set=t=>{r.dataset.theme=t;try{localStorage.setItem(k,t)}catch(e){}};
 let t=new URLSearchParams(location.search).get('theme');try{t=t||localStorage.getItem(k)}catch(e){}
 r.dataset.theme=t||(matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light');
 try{if(localStorage.getItem('radar-slim')==='1')document.body.classList.add('slim')}catch(e){}
 document.addEventListener('click',e=>{if(e.target.closest('#theme'))set(r.dataset.theme==='dark'?'light':'dark');
  if(e.target.closest('#slim')){const s=document.body.classList.toggle('slim');try{localStorage.setItem('radar-slim',s?'1':'0')}catch(e){}}})})();
function countUp(el,to){if(!motion||!to){el.textContent=to;return}const t0=performance.now();(function f(t){const p=Math.min(1,(t-t0)/600),e=1-Math.pow(1-p,3);el.textContent=Math.round(to*e);if(p<1)requestAnimationFrame(f)})(t0)}
function fillMeters(root){root.querySelectorAll('.meter i[data-w]').forEach(i=>{i.style.width='0';requestAnimationFrame(()=>requestAnimationFrame(()=>i.style.width=i.dataset.w+'%'))})}
"""

LIST_JS = r"""
const D=window.__DATA__;let rows=D.rows,sel=-1,f='all',q='';
const FACT=D.factors;
const flt={all:r=>1,breakaway:r=>r.breakaway==='True',sec:r=>r.regulator==='SEC',state:r=>(r.regulator||'').startsWith('STATE'),todo:r=>!r.status||r.status==='new'};
const TABS=[['all','list','All'],['breakaway','swap','Breakaway'],['sec','scale','SEC'],['state','building','State'],['todo','mail','To contact']];
function tabs(){$('tabs').innerHTML=TABS.map(([k,i,l])=>`<button class="tab" data-f="${k}" aria-pressed="${k===f}">${ic(i)}${l}<em>${rows.filter(flt[k]).length}</em></button>`).join('')}
const stat={contacted:['done','Contacted'],skip:['off','Skipped']};
function view(){return rows.filter(r=>flt[f](r)&&(!q||(r.name+' '+r.founder_name+' '+r.city+' '+r.state).toLowerCase().includes(q)))}
function render(first){const v=view();
 $('rows').innerHTML=v.length?v.map((r,n)=>{const i=rows.indexOf(r),loc=[r.city,r.state].filter(Boolean).join(', '),s=stat[r.status]||['new','New'];
  const isS=(r.regulator||'').startsWith('STATE'),sg=(r.breakaway==='True'?'<span class="chip ok">Breakaway</span>':'')+`<span class="chip" title="${isS?'Registered with a state regulator':'Registered with the SEC'}">${isS?'State':'SEC'}</span>`+(r.maybe_not_new==='True'?'<span class="chip warn" title="CRD number looks older than the registration date">Older</span>':'');
  return `<div class="lrow" role="button" tabindex="0" data-i="${i}" aria-selected="${i===sel}" style="--d:${first?Math.min(n,14)*18:0}ms"><span class="rk">${esc(r.rank)}</span>
  <div class="nm"><b>${esc(r.name)}</b><span>${esc([loc,r.founder_name].filter(Boolean).join(' · ')||'—')}</span></div><div class="sg">${sg}</div>
  <div class="sc"><span>${esc(r.score)}</span><span class="meter"><i data-w="${Math.min(100,+r.score||0)}"></i></span></div>
  <div class="st ${s[0]==='off'?'off':''}"><i class="dot ${s[0]}"></i>${s[1]}</div>${ic('chev')}</div>`}).join('')
  :`<div class="empty">${ic('search',24)}<p>No firms match</p></div>`;
 fillMeters($('rows'))}
function parts(r){let p={};try{p=JSON.parse(r.score_parts||'{}')}catch(e){}return p}
function open_(i){sel=i;history.replaceState(null,'','#'+rows[i].crd);const r=rows[i],loc=[r.city,r.state].filter(Boolean).join(', '),p=parts(r),w=D.weights,site=safeUrl(r.website),li=safeUrl(r.linkedin_search),so=(r.socials||'').split('; ').map(x=>{const k=x.indexOf(': ');return [x.slice(0,k),safeUrl(x.slice(k+2))]}).filter(x=>x[0]&&x[1]);
 const fact=(n,v)=>`<div class="fact${v?'':' mut'}" title="${n}">${ic(n==='user'?'user':n)}<span>${esc(v||'—')}</span></div>`;
 $('dlg').innerHTML=`<div class="dh"><div style="min-width:0;flex:1"><h2>${esc(r.name)}</h2>
  <div class="chips">${r.breakaway==='True'?`<span class="chip ok">Breakaway · ${esc(r.prior_firm||'large BD')}</span>`:''}<span class="chip">${esc((r.regulator||'').replace(/^STATE[-:]/,''))}</span>${r.maybe_not_new==='True'?`<span class="chip warn">Older</span>`:''}</div></div>
  <div class="fig big" title="Fit score"><span id="bign">0</span><small>Rank ${esc(r.rank)}</small></div><button class="btn ghost ico" id="x" aria-label="Close">${ic('x')}</button></div>
 <div class="facts">${fact('user',r.founder_name)}${fact('phone',r.phone)}${fact('pin',loc)}${fact('cal',r.reg_date)}${fact('people',r.employees?r.employees+' staff':'')}${fact('coin',+r.aum>0?'$'+(+r.aum).toLocaleString():'')}</div>
 <div class="row" style="margin-top:8px">${site?`<a class="btn sm" href="${esc(site)}" target=_blank rel=noopener>${ic('globe')}Website</a>`:''}${li?`<a class="btn sm" href="${esc(li)}" target=_blank rel=noopener>${ic('link')}LinkedIn</a>`:''}${so.length?`<button type="button" class="btn sm" id="soc" aria-expanded="false" aria-controls="socl">${ic('people')}Socials (${so.length})</button>`:''}</div>
 ${so.length?`<div class="facts hide" id="socl" style="margin-top:8px">${so.map(([n,u])=>`<a class="fact" href="${esc(u)}" target=_blank rel=noopener title="${esc(u)}">${ic(I[n]?n:'link')}<span><u>${esc(n)}</u></span></a>`).join('')}</div>`:''}
 ${Object.keys(p).length?'<div class="parts">'+FACT.map(([k,n])=>p[k]==null?'':`<div class="part">${n}<span class="meter"><i data-w="${Math.round(100*p[k]/(w[k]||1))}"></i></span><em>${p[k]}/${w[k]}</em></div>`).join('')+'</div>':''}
 <form id="df" class="stack" style="margin-top:24px"><div class="field"><label for="su">Subject</label><input id="su" name="subject" value="${esc(r.draft_subject)}"></div>
 <div class="field"><label for="bo">Email</label><textarea id="bo" name="body" placeholder="${r.draft_body?'':'No draft outside the top '+D.draftN}">${esc(r.draft_body)}</textarea></div>
 <div class="g2"><div class="field"><label for="em">To</label><div class="row" style="gap:8px"><input id="em" name="email" value="${esc(r.email)}" placeholder="name@firm.com"><button type="button" class="btn ico" id="fe" title="Find on the firm's site" aria-label="Find email on the firm's site">${ic('search')}</button></div><div class="chips" id="fr" style="margin-top:0"></div></div>
 <div class="field"><label for="es">Found at</label><input id="es" name="email_source" value="${esc(r.email_source)}" placeholder="https://…/contact"></div></div>
 <div class="g2"><div class="field"><label for="st">Status</label><span class="sel"><select id="st" name="status"><option value="new">New</option><option value="contacted">Contacted</option><option value="skip">Skip</option></select>${ic('down')}</span></div></div>
 <div class="note">${ic('info',14)}Verify facts. Add postal address and opt-out before sending.</div>
 <div class="foot2"><button type="button" class="btn ghost" id="copy">${ic('copy')}Copy</button><span class="sp"></span><button class="btn pri">${ic('check')}Save</button></div></form>`;
 $('st').value=r.status||'new';$('x').onclick=close_;
 if(so.length)$('soc').onclick=()=>{const o=$('socl').classList.toggle('hide');$('soc').setAttribute('aria-expanded',!o)};
 $('df').onsubmit=async e=>{e.preventDefault();const fd=new URLSearchParams(new FormData($('df')));fd.set('crd',r.crd);
  const res=await fetch('/save',{method:'POST',body:fd});if(res.ok){for(const [k,v] of fd)r[k]=v;r.draft_subject=fd.get('subject');r.draft_body=fd.get('body');tabs();render();toast('Saved')}else toast('Save failed')};
 $('fe').onclick=async()=>{const b=$('fe');b.disabled=true;try{const j=await (await fetch('/find_email',{method:'POST',body:new URLSearchParams({crd:r.crd})})).json();
  $('fr').innerHTML=j.found&&j.found.length?j.found.map(x=>`<button type="button" class="chip ${x.kind==='generic'?'':'ok'}" data-e="${esc(x.email)}" data-s="${esc(x.source)}" title="${esc(x.source)}">${esc(x.email)}</button>`).join(''):`<span class="note">${j.site?'None published on their site':'No website on file'}</span>`;
  }catch(e){toast('Lookup failed')}b.disabled=false};
 $('fr').onclick=e=>{const c=e.target.closest('[data-e]');if(c){$('em').value=c.dataset.e;$('es').value=c.dataset.s}};
 $('copy').onclick=async()=>{const x=$('df');try{await navigator.clipboard.writeText('Subject: '+x.subject.value+'\n\n'+x.body.value);toast('Copied')}catch(e){toast('Copy blocked')}};
 $('dlg').scrollTop=0;$('dlg').classList.add('on');$('scrim').classList.add('on');countUp($('bign'),+r.score||0);fillMeters($('dlg'));render();setTimeout(()=>$('su').focus({preventScroll:true}),60)}
function close_(){if(sel<0)return;const i=sel;sel=-1;history.replaceState(null,'',location.pathname);$('dlg').classList.remove('on');$('scrim').classList.remove('on');render();const el=document.querySelector(`.lrow[data-i="${i}"]`);if(el)el.focus()}
$('rows').addEventListener('click',e=>{const t=e.target.closest('.lrow[data-i]');if(t)open_(+t.dataset.i)});
$('rows').addEventListener('keydown',e=>{const t=e.target.closest('.lrow[data-i]');if(!t)return;
 if(e.key==='Enter'||e.key===' '){e.preventDefault();open_(+t.dataset.i)}else if(e.key==='ArrowDown'&&t.nextElementSibling){e.preventDefault();t.nextElementSibling.focus()}else if(e.key==='ArrowUp'&&t.previousElementSibling){e.preventDefault();t.previousElementSibling.focus()}});
$('scrim').onclick=close_;
document.addEventListener('keydown',e=>{if(e.key==='Escape')close_();if(e.key==='/'&&!/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)){e.preventDefault();$('q').focus()}});
$('q').oninput=e=>{q=e.target.value.toLowerCase().trim();render()};
$('tabs').addEventListener('click',e=>{const b=e.target.closest('.tab');if(b){f=b.dataset.f;tabs();render()}});
document.querySelectorAll('[data-count]').forEach(el=>countUp(el,+el.dataset.count));
tabs();render(true);
const h0=location.hash.slice(1);if(h0){const i=rows.findIndex(r=>r.crd===h0);if(i>=0)open_(i)}
"""

RUN_JS = r"""
let was=false;const FETCH=window.__DATA__.fetchJobs;
async function poll(){try{const j=await (await fetch('/api/job')).json();const log=$('log');const stick=log.scrollTop+log.clientHeight>=log.scrollHeight-20;
 log.textContent=j.log||'Nothing run yet.';if(stick)log.scrollTop=log.scrollHeight;
 $('state').innerHTML=j.running?'<i class="dot live"></i>Running':j.error?`<span class="chip warn">${ic('info',14)}${esc(j.error)}</span>`:'<i class="dot off"></i>Idle';
 $('prog').classList.toggle('on',j.running);
 document.querySelectorAll('[data-job]').forEach(b=>b.disabled=j.running);
 document.querySelectorAll('.step').forEach(s=>s.dataset.on=j.running&&s.dataset.script===j.step);
 if(was&&!j.running)toast(j.error||'Finished',!!j.error);was=j.running}catch(e){}}
const C=$('contact'),note=()=>$('cnote').classList.toggle('hide',!!C.value.trim());
try{C.value=localStorage.getItem('radar-contact')||''}catch(e){}note();
C.oninput=()=>{note();try{localStorage.setItem('radar-contact',C.value.trim())}catch(e){}};
document.querySelectorAll('[data-job]').forEach(b=>b.onclick=async()=>{const contact=C.value.trim();
 if(FETCH.includes(b.dataset.job)&&(!contact||!C.checkValidity())){toast(contact?'Contact email looks wrong':'Add a contact email to fetch',1);C.focus();return}
 const fd=new URLSearchParams({job:b.dataset.job,days:$('days').value||'30',contact});
 const r=await fetch('/start',{method:'POST',body:fd});if(!r.ok)toast((await r.json().catch(()=>({}))).error||'Could not start',1);poll()});
poll();setInterval(poll,1000);
"""

SET_JS = r"""
document.querySelectorAll('input[data-w]').forEach(inp=>{const m=document.querySelector('[data-m="'+inp.dataset.w+'"]');
 const u=()=>{m.style.width=Math.max(0,Math.min(100,+inp.value||0))+'%'};inp.addEventListener('input',u);m.dataset.w=Math.max(0,Math.min(100,+inp.value||0))});
fillMeters(document);
"""


def page(title, active, body, script="", data=None, tools="", icon="list"):
    nav = "".join('<a class="nav" href="%s" title="%s" %s><span class="bar"></span>%s<span class="lb">%s</span></a>'
                  % (h, t, 'aria-current="page"' if k == active else "", svg(i, 17), t)
                  for k, h, i, t in (("list", "/", "list", "Ranked"), ("run", "/run", "play", "Run"), ("settings", "/settings", "sliders", "Settings")))
    head = ('<!doctype html><html lang=en data-theme=light><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">'
            '<title>%s · RIA Radar</title><link rel=preconnect href="https://fonts.googleapis.com"><link rel=preconnect href="https://fonts.gstatic.com" crossorigin>'
            '<link rel=stylesheet href="https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600&family=Urbanist:wght@300;400;500&display=swap"><style>%s</style>' % (title, CSS))
    shell = ('<div class="bloom a"></div><div class="bloom b"></div><div class="bloom c"></div>'
             '<aside class="rail"><div class="brand"><span class="tile">R</span><span class="lb">RIA Radar</span></div><nav>%s</nav>'
             '<div class="foot"><button class="nav" id="theme" type="button" title="Theme">%s<span class="lb">Theme</span></button>'
             '<button class="nav colbtn" id="slim" type="button" title="Collapse">%s<span class="lb">Collapse</span></button></div></aside>'
             '<div class="main"><header class="top"><h1>%s%s</h1>%s<span class="sp"></span><span id="topx"></span></header>'
             '<div class="content">%s</div></div><div class="toast" id="toast" role="status"></div>'
             % (nav, svg("moon", 17), svg("panel", 17), svg(icon, 17), title, tools, body))
    d = "<script>window.__DATA__=%s</script>" % jdump(data) if data is not None else ""
    return (head + "<body>" + shell + d + "<script>window.__I__=" + jdump(_I) + "</script><script>" + BASE_JS + script + "</script>").encode()


# ----------------------------------------------------------------------------- views
def view_list():
    rs = read_csv("05_ranked_with_drafts.csv")
    if not rs:
        body = ('<div class="card empty"><span class="tile">%s</span><h2>No results yet</h2>'
                '<a class="btn pri" href="/run">%s Run</a></div>' % (svg("target", 24), svg("play")))
        return page("Ranked", "list", body)
    cand = len(read_csv("02_candidates.csv"))
    brk = sum(1 for r in rs if r.get("breakaway") == "True")
    drafts = sum(1 for r in rs if r["draft_body"])
    cfg = json.load(open(CFG))

    def fig(i, label, n, sub, d):
        return ('<div class="glass figc" style="--d:%dms"><div class="l">%s%s</div><div class="fig n" data-count="%d">%d</div><div class="s">%s</div></div>'
                % (d, svg(i), label, n, n, sub))
    body = ('<div class="figs">%s%s%s</div><div class="tabs" id="tabs" role="group" aria-label="Filter"></div><div class="list" id="rows"></div>'
            '<div class="scrim" id="scrim"></div><div class="dlg" id="dlg" role="dialog" aria-modal="true" aria-label="Firm"></div>'
            % (fig("target", "Ranked", len(rs), "of %d candidates" % cand, 0), fig("swap", "Breakaway", brk, "left a large broker-dealer", 60),
               fig("mail", "Drafted", drafts, "ready to review", 120)))
    tools = ('<label class="sbox">%s<input id="q" type="search" placeholder="Search" aria-label="Search"><kbd>/</kbd></label>' % svg("search"))
    data = {"rows": rs, "factors": FACTORS, "weights": cfg["weights"], "draftN": cfg["draft_top_n"]}
    page_html = page("Ranked", "list", body, LIST_JS, data, tools, "list")
    return page_html.replace(b'<span id="topx"></span>', ('<a class="btn ghost ico" href="/export" title="Export CSV" aria-label="Export CSV">%s</a>' % svg("download")).encode())


def view_run():
    steps = [("fetch_new_rias.py", "download", "Fetch", "SEC, state and people feeds", "fetch"),
             ("rank_and_draft.py", "bars", "Score", "Rank and draft, no web", "rank_fast"),
             ("rank_and_draft.py", "globe", "Enrich", "Add websites, about 4 min", "rank_web")]
    cards = "".join('<div class="step" data-script="%s" style="--d:%dms"><div class="hd"><span class="tile">%s</span><h2>%s</h2><span class="n">%d</span></div>'
                    '<p>%s</p><button class="btn" data-job="%s">%s Run</button></div>'
                    % (sc, i * 60, svg(ic, 20), t, i + 1, d, j, svg("play")) for i, (sc, ic, t, d, j) in enumerate(steps))
    body = ('<div class="stack"><div class="row"><div class="field" style="width:140px"><label for="days">Days</label><input id="days" type="number" min="1" max="365" value="30"></div>'
            '<div class="field" style="width:280px"><label for="contact">Contact email</label><input id="contact" type="email" autocomplete="email" placeholder="you@company.com"></div>'
            '<span class="sp"></span><span class="state" id="state"></span><button class="btn pri" data-job="all_fast">%s Run all</button></div>'
            '<div class="note" id="cnote">%sFetch needs a contact email. The SEC asks for one on downloads; it stays in this browser.</div></div>'
            '<div class="steps">%s</div><div class="card"><details><summary>%s Log</summary><pre class="log" id="log" role="log" aria-live="polite">Nothing run yet.</pre></details></div>'
            % (svg("bolt"), svg("info", 14), cards, svg("down")))
    return page("Run", "run", body, RUN_JS, {"fetchJobs": FETCH_JOBS}, '<span class="prog" id="prog"><i></i></span>', "play")


def view_settings(saved=False):
    c = json.load(open(CFG))
    e = lambda s: str(s).replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
    w = "".join('<div class="wrow"><label for="w_%s">%s</label><span class="meter" style="width:100%%"><i data-m="%s" data-w="%s"></i></span>'
                '<input class="inp" id="w_%s" type="number" min="0" max="100" name="w_%s" value="%s" data-w="%s"></div>'
                % (k, n, k, c["weights"][k], k, k, c["weights"][k], k) for k, n in FACTORS)
    hd = lambda i, t: '<div class="hd2">%s<h2>%s</h2></div>' % (svg(i, 20), t)
    body = ('<form method="post" action="/settings" class="stack" style="max-width:720px">'
            '<div class="card">%s<div class="stack"><div class="field"><label for="sn">Sender</label><input id="sn" type="text" name="sender_name" value="%s"></div>'
            '<div class="field"><label for="ol">Pravar one-liner</label><textarea id="ol" name="pravar_one_liner" style="min-height:88px" placeholder="One true sentence about Pravar">%s</textarea></div></div></div>'
            '<div class="card">%s<div class="stack">%s</div></div>'
            '<div class="card">%s<div class="stack"><div class="field"><label for="cu">Custodians</label><input id="cu" type="text" name="custodians" value="%s"></div>'
            '<div class="g2"><div class="field"><label for="a1">AUM min ($)</label><input id="a1" type="number" name="aum_min" value="%s"></div>'
            '<div class="field"><label for="a2">AUM max ($)</label><input id="a2" type="number" name="aum_max" value="%s"></div></div></div></div>'
            '<div class="row"><button class="btn pri">%s Save</button></div></form>'
            % (hd("mail", "Email"), e(c["sender_name"]), e(c["pravar_one_liner"]), hd("sliders", "Weights"), w,
               hd("target", "Targets"), e(", ".join(c["preferred_custodians"])), c["aum_band"]["target_min"], c["aum_band"]["target_max"], svg("check")))
    return page("Settings", "settings", body, SET_JS + ("toast('Saved')" if saved else ""), None, "", "sliders")



# ----------------------------------------------------------------------------- server
class H(BaseHTTPRequestHandler):
    def send(self, body, code=200, ctype="text/html; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/":
            self.send(view_list())
        elif u.path == "/run":
            self.send(view_run())
        elif u.path == "/settings":
            self.send(view_settings("saved" in u.query))
        elif u.path == "/api/job":
            with lock:
                self.send(json.dumps(job).encode(), ctype="application/json", extra={"Cache-Control": "no-store"})
        elif u.path == "/export":
            f = os.path.join(OUT, "05_ranked_with_drafts.csv")
            self.send(open(f, "rb").read() if os.path.exists(f) else b"", ctype="text/csv",
                      extra={"Content-Disposition": "attachment; filename=ranked_with_drafts.csv"})
        else:
            self.send(b"not found", 404, "text/plain")

    def do_POST(self):
        # Any page the person visits could post here; browsers always send Origin on cross-site POSTs.
        port = self.server.server_address[1]
        if self.headers.get("Origin") not in (None, "http://127.0.0.1:%d" % port, "http://localhost:%d" % port):
            self.send(b"cross-origin request refused", 403, "text/plain")
            return
        n = int(self.headers.get("Content-Length") or 0)
        f = {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode(), keep_blank_values=True).items()}
        p = urlparse(self.path).path
        if p == "/start":
            days = f.get("days", "30") if f.get("days", "30").isdigit() else "30"
            contact = f.get("contact", "").strip()
            if f.get("job") in FETCH_JOBS and not EMAIL.fullmatch(contact):
                self.send(jdump({"error": "Add a valid contact email to fetch" if contact else "Add a contact email to fetch"}).encode(),
                          400, "application/json")
                return
            fetch = ["fetch_new_rias.py", "--days", days, "--contact=" + contact]   # "=" so a leading "-" can't read as a flag
            fast, web = ["rank_and_draft.py", "--no-web"], ["rank_and_draft.py"]
            cmds = {"fetch": [fetch], "rank_fast": [fast], "rank_web": [web], "all_fast": [fetch, fast]}.get(f.get("job"))
            ok = bool(cmds) and run_job(f["job"], cmds)
            self.send(jdump({} if ok else {"error": "Already running" if cmds else "Unknown job"}).encode(), 200 if ok else 409, "application/json")
        elif p == "/find_email":
            import rank_and_draft as rd
            row = next((r for r in read_csv("05_ranked_with_drafts.csv") if r["crd"] == f.get("crd")), None)
            if not row:
                self.send(b"{}", 404, "application/json")
                return
            found = rd.find_emails(row.get("website", ""), row.get("founder_name", ""))
            self.send(jdump({"found": [{"email": e, "source": u, "kind": k} for e, u, k in found[:6]],
                             "site": bool(row.get("website"))}).encode(), 200, "application/json")
        elif p == "/save":
            rs, hit = read_csv("05_ranked_with_drafts.csv"), False
            for r in rs:
                if r["crd"] == f.get("crd"):
                    hit = True
                    for k, col in (("subject", "draft_subject"), ("body", "draft_body"), ("email", "email"),
                                   ("email_source", "email_source"), ("status", "status")):
                        if k in f:
                            # rank_and_draft keeps an edited draft on re-runs. Forms send textarea newlines as \r\n.
                            if col.startswith("draft_") and f[k].replace("\r\n", "\n") != r.get(col, "").replace("\r\n", "\n"):
                                r["draft_edited"] = "True"
                            r[col] = f[k]
            if hit:
                save_rows(rs)
            self.send(b"{}", 200 if hit else 404, "application/json")
        elif p == "/settings":
            c = json.load(open(CFG))
            c["sender_name"] = f.get("sender_name", "").strip() or c["sender_name"]   # drafts are signed, so never blank
            c["pravar_one_liner"] = f.get("pravar_one_liner", "").strip()
            c["preferred_custodians"] = [x.strip() for x in f.get("custodians", "").split(",") if x.strip()]
            try:
                for k, _ in FACTORS:
                    c["weights"][k] = max(0, min(100, int(f["w_" + k])))
                c["aum_band"]["target_min"], c["aum_band"]["target_max"] = int(f["aum_min"]), int(f["aum_max"])
            except (ValueError, KeyError):
                self.send(b"Weights and AUM must be whole numbers.", 400, "text/plain")
                return
            json.dump(c, open(CFG, "w"), indent=2)
            self.send(b"", 303, extra={"Location": "/settings?saved=1"})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print("New RIA Radar at http://127.0.0.1:%d" % PORT)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
