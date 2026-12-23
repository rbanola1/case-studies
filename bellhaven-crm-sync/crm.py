"""Small client for the CRM API: read, create, update."""
import json
import urllib.error
import urllib.request

import config


def call(method, path, body=None):
    request = urllib.request.Request(
        config.BASE_URL + "/api/v1" + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": "Bearer " + config.TOKEN, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"CRM said {error.code} to {method} {path}: {error.read().decode()[:300]}") from error


def _record(answer):
    return answer["data"] if isinstance(answer.get("data"), dict) else answer


def list_accounts():
    accounts, page = {}, 1
    while True:
        answer = call("GET", f"/accounts?page={page}&page_size=100")
        accounts.update({a["account_id"]: a for a in answer["data"]})
        if len(accounts) >= answer["total"]:
            return list(accounts.values())
        if not answer["data"]:
            raise RuntimeError(f"CRM listed {len(accounts)} of {answer['total']} accounts, stopping")
        page += 1


def get_account(account_id):
    return _record(call("GET", f"/accounts/{account_id}"))


def create_account(fields):
    return _record(call("POST", "/accounts", fields))


def update_account(account_id, fields):
    return _record(call("PATCH", f"/accounts/{account_id}", fields))
