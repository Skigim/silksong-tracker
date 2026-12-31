# Silksong tracker

A live map of what you have found, and what you have not, in *Hollow Knight: Silksong*. It reads your save and the running game, then shows the way to the nearest thing you are missing.

## What it does

- Draws the game's map with every tracked pickup and unlock, updated live as you play.
- Follows Hornet on the map.
- Routes you to the nearest item or one you choose, counting closed gates, climbs you lack the ability for, Bellways and the Ventrica.
- Marks what each item still needs: abilities, wishes, fleas, crest slots and so on.
- Lists each shop's stock, what it costs and what you have bought.
- Filters by kind and area, and searches everything.
- Hides rooms you have not visited, to avoid spoilers.
- Switches to the Act 3 map when your save reaches it. A checkbox shows either version.

## What you need

- Windows, and the **Xbox app (Game Pass) version** of Silksong. Steam saves live elsewhere and are not supported.
- Python 3.13. Other recent versions may work but are untested.

## Set up

```powershell
python -m pip install -r requirements.txt
python extract_art.py
python tracker.py
```

Then open <http://127.0.0.1:8765>.

`extract_art.py` copies the map pictures from your installed game. They are Team Cherry's work, so this repo does not include them. Run it once.

## The page on its own

The page also works without `tracker.py`, from any static web host. You load your save files into it, and it works everything out in the browser. Nothing is uploaded. To try it:

```powershell
python -m http.server 8770 --bind 127.0.0.1
```

Then open <http://127.0.0.1:8770>. To publish it, run `python build_site.py` and put the `site` folder it makes on a host that serves HTTPS. Do not publish the project folder itself: it holds your own settings. The pictures go on a site of their own, so that a fix to the page never needs them: set its address in `ART` in `index.html`, run `python build_art.py`, and publish the `art-site` folder. They are Team Cherry's, so settle that before publishing them.

### Live tracking on that page

A visitor can add live tracking by running `helper.py`. It sends the running game's position and records to the page, and to nothing else. To allow your page, add the page's address to `SITES` in `helper.py`, such as `https://example.com`. The helper refuses every other site.

`python build_helper.py` packs it into `silksong-live.zip`, which needs no Python. The site does not offer that file, because Microsoft Defender mistakes it for malware and deletes it.

The local address above is allowed already, so you can also run `python helper.py` and press "Go live". Chrome asks visitors before it lets a site reach their computer.

## Automatic fixes

"Report" on an item opens a GitHub issue. `.github/workflows/fix-issues.yml` has Claude fix it, tests the patch, publishes it and answers on the issue. It handles the owner's own issues, and other people's once the owner adds the `approved` label. What it cannot settle gets the label `needs owner`; remove that to have it try again. It runs only while the repository variable `AUTOFIX` is `on`, and needs the secrets `CLAUDE_CODE_OAUTH_TOKEN` (repository) and `VERCEL_TOKEN` (environment `production`).

## Spoilers

The map shows only rooms you have visited. To see everything, create `settings.json` beside `tracker.py`:

```json
{"show_all": true}
```

## Safety

- It never writes to your save or to the game. It opens the game's process with read rights only.
- It serves only your own computer.

## Limits

- Built for game version 1.1.33404. A patch may move items or break the live reading.
- Climbs are estimated from room layouts, so a route may be wrong. "Hide" on an item keeps it out of Nearest.
- Distances are estimates.

## Files

| File | Holds |
|---|---|
| `tracker.py` | The server: reads the save, works out routes |
| `live.py` | Reads position and progress from the running game |
| `index.html` | The page |
| `logic.js` | The rules from `tracker.py`, for the page on its own |
| `save.js` | Reads save files in the browser |
| `helper.py`, `build_helper.py` | Live tracking for the page on its own, and the script that packs it for download |
| `build_site.py` | Gathers the files to publish |
| `build_art.py` | Gathers the pictures to publish, apart from the page |
| `publish.py` | Tests, pushes, deploys and checks the live site |
| `tickets.py` | Lists the GitHub issues cleared for automatic fixing |
| `data.json` | Rooms, doors, pickups, unlocks, shops and pins |
| `gates.json`, `climbs.json` | Walls, gates and ledges in each room |
| `extract_art.py` | Copies the map pictures from your game |
| `test_tracker.py`, `test_logic.py`, `test_helper.py`, `test_tickets.py` | Tests: `python -m unittest`. The second needs Node.js and checks that `logic.js` agrees with `tracker.py` |

This is a fan project, not affiliated with Team Cherry. Item links go to [MapGenie](https://mapgenie.io/hollow-knight-silksong/maps/pharloom).
