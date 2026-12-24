"""The review page. Run `python app.py`, then open http://localhost:8765"""
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import config
import run
import store
import writer

ESC = lambda value: html.escape(str(value if value not in (None, "") else "—"))
FIELD = {"name": "Name", "parent_id": "Parent", "billing_street": "Street", "billing_city": "City",
         "billing_state": "State", "billing_zip": "Zip", "care_type": "Care type", "phone": "Phone", "status": "Status",
         "note": "Note", "duplicate_of_account": "Duplicate of", "chow_current_account": "Linked new account"}
STYLE = """
body{font:15px/1.5 system-ui,sans-serif;margin:0;background:#f4f5f7;color:#1c2430}
header{background:#1f3864;color:#fff;padding:14px 24px;display:flex;gap:20px;align-items:center;flex-wrap:wrap}
header h1{font-size:19px;margin:0 auto 0 0}header a{color:#fff}header a.on{font-weight:700;text-underline-offset:5px}
main{max-width:980px;margin:20px auto;padding:0 16px}
.msg{background:#fff7d6;border:1px solid #e6d58a;padding:10px 14px;border-radius:6px}
.group{display:flex;justify-content:space-between;align-items:center;margin:26px 0 8px}h2{font-size:17px;margin:0}
.card{background:#fff;border:1px solid #dcdfe4;border-radius:8px;padding:16px 18px;margin-bottom:14px}
h3{margin:0 0 6px;font-size:17px}.tag{font-size:12px;background:#fde9c8;color:#6b4300;padding:2px 8px;border-radius:10px}
table{border-collapse:collapse;width:100%;margin:10px 0}td,th{border:1px solid #e3e6ea;padding:5px 9px;text-align:left;font-size:14px}
th{background:#f4f5f7}.diff{background:#ffd9dc}ul{margin:6px 0;padding-left:20px}.write{background:#eef4ff;padding:8px 12px;border-radius:6px}
form{display:inline}button{font:inherit;border:0;border-radius:6px;padding:8px 16px;cursor:pointer;background:#e4e7ec}
.yes{background:#1d7a3e;color:#fff}.no{background:#b3261e;color:#fff}.why{font:inherit;padding:7px 10px;border:1px solid #c5cad3;border-radius:6px;width:300px;margin-left:24px}
.muted{color:#5c6675;font-size:13px}.err{color:#b3261e}
"""


def button(action, label, css="", ask="", **fields):
    hidden = "".join(f'<input type="hidden" name="{k}" value="{ESC(v)}">' for k, v in fields.items())
    confirm = f' onsubmit="return confirm(\'{ask}\')"' if ask else ""
    return f'<form method="post" action="/{action}"{confirm}>{hidden}<button class="{css}">{label}</button></form>'


def reject_form(item_id):
    return (f'<form method="post" action="/reject"><input type="hidden" name="id" value="{ESC(item_id)}">'
            '<input class="why" name="reason" maxlength="300" placeholder="Reason for rejecting (optional)" autocomplete="off"> '
            '<button class="no">Reject</button></form>')


def crm_link(account_id, label):
    return f'<a target="_blank" href="{config.BASE_URL}/crm/{config.TOKEN}/accounts/{ESC(account_id)}">{ESC(label)}</a>'


def quick_links(item):
    """Links to check the evidence: the home on the website, and each account in the CRM."""
    if item["home"]:
        links = [f'<a target="_blank" href="{config.BASE_URL}{ESC(item["home"]["url"])}">Open on website</a>']
    else:
        links = [f'Not on the website (<a target="_blank" href="{config.BASE_URL}/communities">see the full list</a>)']
    accounts = ([item["account"]] if item["account"] else []) + item["others"]
    links += [crm_link(a["account_id"], "Open in CRM: " + a["name"]) for a in accounts] or ["Not in the CRM yet"]
    return "<p>" + " &nbsp;|&nbsp; ".join(links) + "</p>"


def compare(item):
    """Website and CRM side by side, differences in red."""
    home, accounts = item["home"], ([item["account"]] if item["account"] else []) + item["others"]
    changing = {(s["account_id"], f) for s in item["steps"] if s["do"] == "update" for f in s["fields"]}
    head = "<th></th>" + ("<th>Website</th>" if home else "") + "".join(
        f"<th>CRM: {crm_link(a['account_id'], a['name'])}</th>" for a in accounts)
    rows = [("Name", "name", "name"), ("Street", "street", "billing_street"), ("City", "city", "billing_city"),
            ("Zip", "zip", "billing_zip"), ("Parent", None, "parent_name"), ("Care type", "care", "care_type"),
            ("Phone", "phone", "phone"), ("Status", None, "status"), ("Past revenue", None, "lifetime_revenue"),
            ("Unpaid money", None, "outstanding_ar")]
    body = ""
    for label, site_key, crm_key in rows:
        body += f"<tr><th>{label}</th>"
        if home:
            value = config.PARENT_NAME if label == "Parent" else home.get(site_key) if site_key else ""
            body += f"<td>{ESC(', '.join(value) if isinstance(value, list) else value)}</td>"
        for a in accounts:
            value = a[crm_key]
            if crm_key in ("lifetime_revenue", "outstanding_ar"):
                value = f"${value or 0:,.0f}"
            real = "parent_id" if crm_key == "parent_name" else crm_key
            body += f'<td class="{"diff" if (a["account_id"], real) in changing else ""}">{ESC(str(value).replace(" (Parent Account)", ""))}</td>'
        body += "</tr>"
    return f"<table><tr>{head}</tr>{body}</table>"


def writes(item):
    known = {a["account_id"]: a for a in ([item["account"]] if item["account"] else []) + item["others"]}

    def show(field, value):
        if value == "$NEW":
            return "the new account"
        if field == "parent_id":
            return config.PARENT_NAME
        if value in known:   # say which account it is, not only its id
            owner = (known[value]["parent_name"] or "no parent").replace(" (Parent Account)", "")
            return ESC(f"{known[value]['name']}, under {owner} (id {value})")
        return ESC(value)

    lines = []
    for step in item["steps"]:
        fields = "; ".join(f"{FIELD[k]} = {show(k, v)}"
                           for k, v in step["fields"].items())
        lines.append(f"<li><b>{'Create a new account' if step['do'] == 'create' else 'Update ' + ESC(step['name'])}</b>: {fields}</li>")
    return "<div class='write'><b>If you approve, this is sent to the CRM:</b><ul>" + "".join(lines) + "</ul></div>"


def card(item):
    tag = ' <span class="tag">Judgment call: read carefully</span>' if item["judgment"] else ""
    out = f'<div class="card" id="{item["id"]}"><h3>{ESC(item["title"])}{tag}</h3><div class="muted">{ESC(item["kind"])}</div>{quick_links(item)}'
    out += "<ul>" + "".join(f"<li>{ESC(w)}</li>" for w in item["why"]) + "</ul>"
    if item["account"]:
        out += compare(item)
    out += writes(item)
    if item["status"] == "pending":
        if item["result"]:
            out += f'<p class="err">{ESC(item["result"])}</p>'
        out += "<p>" + button("approve", "Approve", "yes", id=item["id"]) + " " + reject_form(item["id"]) + "</p>"
    else:
        out += f'<p><b>{ESC(item["status"].capitalize())}</b> <span class="muted">{ESC(item["updated_at"])} UTC. {ESC(item["result"])}</span> '
        if item["status"] == "approved":
            ids = [s["account_id"] for s in item["steps"] if s["do"] == "update"] + ([item["created_account"]] if item["created_account"] else [])
            out += " · ".join(crm_link(i, "See it in the CRM") for i in ids)
        elif item["status"] == "rejected":
            out += button("reopen", "Reopen", id=item["id"])
        out += "</p>"
    return out + "</div>"


def page(view, message):
    items = store.everything()
    count = {s: sum(i["status"] == s for i in items) for s in ("pending", "approved", "rejected")}
    out = f'<!doctype html><meta charset="utf-8"><title>CRM review</title><style>{STYLE}</style><header><h1>Bellhaven CRM review</h1>'
    out += "".join(f'<a class="{"on" if view == s else ""}" href="/?view={s}">{label} ({count[s]})</a>'
                   for s, label in (("pending", "To review"), ("approved", "Approved"), ("rejected", "Rejected")))
    out += button("check", "Run the check again") + "</header><main>"
    if message:
        out += f'<p class="msg">{ESC(message)}</p>'
    shown = [i for i in items if i["status"] == view]
    groups = {}
    for item in sorted(shown, key=lambda i: (i["judgment"], i["kind"], i["title"])):
        groups.setdefault("Judgment calls" if item["judgment"] else item["kind"], []).append(item)
    for name, group in groups.items():
        out += f'<div class="group"><h2>{ESC(name)} ({len(group)})</h2>'
        if view == "pending" and name != "Judgment calls" and len(group) > 1:
            out += button("approve", f"Approve all {len(group)}", "yes", f"Approve all {len(group)} items in this group?",
                          id=",".join(i["id"] for i in group))
        out += "</div>" + "".join(card(i) for i in group)
    return out + ("" if shown else "<p>Nothing here.</p>") + "</main>"


def act(action, ids, reason=""):
    if action == "check":
        return run.main()
    if action == "approve":
        results = [writer.approve(i) for i in ids]
        errors = [text for ok, text in results if not ok]
        return f"{len(results) - len(errors)} saved in the CRM." + (" Problem: " + " | ".join(errors) if errors else "")
    done = [writer.reject(i, reason) if action == "reject" else writer.reopen(i) for i in ids]
    return ("Rejected. Nothing was sent to the CRM." if action == "reject" else "Moved back to review.") if all(done) else "Already decided."


class Handler(BaseHTTPRequestHandler):
    def local(self):   # only this computer's own page may use the app
        good = {f"localhost:{config.PORT}", f"127.0.0.1:{config.PORT}"}
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in good and (not origin or urlparse(origin).netloc in good)

    def reply(self, code, body="", **headers):
        data = body.encode("utf8")
        self.send_response(code)
        for key, value in {"Content-Type": "text/html; charset=utf-8", "Content-Length": str(len(data)),
                           "Referrer-Policy": "same-origin", **headers}.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlparse(self.path)
        if not self.local() or url.path != "/":
            return self.reply(404, "Not found")
        query = parse_qs(url.query)
        view = query.get("view", ["pending"])[0]
        self.reply(200, page(view if view in ("approved", "rejected") else "pending", query.get("msg", [""])[0]))

    def do_POST(self):
        action = self.path.strip("/")
        if not self.local() or action not in ("approve", "reject", "reopen", "check"):
            return self.reply(404, "Not found")
        form = parse_qs(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode())
        try:
            message = act(action, [i for i in form.get("id", [""])[0].split(",") if i],
                          form.get("reason", [""])[0])
        except (Exception, SystemExit) as error:
            message = f"Problem: {error}"
        self.reply(303, Location="/?" + urlencode({"msg": message}))

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    if not config.TOKEN:
        raise SystemExit("Put your CRM token in the .env file first (see .env.example).")
    for stuck in store.everything():          # the app was closed in the middle of a write: let the person retry
        if stuck["status"] == "writing":
            store.move(stuck["id"], "writing", "pending", "Interrupted. Approve again to finish.")
    print(f"Open http://localhost:{config.PORT}")
    ThreadingHTTPServer(("127.0.0.1", config.PORT), Handler).serve_forever()
