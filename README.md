# Cinema Trail

By Jeffrey Dyer · [Explore the cinema guide](https://coolcode.ca/cinematrail/)

<!-- coolcode:guide -->
Compare Langley’s Twilight Drive-In with Enderby’s Starlight. Twilight held its last screenings in September 2024. Starlight posts a seasonal return notice. Try the Class of 1937 pair to see how two cinemas that opened the same year took different paths in Montréal and Halifax.
Open the showtimes desk for the Ottawa-area pilot or compare daily Canadian screening counts from the open archive.
At the ticket window, try $15 in 2003–04. The national average left 10 cents at an indoor theatre. At a drive-in, you were 8 cents short.
<!-- /coolcode:guide -->

## Two tickets, please

[Play at the ticket window](https://coolcode.ca/cinematrail/box-office/) or switch to admissions. [Statistics Canada table 21-10-0142-01](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=2110014201) covers 1996–97 through 2004–05. Choose Canada to avoid combining provincial reporting practices. The game doubles average ticket prices in cents, compares the result to an invented budget and leaves 2001–02 unavailable. Paid admissions are published in thousands. Average prices use nominal dollars. A carload could pay differently.

The [reviewed download](https://www150.statcan.gc.ca/n1/tbl/csv/21100142-eng.zip) is pinned under archive/2026-12-24/. Run `python scripts/import_survey.py` to regenerate web/box-office/survey.json. An unexpected digest or survey change requires review before adding an edition. Keep the old file. This fixed release has no scheduled requests. The game keeps controls in the URL fragment. After the regular tests and build run `python tests/check_expansion.py`. Publish through the existing Pages workflow.

## Try a double feature

- [BC drive-ins](https://coolcode.ca/cinematrail/?a=twilight&b=starlight) pairs a former site on Fraser Highway with an outdoor screen in the North Okanagan. Open [the Twilight farewell report](https://dailyhive.com/vancouver/twilight-drive-in-closed-final-goodbye) and compare it with [the Starlight season notice](https://www.starlightdrivein.ca/index.html).
- [Nova Scotia](https://coolcode.ca/cinematrail/?a=oxford&b=valley) connects the Oxford’s final programme in Halifax with the Lions Club’s revival of a drive-in in Cambridge. Search for Titanic to find the Oxford farewell programme.
- [Toronto originals](https://coolcode.ca/cinematrail/?a=revue&b=fox) compares two neighbourhood theatres. Both have a story to tell about 2007.
- [Atlantic summers](https://coolcode.ca/cinematrail/?a=neptune&b=brackley) traces closures, renewals and a family restoration in New Brunswick and PEI.
- [Class of 1937](https://coolcode.ca/cinematrail/?a=beaubien&b=oxford) compares [Cinéma Beaubien’s history](https://cinemacinema.ca/en/about-cinema-beaubien) with the [Cineplex farewell announcement for the Oxford (PDF)](https://mediafiles.cineplex.com/press-releases/Cineplex%20Oxford%20Closure%20Release%20FINAL_20170831125632_0.PDF).

Pick two venues in the selectors or use **Find a cinema** to filter the directory by province, venue type and status. Search matches every word across the cinema’s name, city, province code, address, category, notes and historical entries. Accents, case and apostrophes are optional. Set A or B from a match to return to the comparison. Choosing the opposite venue swaps sides. Print the pair or copy its link to save it.

## What the records mean

The 18 December 2026 review covers 16 selected venues in ten Canadian provinces. They include independent cinemas, performing arts spaces with film programmes, drive-ins and former movie houses. This is a curated sample. An empty search does not establish that an area has no theatres.

Each year links to the history, register, publisher announcement or reporting behind that timeline. A year can mark construction, an opening, a reopening, new ownership or a restoration. Gaps do not imply that the venue ran continuously. Brackley opened in the mid-1950s according to its operator. Its first precise year here is the 1992 purchase. Winnipeg’s 1982 entry refers to the first screenings at a different address.

- **Film programme** means the venue publishes film listings. Some schedules include plays, concerts and private events.
- **Seasonal** links to the operator for its season, programme or reopening notice. A future date is a plan as of the review.
- **Former cinema** identifies a closed operation. Historic addresses provide context only and imply no public access.

The curated directory covers cinema history. The separate [showtimes desk](https://coolcode.ca/cinematrail/showtimes/) lets you look up past Canadian screenings and browse saved [upcoming Ottawa listings](https://coolcode.ca/cinematrail/showtimes/#now). Check the venue before travelling for dates, tickets, accessibility and age restrictions. The optional Screen Places links open regional filming records. The Langley record describes a production associated with the city. It says nothing about filming at the drive-in.

## Data and privacy

[Download the reviewed edition](https://coolcode.ca/cinematrail/venues.json). The dataset contains original summaries and links. The masthead illustration is decorative. The reviewed directory links to venue schedules. It excludes posters and archival images.

The browser fetches the local JSON and runs the filters. The guide keeps searches in the tab. The archive includes the search and filters in the URL fragment, so anyone you share the link with can see them. The application saves nothing to local storage. Pair links contain the two public IDs as query parameters, so loading one exposes those IDs to the host. It loads the shared CoolCode navigation and aggregate counter. Following a source, programme or filming link opens that site. The browser loads only same-site static data. The collection API token is a GitHub Actions secret.

## Expand or customize

1. Edit [web/venues.json](web/venues.json). Add an object to `venues` with a unique lowercase `id`, `name`, `city`, two-letter `province`, `site`, `kind` (Indoor or Drive-in), `status` (programme, seasonal or former), `note`, `source` label and HTTPS `record`. Supply an HTTPS `schedule` only for programme or seasonal entries. Verify the address, status and source pages.
2. Enter `history` as an array of [year, event] pairs in chronological order. Use precise, supported years and explain which event each marks. Optional `related` is [link label, Screen Places region ID] with an optional third field for a public production and location ID. Check the region has records.
3. Edit `pairs` to add or reorder [label, first ID, second ID] examples. The first pair opens by default. Keep existing IDs so saved links continue to work. After a full source review, set `reviewed` to its ISO date and update the scope above. Previous editions remain in Git history. Venue-history review is manual. The independent showtimes collector is scheduled.
4. Run the checks below, inspect the comparison and verify the original records and programme links. Commit the reviewed source files and push to main. Successful Pages checks publish the build. Update the CoolCode catalogue, guide, dataset details and integration checks following the [release procedure](https://github.com/jsdyer/jsdyer.github.io/blob/main/docs/tool-lifecycle.md).

## Build and test

Python 3.12 and Node 24 match CI. The build is offline. Browser tests use Playwright and Chromium.

```sh
node --test tests/*.test.mjs
python3 -m unittest discover -s tests -v
python3 scripts/build.py
python3 -m pip install -r tests/browser-requirements.txt
python3 -m playwright install chromium
python3 tests/browser_smoke.py
python3 -m http.server 8000 --directory dist
```

Serve the generated files over HTTP. The local preview lacks CoolCode’s shared navigation assets. The browser checks intercept the counter, test a non-root path at four widths, and include a JavaScript-disabled source directory.

## Showtimes desk

Choose an archived day, then search by film or cinema name. Open a cinema to see start times in its own time zone. The chart shows Canadian totals for each day. Choose a bar to change dates or select a film or cinema in the rankings to see its listings. To reproduce [Langley on December 21](https://coolcode.ca/cinematrail/showtimes/#trends?date=2026-12-21&cinema=1003806), open the linked original CSV for that date and count distinct `showtime_id` values with `cinema_id` equal to `1003806`. That gives 72 screenings.

Each daily file groups screenings by cinema ID and ordered film IDs in `programmes`. Two screenings that start at the same time retain both entries. A double feature has one start and contributes to both films’ totals. The original compressed file’s SHA-256 must match the saved digest when filling in old summaries.

To add new archive dates, run `python3 scripts/refresh_showtimes.py --archive-only`. The collector checks missing dates from `archive_start` in `showtimes-config.json` through yesterday UTC. Review the archive and index under `web/showtimes/`, run the checks above, then commit both and push to main. Leave the live refresh to the scheduled workflow to conserve requests.

[Showtimes API](https://showtimes-api.com/) permitted public caching and non-commercial display on the free plan. The archive from December 8, 2026 is CC BY 4.0; aggregated daily counts deduplicate screening IDs and film/screening pairs. They are published listings, not attendance or complete coverage. The separate live snapshot is restricted to 25 km around Ottawa, seven days, max 65 API requests per capture, Monday and Thursday. Set the repository secret `SHOWTIMES_API_TOKEN`; it is never embedded in the application. The workflow can be manually dispatched with include_live=true; preserve quota (200 requests per rolling seven days). Failed live retrieval retains the previous capture, and expired listings are hidden. The static build does not contact the API.

Visitors load saved files. The daily Canadian archive uses no API token. Live collection uses pages of 50, at least 1.1 seconds apart. It loads cinemas in the same radius as the listings. It reuses matching film titles from the latest 14 archive days when at most three film IDs need a direct lookup. Otherwise it requests film lists for groups of up to 50 matching cinema IDs. It follows every listing page, excludes out-of-window screenings before looking up their venues and stops metadata paging once all required cinemas or film titles are known. Showtimes and booking links always come from the live listing query. Each run checks the weekly allowance reported by the API starting with the first listing page. If there is too little left for the full configured request budget plus two spare requests, the run stops and keeps the previous snapshot. The first page and any other attempts still count against the allowance. The refresh log breaks down successful captures by endpoint. A recovery run can also refresh a snapshot at least 96 hours old. If the weekly allowance cannot cover a full run, or a request returns HTTP 429, the workflow records a pause of at least 24 hours in `web/showtimes/pilot-status.json`. It also honours longer waits reported by the provider. A fresh refusal still fails the live check. During an existing pause, ordinary scheduled and watchdog runs warn and skip the live step without changing its capture time. An explicit live request still reports the pause as a failure. No path can spend a request during the wait. The independent Canadian archive can still publish.

The [provider’s rate limits](https://showtimes-api.com/ca/docs#rate-limits) apply to the whole account. The status file reports the actual attempt time, calls by endpoint and the last weekly balance when supplied. During a weekly pause, `required_remaining` counts the maximum unused requests for that capture plus two spare calls. A per-second limit cannot supply a weekly balance. The optional `next_credit_at` marks the earliest reported increase of one credit. The `retry_after` time marks the earliest allowed retry, which may still find insufficient capacity. A complete capture clears the pause. The original capture time in `live.json` determines freshness. Once every listing has passed, the Ottawa tab hides the filters and reports that upcoming listings are unavailable. If the provider requires a wait, the tab shows the earliest allowed check in Ottawa time. A check may still find insufficient quota.

Run `python3 -m unittest discover -s tests -p 'test_pilot*.py' -v` for offline quota, coverage and recovery checks. These tests use synthetic data, spend no quota and leave all saved files in place.
