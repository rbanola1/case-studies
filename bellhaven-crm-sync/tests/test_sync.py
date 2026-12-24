"""Runs the whole flow on a fake in-memory CRM. The real CRM is never touched."""
import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ["CRM_TOKEN"], os.environ["BASE_URL"] = "test", "http://127.0.0.1:9"

import config, crm, match, store, writer  # noqa: E402

B, O = "BELL", "OTHER"


def account(id, name, street="1 Main St", city="Lima", parent=B, rev=0, ar=0, phone="", zip="45801", state="OH"):
    return {"account_id": id, "name": name, "parent_id": parent, "parent_name": {B: "Bellhaven", O: "Cedar"}.get(parent, ""),
            "billing_street": street, "billing_city": city, "billing_state": state, "billing_zip": zip, "care_type": "Assisted Living",
            "status": "Active", "phone": phone, "lifetime_revenue": rev, "outstanding_ar": ar, "chow_current_account": None,
            "duplicate_of_account": None, "note": ""}


def home(name="Bellhaven of Lima", street="1 Main Street", city="Lima", zip="45801", phone="5", state="OH"):
    return {"url": "/communities/" + name, "name": name, "street": street, "city": city, "state": state, "zip": zip,
            "care": ["Assisted Living"], "phone": phone}


class Flow(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        config.DB_PATH = str(Path(folder.name) / "t.db")
        self.db, self.posts, self.fail = {}, 0, None
        self.put(account(B, config.PARENT_NAME + " (Parent Account)", "", "", None))
        crm.list_accounts = lambda: copy.deepcopy(list(self.db.values()))
        crm.get_account = lambda i: copy.deepcopy(self.db[i])
        crm.create_account, crm.update_account = self.create, self.update

    def put(self, *accounts):
        self.db.update({a["account_id"]: a for a in accounts})

    def create(self, fields):
        self.posts += 1
        self.put({**account(f"NEW{self.posts}", ""), **fields})
        return self.db[f"NEW{self.posts}"]

    def update(self, i, fields):
        if self.fail:
            self.fail = None
            raise RuntimeError("network down")
        self.db[i].update(fields)

    def check(self, *homes):
        store.save_new(match.find_fixes(list(homes), crm.list_accounts()))
        return [p for p in store.everything() if p["status"] == "pending"]

    def approve_all(self, *homes):
        for p in self.check(*homes):
            self.assertTrue(writer.approve(p["id"])[0])
        self.assertEqual(self.check(*homes), [], "a second run must have nothing left to ask")

    def test_correct_account_is_left_alone(self):
        self.put(account("A", "Bellhaven of Lima"))
        self.assertEqual(self.check(home()), [])

    def test_old_name_and_zip(self):
        self.put(account("A", "Old Manor", zip="11111"))
        self.approve_all(home())
        self.assertEqual((self.db["A"]["name"], self.db["A"]["billing_zip"]), ("Bellhaven of Lima", "45801"))

    def test_wrong_parent_nothing_unpaid(self):
        self.put(account("A", "Bellhaven of Lima", parent=O, rev=47000))
        self.approve_all(home())
        self.assertEqual((self.db["A"]["parent_id"], self.posts), (B, 0))

    def test_unpaid_but_no_revenue_is_moved_directly(self):
        self.put(account("A", "Bellhaven of Lima", parent=O, ar=10))
        self.approve_all(home())
        self.assertEqual(self.db["A"]["parent_id"], B)

    def test_unpaid_money_keeps_old_account(self):
        self.put(account("A", "Bellhaven of Lima", parent=O, rev=84000, ar=12400))
        before = dict(self.db["A"])
        self.approve_all(home())
        self.assertEqual(self.db["A"], {**before, "chow_current_account": "NEW1"})
        self.assertEqual((self.db["NEW1"]["parent_id"], self.db["NEW1"]["name"]), (B, "Bellhaven of Lima"))

    def test_failed_link_does_not_create_twice(self):
        self.put(account("A", "Bellhaven of Lima", parent=O, rev=84000, ar=12400))
        item = self.check(home())[0]
        self.fail = True
        self.assertFalse(writer.approve(item["id"])[0])
        self.assertTrue(writer.approve(item["id"])[0])
        self.assertEqual((self.posts, self.db["A"]["chow_current_account"]), (1, "NEW1"))

    def test_failed_link_then_new_check_does_not_create_twice(self):
        self.put(account("A", "Bellhaven of Lima", parent=O, rev=84000, ar=12400))
        self.fail = True
        writer.approve(self.check(home())[0]["id"])
        self.approve_all(home())
        self.assertEqual((self.posts, self.db["A"]["chow_current_account"], self.db["A"]["status"]), (1, "NEW1", "Active"))

    def test_duplicate(self):
        self.put(account("A", "Bellhaven of Lima"), account("Z", "Cedar Lima", "1 Main Street", parent=O))
        self.approve_all(home())
        self.assertEqual((self.db["Z"]["duplicate_of_account"], self.db["Z"]["status"]), ("A", "Inactive"))

    def test_duplicate_keeps_the_copy_with_the_website_phone(self):
        self.put(account("A", "Bellhaven of Lima", phone="9"), account("Z", "Bellhaven of Lima", phone="5"))
        self.approve_all(home())
        self.assertEqual(self.db["A"]["duplicate_of_account"], "Z")

    def test_same_name_in_another_state_is_not_a_match(self):
        self.put(account("CO", "Amberly Manor", "9 Nevada Ave", "Denver", O, state="CO"))
        self.approve_all(home("Amberly Manor", "4390 Darrow Rd", "Hudson"))
        self.assertEqual((self.posts, self.db["CO"]["parent_id"]), (1, O))

    def test_po_box(self):
        self.put(account("A", "Bellhaven of Lima", "PO Box 517"))
        self.approve_all(home())
        self.assertEqual((self.db["A"]["billing_street"], self.posts), ("1 Main Street", 0))

    def test_not_on_website(self):
        self.put(account("A", "Bellhaven of Coldwater", "7 X St", "Coldwater"))
        self.approve_all()
        self.assertEqual(self.db["A"]["status"], "Needs Review")

    def test_sold_with_unpaid_money(self):
        self.put(account("A", "Bellhaven of Sandusky", rev=9, ar=9), account("M", "Millstone", parent=O))
        self.approve_all()
        self.assertEqual((self.db["A"]["chow_current_account"], self.db["A"]["parent_id"], self.db["A"]["status"]), ("M", B, "Active"))

    def test_reject_writes_nothing_and_is_remembered(self):
        self.put(account("A", "Old Manor"))
        before = copy.deepcopy(self.db)
        item = self.check(home())[0]
        self.assertTrue(writer.reject(item["id"], "Check with sales"))
        self.assertIn("Check with sales", store.get(item["id"])["result"])
        self.assertEqual((self.check(home()), self.db), ([], before))
        self.assertFalse(writer.approve(item["id"])[0])

    def test_rewording_a_note_is_not_a_new_decision(self):
        step = match.update(account("A", "X"), {"status": "Needs Review", "note": "one"})
        other = match.update(account("A", "X"), {"status": "Needs Review", "note": "two"})
        self.assertEqual(match.fingerprint("p", [step]), match.fingerprint("p", [other]))

    def test_changed_crm_is_not_overwritten(self):
        self.put(account("A", "Old Manor"))
        item = self.check(home())[0]
        self.db["A"]["name"] = "Edited by a person"
        self.assertFalse(writer.approve(item["id"])[0])
        self.assertEqual(self.db["A"]["name"], "Edited by a person")


if __name__ == "__main__":
    unittest.main()
