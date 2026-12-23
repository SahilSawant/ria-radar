#!/usr/bin/env python3
"""Local UI for New RIA Radar.  python app.py  ->  http://127.0.0.1:8765  (standard library only)"""
import csv
import html
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "out")
CFG = os.path.join(HERE, "config.json")
PORT = int(os.environ.get("PORT", 8765))
job = {"name": "", "running": False, "log": ""}
lock = threading.Lock()


def run_job(name, cmds):
    def go():
        for c in cmds:
            with lock:
                job["log"] += "$ %s\n" % " ".join(c)
            p = subprocess.Popen([sys.executable] + c, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            for line in p.stdout:
                with lock:
                    job["log"] += line
            p.wait()
        with lock:
            job["running"] = False
            job["log"] += "-- finished --\n"
    with lock:
        if job["running"]:
            return False
        job.update(name=name, running=True, log="")
    threading.Thread(target=go, daemon=True).start()
    return True


def rows():
    p = os.path.join(OUT, "05_ranked_with_drafts.csv")
    return list(csv.DictReader(open(p, encoding="utf-8"))) if os.path.exists(p) else []


def save_rows(rs):
    p = os.path.join(OUT, "05_ranked_with_drafts.csv")
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rs[0].keys()))
        w.writeheader()
        w.writerows(rs)


CSS = """body{font:15px system-ui;margin:0;color:#1a1a1a;background:#fafafa}header{background:#fff;border-bottom:1px solid #e3e3e3;padding:.8rem 1.5rem;display:flex;gap:1rem;align-items:center}
header b{font-size:17px}main{max-width:1050px;margin:1.2rem auto;padding:0 1.5rem}button,.btn{font:inherit;padding:.4rem .9rem;border:1px solid #bbb;border-radius:6px;background:#fff;cursor:pointer;text-decoration:none;color:inherit}
button.p{background:#1a1a1a;color:#fff;border-color:#1a1a1a}table{width:100%;border-collapse:collapse;background:#fff;border:1px solid #e3e3e3;border-radius:8px}
th,td{text-align:left;padding:.5rem .7rem;border-bottom:1px solid #eee}th{font-size:12px;text-transform:uppercase;color:#666}tr.r{cursor:pointer}tr.r:hover{background:#f4f7fb}
.sc{font-weight:700}.b{background:#e8f3ec;color:#1f6b3b;font-size:12px;padding:1px 7px;border-radius:9px}.m{color:#666;font-size:13px}
.d{display:none;background:#f7f7f7}.d td{padding:1rem}pre,textarea,input[type=text]{font:inherit;width:100%;box-sizing:border-box;white-space:pre-wrap}
textarea,input[type=text]{padding:.5rem;border:1px solid #ccc;border-radius:6px}pre{background:#fff;border:1px solid #e3e3e3;border-radius:6px;padding:.7rem}
.card{background:#fff;border:1px solid #e3e3e3;border-radius:8px;padding:1rem;margin-bottom:1rem}.log{background:#111;color:#cfc;padding:.8rem;border-radius:6px;max-height:300px;overflow:auto;font:12px ui-monospace,monospace;white-space:pre-wrap}"""


def page(body, title="New RIA Radar"):
    nav = "<a class=btn href='/'>Ranked list</a><a class=btn href='/run'>Run pipeline</a><a class=btn href='/settings'>Settings</a>"
    return ("<!doctype html><meta charset=utf-8><title>%s</title><style>%s</style><header><b>New RIA Radar</b>%s</header><main>%s</main>"
            % (title, CSS, nav, body)).encode()


def view_list():
    rs = rows()
    if not rs:
        return page("<div class=card>No results yet. Go to <a href='/run'>Run pipeline</a>.</div>")
    e = html.escape
    q = ["<p class=m>%d firms ranked. Click a row for details and the draft email. Fill in the email by hand from the firm's site "
         "and save the source link. Don't guess or scrape addresses.</p><p><a class=btn href='/export'>Download CSV</a></p>"
         "<table><tr><th>#<th>Score<th>Firm<th>Where<th>Registered<th>Why they fit</tr>" % len(rs)]
    for i, r in enumerate(rs):
        loc = ", ".join(x for x in (r["city"], r["state"]) if x)
        q.append("<tr class=r onclick=\"t(%d)\"><td>%s<td class=sc>%s<td><b>%s</b><td>%s<td>%s<td>%s</tr>"
                 % (i, e(r["rank"]), e(r["score"]), e(r["name"]), e(loc), e(r["reg_date"]), e(r["why_they_fit"])))
        link = lambda u, t: "<a href='%s' target=_blank>%s</a>" % (e(u), t) if u else ""
        det = ("<p class=m>Founder: <b>%s</b> &middot; Phone: %s &middot; %s %s &middot; Staff: %s &middot; CRD %s</p>"
               % (e(r["founder_name"] or "unknown"), e(r["phone"]), link(r["website"], "Website"), link(r["linkedin_search"], "LinkedIn"),
                  e(r["employees"]), e(r["crd"])))
        draft = ("<form method=post action='/save'><input type=hidden name=crd value='%s'>"
                 "<p><input type=text name=subject value='%s'></p><p><textarea name=body rows=9>%s</textarea></p>"
                 % (e(r["crd"]), e(r["draft_subject"], True), e(r["draft_body"]))
                 if r["draft_body"] else "<form method=post action='/save'><input type=hidden name=crd value='%s'><p class=m>No draft (outside top N).</p>" % e(r["crd"]))
        draft += ("<p><input type=text name=email placeholder='Email (copied by hand)' value='%s'></p>"
                  "<p><input type=text name=email_source placeholder='Page where you found it' value='%s'></p>"
                  "<button class=p>Save</button></form>" % (e(r["email"], True), e(r["email_source"], True)))
        q.append("<tr class=d id=d%d><td colspan=6>%s%s</tr>" % (i, det, draft))
    q.append("</table><script>function t(i){var d=document.getElementById('d'+i);d.style.display=d.style.display=='table-row'?'none':'table-row'}</script>")
    return page("".join(q))


def view_run():
    with lock:
        running, log = job["running"], job["log"]
    refresh = "<meta http-equiv=refresh content=2>" if running else ""
    body = (refresh + "<div class=card><h3>Run</h3><p class=m>Download and filter run in ~15 s once files are cached. "
            "Rank &amp; draft without website fetches is instant; with them it takes ~4 min.</p>"
            "<form method=post action='/start'><label>Window (days) <input type=text name=days value=30 style='width:4rem'></label> "
            "<button name=job value=fetch %(d)s>1. Fetch &amp; filter</button> "
            "<button name=job value=rank_fast %(d)s>2. Score &amp; draft (no website fetch)</button> "
            "<button name=job value=rank_web %(d)s>2. Score &amp; draft (with websites)</button> "
            "<button class=p name=job value=all_fast %(d)s>Run everything (fast)</button></form></div>"
            "<div class=card><h3>%(s)s</h3><div class=log>%(l)s</div></div>"
            % {"d": "disabled" if running else "", "s": "Running: " + html.escape(job["name"]) if running else "Log", "l": html.escape(log) or "Nothing run yet."})
    return page(body)


def view_settings(msg=""):
    c = json.load(open(CFG))
    e = html.escape
    body = ("<div class=card><h3>Settings</h3>%s<form method=post action='/settings'>"
            "<p>Sender name<br><input type=text name=sender_name value='%s'></p>"
            "<p>Pravar one-liner (used in every email)<br><textarea name=pravar_one_liner rows=3>%s</textarea></p>"
            "<p>Weights (JSON)<br><textarea name=weights rows=3>%s</textarea></p>"
            "<p>Preferred custodians (comma separated)<br><input type=text name=custodians value='%s'></p>"
            "<p>Target AUM, min and max ($)<br><input type=text name=aum_min value='%s' style='width:12rem'> "
            "<input type=text name=aum_max value='%s' style='width:12rem'></p>"
            "<button class=p>Save settings</button> <span class=m>Then re-run step 2 to apply.</span></form></div>"
            % ("<p class=b>%s</p>" % msg if msg else "", e(c["sender_name"], True), e(c["pravar_one_liner"]), e(json.dumps(c["weights"])),
               e(", ".join(c["preferred_custodians"]), True), c["aum_band"]["target_min"], c["aum_band"]["target_max"]))
    return page(body)


class H(BaseHTTPRequestHandler):
    def send(self, body, code=200, ctype="text/html; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, to):
        self.send(b"", 303, extra={"Location": to})

    def do_GET(self):
        p = urlparse(self.path).path
        if p == "/":
            self.send(view_list())
        elif p == "/run":
            self.send(view_run())
        elif p == "/settings":
            self.send(view_settings())
        elif p == "/export":
            f = os.path.join(OUT, "05_ranked_with_drafts.csv")
            self.send(open(f, "rb").read() if os.path.exists(f) else b"", ctype="text/csv",
                      extra={"Content-Disposition": "attachment; filename=ranked_with_drafts.csv"})
        else:
            self.send(b"not found", 404, "text/plain")

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        f = {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode()).items()}
        p = urlparse(self.path).path
        if p == "/start":
            days = str(int(f.get("days") or 30)) if (f.get("days") or "30").isdigit() else "30"
            fetch = ["fetch_new_rias.py", "--days", days]
            fast, web = ["rank_and_draft.py", "--no-web"], ["rank_and_draft.py"]
            cmds = {"fetch": [fetch], "rank_fast": [fast], "rank_web": [web], "all_fast": [fetch, fast]}.get(f.get("job"))
            if cmds:
                run_job(f["job"], cmds)
            self.redirect("/run")
        elif p == "/save":
            rs = rows()
            for r in rs:
                if r["crd"] == f.get("crd"):
                    for k, col in (("subject", "draft_subject"), ("body", "draft_body"), ("email", "email"), ("email_source", "email_source")):
                        if k in f:
                            r[col] = f[k]
            if rs:
                save_rows(rs)
            self.redirect("/")
        elif p == "/settings":
            c = json.load(open(CFG))
            c["sender_name"] = f.get("sender_name", c["sender_name"]).strip()
            c["pravar_one_liner"] = f.get("pravar_one_liner", "").strip()
            c["preferred_custodians"] = [x.strip() for x in f.get("custodians", "").split(",") if x.strip()]
            try:
                c["weights"] = {k: int(v) for k, v in json.loads(f["weights"]).items()}
                c["aum_band"]["target_min"], c["aum_band"]["target_max"] = int(f["aum_min"]), int(f["aum_max"])
            except (ValueError, KeyError):
                self.send(view_settings("Could not save: weights must be JSON and AUM must be numbers."))
                return
            json.dump(c, open(CFG, "w"), indent=2)
            self.send(view_settings("Saved."))

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print("New RIA Radar at http://127.0.0.1:%d" % PORT)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
