"""The only file that changes the CRM, and it only runs for a suggestion a person approved."""
import crm
import store


def approve(proposal_id):
    if not store.move(proposal_id, "pending", "writing"):
        return False, "This item was already decided."
    item = store.get(proposal_id)
    try:
        new_id = item["created_account"]
        for step in item["steps"]:          # stop if someone changed the CRM since the suggestion was made
            if step["do"] == "update":
                current = crm.get_account(step["account_id"])
                for field, old in step["before"].items():
                    wanted = new_id if step["fields"][field] == "$NEW" else step["fields"][field]
                    if current.get(field) not in (old, wanted):
                        raise RuntimeError(f"{step['name']}: {field} changed in the CRM since this was suggested. Run the check again.")
        done = []
        for step in item["steps"]:
            if step["do"] == "create":
                if not new_id:              # a retry must not create the account twice
                    new_id = crm.create_account(step["fields"])["account_id"]
                    store.remember_created(proposal_id, new_id)
                account_id, fields = new_id, step["fields"]
            else:
                account_id = step["account_id"]
                fields = {k: new_id if v == "$NEW" else v for k, v in step["fields"].items()}
                crm.update_account(account_id, fields)
            saved = crm.get_account(account_id)  # read back to prove the change landed
            wrong = [k for k, v in fields.items() if saved.get(k) != v]
            if wrong:
                raise RuntimeError(f"CRM did not save {', '.join(wrong)} on {account_id}")
            done.append(account_id)
    except Exception as error:
        store.move(proposal_id, "writing", "pending", f"Failed: {error}")
        return False, str(error)
    store.move(proposal_id, "writing", "approved", "Saved in CRM: " + ", ".join(done))
    return True, "Saved in the CRM."


def reject(proposal_id, reason=""):
    """The reason stays in the decision log. Nothing goes to the CRM."""
    text = f"Reason: {reason.strip()[:300]}. " if reason.strip() else ""
    return store.move(proposal_id, "pending", "rejected", text + "Nothing sent to the CRM.")


def reopen(proposal_id):
    return store.move(proposal_id, "rejected", "pending")
