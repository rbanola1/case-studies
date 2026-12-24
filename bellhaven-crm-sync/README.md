# Bellhaven CRM sync

Care homes are often sold, renamed or moved to a new owner, and the CRM falls behind. This tool compares the homes on Bellhaven's website with the CRM, suggests fixes with evidence, and updates the CRM only after a person approves each one.

**Status:** working. Python 3 only, nothing to install.

## The problem

A care home stays in the same building, but its owner and name can change. The website gets updated and the CRM does not, so the two stop matching.

**Source of truth:** the website, for which homes Bellhaven has now and their names and addresses. Revenue and unpaid money exist only in the CRM, so those always come from the CRM.

```mermaid
flowchart TD
    E["A care home is sold,<br/>renamed or newly added"] --> W["Owner's website is updated<br/>SOURCE OF TRUTH"]
    E --> C["CRM is not updated<br/>HAS THE ERRORS"]
    C --> P1["Old name"]
    C --> P2["Wrong parent<br/>company"]
    C --> P3["Same home<br/>listed twice"]
    C --> P4["Home missing<br/>from CRM"]
    C --> P5["Home still listed<br/>after it left"]
    P1 --> R["Sales contacts the wrong company<br/>Billing chases the wrong owner"]
    P2 --> R
    P3 --> R
    P4 --> R
    P5 --> R
```

These examples show the CRM before the fixes.

| Problem | Example from the data |
|---|---|
| Old name | The website says Bellhaven of Chagrin Falls. The CRM says Riverbend Manor Care Center, at the same address |
| Wrong parent | Bellhaven Crossings of Lima is on Bellhaven's website, but the CRM has it under Harborview |
| Wrong parent with money unpaid | Bellhaven of Tiffin is under Cedar Trail in the CRM and still owes $12,400, so its parent cannot simply be changed |
| Listed more than once | Three CRM accounts share the Monroe address |
| Missing | Amberly Manor in Hudson, OH is not in the CRM. A different Amberly Manor, in Colorado, is |
| Still listed | Bellhaven of Coldwater is under Bellhaven in the CRM but is not on the website |

## The solution: architecture

```mermaid
flowchart TD
    W["Bellhaven website<br/>current homes"] --> S["Scraper<br/>copies the homes"]
    S --> M["Matcher<br/>compares, suggests fixes"]
    C["CRM<br/>existing accounts"] -- "Read (GET)" --> M
    M --> R["Review app<br/>person approves or rejects"]
    R --> L["Decision log<br/>never asks twice"]
    L -- "skips decided items" --> M
    R -- "approved only" --> X["CRM writer"]
    X -- "Write (POST, PATCH)" --> C
```

## How the logic works

1. **Scrape** every home on the website: name, address, city, state, zip and care offerings.
2. **Match on address first.** Same street and city means the same home, because names change when a home is sold but the building does not move. Name and zip are supporting checks.
3. **Suggest a fix** when something differs.
4. **Review.** Nothing is written without approval.
5. **Remember** every decision, so a daily re-run never asks about the same item again.

## What each case does

| Case | Fix |
|---|---|
| Old name, address or zip | Update the field |
| Same home more than once | Keep one. Set `duplicate_of_account` on the others and mark them Inactive |
| Wrong parent, no past revenue or nothing unpaid | Change the parent |
| Wrong parent, past revenue and money unpaid | Keep the old account and its parent. Create a new account under the right parent and set `chow_current_account` on the old one |
| On the website, not in the CRM | Create a new account |
| Under Bellhaven in the CRM, not on the website | Mark Needs Review, or link to the new owner's account if there is one |

## Results

26 fixes reviewed and approved. See [DECISIONS.md](DECISIONS.md) for the reason behind each one. A fresh run now finds nothing left to fix.

## Run it

1. Copy `.env.example` to `.env` and add the CRM token.
2. `python run.py` reads the website and the CRM and saves suggestions. It never writes to the CRM.
3. `python app.py`, then open http://localhost:8765 to approve or reject.
4. `python tests/test_sync.py` runs the tests on a fake CRM.

To run it daily, use the cron line in `schedule/crontab.txt`.

## Files

| File | Job |
|---|---|
| `scrape.py` | Copies the homes from the website |
| `match.py` | All the matching rules. Suggests, never writes |
| `store.py` | Decision log (SQLite) |
| `app.py` | Review page |
| `writer.py` | The only file that changes the CRM, after approval. Reads each change back to confirm it |
| `crm.py` | API calls |
| `run.py` | The daily check |

## Safety

- If the CRM record changed after the suggestion was made, the write stops.
- If a write fails halfway, approving again continues without creating a second account.
- If the website returns fewer than 20 homes, the check stops instead of flagging everything.
