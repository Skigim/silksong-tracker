"""Reads the player's position and progress from the running game. The handle has read rights only, so nothing here can change the game.

Field offsets are looked up by name. The Mono structure offsets below fit Unity 6000.0 and may need updating if the game changes engine version.
"""
import ctypes as C
import struct
import threading
import time
from ctypes import wintypes as W

EXE = 'Hollow Knight Silksong.exe'
QUERY_AND_READ = 0x0410

k32 = C.WinDLL('kernel32', use_last_error=True)
psapi = C.WinDLL('psapi', use_last_error=True)
k32.OpenProcess.restype = k32.CreateToolhelp32Snapshot.restype = W.HANDLE
k32.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
k32.CloseHandle.argtypes = [W.HANDLE]
k32.ReadProcessMemory.argtypes = [W.HANDLE, C.c_void_p, C.c_void_p, C.c_size_t, C.POINTER(C.c_size_t)]
psapi.EnumProcessModulesEx.argtypes = [W.HANDLE, C.c_void_p, W.DWORD, C.POINTER(W.DWORD), W.DWORD]
psapi.GetModuleBaseNameW.argtypes = [W.HANDLE, C.c_void_p, W.LPWSTR, W.DWORD]


class ProcessEntry(C.Structure):
    _fields_ = [('size', W.DWORD), ('usage', W.DWORD), ('pid', W.DWORD), ('heap', C.c_void_p), ('module', W.DWORD), ('threads', W.DWORD),
                ('parent', W.DWORD), ('priority', W.LONG), ('flags', W.DWORD), ('exe', W.WCHAR * 260)]


k32.Process32FirstW.argtypes = k32.Process32NextW.argtypes = [W.HANDLE, C.POINTER(ProcessEntry)]


def find_pid():
    snap = k32.CreateToolhelp32Snapshot(2, 0)
    entry = ProcessEntry(size=C.sizeof(ProcessEntry))
    try:
        more = k32.Process32FirstW(snap, C.byref(entry))
        while more:
            if entry.exe == EXE:
                return entry.pid
            more = k32.Process32NextW(snap, C.byref(entry))
    finally:
        k32.CloseHandle(snap)


class Game:
    def __init__(self, pid):
        self.layouts = {}
        self.handle = k32.OpenProcess(QUERY_AND_READ, False, pid)
        if not self.handle:
            raise OSError(f'cannot open the game (error {C.get_last_error()})')
        try:
            self.manager, self.hero = self.find_classes('GameManager', 'HeroController')
            self.manager_fields, self.hero_fields = self.fields(self.manager), self.fields(self.hero)
        except Exception:
            self.close()
            raise

    def close(self):
        k32.CloseHandle(self.handle)

    def read(self, address, size):
        buffer, got = C.create_string_buffer(size), C.c_size_t()
        if not k32.ReadProcessMemory(self.handle, address, buffer, size, C.byref(got)):
            raise OSError(f'read failed (error {C.get_last_error()})')
        return buffer.raw

    def ptr(self, address):
        return struct.unpack('<Q', self.read(address, 8))[0]

    def int(self, address):
        return struct.unpack('<i', self.read(address, 4))[0]

    def name(self, address):
        try:
            return self.read(address, 80).split(b'\0')[0].decode('utf-8', 'replace')
        except OSError:
            return ''

    def mono_export(self, wanted):
        modules, need = (C.c_void_p * 1024)(), W.DWORD()
        psapi.EnumProcessModulesEx(self.handle, modules, C.sizeof(modules), C.byref(need), 3)
        for base in modules[:need.value // 8]:
            label = C.create_unicode_buffer(260)
            psapi.GetModuleBaseNameW(self.handle, base, label, 260)
            if not label.value.lower().startswith('mono-'):
                continue
            table = base + self.int(base + self.int(base + 0x3c) + 0x88)
            count = self.int(table + 0x18)
            functions, names, ordinals = (base + self.int(table + o) for o in (0x1c, 0x20, 0x24))
            for i in range(count):
                if self.name(base + self.int(names + 4 * i)) == wanted:
                    return base + self.int(functions + 4 * struct.unpack('<H', self.read(ordinals + 2 * i, 2))[0])
        raise OSError('Mono is not loaded')

    def find_classes(self, *wanted):
        root = self.mono_export('mono_get_root_domain')  # mov rax, [rip + offset]
        node = self.ptr(self.ptr(root + 7 + self.int(root + 3)) + 0xa0)
        while node:
            assembly = self.ptr(node)
            if self.name(self.ptr(assembly + 0x10)) == 'Assembly-CSharp':
                break
            node = self.ptr(node + 8)
        else:
            raise OSError('game code is not loaded')
        cache = self.ptr(assembly + 0x60) + 0x4d0
        size, table = self.int(cache + 0x18), self.ptr(cache + 0x20)
        found = {}
        for cls in struct.unpack(f'<{size}Q', self.read(table, 8 * size)):
            while cls:
                name = self.name(self.ptr(cls + 0x48))
                if name in wanted:
                    found[name] = cls
                cls = self.ptr(cls + 0x108)
        if len(found) < len(wanted):
            raise OSError('game classes are not loaded')
        return [found[w] for w in wanted]

    def fields(self, cls):
        start, out = self.ptr(cls + 0x98), {}
        for i in range(self.int(cls + 0x100)):
            _, name, _, offset = struct.unpack('<QQQi', self.read(start + 32 * i, 28))
            out[self.name(name)] = offset
        return out

    def instance(self, cls, fields):
        vtable = self.ptr(self.ptr(cls + 0xd0) + 8)
        obj = self.ptr(self.ptr(vtable + 0x48 + 8 * self.int(cls + 0x5c)) + fields['_instance'])
        return obj if obj and self.ptr(self.ptr(obj)) == cls else None

    def text(self, address):
        return self.read(address + 0x14, 2 * self.int(address + 0x10)).decode('utf-16-le') if address else ''

    def position(self):
        """{'slot', 'room', 'x', 'y'}, or None while a room is loading or no save is open."""
        manager, hero = self.instance(self.manager, self.manager_fields), self.instance(self.hero, self.hero_fields)
        if not manager or not hero or self.in_menu(manager):
            return None
        f = self.manager_fields

        def room():
            entered = self.read(manager + f['hasFinishedEnteringScene'], 1)[0]
            moving = self.read(manager + f['<IsInSceneTransition>k__BackingField'], 1)[0]
            now, following = self.text(self.ptr(manager + f['sceneName'])), self.text(self.ptr(manager + f['nextSceneName']))
            return now if entered and not moving and now == following else None

        # While a room loads, its name pairs with the old room's coordinates, so check the room on both sides of the read
        before = room()
        history = self.ptr(hero + self.hero_fields['positionHistory'])
        if not before or not history or self.int(history + 0x18) < 1:
            return None
        x, y = struct.unpack('<2f', self.read(history + 0x20, 8))
        width, height = struct.unpack('<2f', self.read(manager + f['sceneWidth'], 8))
        if room() != before or not (0 <= x <= width and 0 <= y <= height):
            return None
        return {'slot': self.int(manager + f['profileID']), 'room': before, 'x': x, 'y': y}


    def in_menu(self, manager):
        return self.text(self.ptr(manager + self.manager_fields['sceneName'])).startswith('Menu_')

    def layout(self, cls):
        """{field: (offset, type code)} for a class and its parents."""
        if cls not in self.layouts:
            out, at = {}, cls
            while at:
                generic = self.read(at + 0x1b, 1)[0] & 7 == 3
                count, start = self.int((self.ptr(self.ptr(at + 0xf0)) if generic else at) + 0x100), self.ptr(at + 0x98)
                for i in range(count if start and 0 < count < 5000 else 0):
                    kind, name, _, offset = struct.unpack('<QQQi', self.read(start + 32 * i, 28))
                    bits = struct.unpack('<I', self.read(kind + 8, 4))[0]
                    if not bits & 0x10:  # static
                        out.setdefault(self.name(name), (offset, bits >> 16 & 0xff))
                at = self.ptr(at + 0x30)
            self.layouts[cls] = out
        return self.layouts[cls]

    def layout_of(self, obj):
        return self.layout(self.ptr(self.ptr(obj)))

    def field(self, obj, name):
        """The object a field points to, or 0."""
        spot = self.layout_of(obj).get(name)
        return self.ptr(obj + spot[0]) if spot else 0

    def flag(self, obj, name):
        return bool(self.read(obj + self.layout_of(obj)[name][0], 1)[0])

    def slots(self, array, count):
        """Raw struct entries of a collection's array, and their layout with offsets from the start of an entry."""
        cls = self.ptr(self.ptr(self.ptr(array)))
        size = self.int(cls + 0x1c) - 0x10
        raw = self.read(array + 0x20, size * count) if count else b''
        return [raw[i * size:(i + 1) * size] for i in range(count)], {k: v[0] - 0x10 for k, v in self.layout(cls).items()}

    def pairs(self, dictionary):
        """(key, raw value) for each entry of a Dictionary with string keys."""
        entries = self.field(dictionary, '_entries') if dictionary else 0
        if not entries:
            return
        rows, at = self.slots(entries, self.int(dictionary + self.layout_of(dictionary)['_count'][0]))
        for row in rows:
            if struct.unpack_from('<i', row)[0] >= 0:
                yield self.text(struct.unpack_from('<Q', row, at['key'])[0]), row[at['value']:]

    def strings(self, hashset):
        rows, at = self.slots(self.field(hashset, '_slots'), self.int(hashset + self.layout_of(hashset)['_lastIndex'][0]))
        return [self.text(struct.unpack_from('<Q', row, at['value'])[0]) for row in rows if struct.unpack_from('<i', row)[0] >= 0]

    def in_room(self, manager):
        """(room, id, value) for things in the current room: taken or not, or the hits a rosary string has left. The game copies these to its records only on leaving the room or saving."""
        def targets(delegate):
            parts = self.field(delegate, 'delegates')
            if not parts:
                return [self.field(delegate, 'm_target')]
            return [t for i in range(self.int(parts + 0x18)) if (one := self.ptr(parts + 0x20 + 8 * i)) for t in targets(one)]

        event, room = self.field(manager, 'SavePersistentObjects'), self.text(self.ptr(manager + self.manager_fields['sceneName']))
        for item in targets(event) if event else []:
            data = self.field(item, 'itemData') if item else 0
            kind = self.layout_of(data).get('Value', (0, 0))[1] if data else 0
            if kind not in (2, 8) or self.flag(item, 'dontSave'):
                continue
            name, done = self.text(self.field(data, 'ID')), self.flag(data, 'Value') if kind == 2 else None
            getter = self.field(item, 'OnGetSaveState')
            for owner in targets(getter) if getter else []:
                if kind == 2 and owner and self.layout_of(owner).get('activated', (0, 0))[1] == 2:
                    done = done or self.flag(owner, 'activated')
                elif kind == 8 and owner and self.layout_of(owner).get('hitsLeft', (0, 0))[1] == 8:
                    done = self.int(owner + self.layout_of(owner)['hitsLeft'][0])
            if name and done is not None:
                yield self.text(self.field(data, 'SceneName')) or room, name, done

    def progress(self):
        """The game's own live records, shaped like a decoded save, with the slot; None when no save is open."""
        manager = self.instance(self.manager, self.manager_fields)
        if not manager or not self.instance(self.hero, self.hero_fields) or self.in_menu(manager):
            return None
        player, scenes = self.field(manager, 'playerData'), self.field(manager, 'sceneData')
        layout = self.layout_of(player)
        raw, pd = self.read(player, max(o for o, _ in layout.values()) + 8), {}
        for name, (offset, kind) in layout.items():
            if kind in (2, 8, 12, 17):  # 17 is an enum, saved as its number
                pd[name] = struct.unpack_from({2: '<?', 8: '<i', 12: '<f', 17: '<i'}[kind], raw, offset)[0]
            elif kind == 14:
                pd[name] = self.text(struct.unpack_from('<Q', raw, offset)[0])
        x, y = struct.unpack_from('<2f', raw, layout['HeroDeathScenePos'][0])
        pd['HeroDeathScenePos'] = {'x': x, 'y': y}
        pd['scenesVisited'] = self.strings(self.field(player, 'scenesVisited'))
        # The wanted flag is the first field of each of these records
        for name, flag in (('Tools', 'IsUnlocked'), ('ToolEquips', 'IsUnlocked'), ('Relics', 'IsCollected')):
            rows = self.pairs(self.field(self.field(player, name), 'RuntimeData'))
            pd[name] = {'savedData': [{'Name': key, 'Data': {flag: bool(value[0])} | ({'IsDeposited': value[1:2] > b'\0'} if name == 'Relics' else {})} for key, value in rows]}
        rows = self.pairs(self.field(self.field(player, 'QuestCompletionData'), 'RuntimeData'))
        pd['QuestCompletionData'] = {'savedData': [{'Name': key, 'Data': {'IsCompleted': value[8:9] > b'\0', 'WasEverCompleted': value[9:10] > b'\0'}} for key, value in rows]}
        crests = {c['Name']: c['Data'] for c in pd['ToolEquips']['savedData']}
        for key, value in self.pairs(self.field(self.field(player, 'ToolEquips'), 'RuntimeData')):
            slots = struct.unpack_from('<Q', value, 8)[0]
            rows, at = self.slots(self.field(slots, '_items'), self.int(slots + self.layout_of(slots)['_size'][0])) if slots else ([], {})
            crests[key]['Slots'] = [{'IsUnlocked': row[at['IsUnlocked']] > 0} for row in rows]
        # The next two records each start with the number wanted: how many are held, and how many were killed
        rows = self.pairs(self.field(self.field(player, 'Collectables'), 'RuntimeData'))
        pd['Collectables'] = {'savedData': [{'Name': key, 'Data': {'Amount': struct.unpack_from('<i', value)[0]}} for key, value in rows]}
        rows = self.pairs(self.field(self.field(player, 'EnemyJournalKillData'), 'dictionary'))
        pd['EnemyJournalKillData'] = {'list': [{'Name': key, 'Record': {'Kills': struct.unpack_from('<i', value)[0]}} for key, value in rows]}
        bools = {}
        for scene, inner in self.pairs(self.field(self.field(scenes, 'persistentBools'), 'scenes')):
            for key, value in self.pairs(struct.unpack_from('<Q', inner)[0]):
                bools[scene, key] = self.flag(struct.unpack_from('<Q', value)[0], 'Value')
        ints = {}
        for scene, inner in self.pairs(self.field(self.field(scenes, 'persistentInts'), 'scenes')):
            for key, value in self.pairs(struct.unpack_from('<Q', inner)[0]):
                item = struct.unpack_from('<Q', value)[0]
                ints[scene, key] = self.int(item + self.layout_of(item)['Value'][0])
        for scene, key, done in self.in_room(manager):
            if isinstance(done, bool):
                bools[scene, key] = done or bools.get((scene, key), False)
            else:
                ints[scene, key] = done
        return self.int(manager + self.manager_fields['profileID']), {'playerData': pd, 'sceneData': {'persistentBools': {
            'serializedList': [{'SceneName': s, 'ID': i, 'Value': v} for (s, i), v in bools.items()]}, 'persistentInts': {
            'serializedList': [{'SceneName': s, 'ID': i, 'Value': v} for (s, i), v in ints.items()]}}}


lock = threading.Lock()
game, retry_at = None, 0


def position():
    """The player's position, or None if the game is closed, loading, or unreadable."""
    global game, retry_at
    with lock:
        try:
            if game is None:
                if time.monotonic() < retry_at:
                    return None
                retry_at = time.monotonic() + 5
                pid = find_pid()
                if not pid:
                    return None
                game = Game(pid)
            return game.position()
        except (OSError, KeyError, struct.error, UnicodeDecodeError, OverflowError, ValueError, MemoryError):
            if game:
                game.close()
                game = None
            return None


progress_lock = threading.Lock()  # separate, so reading progress never holds up the position
latest = [None, 0, 0]  # progress, when read, when tried


def progress():
    """(slot, save-shaped progress) read at most four times a second, or None. A read can fail while the game is
    changing its records, so the last good one stands in for up to 15 s."""
    with progress_lock:
        now, source = time.monotonic(), game
        if source and now - latest[2] >= .25:
            latest[2] = now
            try:
                found = source.progress()
                if found:
                    latest[:2] = [found, now]
            except (OSError, KeyError, struct.error, UnicodeDecodeError, OverflowError, ValueError, MemoryError, RecursionError):
                pass
        return latest[0] if now - latest[1] < 15 else None
