# Example task list

The collector reads the rows between `## Open` and `## Closed`. The column order matters; the names do not.
It uses ID, Title, Kind, Owner and Updated. All rows here are made up.

## Open

| ID | Title | Kind | Owner | Project | Created | Updated | Ref | Next step |
|---|---|---|---|---|---|---|---|---|
| T-1 | **Pick a paint colour** (hallway): two samples left | D decision | Me | Example house | 2027-03-01 | 2027-03-10 | - | choose one |
| T-2 | Book the bicycle service. Any weekday works | A action | Me | Example bicycle | 2027-03-02 | 2027-03-14 | - | call the shop |
| T-3 | Return the library books | A action | Me | Example errands | 2027-03-03 | 2027-03-12 | - | before Friday |
| T-4 | Waiting for the parcel | W waiting | The courier | Example errands | 2027-03-04 | 2027-03-13 | - | none |
| T-5 | A row that stays on this computer | D decision | Me | private example | 2027-03-05 | 2027-03-15 | - | none |

## Closed

| ID | Title | Outcome | Closed |
|---|---|---|---|
| T-0 | An old example | done | 2027-02-20 |
