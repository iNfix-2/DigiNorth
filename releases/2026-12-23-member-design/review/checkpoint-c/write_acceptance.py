"""Fill the rows that come from measurements and the suite, then write acceptance.csv."""
import collections
from acceptance_rows import write

V = "review/checkpoint-c/viewport.tsv (staging/viewport.sh: 40 pages, nine sizes, headless Chrome)"
rows = write({
    "DN-02": ("Partly", f"{V}: at 320×740, 360×800 and 390×844 no page scrolls sideways and nothing sticks out past the edge. "
              "Home's main button sits 322–345 px from the top, above the bottom bar (588–692 px). "
              "Still to do by a person: the phone keyboard over a form (does it cover Submit?).", "John, on a phone"),
    "DN-03": ("Pass", f"{V}: the bottom bar and More menu show at 768 and 960, the sidebar from 961 (also 1024, 1280, 1440); never both, "
              "never neither on a member page. No sideways scrolling at any size. Rotating the screen is the same 768/1024 pair.", "Done"),
    "DN-24": ("Pass", "247 tests OK (review/checkpoint-c/test-suite.log); manage.py check clean; check --deploy with debug off shows "
              "only W005, W021 (HSTS options live never set) and W009 (the rehearsal's own key). No migrations (go-live.sh checks "
              "migrate --plan is empty). Static built and served with debug off in the rehearsal, member.css by its hashed name. "
              "Query counts: test_dn24 (every member page asks the same number of questions as records grow; fixed in this "
              "checkpoint). No paging on People (one page, as before; fine at 34 members). Mail, CRM, guide engine, management "
              "commands and timers: no file changed. Staging sent nothing (no email keys).", "Done"),
})
count = collections.Counter(row["Result"] for row in rows)
print(dict(count))
