// The tracker's rules: what a save has found, what is left, and the way there. Ported from tracker.py; test_logic.py checks that the two agree.

const ABILITIES = {
  W: ['hasWalljump', 'Cling Grip'], D: ['hasDash', 'Swift Step'], B: ['hasBrolly', "Drifter's Cloak"], H: ['hasHarpoonDash', 'Clawline'],
  J: ['hasDoubleJump', 'Faydown Cloak'], N: ['hasNeedolin', 'Needolin'], S: ['hasSuperJump', 'Silk Soar'], 3: ['blackThreadWorld', 'Act 3'],
  A: ['ArchitectLeft', "the Architect's departure"], C: ['MottledChildNewTool', 'the Curveclaw trade-in'],
  P: ['IsPinGallerySetup', 'the pin challenge, which opens once you beat Widow'],
};
const CONDITIONS = {
  blackThreadWorld: 'Act 3 begins', defeatedBellBeast: 'you beat the Bell Beast', spinnerDefeated: 'you beat Widow',
  visitedBellhartSaved: 'you visit Bellhart after saving it', visitedDeepDocks: 'you visit the Deep Docks', visitedCrawl: 'you visit Wormways',
  visitedGreymoor: 'you visit Greymoor', visitedBellhart: 'you visit Bellhart', visitedCitadel: 'you reach the Citadel', hasBrolly: "you have Drifter's Cloak",
  hasHarpoonDash: 'you have Clawline', mapperSellingTubePins: 'Shakra offers them', ForgeDaughterMentionedWebShot: 'you bring her the Ruined Tool',
  ArchitectMentionedWebShot: 'you bring them the Ruined Tool', BelltownHouseVisited: 'you have a house in Bellhart', IsAnyRelicsDeposited: 'you hand in a relic',
  BelltownFurnishingSpaAvailable: 'the spa is on offer', BelltownFurnishingDesk: 'you own the Desk', LibrarianCollectionComplete: 'you complete the relic collection',
  HasMelodyLibrarian: "you learn the librarian's melody",
};
const WISHES = {
  'Save Courier Short': 'My Missing Courier', 'Save City Merchant Bridge': 'The Lost Merchant', 'Courier Delivery Pilgrims Rest': "Pilgrim's Rest Supplies",
};
const STALLS = {
  BoneForest: 'the Marrow', Docks: 'the Deep Docks', Wilds: 'the Far Fields', Crawl: 'Wormways', HuntersNest: "Hunter's March", JudgeSteps: 'the Blasted Steps',
  Dustpens: "Sinner's Road", Peak: 'Mount Fay', Shadow: 'Bilewater', CoralCaverns: 'the Sands of Karak',
};
const BLOCKED = 1_000_000; // cost of a gate you cannot open; routes use one only when nothing else connects
const UNSURE = 10_000; // cost where the way through is in doubt; more than any walk, so a sure route always comes first
const DOUBTS = ['no clear way', 'a one-way wall', 'a gate whose state', 'a closed gate; its lever is elsewhere'];
const CLIMBERS = 'WJH'; // bit order of the ability sets in climbs.json
const RIDE = 200; // what a ride costs in tiles, so short trips stay on foot

const has = Object.hasOwn;
const node = (room, name) => `${room}\0${name}`; // sorts as the pair would
// Exit beside each platform -> [network, name in the game, PlayerData flag or null if it opens with the network].
// The map lacks Bone Bottom's station room, so the door that leads to it stands in.
const STATIONS = new Map([
  [node('bonetown', 'door1'), ['bell', 'Bone Bottom', null]],
  [node('bone_05', 'door_fastTravelExit'), ['bell', 'The Marrow', null]],
  [node('bellway_02', 'door_fastTravelExit'), ['bell', 'Deep Docks', 'UnlockedDocksStation']],
  [node('bellway_03', 'door_fastTravelExit'), ['bell', 'Far Fields', 'UnlockedBoneforestEastStation']],
  [node('bellway_04', 'door_fastTravelExit'), ['bell', 'Greymoor', 'UnlockedGreymoorStation']],
  [node('belltown_basement', 'door_fastTravelExit'), ['bell', 'Bellhart', 'UnlockedBelltownStation']],
  [node('shellwood_19', 'door_fastTravelExit'), ['bell', 'Shellwood', 'UnlockedShellwoodStation']],
  [node('bellway_08', 'door_fastTravelExit'), ['bell', 'Blasted Steps', 'UnlockedCoralTowerStation']],
  [node('slab_06', 'door_fastTravelExit'), ['bell', 'The Slab', 'UnlockedPeakStation']],
  [node('bellway_shadow', 'door_fastTravelExit'), ['bell', 'Bilewater', 'UnlockedShadowStation']],
  [node('bellway_aqueduct', 'door_fastTravelExit'), ['bell', 'Putrified Ducts', 'UnlockedAqueductStation']],
  [node('bellway_city', 'door_fastTravelExit'), ['bell', 'Grand Bellway', 'UnlockedCityStation']],
  [node('tube_hub', 'door_tubeEnter'), ['tube', 'Terminus', null]],
  [node('song_01b', 'door_tubeEnter'), ['tube', 'Choral Chambers', 'UnlockedSongTube']],
  [node('under_22', 'door_tubeEnter'), ['tube', 'Underworks', 'UnlockedUnderTube']],
  [node('bellway_city', 'door_tubeEnter'), ['tube', 'Grand Bellway', 'UnlockedCityBellwayTube']],
  [node('hang_06b', 'door_tubeEnter'), ['tube', 'High Halls', 'UnlockedHangTube']],
  [node('song_enclave_tube', 'door_tubeEnter'), ['tube', 'First Shrine', 'UnlockedEnclaveTube']],
  [node('arborium_tube', 'door_tubeEnter'), ['tube', 'Memorium', 'UnlockedArboriumTube']],
]);

const CRC = Uint32Array.from({length: 256}, (_, n) => {
  for (let k = 0; k < 8; k++) n = n & 1 ? n >>> 1 ^ 0xedb88320 : n >>> 1;
  return n;
});
function crc32(text) {
  let c = -1;
  for (const b of new TextEncoder().encode(text)) c = CRC[(c ^ b) & 255] ^ c >>> 8;
  return ~c >>> 0;
}

/** A short, stable ID such as SK-7F3QA, made from what identifies the item in the game. */
function uid(...parts) {
  const n = crc32(parts.map(p => p ?? 'None').join('|')); // spelled as Python does, so both give the same IDs
  return 'SK-' + [0, 1, 2, 3, 4].map(i => '0123456789ABCDEFGHJKMNPQRSTVWXYZ'[n >>> 5 * i & 31]).join('');
}
const decimal = x => Number.isInteger(x) ? x + '.0' : String(x);

const byText = (a, b) => a < b ? -1 : a > b ? 1 : 0;
const dist2 = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const roundEven = x => { const r = Math.round(x); return r - x === .5 && r % 2 ? r - 1 : r; };

class Heap {
  constructor(compare) { this.list = []; this.compare = compare; }
  push(item) {
    const list = this.list;
    let k = list.push(item) - 1;
    while (k) {
      const up = k - 1 >> 1;
      if (this.compare(list[up], item) <= 0) break;
      list[k] = list[up];
      k = up;
    }
    list[k] = item;
  }
  pop() {
    const list = this.list, top = list[0], item = list.pop();
    if (list.length) {
      let k = 0;
      for (;;) {
        let c = 2 * k + 1;
        if (c >= list.length) break;
        if (c + 1 < list.length && this.compare(list[c + 1], list[c]) < 0) c++;
        if (this.compare(list[c], item) >= 0) break;
        list[k] = list[c];
        k = c;
      }
      list[k] = item;
    }
    return top;
  }
}

/** What the player lacks, as [] or one phrase. 'HW' needs both; 'W/J' needs either; 'S/DHJ' needs S, or all of D, H and J. */
function missing(pd, needs) {
  const lacks = needs.split('/').map(way => [...way].filter(c => !pd[ABILITIES[c][0]]).map(c => ABILITIES[c][1]));
  if (lacks.some(way => !way.length)) return [];
  const within = (o, way) => o.length < way.length && o.every(x => way.includes(x));
  const least = lacks.filter((way, i) => !lacks.slice(0, i).some(o => o.join() === way.join()) && !lacks.some(o => within(o, way)));
  return [least.map(way => way.join(' + ')).join(' or ')];
}

/** The fewest abilities that make a climb possible, in `needs` form. Bit m of reach is set if the ability set m gets there. */
function climbNeeds(reach) {
  const ways = [0, 1, 2, 3, 4, 5, 6, 7].filter(m => reach >> m & 1);
  return ways.filter(m => !ways.some(o => o !== m && (o & m) === o)).map(m => [...CLIMBERS].filter((_, i) => m >> i & 1).join('')).join('/');
}

export function makeTracker(DATA, GATES, CLIMBS) {
  const DOORS = new Map(DATA.doors.map(d => [node(d[0].toLowerCase(), d[1]), d]));
  const ROOM_CASE = new Map(Object.keys(DATA.rooms).map(name => [name.toLowerCase(), name]));
  const TWINS = twins(), SHARED = sharedIds();
  const PARENT = Object.fromEntries(Object.keys(DATA.art).map(name => [name, startIn(name)?.[0] ?? name]));
  const DRAWN = new Set(Object.values(PARENT)); // the map shows no picture of the other rooms, so their exits land in unrelated places

  function toMap(scene, x, y) {
    const [rx, ry, rw, rh] = DATA.rooms[scene], [w, h] = DATA.size[scene];
    return [rx + (x / w - .5) * rw, ry + (y / h - .5) * rh];
  }

  function toRoom(scene, x, y) {
    const [rx, ry, rw, rh] = DATA.rooms[scene], [w, h] = DATA.size[scene];
    return [((x - rx) / rw + .5) * w, ((y - ry) / rh + .5) * h];
  }

  /** The room's bench (the named one if given), else its centre. Map segments such as Bone_10_left use their parent room. */
  function startIn(room, marker) {
    let scene = ROOM_CASE.get(room.toLowerCase());
    while (!has(DATA.size, scene)) {
      if (!room.includes('_')) return null;
      room = room.slice(0, room.lastIndexOf('_'));
      scene = ROOM_CASE.get(room.toLowerCase());
    }
    const benches = DATA.benches.filter(b => b[0] === scene), bench = benches.find(b => b[1] === marker) ?? benches[0], [w, h] = DATA.size[scene];
    return [scene, bench ? bench.slice(2, 4) : [w / 2, h / 2], !!bench];
  }

  /** room and gate id -> the next room, where both rooms record the same gate. The game marks it open only in the room you opened it from. */
  function twins() {
    const rooms = new Map(), out = new Map(), joined = new Set(DATA.doors.map(d => node(d[0], d[2])));
    for (const [room, v] of Object.entries(GATES)) for (const g of v.b) if (g.id) rooms.set(g.id, (rooms.get(g.id) ?? new Set()).add(room));
    for (const [id, two] of rooms) if (two.size === 2) for (const a of two) for (const b of two) if (joined.has(node(a, b))) out.set(node(a, id), b);
    return out;
  }

  /** Records that two different items share, so the record cannot say which one was taken. */
  function sharedIds() {
    const items = new Map();
    for (const p of DATA.pickups) { const key = node(p.scene.toLowerCase(), p.id); items.set(key, (items.get(key) ?? new Set()).add(p.item)); }
    return new Set([...items].filter(([, names]) => names.size > 1).map(([key]) => key));
  }

  /** What an unlock waits for beyond abilities, from its 'wants' list in data.json: hand-ins for a wish, fleas, crest slots and so on. */
  function wants(pd, u) {
    const held = new Map(pd.Collectables.savedData.map(c => [c.Name, c.Data.Amount ?? 0]));
    const quests = new Map((pd.QuestCompletionData?.savedData ?? []).map(q => [q.Name, q.Data]));
    const crests = new Map(pd.ToolEquips.savedData.map(c => [c.Name, c.Data]));
    const short = (have, count, name) => have >= count ? [] : [`${count} ${name} (you have ${have})`];
    const kinds = {
      flag: (field, phrase) => pd[field] ? [] : [phrase],
      is: (field, value, phrase) => pd[field] === value ? [] : [phrase],
      item: (item, count, name) => short(held.get(item) ?? 0, count, name),
      had: (item, name) => held.has(item) ? [] : [name], // it may have been used since
      wish(quest, title, items) {
        if (quests.get(quest)?.IsCompleted) return [];
        const lacks = items.flatMap(([item, count, name]) => short(held.get(item) ?? 0, count, name));
        return lacks.length ? [`${lacks.join(', ')} for the wish "${title}"`] : [];
      },
      fleas(count) { // 0 for all of them
        const fleas = [...Object.keys(pd).filter(k => k.startsWith('SavedFlea_')), 'CaravanLechSaved', 'MetTroupeHunterWild', 'tamedGiantFlea'];
        return short(fleas.filter(k => pd[k]).length, count || fleas.length, 'rescued fleas');
      },
      journal: count => short(pd.EnemyJournalKillData.list.filter(e => e.Record.Kills > 0).length, count, "kinds of enemy in the Hunter's Journal"),
      slots(count) { // the Hunter crest stops counting once Eva upgrades it, which she does first
        let open = 0;
        for (const [c, slots] of Object.entries(DATA.crestSlots)) {
          if (!crests.get(c)?.IsUnlocked) continue;
          const saved = crests.get(c).Slots ?? []; // the game may leave Slots out
          open += slots.filter((locked, i) => !locked || saved[i]?.IsUnlocked).length;
        }
        return short(open, count, 'open tool slots on crests other than Hunter');
      },
      berries() { // three for the wish, then three trades
        const eye = pd.Tools.savedData.some(x => x.Name === 'Mosscreep Tool 1' && x.Data.IsUnlocked);
        return short(held.get('Mossberry') ?? 0, 3 - (pd.druidMossBerriesSold ?? 0) + (eye ? 0 : 3), 'Mossberries');
      },
      needle: () => pd.nailUpgrades === 0 ? pd.spinnerDefeated ? [] : ['Bellhart saved from Widow'] : short(held.get('Pale_Oil') ?? 0, 1, 'Pale Oil'),
    };
    return (u.wants ?? []).flatMap(([kind, ...a]) => kinds[kind](...a));
  }

  /** The game's own map pins: 'locked' until their unlock condition holds, dropped once the thing itself is gone. */
  function mapPins(pd, bools, visited, everything) {
    const met = need => {
      if (need[0] === 'bool') return !!bools.get(node(need[1], need[2])) === !!need[3];
      const value = need[1] === 'UnlockedAnyTube' ? Object.entries(pd).some(([k, v]) => v === true && k.startsWith('Unlocked') && k.endsWith('Tube')) : pd[need[1]];
      return !!value === !!need[2];
    };
    const out = [];
    for (const p of DATA.pins) {
      if (!everything && !visited.has(p.room.toLowerCase())) continue;
      if (p.caravan !== null && p.caravan !== pd.CaravanTroupeLocation) continue;
      const unmet = p.needs.filter(n => !met(n));
      if (unmet.some(n => !n.at(-1))) continue;
      out.push({uid: uid('pin', p.kind, p.room, decimal(p.x), decimal(p.y)), kind: p.kind, room: startIn(p.room)?.[0] ?? '', at: p.room, x: p.x, y: p.y, locked: unmet.length > 0});
    }
    return out;
  }

  /** Abilities, crests, tools and upgrades. The save counts some upgrades without saying where each came from: those are 'unknown' when only some are found. */
  function unlocks(pd, tools, visited, everything) {
    const crests = new Set(pd.ToolEquips.savedData.filter(c => c.Data.IsUnlocked).map(c => c.Name));
    const got = ([kind, ...keys]) => {
      if (kind === 'flag') return !!pd[keys[0]];
      if (kind === 'needle') return pd.nailUpgrades >= 4;
      if (kind === 'slots') return !!pd.UnlockedExtraBlueSlot + !!pd.UnlockedExtraYellowSlot >= keys[0];
      if (kind === 'rest') {
        const label = keys[0] === 'ToolKitUpgrades' ? 'Crafting Kit Upgrade' : 'Tool Pouch Upgrade', alike = DATA.unlocks.filter(u => u.label === label).map(u => u.key);
        const spare = (pd[keys[0]] ?? 0) - alike.filter(k => k[0] === 'flag' && got(k)).length;
        return spare <= 0 ? false : spare >= alike.filter(k => k[0] === 'rest').length ? true : null;
      }
      return keys.some(k => (kind === 'crest' ? crests : tools).has(k));
    };
    const out = [];
    for (const u of DATA.unlocks) {
      if (u.shop) continue; // listed in the shop's stock
      const taken = got(u.key), seen = !!u.scene && visited.has(u.scene.toLowerCase());
      if (!(everything || taken || seen)) continue;
      if (!taken && (u.only && !pd[u.only] || u.until && pd[u.until])) continue; // not in this world
      const {scene, zone, marker, x, y, group, needs} = u;
      out.push({scene, zone, marker, x, y, group, needs, wants: taken ? [] : wants(pd, u), uid: uid('unlock', u.label, u.scene, ...u.key), unlock: true,
        label: u.key[0] === 'needle' ? `${u.label} (${pd.nailUpgrades} of 4)` : u.label, status: taken === null ? 'unknown' : taken ? 'taken' : seen ? 'left' : 'new'});
    }
    return out;
  }

  /** Each shopkeeper with what they sell: 'sale', 'bought', 'always' (restocks) or 'later', with what it waits for. */
  function shops(pd, visited, everything) {
    const tools = new Set(pd.Tools.savedData.filter(t => t.Data.IsUnlocked).map(t => t.Name));
    const relics = new Map(pd.Relics.savedData.map(r => [r.Name, r.Data]));
    const quests = new Map((pd.QuestCompletionData?.savedData ?? []).map(q => [q.Name, q.Data]));
    const flag = name => name === 'IsAnyRelicsDeposited' ? [...relics.values()].some(r => r.IsDeposited) : !!pd[name === 'BelltownHouseVisited' ? 'BelltownHouseUnlocked' : name];
    const owned = ([kind, ...names]) => kind === 'tool' ? names.some(n => tools.has(n)) : kind === 'relic' ? !!relics.get(names[0])?.IsCollected : !!pd[names[0]];
    const says = n => CONDITIONS[n] ?? (n.startsWith('SeenMapper') ? `you meet Shakra in ${STALLS[n.slice(10)] ?? n.slice(10)}` : n);
    const waitsFor = item => {
      const waits = item.quests.filter(([name, want, field]) => !!quests.get(name)?.[field] !== !!want).map(([name]) => `you complete the wish "${WISHES[name] ?? name}"`);
      const unmet = item.when.map(group => group.filter(([name, want]) => flag(name) !== !!want));
      if (unmet.length && unmet.every(group => group.length)) waits.push(unmet.map(group => group.map(([n]) => says(n)).join(' and ')).join(' or '));
      if (item.tools && tools.size < item.tools) waits.push(`you own ${item.tools} tools (you have ${tools.size})`);
      return waits.join(' and ');
    };
    const out = [];
    for (const s of DATA.shops) {
      let {scene, x, y} = s, note = '', known;
      if (s.key === 'shakra') {
        known = pd.metMapper;
        const stall = s.stalls.find(z => pd['SeenMapper' + z[0]] && !pd['MapperLeft' + z[0]]);
        if (stall) [, scene, x, y] = stall;
        note = stall ? 'She moves around; this is her likeliest spot' : 'She moves around';
      } else known = visited.has((s.pin || scene).toLowerCase()) || visited.has(scene.toLowerCase());
      if (!everything && !known) continue;
      const gone = !!(s.gone && pd[s.gone]), stock = [];
      let hidden = 0;
      for (const item of s.stock) {
        const bought = !!item.got && owned(item.got), waits = bought ? '' : waitsFor(item), status = bought ? 'bought' : waits ? 'later' : item.got ? 'sale' : 'always';
        if (status === 'later' && !everything) hidden++;
        else stock.push({name: item.name, cost: item.cost, also: item.also, status, waits});
      }
      out.push({uid: uid('shop', s.key), name: s.name, scene, pin: s.pin, zone: scene ? DATA.rooms[scene][4] : null, x, y, note: gone ? 'Has left' : note, gone, stock, hidden});
    }
    return out;
  }

  /** Which parts of a room connect right now. gates.json splits each room into walled-off areas and lists the gates and breakable walls between them.
   *  climbs.json lists each room's ledges and exits, with the ability sets that get Hornet from one to another. */
  class Passages {
    constructor(pd, bools, visited) {
      Object.assign(this, {pd, bools, visited, links: new Map(), known: new Map()});
      this.able = [...CLIMBERS].reduce((sum, c, i) => sum + (!!pd[ABILITIES[c][0]] << i), 0);
    }

    /** The climbs.json index of an exit (given by name), a listed item, or the ledge below a point. null if unknown. */
    ledge(room, spot) {
      const c = CLIMBS[room];
      if (!c) return null;
      if (typeof spot === 'string') return c.d.includes(spot) ? c.n + c.d.indexOf(spot) : null;
      const listed = c.p.findIndex(p => dist2(p, spot) < .2);
      if (listed >= 0) return c.n + c.d.length + listed;
      const area = this.area(room, spot[0], spot[1], c.g);
      return area ? area - 1 : null;
    }

    /** [extra cost, notes] for the climb from a to b, each an exit name or a point. */
    climb(room, a, b) {
      const c = CLIMBS[room], i = this.ledge(room, a), j = i === null ? null : this.ledge(room, b);
      if (j === null || i >= c.m.length || i === j) return [0, []];
      const reach = c.k[c.m[i].charCodeAt(j) - 48];
      if (!reach || reach >> this.able & 1) return [0, []]; // when no ability set gets there, the climb data is wrong, so ignore it
      return [BLOCKED, [`needs ${missing(this.pd, climbNeeds(reach))[0]} to climb`]];
    }

    area(room, x, y, grid = GATES[room]?.g) {
      if (!grid?.length) return 0;
      x = Math.trunc(x);
      y = Math.trunc(y);
      for (let reach = 0; reach < 4; reach++) for (let dy = -reach; dy <= reach; dy++) for (let dx = -reach; dx <= reach; dx++) {
        if (Math.max(Math.abs(dx), Math.abs(dy)) !== reach || y + dy < 0 || y + dy >= grid.length) continue;
        const row = grid[y + dy]; // pairs of area and run length
        let at = x + dx;
        for (let k = 0; k < row.length; k += 2) {
          if (at >= 0 && at < row[k + 1]) {
            if (row[k]) return row[k];
            break;
          }
          at -= row[k + 1];
        }
      }
      return 0;
    }

    door(d) { return GATES[d[0]]?.d[d[1]] ?? 0; }

    /** [cost, note, areas you can open it from or null for any] */
    cost(room, gate) {
      const on = (key, where = room) => !!key && !!this.bools.get(node(where.toLowerCase(), key)), twin = TWINS.get(node(room, gate.id));
      if (on(gate.id) || twin && on(gate.id, twin) || gate.lev.some(([key]) => on(key)) || ['Battle', 'Boss', 'Ambush'].some(w => gate.n.includes(w))) return [0, null, null];
      if (gate.pd) return !!this.pd[gate.pd[0]] === !!gate.pd[1] ? [0, null, null] : [BLOCKED, 'a closed gate', null];
      if (gate.t === 'break') return [40, 'break the wall', null];
      if (gate.t === 'oneway') return [UNSURE, 'a one-way wall, which may break only from the other side', null];
      if (gate.t === 'toll') return [60, 'pay the toll', null];
      if (gate.lev.length) {
        const beside = new Set(gate.j.flat()), sides = new Set(gate.lev.map(([, area]) => area));
        if (!gate.id && !gate.lev.some(([key]) => key)) return [40, 'a gate with a lever', null]; // the game keeps no record of these
        if ([...sides].some(area => !beside.has(area))) return [UNSURE, 'a closed gate; its lever is elsewhere in the room', null];
        return [40, 'use the lever to open the gate', sides];
      }
      if (gate.id) return [BLOCKED, 'a closed gate', null];
      return this.visited.has(room.toLowerCase()) ? [0, null, null] : [UNSURE, 'a gate whose state is unknown', null];
    }

    linksIn(room) {
      if (!this.links.has(room)) {
        const out = new Map();
        this.links.set(room, out);
        for (const gate of GATES[room].b) {
          const [cost, note, sides] = this.cost(room, gate);
          for (const areas of gate.j) for (const a of areas) for (const b of areas) {
            if (a === b) continue;
            const shut = sides !== null && !sides.has(a);
            if (!out.has(a)) out.set(a, []);
            out.get(a).push([b, shut ? BLOCKED : cost, shut ? 'a closed gate; its lever is on the other side' : note]);
          }
        }
      }
      return this.links.get(room);
    }

    /** [extra cost, notes] for going from a to b in a room, counting gates and climbs. */
    cross(room, a, b, areaA, areaB) {
      const gate = this.way(room, areaA, areaB), climb = this.climb(room, a, b);
      return [gate[0] + climb[0], [...gate[1], ...climb[1]]];
    }

    /** [extra cost, notes] for crossing a room from area a to area b. */
    way(room, a, b) {
      if (!a || !b || a === b) return [0, []];
      const key = node(room, a);
      if (!this.known.has(key)) {
        const best = new Map(), heap = new Heap((p, q) => p[0] - q[0] || p[1] - q[1] || byText(p[2].join('\0'), q[2].join('\0')));
        heap.push([0, a, []]);
        while (heap.list.length) {
          const [cost, at, notes] = heap.pop();
          if (best.has(at)) continue;
          best.set(at, [cost, notes]);
          for (const [to, extra, note] of this.linksIn(room).get(at) ?? []) if (!best.has(to)) heap.push([cost + extra, to, note && !notes.includes(note) ? [...notes, note] : notes]);
        }
        this.known.set(key, best);
      }
      return this.known.get(key).get(b) ?? [UNSURE, ['no clear way through']];
    }
  }

  /** The stations you can ride between now. */
  function stations(pd) {
    // The Bell Beast is gone from Act 3's start, or the Bell Centipede's, until you learn the Beastling Call
    const bell = pd.UnlockedFastTravel && (pd.UnlockedFastTravelTeleport || !(pd.blackThreadWorld || pd.bellCentipedeAppeared));
    const tube = [...STATIONS.values()].some(([kind, , flag]) => kind === 'tube' && flag && pd[flag]), runs = {bell, tube};
    return [...STATIONS].filter(([, [kind, , flag]]) => runs[kind] && (flag ? pd[flag] : kind === 'bell' || !pd.blackThreadWorld)).map(([key]) => key);
  }

  const roomOf = key => key.slice(0, key.indexOf('\0'));
  const beyond = d => node(d[2].toLowerCase(), d[3]);
  const isRide = (a, b) => STATIONS.has(a) && STATIONS.has(b) && roomOf(a) !== roomOf(b) && STATIONS.get(a)[0] === STATIONS.get(b)[0] && beyond(DOORS.get(a)) !== b;

  /** Cheapest walk from pos to every door in shown rooms: straight lines within a room, plus the cost of gates, and rides between the stations in stops.
   *  dist holds [cost, length]; prev holds [door before, notes]. */
  function routes(scene, pos, shown, ways, stops) {
    const byRoom = new Map(), dist = new Map(), prev = new Map(), heap = new Heap((p, q) => p[0] - q[0] || byText(p[1], q[1]));
    for (const [key, d] of DOORS) {
      const room = roomOf(key);
      if (!shown.has(room)) continue;
      if (!byRoom.has(room)) byRoom.set(room, []);
      byRoom.get(room).push([key, d]);
    }
    const push = (key, cost, length, came, notes = []) => {
      if (cost >= (dist.get(key)?.[0] ?? Infinity)) return;
      dist.set(key, [cost, length]);
      prev.set(key, [came, notes]);
      heap.push([cost, key]);
    };
    const here = ways.area(scene, ...pos);
    for (const [key, d] of byRoom.get(scene.toLowerCase()) ?? []) {
      const [extra, notes] = ways.cross(d[0], pos, d[1], here, ways.door(d)), step = dist2(pos, d.slice(4, 6));
      push(key, step + extra, step, null, notes);
    }
    while (heap.list.length) {
      const [cost, key] = heap.pop();
      if (cost > dist.get(key)[0]) continue;
      const d = DOORS.get(key), length = dist.get(key)[1], far = beyond(d);
      for (const [other, o] of byRoom.get(roomOf(key))) {
        const [extra, notes] = ways.cross(d[0], d[1], o[1], ways.door(d), ways.door(o)), step = dist2(d.slice(4, 6), o.slice(4, 6));
        push(other, cost + step + extra, length + step, key, notes);
      }
      if (DOORS.has(far) && shown.has(roomOf(far))) push(far, cost + 5, length + 5, key);
      if (stops.includes(key)) for (const other of stops) if (shown.has(roomOf(other)) && isRide(key, other)) push(other, cost + RIDE, length, key);
    }
    return {dist, prev, byRoom};
  }

  function exitSide(d) {
    const [w, h] = DATA.size[d[0]] ?? [1, 1], x = d[4] / w, y = d[5] / h;
    const side = [[x, 'left'], [1 - x, 'right'], [y, 'bottom'], [1 - y, 'top']].sort((a, b) => a[0] - b[0] || byText(a[1], b[1]))[0][1];
    const part = side === 'left' || side === 'right' ? y > .66 ? 'upper' : y < .33 ? 'lower' : 'middle' : x < .33 ? 'left side' : x > .66 ? 'right side' : 'middle';
    return `${side} exit (${part})`;
  }

  /** The way to each pickup not yet taken, nearest first. */
  function guide(pd, visited, shown, pickups, [scene, pos], ways, stops) {
    const {dist, prev, byRoom} = routes(scene, pos, shown, ways, stops), here = ways.area(scene, ...pos), out = [];
    for (const p of pickups) {
      if (p.status === 'taken' || !has(DATA.size, p.scene) || p.x === null) continue;
      const spot = toRoom(p.scene, p.x, p.y), area = ways.area(p.scene, ...spot);
      let best = [Infinity, 0, null, []];
      if (p.scene.toLowerCase() === scene.toLowerCase()) {
        const [extra, notes] = ways.cross(p.scene, pos, spot, here, area), step = dist2(pos, spot);
        best = [step + extra, step, null, notes];
      }
      for (const [key, d] of byRoom.get(p.scene.toLowerCase()) ?? []) {
        if (!dist.has(key)) continue;
        const [extra, notes] = ways.cross(p.scene, d[1], spot, ways.door(d), area), step = dist2(d.slice(4, 6), spot), [cost, length] = dist.get(key);
        if (cost + step + extra < best[0]) best = [cost + step + extra, length + step, key, notes];
      }
      if (best[0] === Infinity) continue;
      const chain = [], steps = [], name = key => DOORS.get(key)[0];
      for (let key = best[2]; key; key = prev.get(key)[0]) chain.unshift(key);
      chain.forEach((key, k) => {
        for (const note of prev.get(key)[1]) steps.push(`${name(key)}: ${note}`);
        const after = chain[k + 1];
        if (after && isRide(key, after)) {
          const [kind, station] = STATIONS.get(after);
          steps.push(`${name(key)}: ${kind === 'bell' ? 'ride the Bell Beast' : 'take the Ventrica'} to ${station}`);
        } else if (after && roomOf(after) !== roomOf(key)) steps.push(`${name(key)}: ${exitSide(DOORS.get(key))} to ${name(after)}${visited.has(roomOf(after)) ? '' : ' (not visited yet)'}`);
      });
      for (const note of best[3]) steps.push(`${p.scene}: ${note}`);
      const drawn = chain.filter(key => DRAWN.has(name(key)) && has(DATA.size, name(key)));
      const line = [toMap(scene, ...pos), ...drawn.map(key => toMap(name(key), ...DOORS.get(key).slice(4, 6))), [p.x, p.y]];
      const rides = []; // line[i] to line[i + 1]
      for (let k = 0; k + 1 < chain.length; k++) if (isRide(chain[k], chain[k + 1])) rides.push(chain.slice(0, k + 1).filter(key => drawn.includes(key)).length);
      for (let i = 1; i < drawn.length; i++) { // the two sides of a doorway overlap a little on the map, so meet in the middle
        if (rides.includes(i) || roomOf(drawn[i - 1]) === roomOf(drawn[i]) || dist2(line[i], line[i + 1]) >= .4) continue;
        line[i] = line[i + 1] = [0, 1].map(j => (line[i][j] + line[i + 1][j]) / 2);
      }
      const notes = [...chain.flatMap(key => prev.get(key)[1]), ...best[3]], blocked = best[0] >= BLOCKED;
      const why = blocked ? notes.find(n => n.startsWith('needs ')) ?? 'closed gate' : best[0] >= UNSURE ? notes.find(n => DOUBTS.some(d => n.startsWith(d))) ?? null : null;
      out.push({uid: p.uid ?? null, label: p.label, zone: p.zone, scene: p.scene, marker: p.marker, status: p.status, distance: roundEven(best[1]), cost: best[0],
        changes: chain.filter((key, k) => k && roomOf(chain[k - 1]) !== roomOf(key)).length - rides.length, rides, blocked, why, steps, line,
        at: [scene, ...drawn.map(name), p.scene], unlock: !!p.unlock, rooms: [...new Set([scene, ...chain.map(name), p.scene])], missing: p.missing ?? missing(pd, p.needs)});
    }
    return out.sort((a, b) => a.cost - b.cost);
  }

  /** Visited rooms, shown rooms, room records, and pickups with their status. */
  function found(save, everything, walked) {
    const pd = save.playerData, visited = new Set([...pd.scenesVisited, ...walked].map(s => s.toLowerCase())), shown = everything ? new Set(ROOM_CASE.keys()) : visited;
    for (const name of Object.entries(DATA.act3.with).filter(([, others]) => others.every(o => visited.has(o.toLowerCase()))).map(([name]) => name.toLowerCase())) visited.add(name); // pieces the game reveals along with other rooms
    const records = list => new Map(list.map(e => [node(e.SceneName.toLowerCase(), e.ID), e.Value]));
    const bools = records(save.sceneData.persistentBools.serializedList), hits = records(save.sceneData.persistentInts.serializedList);
    const tools = new Set(pd.Tools.savedData.filter(t => t.Data.IsUnlocked).map(t => t.Name)), relics = new Set(pd.Relics.savedData.filter(r => r.Data.IsCollected).map(r => r.Name));
    const pickups = [];
    for (const p of DATA.pickups) {
      const room = p.scene.toLowerCase(), saved = bools.get(node(room, p.id)), owned = tools.has(p.item) || relics.has(p.item), left = visited.has(room) ? 'left' : 'new';
      if (!shown.has(room) || p.only && !pd[p.only]) continue;
      if (!saved && p.until && pd[p.until]) continue; // no longer in the world
      let status;
      if (p.id.startsWith('SavedFlea_')) status = pd[p.id] ? 'taken' : left;
      else if (p.strings) {
        // Most rosary strings count hits up from -1 and break at a set number; those with none count down to 0
        const broken = Object.entries(p.strings).every(([s, goal]) => { const n = hits.get(node(room, s)) ?? (goal === null ? 1 : -1); return goal === null ? n <= 0 : n >= goal; });
        status = broken ? 'taken' : left;
      } else if (SHARED.has(node(room, p.id))) status = owned ? 'taken' : left;
      else if (saved !== undefined) status = saved ? 'taken' : 'left';
      else status = owned ? 'taken' : visited.has(room) ? 'unknown' : 'new';
      const {scene, label, zone, marker, x, y, needs} = p;
      pickups.push({scene, label, zone, marker, x, y, needs, uid: uid('pickup', p.label, p.scene, p.id), status, group: p.group ?? null});
    }
    const corpse = ROOM_CASE.get((pd.HeroCorpseScene || '').toLowerCase());
    if (has(DATA.size, corpse) && pd.HeroCorpseMoneyPool) {
      const [x, y] = toMap(corpse, pd.HeroDeathScenePos.x, pd.HeroDeathScenePos.y);
      pickups.push({uid: uid('cocoon'), scene: corpse, label: `Your cocoon (${pd.HeroCorpseMoneyPool} rosaries)`, zone: DATA.rooms[corpse][4], marker: null, x, y, needs: '', status: 'left', group: null});
    }
    pickups.push(...unlocks(pd, tools, visited, everything));
    for (const p of pickups) {
      const lacks = p.status === 'taken' ? [] : [...missing(pd, p.needs), ...p.wants ?? []];
      delete p.wants;
      p.missing = lacks.length ? [lacks.join(' and ')] : [];
    }
    return {visited, shown, bools, pickups};
  }

  const SIDE_ROOMS = sideRooms();

  /** Rooms the map lacks -> the one mapped door that leads to them, such as Bone Bottom's station. */
  function sideRooms() {
    const ways = new Map();
    for (const d of DATA.doors) if (d[2] && d[2] !== '[dynamic]' && !ROOM_CASE.has(d[2].toLowerCase()) && has(DATA.size, d[0]) && has(DATA.rooms, d[0])) ways.set(d[2].toLowerCase(), [...ways.get(d[2].toLowerCase()) ?? [], d]);
    return new Map([...ways].filter(([, doors]) => doors.length === 1).map(([room, [door]]) => [room, door]));
  }

  /** The game's {slot, room, x, y} with its place on the map as at, which is null in a room the map lacks. mapped is the room to count as visited, if any. */
  function place(spot) {
    const room = ROOM_CASE.get(spot.room.toLowerCase()), door = room ? null : SIDE_ROOMS.get(spot.room.toLowerCase());
    if (door) return {...spot, at: toMap(door[0], door[4], door[5]), room: door[0], x: door[4], y: door[5], inside: spot.room, mapped: null}; // stand at the door while inside
    return {...spot, at: has(DATA.size, room) ? toMap(room, spot.x, spot.y) : null, room: room ?? spot.room, mapped: room ?? null};
  }

  /** Everything the page draws. here is a result of place, and walked the rooms entered since the save was made. origin is a room to start from, target a place to lead to; been keeps routes to visited rooms, ride allows stations, everything lifts the spoiler filter. */
  function state(save, {origin = null, target = null, been = false, ride = false, everything = false, here = null, walked = []} = {}) {
    const pd = save.playerData, {visited, shown, bools, pickups} = found(save, everything, walked), last = startIn(pd.respawnScene, pd.respawnMarkerName);
    const tracking = !origin && !!here?.at;
    let start = tracking ? [here.room, [here.x, here.y], false] : origin ? startIn(origin) : last;
    if (!tracking && start && last && start[0] === last[0]) start = last;
    const ways = new Passages(pd, bools, visited), allowed = new Set(been && start ? [...visited, start[0].toLowerCase()] : shown), stops = ride ? stations(pd) : [];
    if (!pd.blackThreadWorld) for (const name of DATA.act3.in) allowed.delete(name.toLowerCase()); // the ruins do not exist before Act 3
    const lead = list => start ? guide(pd, visited, allowed, list, start, ways, stops) : [];
    if (target) {
      const listed = pickups.find(p => p.scene === target.scene && p.x === target.x && p.y === target.y); // a listed item knows more about what it needs than the page sends
      target = {label: '', zone: '', marker: null, status: 'left', ...target, needs: [...target.needs || ''].filter(c => has(ABILITIES, c) || c === '/').join(''), ...listed && {missing: listed.missing}};
    }
    const rooms = Object.entries(DATA.rooms).filter(([name]) => shown.has(name.toLowerCase())).map(([name, r]) => [name, ...r, visited.has(name.toLowerCase())]);
    const pick = from => Object.fromEntries(rooms.filter(([name]) => has(from, name)).map(([name]) => [name, from[name]]));
    const pins = mapPins(pd, bools, visited, everything), stores = shops(pd, visited, everything);
    return {rev: crc32(JSON.stringify([pins, stores, pickups, rooms])), percent: pd.completionPercentage, playTime: pd.playTime, here: pd.respawnScene, live: tracking,
      target: target && lead([target])[0] || null, start: start && [start[0], ...toMap(start[0], ...start[1]), start[2]], guide: lead(pickups), rooms, pins, shops: stores,
      art: pick(DATA.art), parent: pick(PARENT), pickups, act3: {on: !!pd.blackThreadWorld, out: DATA.act3.out, in: DATA.act3.in}};
  }

  return {state, place};
}
