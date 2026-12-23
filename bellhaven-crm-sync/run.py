"""The daily check: read the website and the CRM, save suggestions. Never writes to the CRM."""
import crm
import match
import scrape
import store


def main():
    homes, accounts = scrape.scrape(), crm.list_accounts()
    if len(homes) < 20:   # a broken website must not make every account look "not on website"
        raise SystemExit(f"Only {len(homes)} homes found on the website, stopping.")
    fixes = match.find_fixes(homes, accounts)
    new, skipped = store.save_new(fixes)
    message = f"{len(homes)} homes, {len(accounts)} accounts, {len(fixes)} need a fix: {new} new, {skipped} already decided."
    print(message)
    return message


if __name__ == "__main__":
    main()
