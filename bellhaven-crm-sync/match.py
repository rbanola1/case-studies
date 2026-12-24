"""Compare the website with the CRM and suggest fixes. This file only suggests: it never writes.

Main rule: same street + same city = same home. Names change when a home is sold, buildings don't move.
"""
import hashlib
import json
import re

import config

SHORT = {"northwest": "nw", "northeast": "ne", "southwest": "sw", "southeast": "se", "north": "n", "south": "s",
         "east": "e", "west": "w", "street": "st", "avenue": "ave", "road": "rd", "lane": "ln", "drive": "dr",
         "boulevard": "blvd", "pike": "pk", "court": "ct", "place": "pl", "highway": "hwy"}
CARE = {"Short-Term Rehabilitation & Nursing": "Skilled Nursing", "Memory Support": "Memory Care",
        "Assisted Living": "Assisted Living"}
COMMON_WORDS = {"bellhaven", "of", "at", "the", "and"}


def clean(text):
    """'980 W Michigan Ave.' and '980 West Michigan Avenue' become the same text."""
    words = re.sub(r"[^a-z0-9 ]", "", (text or "").lower()).split()
    return " ".join(SHORT.get(w, w) for w in words)


def same_place(account, home):
    return (clean(account["billing_street"]) == clean(home["street"])
            and clean(account["billing_city"]) == clean(home["city"]) and account["billing_state"] == home["state"])


def owes_money(account):
    """The billing rule: past revenue AND unpaid money means the old account must be preserved."""
    return (account["lifetime_revenue"] or 0) > 0 and (account["outstanding_ar"] or 0) > 0


def settled(account):
    """Already dealt with: linked to a newer account, or marked as a duplicate."""
    return bool(account["chow_current_account"] or account["duplicate_of_account"])


def parent_label(account):
    return (account["parent_name"] or "no parent").replace(" (Parent Account)", "")


def lookalikes(home, accounts):
    words = set(clean(home["name"]).split()) - COMMON_WORDS
    return [a for a in accounts if words and words <= set(clean(a["name"]).split())]


def fingerprint(place, steps):
    """Same place + same fix = same id. Note wording is left out: rewording a note is not a new decision."""
    fix = [{**s, **{part: {k: v for k, v in s[part].items() if k != "note"} for part in ("fields", "before") if part in s}}
           for s in steps]
    return hashlib.sha256(json.dumps([place, fix], sort_keys=True).encode()).hexdigest()[:16]


def proposal(kind, title, why, steps, home=None, account=None, others=(), judgment=False):
    """Steps are the exact API calls to make if approved. The id is a fingerprint of place + steps,
    so the same suggestion always gets the same id and a decided one is never asked again."""
    place = home["url"] if home else account["account_id"]
    return {"id": fingerprint(place, steps), "kind": kind, "title": title, "why": why, "steps": steps, "home": home,
            "account": account, "others": list(others), "judgment": judgment}


def update(account, fields):
    return {"do": "update", "account_id": account["account_id"], "name": account["name"], "fields": fields,
            "before": {k: account.get(k) for k in fields}}


def create(home, parent_id):
    return {"do": "create", "fields": {
        "name": home["name"], "parent_id": parent_id, "billing_street": home["street"], "billing_city": home["city"],
        "billing_state": home["state"], "billing_zip": home["zip"], "care_type": CARE.get(home["care"][0], home["care"][0]),
        "phone": home["phone"], "status": "Active"}}


def close_copy(copy, keeper):
    """A second account for the same home. If it still owes money, link it instead of closing it."""
    if owes_money(copy):
        return update(copy, {"chow_current_account": keeper["account_id"]})
    return update(copy, {"duplicate_of_account": keeper["account_id"], "status": "Inactive",
                         "note": f"Duplicate of {keeper['name']} ({keeper['account_id']}): same address."})


def check_home(home, accounts, parent_id):
    """Return a suggestion for one website home, or None if the CRM is already right."""
    found = [a for a in accounts if same_place(a, home) and not settled(a)]
    why = []
    if not found:
        found = [a for a in accounts if clean(a["name"]) == clean(home["name"]) and a["billing_state"] == home["state"]
                 and clean(a["billing_city"]) == clean(home["city"]) and not settled(a)]
        if found:
            why.append("The address differs, but the name, city and state are the same.")
    if not found:
        why = ["No CRM account has this address."]
        why += [f"Similar name, but a different home: {a['name']}, {a['billing_street']}, {a['billing_city']}, "
                f"{a['billing_state']} ({parent_label(a)})." for a in lookalikes(home, accounts)]
        return proposal("Create new account", home["name"], why, [create(home, parent_id)], home=home)

    # Which copy to keep: under Bellhaven first, then same phone as the website, then no rival parent.
    found.sort(key=lambda a: (a["parent_id"] != parent_id, a["phone"] != home["phone"], bool(a["parent_id"]),
                              -(a["lifetime_revenue"] or 0), a["account_id"]))
    keeper, copies = found[0], found[1:]
    if not why:
        why.append("Same street and city as the website.")
    wrong_parent = keeper["parent_id"] != parent_id

    if wrong_parent and owes_money(keeper):
        why += [f"The CRM parent is {parent_label(keeper)}, but the home is on Bellhaven's website.",
                f"Past revenue ${keeper['lifetime_revenue']:,.0f} and unpaid ${keeper['outstanding_ar']:,.0f}: "
                "billing rule applies, so the old account keeps its parent."]
        steps = [create(home, parent_id), update(keeper, {"chow_current_account": "$NEW"})]
        steps += [update(c, {"duplicate_of_account": "$NEW", "status": "Inactive",
                             "note": "Duplicate: same address as the Bellhaven account."})
                  if not owes_money(c) else update(c, {"chow_current_account": "$NEW"}) for c in copies]
        return proposal("Unpaid money: new account + link", home["name"], why, steps, home, keeper, copies)

    changes, kinds = {}, []
    if wrong_parent:
        changes["parent_id"] = parent_id
        kinds.append("Fix parent")
        why += [f"The CRM parent is {parent_label(keeper)}, but the home is on Bellhaven's website.",
                f"Unpaid money is ${keeper['outstanding_ar'] or 0:,.0f}, so the parent can be changed directly."]
    for field, key, label in (("name", "name", "Fix name"), ("billing_street", "street", "Fix address"),
                              ("billing_city", "city", "Fix address"), ("billing_zip", "zip", "Fix address")):
        differs = keeper[field] != home[key] if field in ("name", "billing_zip") else clean(keeper[field]) != clean(home[key])
        if differs:
            changes[field] = home[key]
            kinds.append(label)
            why.append(f"{key.capitalize()}: the CRM says “{keeper[field]}”, the website says “{home[key]}”.")
    steps = [update(keeper, changes)] if changes else []
    if copies:
        kinds.insert(0, "Duplicate")
        why.append(f"{len(found)} CRM accounts share this address. Keeping {keeper['name']} ({parent_label(keeper)})"
                   + (", whose phone matches the website." if keeper["phone"] == home["phone"] else "."))
        steps += [close_copy(c, keeper) for c in copies]
    if not steps:
        return None
    unclear = bool(copies) and wrong_parent
    return proposal(" + ".join(dict.fromkeys(kinds)), home["name"], why, steps, home, keeper, copies, unclear)


def check_extra(account, accounts):
    """An account under Bellhaven that is not on the website."""
    why = ["Under Bellhaven in the CRM, but not on the website."]
    owners = [a for a in accounts if a is not account and not settled(a) and a["parent_id"]
              and a["parent_id"] != account["parent_id"] and a["billing_street"]
              and clean(a["billing_street"]) == clean(account["billing_street"])
              and clean(a["billing_city"]) == clean(account["billing_city"])]
    if owners:
        owner = owners[0]
        why.append(f"{owner['name']} ({parent_label(owner)}) has the same address, so it was probably sold.")
        if owes_money(account):
            why.append(f"Past revenue ${account['lifetime_revenue']:,.0f} and unpaid ${account['outstanding_ar']:,.0f}: "
                       "billing rule applies, so this account stays as is and is linked to the new owner's account.")
        return proposal("Not on website: sold", account["name"], why, [close_copy(account, owner)],
                        account=account, others=[owner], judgment=True)
    if account["status"] == "Needs Review":
        return None
    why.append("Nothing in the CRM shows who owns it now, so a person should check before it is closed.")
    note = "Not on Bellhaven's website, and no sign of a new owner in the CRM. Check with the sales person before changing the owner."
    return proposal("Not on website: needs review", account["name"], why,
                    [update(account, {"status": "Needs Review", "note": note})], account=account, judgment=True)


def find_fixes(homes, accounts):
    parents = [a for a in accounts if a["name"].startswith(config.PARENT_NAME) and not a["parent_id"]]
    if len(parents) != 1:
        raise RuntimeError(f"Expected one {config.PARENT_NAME} parent account, found {len(parents)}")
    parent_id = parents[0]["account_id"]
    fixes = [check_home(home, accounts, parent_id) for home in homes]
    names = {(clean(h["name"]), clean(h["city"])) for h in homes}
    for account in accounts:
        on_site = any(same_place(account, h) for h in homes) or (clean(account["name"]), clean(account["billing_city"])) in names
        if account["parent_id"] == parent_id and not on_site and not settled(account) and account["status"] != "Inactive":
            fixes.append(check_extra(account, accounts))
    return [f for f in fixes if f]
