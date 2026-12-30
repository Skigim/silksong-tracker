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
- Climbs are estimated from room layouts, so a route may be wrong. "Remove from Nearest" hides any item that misleads you.
- Distances are estimates.

## Files

| File | Holds |
|---|---|
| `tracker.py` | The server: reads the save, works out routes |
| `live.py` | Reads position and progress from the running game |
| `index.html` | The page |
| `data.json` | Rooms, doors, pickups, unlocks, shops and pins |
| `gates.json`, `climbs.json` | Walls, gates and ledges in each room |
| `extract_art.py` | Copies the map pictures from your game |

This is a fan project, not affiliated with Team Cherry. Item links go to [MapGenie](https://mapgenie.io/hollow-knight-silksong/maps/pharloom).
