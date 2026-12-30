# Bellhaven CRM sync

Care homes are often sold, renamed or moved to a new owner, and the CRM falls behind. This tool compares the homes on a company's website with the CRM, suggests fixes with evidence, and updates the CRM only after a person approves each one.

Bellhaven is a fictional company and all the data is sample data. Python 3 only, nothing to install.

## The project in STAR format

```mermaid
flowchart TD
    S["<b>SITUATION</b><br/>35 homes on the website, 121 CRM accounts<br/>Old names, wrong parents, duplicates, missing homes"]
    T["<b>TASK</b><br/>Match every home to one correct account<br/>Protect accounts with unpaid money<br/>Change nothing without approval"]
    A["<b>ACTION</b><br/>Built a scraper, a matcher, a review app<br/>and a CRM writer. Reviewed 26 fixes"]
    R["<b>RESULT</b><br/>All 35 homes have one correct active account<br/>A fresh run finds 0 left to fix"]
    S --> T --> A --> R
    style S fill:#fde2e1,stroke:#c0392b,color:#1a1a1a
    style T fill:#fff3cd,stroke:#b7950b,color:#1a1a1a
    style A fill:#dbeafe,stroke:#1f5fa8,color:#1a1a1a
    style R fill:#d9f2e0,stroke:#1e8449,color:#1a1a1a
```

## Situation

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

## Task

- Match every home on the website to exactly one CRM account.
- Fix wrong names, parents, addresses and duplicates, and add missing homes.
- Follow the billing rule: if an account has past revenue **and** unpaid money, never change its parent. Keep it, and link it to an account under the new parent.
- Write nothing to the CRM without a person's approval.
- Make it safe to run daily, without asking about the same item twice.

## Action

I directed the build with Claude Code, which wrote the code and tests and prepared suggested answers. I questioned the logic, asked for changes and made the final decision on every fix. The tool itself uses plain rules with no AI calls, so every suggestion can be explained.

### Architecture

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

### How the logic works

1. **Scrape** every home on the website: name, address, city, state, zip and care offerings.
2. **Match on address first.** Same street and city means the same home, because names change when a home is sold but the building does not move. Name and zip are supporting checks.
3. **Suggest a fix** when something differs.
4. **Review.** Nothing is written without approval.
5. **Remember** every decision, so a daily re-run never asks about the same item again.

### What each case does

| Case | Fix |
|---|---|
| Old name, address or zip | Update the field |
| Same home more than once | Keep one. Set `duplicate_of_account` on the others and mark them Inactive |
| Wrong parent, no past revenue or nothing unpaid | Change the parent |
| Wrong parent, past revenue and money unpaid | Keep the old account and its parent. Create a new account under the right parent and set `chow_current_account` on the old one |
| On the website, not in the CRM | Create a new account |
| Under Bellhaven in the CRM, not on the website | Mark Needs Review, or link to the new owner's account if there is one |

## Result

| CRM accounts | Before | After |
|---|---|---|
| Active | 112 | 109 |
| Inactive | 9 | 16 |
| Needs Review | 0 | 2 |
| **Total** | **121** | **127** |

- All 35 homes on the website now have exactly one correct active account.
- 26 fixes reviewed and approved: 6 new accounts created, 7 duplicates closed, and 4 parents, 9 names and 2 addresses corrected.
- 3 accounts with unpaid money kept their parent and billing history, and were linked to the current account.
- 2 homes marked Needs Review, because there was no proof they were sold.
- A fresh run finds nothing left to fix, and all 16 tests pass.

See [DECISIONS.md](DECISIONS.md) for the reason behind each fix.

**What I would build next:** a Needs Review button in the app, an alert to sales when a parent changes, and moving contacts from old accounts to new ones.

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
