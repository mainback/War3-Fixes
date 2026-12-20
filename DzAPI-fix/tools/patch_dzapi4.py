"""Build DzAPI fix v4 from the ORIGINAL dzclient_api.dll 1.25.3.2003 (SHA256 CB0F0C9B145D7A1C...).

v4 = v3 (below, byte-identical except the end of INSTALL) plus

  C. Font atlas fix for Game.dll 1.28.5 (GxuFontUtil.cpp; approach of github.com/s09289728096/WC3FontAtlasFix,
     MIT; code rewritten here). Glyph bitmaps are cached per font (font+0x1C hash) apart from their atlas slots
     (CHARCODEDESC, font+0x44 hash). When a slot is evicted (Game+0x15AB30) the bitmap stays cached with its
     "redraw" flag (glyph+0x24) at 0, so when the character comes back it is placed in a new slot
     (Game+0x15A140 -> UV setter Game+0x15B110) but never drawn there: the slot shows the previous owner's
     pixels (wrong glyph). The page update (Game+0x1627F0) also skips zero-alpha source pixels and leaves the
     rows below the bitmap alone, so a redrawn glyph sits on top of the previous owner's pixels (overlap).
       - hook Game+0x15B218 (end of the UV setter, edi = slot): if slot->glyph and glyph+0x24 == 0, set it
         to 1. The page's own dirty flag is set by the placing code (Game+0x158986 / Game+0x15F3C5).
       - hook Game+0x1628CD (page update, just after the glyph+0x24 gate; edx = slot, esi = page,
         ebp = frame): clear the slot's own rectangle (x = slot+0x34 .. slot+0x38 inclusive, rows
         [ebp-8]/256 .. +[ebp+0x10]) to 0 before the glyph is drawn. Checked first: [ebp-8] % 256 == 0,
         [ebp-8]/256 == [ebp+0x1C] (band y kept by the game), esi == [ebp-4] (page), x <= end < 256,
         0 < height <= 256 - y, page pixels != 0. Otherwise the clear is skipped (counted).
     Each hook is installed only if an FNV-1a hash over its function's bytes (relocated bytes left out, so a
     rebased Game.dll matches too) equals the 1.28.5.7680 value; the two hooks are independent.

v3 = v2 (v1 game-end DzAPI guard + Game.dll frame-name registry fix, see patch_dzapi2.py) plus:

  A. When a game ends (the first per-frame tick with no CGameWar3 after a tick with one), DzAPI's per-game
     state is reset with DzAPI's own code. DzAPI never does this itself, so it piles up for the whole
     War3 session (5,427 UI event registrations and 30 key/mouse registrations after 5 games):
       - UI event table dz+0x3379C (unordered_map<frame*, list<registration>>): erase(begin) until empty,
         using DzAPI's erase (dz+0x1BD70, the one DzDestroyFrame uses).
       - key / mouse / wheel / mouse-move / window-size registrations dz+0x33670 (std::array of 5
         std::vectors of 0x2C-byte records): each record's destructor (dz+0xBD20) runs, then last = first.
         These records fire again, by Jass function name or trigger handle, in every later game.
       - DzAPI's "current event" context (dz+0x17C50).
       - DzEnableWideScreen flag (dz+0x3365C -> 0) and DzSetCustomFovFix factor (dz+0x3301C -> 1.0),
         read by DzAPI's projection-matrix hook in every later game and in the menu.
     Only DzAPI's own memory and the C runtime heap are touched (no Game.dll or Jass calls).
  B. Menu cursor (approach of github.com/EVSkyFall/War3-Map-Exit-Fix, MIT): a map's war3mapSkin.txt stays
     loaded after the game (Game.dll keeps CSkinCustom at Game+0xD31F1C until the next map loads), so the
     glue menu asks for the map's cursor model, which no longer loads, and the cursor disappears.
       - hook Game+0x3761E0 (skin lookup, fastcall key/category): while no game is running and the glue
         menu is the active root, key "Cursor" is answered from the base skin (Game+0x376218); every
         other key and every in-game lookup is unchanged.
       - after a game, once per tick until it sticks (at most 120 tries while the glue menu is active):
         refresh the glue cursor sprite (Game+0x313330), bind it to the root cursor frame (Game+0x11F100)
         and check that the cursor frame shows it (Game+0x1256D0).
     Every Game.dll function used is byte-checked first (table below); on any mismatch B is not installed
     (A and v2 still are).

Layout: the new code block (0x800 bytes) sits at the end of .text (RVA 0x23800..0x24000, up to .rdata);
the file grows by 0x800 (.text raw 0x22800 -> 0x23000, later sections and the debug directory's file
pointers move).
Variables live past the end of .data (zero at load); v2's 20 bytes keep their place and meaning:
  0x33814 v2 tramp  0x33818 v2 skip target  0x3381C v2 state  0x33820 v2 skips  0x33824 'W3FX'
  0x33828 'W3F3'    0x3382C lookup-hook state (1 started, 2 hooked, 3 bytes differ, 4 install failed)
  0x33830 lookup trampoline           0x33834 menu "Cursor" lookups answered from the base skin
  0x33838 in a game since last reset  0x3383C game ends (resets done)
  0x33840 UI entries erased at the last end   0x33844 key/mouse records cleared at the last end
  0x33848 menu cursor pending   0x3384C cursor tries   0x33850 cursor restored count
  0x33854 UI entries erased in total   0x33858 key/mouse records cleared in total
  0x3385C widescreen flag at the last end   0x33860 FOV factor (float bits) at the last end
  0x33864..0x3387F Game.dll addresses (game slot, active root, glue root, refresh, bind, getter, base skin)
.data VirtualSize 0x814 -> 0x880 (v3). All new code is position independent.

v4 layout: v3's routines keep their places and bytes; the new code fills gaps of v3's block:
  CLRDET 0x23B5C (after CLEAR), UVDET 0x23C84 (after CURSOR), FHOOK 0x23D7C (after DETOUR2),
  FHASH 0x23F18 / descriptors 0x23F40 / hash ranges 0x23F70 (after the v3 tables).
  INSTALL grows at its end only (after label 'out'): 'W3F4', then FHOOK for each site.
v4 variables (past v3's): 0x33880 'W3F4', 0x33884 UV hook state, 0x33888 UV trampoline,
  0x3388C slots placed (UV setter calls seen), 0x33890 glyphs re-armed (redraw flag was 0),
  0x33894 clear hook state, 0x33898 clear trampoline, 0x3389C slot clears done, 0x338A0 clears skipped.
  States as in v3: 1 started, 2 hooked, 3 bytes differ, 4 install failed. .data VirtualSize -> 0x8A4.

usage: python -I patch_dzapi4.py <original dll> <output dll> <Game.dll 1.28.5.7680>
"""
import hashlib
import struct
import sys

SRC, DST, GAMEDLL = sys.argv[1], sys.argv[2], sys.argv[3]
orig = open(SRC, 'rb').read()
sha_in = hashlib.sha256(orig).hexdigest().upper()
assert sha_in.startswith('CB0F0C9B145D7A1C'), 'unexpected dzclient_api.dll build: ' + sha_in
d = bytearray(orig)

PEOFF = struct.unpack_from('<I', d, 0x3C)[0]
NSEC = struct.unpack_from('<H', d, PEOFF + 6)[0]
OPTSZ = struct.unpack_from('<H', d, PEOFF + 20)[0]
OPT = PEOFF + 24
SH = OPT + OPTSZ
secs = []
for i in range(NSEC):
    name = bytes(d[SH + 40 * i: SH + 40 * i + 8]).rstrip(b'\0').decode()
    vsz, va, rsz, raw = struct.unpack_from('<IIII', d, SH + 40 * i + 8)
    secs.append(dict(name=name, va=va, vsz=vsz, raw=raw, rsz=rsz, hdr=SH + 40 * i))
names = [s['name'] for s in secs]
assert names == ['.text', '.rdata', '.data', '.rsrc', '.reloc'], names
T, R, DA = secs[0], secs[1], secs[2]
assert (T['va'], T['vsz'], T['raw'], T['rsz']) == (0x1000, 0x227A9, 0x400, 0x22800)
assert (DA['va'], DA['vsz'], DA['rsz']) == (0x33000, 0x814, 0x200)
assert R['va'] == 0x24000 and len(d) == secs[-1]['raw'] + secs[-1]['rsz']
assert secs[3]['va'] >= 0x34000
IMAGE_BASE = struct.unpack_from('<I', d, OPT + 28)[0]
assert IMAGE_BASE == 0x10000000


def off(rva):
    for s in secs:
        if s['va'] <= rva < s['va'] + max(s['vsz'], s['rsz']):
            assert rva - s['va'] < s['rsz'], hex(rva)
            return s['raw'] + rva - s['va']
    raise ValueError(hex(rva))


def at(rva, n):
    return bytes(d[off(rva):off(rva) + n])


def put(rva, data, expect=None):
    o = off(rva)
    if expect is not None:
        assert bytes(d[o:o + len(expect)]) == expect, 'bytes at +0x%X differ: %s' % (rva, bytes(d[o:o + len(expect)]).hex())
    d[o:o + len(data)] = data


def rel32(src_next, target):
    return struct.pack('<i', target - src_next)


def u32(v):
    return struct.pack('<I', v & 0xFFFFFFFF)


def s32(v):
    return struct.pack('<i', v)


def va(rva):                 # absolute address at the preferred base, as it appears in the file
    return u32(IMAGE_BASE + rva)


# ---------------- DzAPI addresses (RVAs in dzclient_api.dll) ----------------
GET_GAME_ADDR = 0x123A0      # cdecl uint32 GetGameAddr(uint32 offset) = Game.dll base + offset
PER_FRAME = 0x18510
STR_EMPTY_AND_DEQUE_EMPTY = 0x1BC60
DEQUE_EMPTY = 0x1BDF0
DEQUE_POP_FRONT = 0x1BE50
UPDATE_CALLBACK = 0x33750
PENDING_QUEUE = 0x337BC
UI_TABLE = 0x3379C           # unordered_map<CFrame*, list<reg>>: +0 list head, +4 size
UI_ERASE = 0x1BD70           # thiscall iterator* erase(iterator* out, iterator where), ret 8
KEY_VECS = 0x33670           # std::array<std::vector<record>, 5> (first, last, end), record 0x2C bytes
KEY_KINDS = 5
KEY_REC_DTOR = 0xBD20        # thiscall record::~record() (destroys the std::string at +0x14)
KEY_REC_SIZE = 0x2C
RESET_CONTEXT = 0x17C50      # cdecl void(): [0x33640] = -1, [0x3363C] = 0
WIDE_FLAG = 0x3365C          # DzEnableWideScreen(enable): [0x3365C] = enable (bss, default 0)
FOV_FACTOR = 0x3301C         # DzSetCustomFovFix(r): [0x3301C] = r (.data, default 1.0f)
FLOAT_ONE = 0x3F800000
G = 0x237AC                  # v1 per-frame guard
IAT_INLINE_INSTALL = 0x24174  # ydbase ?inline_install@hook@base@@YA_NPAII@Z

# ---------------- Game.dll 1.28.5 addresses (RVAs) ----------------
CGAMEWAR3_OFFSET = 0xD305E0  # CGameWar3* (0 = no game)
ACTIVE_ROOT = 0xD0F9A4       # active UI root
GLUE_ROOT = 0xD31824         # CGlueMgr*
CUSTOM_SKIN = 0xD31F1C       # CSkinCustom* (map skin)
SKIN_LOOKUP = 0x3761E0       # fastcall const char* lookup(const char* key, const char* category)
SKIN_BASE = 0x376218         # lookup's base-skin path (ebx = category, edi = key, esi = 0)
GLUE_REFRESH = 0x313330      # thiscall void CGlueMgr::refresh cursor (new sprite from skin "Cursor")
CURSOR_BIND = 0x11F100       # stdcall void bind(sprite) to the active root's cursor frame
CURSOR_GETTER = 0x1256D0     # thiscall CSprite* CCursorFrame::sprite() or 0
ROOT_GETTER = 0x14C410       # mov eax, [ACTIVE_ROOT] / ret
GLUE_SITE = 0x3112C5         # mov eax, [GLUE_ROOT]
CURSOR_STR = 0xA99E98        # "Cursor"
GLUE_SPRITE = 0x2C           # CGlueMgr: cursor sprite
GLUE_CURSOR_FRAME = 0x16C    # CGlueMgr (root): CCursorFrame*
SPRITE_MODEL = 0x20          # sprite: model (0 = not loaded)
GAME_SITE = 0x12135C         # v2: mov esi,eax / mov ecx,edi / push esi / call Unlink / ... / ret
GAME_SITE_BYTES = bytes.fromhex('8bf08bcf56e8ea1800008b178bcf56ff125f5ec3')   # Game+0x12135C..0x12136F

# byte checks for part B: (rva, original bytes) and (rva of an absolute pointer, target rva)
CHECK_BYTES = [
    (SKIN_LOOKUP, bytes.fromhex('535657 8bf9 33f6 8b0d')),            # push ebx/esi/edi, mov edi,ecx, xor esi,esi, mov ecx,[
    (SKIN_LOOKUP + 13, bytes.fromhex('8bda 85c9 7425')),               # mov ebx,edx, test ecx,ecx, je +0x25 (-> base path)
    (SKIN_BASE, bytes.fromhex('85db 7409 8bcb e81d170000')),           # test ebx,ebx, je, mov ecx,ebx, call 0x377940
    (GLUE_REFRESH, bytes.fromhex('558bec51 5657 8bf9 b901000000 e83e23ecff 6a00 6a00 6a00 8bf0 e891c90700 50 33d2 b9')),
    (GLUE_REFRESH + 0x27, bytes.fromhex('e8842e0600 8bd0 8bce e8db3cecff')),   # call lookup, mov edx,eax, mov ecx,esi, call
    (GLUE_REFRESH + 0x35, bytes.fromhex('6a00 6a01 8d55fc c745fc00000000 8bce e8c637ecff 56 8bcf ddd8 e83cbde0ff 8bce e8352cd8ff 5f5e 8be5 5d c3')),
    (CURSOR_BIND, bytes.fromhex('558bec e808d30200 85c0 7411 6a01 8bc8 e80bd30200 8bc8 5d e913cb0200 5d c20400')),
    (CURSOR_GETTER, bytes.fromhex('83b974010000 00 7409 8b8178010000 8b00 c3')),
    (ROOT_GETTER, b'\xA1'), (ROOT_GETTER + 5, b'\xC3'),
    (GLUE_SITE, b'\xA1'),
]
CHECK_ABS = [
    (SKIN_LOOKUP + 9, CUSTOM_SKIN),
    (GLUE_REFRESH + 0x23, CURSOR_STR),
    (ROOT_GETTER + 1, ACTIVE_ROOT),
    (GLUE_SITE + 1, GLUE_ROOT),
]
assert (GLUE_REFRESH + 0x2C) + struct.unpack('<i', bytes.fromhex('842e0600'))[0] == SKIN_LOOKUP
assert (SKIN_LOOKUP + 0x13) + 0x25 == SKIN_BASE
assert sum(len(b) for _, b in CHECK_BYTES) + 4 * len(CHECK_ABS) < 0x200

# ---------------- v4: Game.dll 1.28.5 font atlas sites ----------------
UV_SITE = 0x15B218           # mov eax,[edi+0x3C] / pop edi / pop esi / pop ebx / mov dword [eax+0x58],1 / ...
CL_SITE = 0x1628CD           # mov ecx,[edx+0x34] / add ecx,[ebp-0x8] / cmp dword [ebp-0xC],0 / ...
UV_RANGES = [(0x15B110, 6), (0x15B11D, 5), (0x15B166, 6), (0x15B1FA, 49)]   # UV setter, no relocated bytes
CL_RANGES = [(0x1627F0, 0x2B), (0x16281F, 0x1CD)]                           # page update 0x1627F0..0x1629EC
UV_HASH = 0x664EE197         # FNV-1a over UV_RANGES of Game.dll 1.28.5.7680
CL_HASH = 0x2EF4BB84         # FNV-1a over CL_RANGES
FNV_OFFSET, FNV_PRIME = 0x811C9DC5, 0x01000193
GAME_SHA256 = '05285A28E5C55A0BE0C2948EE7E3B41426A1B6D74359B7D3EA57EA322F690420'

gd = open(GAMEDLL, 'rb').read()
assert hashlib.sha256(gd).hexdigest().upper() == GAME_SHA256, 'Game.dll is not 1.28.5.7680'
_gpe = struct.unpack_from('<I', gd, 0x3C)[0]
_gopt = _gpe + 24
_gsh = _gopt + struct.unpack_from('<H', gd, _gpe + 20)[0]
_gsecs = [struct.unpack_from('<IIII', gd, _gsh + 40 * i + 8) for i in range(struct.unpack_from('<H', gd, _gpe + 6)[0])]


def gat(rva, n):
    for vsz, sva, rsz, raw in _gsecs:
        if sva <= rva and rva + n <= sva + rsz:
            return gd[raw + rva - sva: raw + rva - sva + n]
    raise ValueError(hex(rva))


def fnv(ranges):
    h = FNV_OFFSET
    for r, n in ranges:
        for b in gat(r, n):
            h = ((h ^ b) * FNV_PRIME) & 0xFFFFFFFF
    return h


assert fnv(UV_RANGES) == UV_HASH and fnv(CL_RANGES) == CL_HASH
assert gat(UV_SITE, 13) == bytes.fromhex('8b473c 5f5e5b c74058010000 00'.replace(' ', ''))
assert gat(UV_SITE - 5, 5) == bytes.fromhex('f30f7f4348')             # movdqu [ebx+0x48], xmm0 (UV store)
assert gat(CL_SITE - 13, 23) == bytes.fromhex('8b7a3c 837f2400 0f84d7000000 8b4a34 034df8 837df400'.replace(' ', ''))
assert gat(0x1627FB, 5) == bytes.fromhex('8bf18975fc')                 # mov esi,ecx / mov [ebp-4],esi
assert gat(0x162871, 3) == bytes.fromhex('894d10')                     # mov [ebp+0x10],ecx (font+0x1B0)
assert gat(0x16288D, 3) == bytes.fromhex('895d1c') and gat(0x162898, 3) == bytes.fromhex('897df8')
assert gat(0x162981, 3) == bytes.fromhex('8b75fc')                     # mov esi,[ebp-4] after a draw
assert gat(0x1629BA, 0x1D) == bytes.fromhex('8b4d10 8b7df8 8b5508 03d9 037de0 83c210 ff4dec 895508 895d1c 897df8'.replace(' ', ''))
assert gat(0x162984, 7) == bytes.fromhex('c7402400000000')             # glyph+0x24 = 0 after drawing
assert gat(0x1629E9, 3) == b'\xc2\x18\x00'                              # end of the page update
assert gat(0x158986, 6) == bytes.fromhex('c70301000000')               # page dirty = 1 after a placement
assert gat(0x15F3C5, 6) == bytes.fromhex('c70001000000')               # page dirty = 1 after an eviction
# no base relocation inside the hashed bytes (so a rebased Game.dll hashes the same)
_rrva, _rsz = struct.unpack_from('<II', gd, _gopt + 96 + 8 * 5)
_relocs = []
_o = 0
_blk = gat(_rrva, _rsz)
while _o < len(_blk):
    _page, _bsz = struct.unpack_from('<II', _blk, _o)
    if _bsz == 0:
        break
    for _i in range((_bsz - 8) // 2):
        _e = struct.unpack_from('<H', _blk, _o + 8 + 2 * _i)[0]
        if _e >> 12 == 3:
            _relocs.append(_page + (_e & 0xFFF))
    _o += _bsz
assert len(_relocs) > 100000
for _r, _n in UV_RANGES + CL_RANGES:
    assert not [x for x in _relocs if x + 4 > _r and x < _r + _n], hex(_r)

# ---------------- variables (RVAs, past the end of .data) ----------------
VAR_TRAMP, VAR_SKIP, VAR_STATE, VAR_COUNT, VAR_MAGIC = 0x33814, 0x33818, 0x3381C, 0x33820, 0x33824
_vars = ['V3_MAGIC', 'LK_STATE', 'LK_TRAMP', 'LK_REDIR', 'SEEN_GAME', 'GAME_ENDS', 'UI_LAST', 'KEY_LAST',
         'CUR_PENDING', 'CUR_TRIES', 'CUR_FIXES', 'UI_TOTAL', 'KEY_TOTAL', 'WIDE_LAST', 'FOV_LAST',
         'P_GAMESLOT', 'P_ACTIVE', 'P_GLUE', 'FN_REFRESH', 'FN_BIND', 'FN_GETTER', 'J_BASESKIN']
V = {n: 0x33828 + 4 * i for i, n in enumerate(_vars)}
DATA_VSIZE3 = 0x33828 + 4 * len(_vars) - DA['va']
assert DATA_VSIZE3 == 0x880 and V['WIDE_LAST'] == 0x3385C and V['P_GAMESLOT'] == 0x33864
_vars4 = ['V4_MAGIC', 'UV_STATE', 'UV_TRAMP', 'UV_ALL', 'UV_REARM', 'CL_STATE', 'CL_TRAMP', 'CL_DONE', 'CL_SKIP']
V.update({n: 0x33880 + 4 * i for i, n in enumerate(_vars4)})
DATA_VSIZE = 0x33880 + 4 * len(_vars4) - DA['va']
assert DATA_VSIZE == 0x8A4 and V['CL_SKIP'] == 0x338A0
MAGIC = 0x58463357           # bytes 'W3FX' (v2 and later)
MAGIC3 = 0x33463357          # bytes 'W3F3' (v3 and later)
MAGIC4 = 0x34463357          # bytes 'W3F4'
CURSOR_TRY_LIMIT = 120
UI_ERASE_LIMIT = 0x100000
KEY_REC_LIMIT = 0x10000

# ---------------- new code block ----------------
NEW = 0x23800
BLOCK = 0x800                # .text then ends exactly where .rdata starts (RVA 0x24000)
PF = NEW + 0x000
INSTALL = NEW + 0x040
TICK = NEW + 0x200
CLEAR = NEW + 0x280
CURSOR = NEW + 0x400
DETOUR = NEW + 0x4C0         # v2 map_exit detour (same code as v2, new place)
DETOUR2 = NEW + 0x500        # v3 skin lookup detour
TABLES = NEW + 0x600
# v4 parts, in the gaps after v3's routines (v3 sizes: CLEAR 219, CURSOR 129, DETOUR2 123, tables 279)
CLRDET = NEW + 0x35C         # font: slot clear detour (Game+0x1628CD)
UVDET = NEW + 0x484          # font: UV setter detour (Game+0x15B218)
FHOOK = NEW + 0x57C          # font: check one site and hook it (called from INSTALL)
FHASH = NEW + 0x718          # font: FNV-1a over Game.dll ranges
FDESC = NEW + 0x740          # font: two 24-byte site descriptors
FRANGES = NEW + 0x770        # font: (rva, length) lists, 0-terminated

# ---------------- sanity checks on the DzAPI code we rely on (original file) ----------------
assert at(GET_GAME_ADDR, 22).hex() == '558becff15784102108bc8ff158441021003450 85dc3'.replace(' ', '')
assert at(DEQUE_EMPTY + 10, 5) == b'\xe8' + rel32(DEQUE_EMPTY + 15, STR_EMPTY_AND_DEQUE_EMPTY)
assert all(b == 0 for b in at(0x237A9, 0x57))
iat = struct.unpack_from('<I', d, off(IAT_INLINE_INSTALL))[0]   # unbound IAT holds the hint/name RVA
assert d[off(iat) + 2: off(iat) + 2 + 38] == b'?inline_install@hook@base@@YA_NPAII@Z\0', d[off(iat):off(iat) + 40]
# UI table erase: prologue and 'ret 8'
assert at(UI_ERASE, 9).hex() == '558bec83ec0c894dfc' and at(UI_ERASE + 0x5B, 3) == b'\xc2\x08\x00'
# DzDestroyFrame: push where / lea eax,[ebp-0x10] / push eax (out) / mov ecx, UI_TABLE / call UI_ERASE
assert at(0x19219, 15) == b'\x52\x8d\x45\xf0\x50\xb9' + va(UI_TABLE) + b'\xe8' + rel32(0x19228, UI_ERASE)
# key records: destructor, element size of the vectors, vector selection (this + kind * 0xC)
assert at(KEY_REC_DTOR, 0x16) == bytes.fromhex('558bec51894dfc8b4dfc83c114e8') + rel32(KEY_REC_DTOR + 0x12, 0x9930) + bytes.fromhex('8be55dc3')
assert at(0xBC1B, 5) == b'\xb9' + va(KEY_VECS)                   # register: mov ecx, KEY_VECS / call array::operator[]
assert at(0xD107, 4) == b'\x6b\x45\x08\x0c'                       # array::operator[]: imul eax, [ebp+8], 0xC
assert at(0xBB7E, 4) == b'\x83\x7d\x08\x05'                       # register: kind < 5
assert at(0xBB37, 9) == b'\x68' + va(0xD150) + b'\x6a\x05\x6a\x0c'   # array dtor: 5 vectors of 0xC bytes
assert at(RESET_CONTEXT, 25) == b'\x55\x8b\xec\xc7\x05' + va(0x33640) + b'\xff\xff\xff\xff\xc7\x05' + va(0x3363C) + b'\0\0\0\0\x5d\xc3'
# DzEnableWideScreen / DzSetCustomFovFix only store their argument in these globals
assert at(0x19AD0, 13) == b'\x55\x8b\xec\x8b\x45\x08\xa3' + va(WIDE_FLAG) + b'\x5d\xc3'
assert at(0x19AB0, 20) == b'\x55\x8b\xec\x8b\x45\x08\xf3\x0f\x10\x00\xf3\x0f\x11\x05' + va(FOV_FACTOR) + b'\x5d\xc3'
assert struct.unpack_from('<I', d, off(FOV_FACTOR))[0] == FLOAT_ONE
# the only other users of the two globals: DzAPI's projection hook (reads)
assert at(0x1847C, 7) == b'\x83\x3d' + va(WIDE_FLAG) + b'\x00'
assert at(0x18333, 8) == b'\xf3\x0f\x59\x05' + va(FOV_FACTOR)

# ---------------- v1, unchanged (see patch_dzapi.py) ----------------
g = bytearray()
g += b'\x68' + u32(CGAMEWAR3_OFFSET)
g += b'\xE8' + rel32(G + 0x0A, GET_GAME_ADDR)
g += b'\x59'
g += b'\x83\x38\x00'
g += b'\x0F\x85' + rel32(G + 0x14, PER_FRAME)
g += b'\x56'
g += b'\xE8\x00\x00\x00\x00'
g += b'\x5E'
g += b'\x8D\x8E' + s32(UPDATE_CALLBACK - (G + 0x1A))
g += b'\xC7\x41\x10\x00\x00\x00\x00'
g += b'\x83\x79\x14\x10'
g += b'\x72\x02'
g += b'\x8B\x09'
g += b'\xC6\x01\x00'
g += b'\x8D\x8E' + s32(PENDING_QUEUE - (G + 0x1A))
g += b'\xE8' + rel32(G + 0x3E, DEQUE_EMPTY)
g += b'\x84\xC0'
g += b'\x75\x0D'
g += b'\x8D\x8E' + s32(PENDING_QUEUE - (G + 0x1A))
g += b'\xE8' + rel32(G + 0x4D, DEQUE_POP_FRONT)
g += b'\xEB\xE4'
g += b'\x5E'
g += b'\xC3'
assert len(g) == 0x51
put(G, bytes(g), expect=bytes(len(g)))

ui_old = bytes.fromhex('837df800751a' '68f3000000' '68dccc0210' 'e86238ffff' '83c408')
u = bytearray()
u += b'\x83\x7D\xF8\x00'
u += b'\x74\x12'
u += b'\x68' + u32(CGAMEWAR3_OFFSET)
u += b'\xE8' + rel32(0x180E9, GET_GAME_ADDR)
u += b'\x59'
u += b'\x83\x38\x00'
u += b'\x75\x0A'
u += b'\x66\x90'
assert len(u) == 24 == len(ui_old)
put(0x180D9, bytes(u), expect=ui_old)
assert at(0x180F1, 8) == bytes.fromhex('8b45e8e9f9000000')

rva_r, sz_r = struct.unpack_from('<II', d, OPT + 96 + 8 * 5)
o = off(rva_r)
end = o + sz_r
hit = None
while o < end:
    page, bsz = struct.unpack_from('<II', d, o)
    if bsz == 0:
        break
    for i in range((bsz - 8) // 2):
        e = struct.unpack_from('<H', d, o + 8 + 2 * i)[0]
        if (e >> 12) and page + (e & 0xFFF) == 0x180E5:
            hit = o + 8 + 2 * i
    o += bsz
assert hit == 0x3284C, hit
struct.pack_into('<H', d, hit, 0)


# ---------------- assembler helper ----------------
JCC = {'jo': 0x0, 'jno': 0x1, 'jb': 0x2, 'jae': 0x3, 'je': 0x4, 'jne': 0x5, 'jbe': 0x6, 'ja': 0x7,
       'js': 0x8, 'jns': 0x9, 'jl': 0xC, 'jge': 0xD, 'jle': 0xE, 'jg': 0xF}
EAX, ECX, EDX, EBX, ESP, EBP, ESI, EDI = range(8)


class Asm:
    def __init__(self, rva):
        self.rva = rva
        self.b = bytearray()
        self.labels = {}
        self.fix8 = []

    def here(self):
        return self.rva + len(self.b)

    def emit(self, bs):
        self.b += bs

    def label(self, name):
        assert name not in self.labels, name
        self.labels[name] = self.here()

    def base(self, reg, name):
        """call $+5 / pop reg ; reg = address of label name"""
        self.emit(b'\xE8\x00\x00\x00\x00')
        self.label(name)
        self.emit(bytes([0x58 + reg]))
        return self.labels[name]

    def j8(self, cc, name):
        self.emit(bytes([0xEB if cc == 'jmp' else 0x70 + JCC[cc], 0]))
        self.fix8.append((len(self.b) - 1, name))

    def call(self, target):
        self.emit(b'\xE8' + rel32(self.here() + 5, target))

    def jmp(self, target):
        self.emit(b'\xE9' + rel32(self.here() + 5, target))

    def done(self, limit):
        for pos, name in self.fix8:
            disp = self.labels[name] - (self.rva + pos + 1)
            assert -128 <= disp <= 127, (name, disp)
            self.b[pos] = disp & 0xFF
        assert len(self.b) <= limit, (hex(self.rva), len(self.b), limit)
        return bytes(self.b)


def m32(op, reg, base, disp):
    """op r/m32 with [base + disp32] (base != esp)."""
    assert base != ESP
    return bytes(op) + bytes([0x80 | (reg << 3) | base]) + s32(disp)


def mov_r_m(reg, base, disp):      # mov reg, [base+disp32]
    return m32([0x8B], reg, base, disp)


def mov_m_r(base, disp, reg):      # mov [base+disp32], reg
    return m32([0x89], reg, base, disp)


def mov_m_i(base, disp, imm):      # mov dword [base+disp32], imm32
    return m32([0xC7], 0, base, disp) + u32(imm)


def cmp_m_i8(base, disp, imm8):    # cmp dword [base+disp32], imm8
    return m32([0x83], 7, base, disp) + bytes([imm8 & 0xFF])


def cmp_m_i32(base, disp, imm):    # cmp dword [base+disp32], imm32
    return m32([0x81], 7, base, disp) + u32(imm)


def inc_m(base, disp):             # inc dword [base+disp32]
    return m32([0xFF], 0, base, disp)


def lea_r_m(reg, base, disp):      # lea reg, [base+disp32]
    return m32([0x8D], reg, base, disp)


def call_m(base, disp):            # call dword [base+disp32]
    return m32([0xFF], 2, base, disp)


def add_m_r(base, disp, reg):      # add [base+disp32], reg
    return m32([0x01], reg, base, disp)


# ---- PF: called by the per-frame stub (dz+0x185B0) ----
a = Asm(PF)
A = a.base(EAX, 'A')
a.emit(cmp_m_i8(EAX, VAR_STATE - A, 0))                 # INSTALL already ran?
a.j8('jne', 'tick')
a.call(INSTALL)                                         # once
a.label('tick')
a.call(TICK)                                            # v3: game-end reset + menu cursor
a.jmp(G)                                                # v1 guard (returns to the stub)
pf = a.done(INSTALL - PF)

# ---- INSTALL: cdecl void(), keeps ebx/esi/edi ----
a = Asm(INSTALL)
a.emit(b'\x56\x57\x53')                                 # push esi / push edi / push ebx
B = a.base(ESI, 'B')
a.emit(mov_m_i(ESI, VAR_MAGIC - B, MAGIC))              # 'W3FX'
a.emit(mov_m_i(ESI, V['V3_MAGIC'] - B, MAGIC3))         # 'W3F3'
a.emit(mov_m_i(ESI, VAR_STATE - B, 1))
a.emit(mov_m_i(ESI, V['LK_STATE'] - B, 1))
a.emit(b'\x6A\x00')                                     # push 0
a.call(GET_GAME_ADDR)                                   # eax = Game.dll base
a.emit(b'\x59')                                         # pop ecx
a.emit(b'\x8B\xD8')                                     # mov ebx, eax
for var, rva in (('P_GAMESLOT', CGAMEWAR3_OFFSET), ('P_ACTIVE', ACTIVE_ROOT), ('P_GLUE', GLUE_ROOT),
                 ('FN_REFRESH', GLUE_REFRESH), ('FN_BIND', CURSOR_BIND), ('FN_GETTER', CURSOR_GETTER),
                 ('J_BASESKIN', SKIN_BASE)):
    a.emit(lea_r_m(EAX, EBX, rva))                      # lea eax, [ebx+rva]
    a.emit(mov_m_r(ESI, V[var] - B, EAX))               # mov [esi+var], eax
# -- v2 part: Game+0x12135C, same checks and hook as v2 --
a.emit(lea_r_m(EDI, EBX, GAME_SITE))                    # lea edi, [ebx+0x12135C]
for k in range(5):
    v = struct.unpack_from('<I', GAME_SITE_BYTES, 4 * k)[0]
    a.emit((b'\x81\x3F' if k == 0 else b'\x81\x7F' + bytes([4 * k])) + u32(v))   # cmp dword [edi+4k], v
    a.j8('jne', 'v2_mismatch')
a.emit(b'\x8D\x47\x11')                                 # lea eax, [edi+0x11]  (Game+0x12136D)
a.emit(mov_m_r(ESI, VAR_SKIP - B, EAX))
a.emit(mov_m_r(ESI, VAR_TRAMP - B, EDI))                # hook target
a.emit(lea_r_m(EAX, ESI, DETOUR - B))
a.emit(b'\x50')                                         # push detour
a.emit(lea_r_m(EAX, ESI, VAR_TRAMP - B))
a.emit(b'\x50')                                         # push &tramp
a.emit(mov_r_m(EAX, ESI, IAT_INLINE_INSTALL - B))
a.emit(b'\xFF\xD0')                                     # call inline_install (cdecl bool)
a.emit(b'\x83\xC4\x08')                                 # add esp, 8
a.emit(b'\x84\xC0')                                     # test al, al
a.emit(b'\xB8' + u32(4))                                # mov eax, 4 (failed)
a.j8('je', 'v2_store')
a.emit(b'\xB8' + u32(2))                                # mov eax, 2 (hooked)
a.label('v2_store')
a.emit(mov_m_r(ESI, VAR_STATE - B, EAX))
a.j8('jmp', 'v3')
a.label('v2_mismatch')
a.emit(mov_m_i(ESI, VAR_STATE - B, 3))
# -- v3 part B: byte checks, then hook the skin lookup --
a.label('v3')
a.emit(lea_r_m(EDX, ESI, TABLES - B))                   # edx = byte table
a.label('chk_loop')
a.emit(b'\x8B\x02')                                     # mov eax, [edx]        (rva, 0 = end)
a.emit(b'\x85\xC0')                                     # test eax, eax
a.j8('je', 'abs_start')
a.emit(b'\x0F\xB7\x4A\x04')                             # movzx ecx, word [edx+4]  (length)
a.emit(b'\x8D\x3C\x18')                                 # lea edi, [eax+ebx]    (Game bytes)
a.emit(b'\x56')                                         # push esi
a.emit(b'\x8D\x72\x06')                                 # lea esi, [edx+6]      (expected bytes)
a.emit(b'\x8D\x14\x0E')                                 # lea edx, [esi+ecx]    (next entry)
a.emit(b'\xF3\xA6')                                     # repe cmpsb
a.emit(b'\x5E')                                         # pop esi
a.j8('jne', 'v3_mismatch')
a.j8('jmp', 'chk_loop')
a.label('abs_start')
a.emit(b'\x83\xC2\x04')                                 # add edx, 4            (abs table follows)
a.label('abs_loop')
a.emit(b'\x8B\x02')                                     # mov eax, [edx]        (rva of pointer, 0 = end)
a.emit(b'\x85\xC0')                                     # test eax, eax
a.j8('je', 'v3_install')
a.emit(b'\x8B\x4A\x04')                                 # mov ecx, [edx+4]      (target rva)
a.emit(b'\x03\xCB')                                     # add ecx, ebx          (expected pointer)
a.emit(b'\x39\x0C\x18')                                 # cmp [eax+ebx], ecx
a.j8('jne', 'v3_mismatch')
a.emit(b'\x83\xC2\x08')                                 # add edx, 8
a.j8('jmp', 'abs_loop')
a.label('v3_install')
a.emit(lea_r_m(EAX, EBX, SKIN_LOOKUP))
a.emit(mov_m_r(ESI, V['LK_TRAMP'] - B, EAX))            # hook target
a.emit(lea_r_m(EAX, ESI, DETOUR2 - B))
a.emit(b'\x50')                                         # push detour2
a.emit(lea_r_m(EAX, ESI, V['LK_TRAMP'] - B))
a.emit(b'\x50')                                         # push &lk_tramp
a.emit(mov_r_m(EAX, ESI, IAT_INLINE_INSTALL - B))
a.emit(b'\xFF\xD0')                                     # call inline_install
a.emit(b'\x83\xC4\x08')                                 # add esp, 8
a.emit(b'\x84\xC0')                                     # test al, al
a.emit(b'\xB8' + u32(4))
a.j8('je', 'v3_store')
a.emit(b'\xB8' + u32(2))
a.label('v3_store')
a.emit(mov_m_r(ESI, V['LK_STATE'] - B, EAX))
a.j8('jmp', 'out')
a.label('v3_mismatch')
a.emit(mov_m_i(ESI, V['LK_STATE'] - B, 3))
a.label('out')
INSTALL_V3_LEN = a.here() - INSTALL                     # v3's INSTALL up to here is unchanged
# -- v4 part C: font atlas hooks (esi = B, ebx = Game.dll base) --
a.emit(mov_m_i(ESI, V['V4_MAGIC'] - B, MAGIC4))         # 'W3F4'
a.emit(lea_r_m(EDI, ESI, FDESC - B))                    # UV setter site
a.call(FHOOK)
a.emit(lea_r_m(EDI, ESI, FDESC + 24 - B))               # page update site
a.call(FHOOK)
a.emit(b'\x5B\x5F\x5E')                                 # pop ebx / pop edi / pop esi
a.emit(b'\xC3')
inst = a.done(TICK - INSTALL)

# ---- TICK: cdecl void(), every frame (after INSTALL) ----
a = Asm(TICK)
a.emit(b'\x56')                                         # push esi
Tb = a.base(ESI, 'T')
a.emit(mov_r_m(EAX, ESI, V['P_GAMESLOT'] - Tb))         # eax = &CGameWar3 slot
a.emit(b'\x85\xC0')
a.j8('je', 'out')
a.emit(b'\x83\x38\x00')                                 # cmp dword [eax], 0
a.j8('je', 'nogame')
a.emit(mov_m_i(ESI, V['SEEN_GAME'] - Tb, 1))            # in a game
a.emit(mov_m_i(ESI, V['CUR_PENDING'] - Tb, 1))
a.emit(mov_m_i(ESI, V['CUR_TRIES'] - Tb, 0))
a.j8('jmp', 'out')
a.label('nogame')
a.emit(cmp_m_i8(ESI, V['SEEN_GAME'] - Tb, 0))
a.j8('je', 'cursor')
a.emit(mov_m_i(ESI, V['SEEN_GAME'] - Tb, 0))            # the game just ended
a.emit(inc_m(ESI, V['GAME_ENDS'] - Tb))
a.call(CLEAR)
a.label('cursor')
a.emit(cmp_m_i8(ESI, V['CUR_PENDING'] - Tb, 0))
a.j8('je', 'out')
a.emit(cmp_m_i8(ESI, V['LK_STATE'] - Tb, 2))            # only with the lookup hook in place
a.j8('jne', 'out')
a.call(CURSOR)
a.label('out')
a.emit(b'\x5E')                                         # pop esi
a.emit(b'\xC3')
tick = a.done(CLEAR - TICK)

# ---- CLEAR: cdecl void(), keeps ebx/esi/edi ----
a = Asm(CLEAR)
a.emit(b'\x56\x57\x53')                                 # push esi / push edi / push ebx
Cb = a.base(ESI, 'C')
# UI event table: erase(begin()) until empty
a.emit(lea_r_m(EBX, ESI, UI_TABLE - Cb))                # ebx = &table
a.emit(b'\x33\xFF')                                     # xor edi, edi          (erased)
a.emit(b'\x83\xEC\x04')                                 # sub esp, 4            (out iterator)
a.label('ui_loop')
a.emit(b'\x83\x7B\x04\x00')                             # cmp dword [ebx+4], 0  (size)
a.j8('je', 'ui_done')
a.emit(b'\x81\xFF' + u32(UI_ERASE_LIMIT))               # cmp edi, limit
a.j8('jae', 'ui_done')
a.emit(b'\x8B\x03')                                     # mov eax, [ebx]        (list head)
a.emit(b'\x85\xC0')                                     # test eax, eax
a.j8('je', 'ui_done')
a.emit(b'\x8B\x08')                                     # mov ecx, [eax]        (first = head->next)
a.emit(b'\x3B\xC8')                                     # cmp ecx, eax
a.j8('je', 'ui_done')
a.emit(b'\x51')                                         # push ecx              (where)
a.emit(b'\x8D\x44\x24\x04')                             # lea eax, [esp+4]      (&out)
a.emit(b'\x50')                                         # push eax
a.emit(b'\x8B\xCB')                                     # mov ecx, ebx
a.call(UI_ERASE)                                        # thiscall, ret 8
a.emit(b'\x47')                                         # inc edi
a.j8('jmp', 'ui_loop')
a.label('ui_done')
a.emit(b'\x83\xC4\x04')                                 # add esp, 4
a.emit(mov_m_r(ESI, V['UI_LAST'] - Cb, EDI))
a.emit(add_m_r(ESI, V['UI_TOTAL'] - Cb, EDI))
# key / mouse / wheel / move / resize registrations
a.emit(mov_m_i(ESI, V['KEY_LAST'] - Cb, 0))
a.emit(lea_r_m(EBX, ESI, KEY_VECS - Cb))                # ebx = vector 0
a.label('vec_loop')
a.emit(lea_r_m(EAX, ESI, KEY_VECS + KEY_KINDS * 0xC - Cb))
a.emit(b'\x3B\xD8')                                     # cmp ebx, eax
a.j8('jae', 'vec_done')
a.emit(b'\x8B\x3B')                                     # mov edi, [ebx]        (first)
a.emit(b'\x85\xFF')                                     # test edi, edi
a.j8('je', 'vec_next')
a.label('rec_loop')
a.emit(b'\x3B\x7B\x04')                                 # cmp edi, [ebx+4]      (last)
a.j8('jae', 'rec_done')
a.emit(cmp_m_i32(ESI, V['KEY_LAST'] - Cb, KEY_REC_LIMIT))
a.j8('jae', 'rec_done')
a.emit(b'\x8B\xCF')                                     # mov ecx, edi
a.call(KEY_REC_DTOR)                                    # record::~record()
a.emit(inc_m(ESI, V['KEY_LAST'] - Cb))
a.emit(b'\x83\xC7' + bytes([KEY_REC_SIZE]))             # add edi, 0x2C
a.j8('jmp', 'rec_loop')
a.label('rec_done')
a.emit(b'\x8B\x03')                                     # mov eax, [ebx]
a.emit(b'\x89\x43\x04')                                 # mov [ebx+4], eax      (last = first)
a.label('vec_next')
a.emit(b'\x83\xC3\x0C')                                 # add ebx, 0xC
a.j8('jmp', 'vec_loop')
a.label('vec_done')
a.emit(mov_r_m(EAX, ESI, V['KEY_LAST'] - Cb))
a.emit(add_m_r(ESI, V['KEY_TOTAL'] - Cb, EAX))
a.call(RESET_CONTEXT)
# widescreen flag / FOV factor back to their load-time values
a.emit(mov_r_m(EAX, ESI, WIDE_FLAG - Cb))
a.emit(mov_m_r(ESI, V['WIDE_LAST'] - Cb, EAX))
a.emit(mov_m_i(ESI, WIDE_FLAG - Cb, 0))
a.emit(mov_r_m(EAX, ESI, FOV_FACTOR - Cb))
a.emit(mov_m_r(ESI, V['FOV_LAST'] - Cb, EAX))
a.emit(mov_m_i(ESI, FOV_FACTOR - Cb, FLOAT_ONE))
a.emit(b'\x5B\x5F\x5E')                                 # pop ebx / pop edi / pop esi
a.emit(b'\xC3')
clr = a.done(CLRDET - CLEAR)

# ---- CURSOR: cdecl void(), keeps ebx/esi/edi ----
a = Asm(CURSOR)
a.emit(b'\x56\x57\x53')
Kb = a.base(ESI, 'K')
a.emit(mov_r_m(EAX, ESI, V['P_GLUE'] - Kb))
a.emit(b'\x8B\x18')                                     # mov ebx, [eax]        (glue)
a.emit(b'\x85\xDB')
a.j8('je', 'out')
a.emit(mov_r_m(EAX, ESI, V['P_ACTIVE'] - Kb))
a.emit(b'\x3B\x18')                                     # cmp ebx, [eax]        (glue menu active?)
a.j8('jne', 'out')
a.emit(cmp_m_i32(ESI, V['CUR_TRIES'] - Kb, CURSOR_TRY_LIMIT))
a.j8('jae', 'giveup')
a.emit(inc_m(ESI, V['CUR_TRIES'] - Kb))
a.emit(b'\x8B\xCB')                                     # mov ecx, ebx
a.emit(call_m(ESI, V['FN_REFRESH'] - Kb))               # refresh(glue)
a.emit(b'\x8B\x7B' + bytes([GLUE_SPRITE]))              # mov edi, [ebx+0x2C]   (glue cursor sprite)
a.emit(b'\x85\xFF')
a.j8('je', 'out')
a.emit(b'\x83\x7F' + bytes([SPRITE_MODEL]) + b'\x00')   # cmp dword [edi+0x20], 0  (model loaded?)
a.j8('je', 'out')
a.emit(b'\x57')                                         # push edi
a.emit(call_m(ESI, V['FN_BIND'] - Kb))                  # bind(sprite), stdcall
a.emit(b'\x8B\x8B' + s32(GLUE_CURSOR_FRAME))            # mov ecx, [ebx+0x16C]  (cursor frame)
a.emit(b'\x85\xC9')
a.j8('je', 'out')
a.emit(call_m(ESI, V['FN_GETTER'] - Kb))                # eax = sprite shown by the cursor frame
a.emit(b'\x3B\xC7')                                     # cmp eax, edi
a.j8('jne', 'out')
a.emit(mov_m_i(ESI, V['CUR_PENDING'] - Kb, 0))          # done
a.emit(inc_m(ESI, V['CUR_FIXES'] - Kb))
a.j8('jmp', 'out')
a.label('giveup')
a.emit(mov_m_i(ESI, V['CUR_PENDING'] - Kb, 0))
a.label('out')
a.emit(b'\x5B\x5F\x5E')
a.emit(b'\xC3')
cur = a.done(UVDET - CURSOR)

# ---- DETOUR (v2, same code): entered from Game+0x12135C with eax = entry (or NULL), edi = registry table ----
a = Asm(DETOUR)
Db = a.base(ECX, 'D')                                   # ecx is reloaded by the trampoline
a.emit(b'\x85\xC0')                                     # test eax, eax
a.j8('je', 'skip')
a.emit(b'\xFF\xA1' + s32(VAR_TRAMP - Db))               # jmp [ecx+tramp]
a.label('skip')
a.emit(inc_m(ECX, VAR_COUNT - Db))
a.emit(b'\xFF\xA1' + s32(VAR_SKIP - Db))                # jmp [ecx+skip]
det = a.done(DETOUR2 - DETOUR)

# ---- DETOUR2 (v3): entered from Game+0x3761E0, ecx = key, edx = category; eax is free ----
a = Asm(DETOUR2)
a.emit(b'\x56')                                         # push esi
Lb = a.base(ESI, 'L')
a.emit(mov_r_m(EAX, ESI, V['P_GAMESLOT'] - Lb))
a.emit(b'\x83\x38\x00')                                 # cmp dword [eax], 0    (game running?)
a.j8('jne', 'orig')
a.emit(mov_r_m(EAX, ESI, V['P_GLUE'] - Lb))
a.emit(b'\x8B\x00')                                     # mov eax, [eax]        (glue)
a.emit(b'\x85\xC0')
a.j8('je', 'orig')
a.emit(b'\x50')                                         # push eax
a.emit(mov_r_m(EAX, ESI, V['P_ACTIVE'] - Lb))
a.emit(b'\x8B\x00')                                     # mov eax, [eax]        (active root)
a.emit(b'\x3B\x04\x24')                                 # cmp eax, [esp]
a.emit(b'\x58')                                         # pop eax (flags kept)
a.j8('jne', 'orig')
a.emit(b'\x85\xC9')                                     # test ecx, ecx         (key)
a.j8('je', 'orig')
for i, ch in enumerate(b'Cursor\0'):                    # strcmp(key, "Cursor"), stops at the first mismatch
    a.emit(b'\x80\x39' + bytes([ch]) if i == 0 else b'\x80\x79' + bytes([i, ch]))
    a.j8('jne', 'orig')
a.emit(inc_m(ESI, V['LK_REDIR'] - Lb))
a.emit(mov_r_m(EAX, ESI, V['J_BASESKIN'] - Lb))         # eax = Game+0x376218
a.emit(b'\x5E')                                         # pop esi               (caller's esi)
a.emit(b'\x53\x56\x57')                                 # push ebx / push esi / push edi   (= lookup prologue)
a.emit(b'\x8B\xF9')                                     # mov edi, ecx
a.emit(b'\x33\xF6')                                     # xor esi, esi
a.emit(b'\x8B\xDA')                                     # mov ebx, edx
a.emit(b'\xFF\xE0')                                     # jmp eax               (base skin path)
a.label('orig')
a.emit(mov_r_m(EAX, ESI, V['LK_TRAMP'] - Lb))
a.emit(b'\x5E')                                         # pop esi
a.emit(b'\xFF\xE0')                                     # jmp eax               (trampoline)
det2 = a.done(FHOOK - DETOUR2)

# ---- byte check tables ----
tb = bytearray()
for rva, bs in CHECK_BYTES:
    assert 0 < len(bs) < 0x10000
    tb += u32(rva) + struct.pack('<H', len(bs)) + bs
tb += u32(0)
for rva, target in CHECK_ABS:
    tb += u32(rva) + u32(target)
tb += u32(0)
assert TABLES + len(tb) <= FHASH, hex(len(tb))

# ---- v4 FHOOK: edi = site descriptor, esi = INSTALL's B, ebx = Game.dll base; keeps ebx/esi/edi ----
# descriptor: +0 site rva, +4 ranges (rel. B), +8 expected FNV-1a, +0xC state var, +0x10 trampoline var,
#             +0x14 detour (all rel. B)
a = Asm(FHOOK)
a.emit(b'\x8B\x47\x0C')                                 # mov eax, [edi+0xC]    (state)
a.emit(b'\xC7\x04\x06' + u32(1))                        # mov dword [esi+eax], 1  (started)
a.emit(b'\x8B\x57\x04')                                 # mov edx, [edi+4]
a.emit(b'\x03\xD6')                                     # add edx, esi          (ranges)
a.call(FHASH)                                           # eax = FNV-1a over the Game.dll ranges
a.emit(b'\x3B\x47\x08')                                 # cmp eax, [edi+8]
a.j8('jne', 'mismatch')
a.emit(b'\x8B\x0F')                                     # mov ecx, [edi]        (site rva)
a.emit(b'\x03\xCB')                                     # add ecx, ebx          (site)
a.emit(b'\x8B\x47\x10')                                 # mov eax, [edi+0x10]
a.emit(b'\x8D\x14\x06')                                 # lea edx, [esi+eax]    (&tramp)
a.emit(b'\x89\x0A')                                     # mov [edx], ecx        (hook target)
a.emit(b'\x8B\x47\x14')                                 # mov eax, [edi+0x14]
a.emit(b'\x03\xC6')                                     # add eax, esi          (detour)
a.emit(b'\x50')                                         # push detour
a.emit(b'\x52')                                         # push &tramp
a.emit(mov_r_m(EAX, ESI, IAT_INLINE_INSTALL - B))
a.emit(b'\xFF\xD0')                                     # call inline_install (cdecl bool)
a.emit(b'\x83\xC4\x08')                                 # add esp, 8
a.emit(b'\x8B\x4F\x0C')                                 # mov ecx, [edi+0xC]
a.emit(b'\x84\xC0')                                     # test al, al
a.emit(b'\xB8' + u32(4))                                # mov eax, 4 (failed)
a.j8('je', 'store')
a.emit(b'\xB8' + u32(2))                                # mov eax, 2 (hooked)
a.label('store')
a.emit(b'\x89\x04\x0E')                                 # mov [esi+ecx], eax
a.emit(b'\xC3')
a.label('mismatch')
a.emit(b'\x8B\x47\x0C')                                 # mov eax, [edi+0xC]
a.emit(b'\xC7\x04\x06' + u32(3))                        # mov dword [esi+eax], 3  (bytes differ)
a.emit(b'\xC3')
fhk = a.done(TABLES - FHOOK)

# ---- v4 FHASH: edx = (rva, length) list ending in rva 0, ebx = Game.dll base -> eax; keeps edi ----
a = Asm(FHASH)
a.emit(b'\x57')                                         # push edi
a.emit(b'\xB8' + u32(FNV_OFFSET))                       # mov eax, 0x811C9DC5
a.label('next')
a.emit(b'\x8B\x3A')                                     # mov edi, [edx]        (rva, 0 = end)
a.emit(b'\x85\xFF')                                     # test edi, edi
a.j8('je', 'end')
a.emit(b'\x8B\x4A\x04')                                 # mov ecx, [edx+4]      (length)
a.emit(b'\x03\xFB')                                     # add edi, ebx
a.emit(b'\x83\xC2\x08')                                 # add edx, 8
a.label('byte')
a.emit(b'\x32\x07')                                     # xor al, [edi]
a.emit(b'\x69\xC0' + u32(FNV_PRIME))                    # imul eax, eax, 0x01000193
a.emit(b'\x47')                                         # inc edi
a.emit(b'\x49')                                         # dec ecx
a.j8('jne', 'byte')
a.j8('jmp', 'next')
a.label('end')
a.emit(b'\x5F')                                         # pop edi
a.emit(b'\xC3')
fhs = a.done(FDESC - FHASH)

# ---- v4 UVDET: entered from Game+0x15B218 (edi = new slot, slot+0x3C = glyph); eax is free ----
a = Asm(UVDET)
a.emit(b'\x9C')                                         # pushfd
a.emit(b'\x51')                                         # push ecx
Ub = a.base(ECX, 'U')
a.emit(b'\x8B\x47\x3C')                                 # mov eax, [edi+0x3C]   (glyph)
a.emit(b'\x85\xC0')                                     # test eax, eax
a.j8('je', 'done')
a.emit(inc_m(ECX, V['UV_ALL'] - Ub))
a.emit(b'\x83\x78\x24\x00')                             # cmp dword [eax+0x24], 0  (redraw flag)
a.j8('jne', 'done')
a.emit(b'\xC7\x40\x24' + u32(1))                        # mov dword [eax+0x24], 1  (draw it in the new slot)
a.emit(inc_m(ECX, V['UV_REARM'] - Ub))
a.label('done')
a.emit(mov_r_m(EAX, ECX, V['UV_TRAMP'] - Ub))           # eax = trampoline (reloads eax itself)
a.emit(b'\x59')                                         # pop ecx
a.emit(b'\x9D')                                         # popfd
a.emit(b'\xFF\xE0')                                     # jmp eax
uvd = a.done(DETOUR - UVDET)

# ---- v4 CLRDET: entered from Game+0x1628CD (edx = slot, esi = page, ebp = page update frame) ----
a = Asm(CLRDET)
a.emit(b'\x9C\x60\xFC')                                 # pushfd / pushad / cld
a.emit(b'\x8B\x45\xF8')                                 # mov eax, [ebp-0x8]    (band offset = y * 256)
a.emit(b'\xA8\xFF')                                     # test al, 0xFF
a.j8('jne', 'skip')
a.emit(b'\xC1\xE8\x08')                                 # shr eax, 8            (y)
a.emit(b'\x3B\x45\x1C')                                 # cmp eax, [ebp+0x1C]   (band y kept by the game)
a.j8('jne', 'skip')
a.emit(b'\x3B\x75\xFC')                                 # cmp esi, [ebp-0x4]    (page)
a.j8('jne', 'skip')
a.emit(b'\x3D' + u32(0xFF))                             # cmp eax, 0xFF
a.j8('ja', 'skip')
a.emit(b'\x8B\x5D\x10')                                 # mov ebx, [ebp+0x10]   (band height)
a.emit(b'\x85\xDB')                                     # test ebx, ebx
a.j8('je', 'skip')
a.emit(b'\xB9' + u32(0x100))                            # mov ecx, 0x100
a.emit(b'\x2B\xC8')                                     # sub ecx, eax
a.emit(b'\x3B\xD9')                                     # cmp ebx, ecx          (height <= 256 - y)
a.j8('ja', 'skip')
a.emit(b'\x8B\x4A\x34')                                 # mov ecx, [edx+0x34]   (x)
a.emit(b'\x8B\x52\x38')                                 # mov edx, [edx+0x38]   (end, inclusive)
a.emit(b'\x3B\xCA')                                     # cmp ecx, edx
a.j8('ja', 'skip')
a.emit(b'\x81\xFA' + u32(0xFF))                         # cmp edx, 0xFF
a.j8('ja', 'skip')
a.emit(b'\x8B\x7E\x04')                                 # mov edi, [esi+0x4]    (page pixels, 256 x 256 x 4)
a.emit(b'\x85\xFF')                                     # test edi, edi
a.j8('je', 'skip')
a.emit(b'\xC1\xE0\x08')                                 # shl eax, 8
a.emit(b'\x03\xC1')                                     # add eax, ecx
a.emit(b'\x8D\x3C\x87')                                 # lea edi, [edi+eax*4]  (first pixel)
a.emit(b'\x2B\xD1')                                     # sub edx, ecx
a.emit(b'\x42')                                         # inc edx               (width)
a.emit(b'\x33\xC0')                                     # xor eax, eax
a.label('row')
a.emit(b'\x8B\xCA')                                     # mov ecx, edx
a.emit(b'\x57')                                         # push edi
a.emit(b'\xF3\xAB')                                     # rep stosd
a.emit(b'\x5F')                                         # pop edi
a.emit(b'\x81\xC7' + u32(0x400))                        # add edi, 0x400        (next row)
a.emit(b'\x4B')                                         # dec ebx
a.j8('jne', 'row')
C2 = a.base(EAX, 'C2')
a.emit(inc_m(EAX, V['CL_DONE'] - C2))
a.emit(mov_r_m(EAX, EAX, V['CL_TRAMP'] - C2))
a.j8('jmp', 'out')
a.label('skip')
C3 = a.base(EAX, 'C3')
a.emit(inc_m(EAX, V['CL_SKIP'] - C3))
a.emit(mov_r_m(EAX, EAX, V['CL_TRAMP'] - C3))
a.label('out')
a.emit(b'\x89\x44\x24\x1C')                             # mov [esp+0x1C], eax   (popad loads it into eax)
a.emit(b'\x61\x9D')                                     # popad / popfd
a.emit(b'\xFF\xE0')                                     # jmp eax               (trampoline; eax is reloaded)
cld = a.done(CURSOR - CLRDET)

# ---- v4 descriptors and hash ranges ----
RANGES_UV = FRANGES
RANGES_CL = FRANGES + 8 * len(UV_RANGES) + 4
fr = bytearray()
for r, n in UV_RANGES:
    fr += u32(r) + u32(n)
fr += u32(0)
assert FRANGES + len(fr) == RANGES_CL
for r, n in CL_RANGES:
    fr += u32(r) + u32(n)
fr += u32(0)
assert FRANGES + len(fr) <= NEW + BLOCK
fd = bytearray()
for site, rng, hsh, st, tr, det_ in ((UV_SITE, RANGES_UV, UV_HASH, 'UV_STATE', 'UV_TRAMP', UVDET),
                                     (CL_SITE, RANGES_CL, CL_HASH, 'CL_STATE', 'CL_TRAMP', CLRDET)):
    fd += u32(site) + s32(rng - B) + u32(hsh) + s32(V[st] - B) + s32(V[tr] - B) + s32(det_ - B)
assert len(fd) == 48 and FDESC + len(fd) <= FRANGES

block = bytearray(b'\xCC' * BLOCK)
parts = [(PF, pf), (INSTALL, inst), (TICK, tick), (CLEAR, clr), (CLRDET, cld), (CURSOR, cur), (UVDET, uvd),
         (DETOUR, det), (DETOUR2, det2), (FHOOK, fhk), (TABLES, bytes(tb)), (FHASH, fhs), (FDESC, bytes(fd)),
         (FRANGES, bytes(fr))]
for (s0, c0), (s1, c1) in zip(parts, parts[1:]):
    assert s0 + len(c0) <= s1, (hex(s0), len(c0), hex(s1))
for start, code in parts:
    block[start - NEW:start - NEW + len(code)] = code

# stub: call PER_FRAME -> call PF
put(0x185B0, b'\xE8' + rel32(0x185B5, PF), expect=b'\xE8' + rel32(0x185B5, PER_FRAME))
assert at(0x185B5, 2) == b'\xFF\x25'

# ---------------- grow the file: insert the block after .text raw data ----------------
INS = T['raw'] + T['rsz']                                  # 0x22C00
assert INS == 0x22C00 == off(R['va'])
dbg_rva, dbg_sz = struct.unpack_from('<II', d, OPT + 96 + 8 * 6)
dbg_off_old = off(dbg_rva)
d[INS:INS] = block
GROW = len(block)
TEXT_SIZE = T['rsz'] + GROW                                # 0x23000
struct.pack_into('<I', d, T['hdr'] + 8, TEXT_SIZE)         # .text VirtualSize
struct.pack_into('<I', d, T['hdr'] + 16, TEXT_SIZE)        # .text SizeOfRawData
for s in secs[1:]:
    struct.pack_into('<I', d, s['hdr'] + 20, s['raw'] + GROW)   # PointerToRawData
struct.pack_into('<I', d, DA['hdr'] + 8, DATA_VSIZE)       # .data VirtualSize (variables)
assert struct.unpack_from('<I', d, OPT + 4)[0] == 0x22800
struct.pack_into('<I', d, OPT + 4, TEXT_SIZE)              # SizeOfCode
dbg_off = dbg_off_old + GROW
for i in range(dbg_sz // 28):
    p = dbg_off + 28 * i + 24
    fp = struct.unpack_from('<I', d, p)[0]
    if fp >= INS:
        struct.pack_into('<I', d, p, fp + GROW)
assert T['va'] + TEXT_SIZE <= R['va']
assert DA['va'] + DATA_VSIZE <= secs[3]['va']

out = bytes(d)
open(DST, 'wb').write(out)

# ---------------- report ----------------
diff_head = [i for i in range(0, INS) if out[i] != orig[i]]
diff_tail = [i for i in range(INS, len(orig)) if out[i + GROW] != orig[i]]


def ranges(ix):
    r = []
    for i in ix:
        if r and i == r[-1][1] + 1:
            r[-1][1] = i
        else:
            r.append([i, i])
    return r


print('built %s' % DST)
print('file size %d -> %d (+0x%X block at file 0x%X = RVA 0x%X)' % (len(orig), len(out), GROW, INS, NEW))
print('changed bytes before the block (original offsets):')
for a0, b0 in ranges(diff_head):
    print('  0x%X..0x%X (%d)' % (a0, b0, b0 - a0 + 1))
print('changed bytes after the block (original offsets):')
for a0, b0 in ranges(diff_tail):
    print('  0x%X..0x%X (%d)' % (a0, b0, b0 - a0 + 1))
print('PF %d, INSTALL %d (v3 part %d), TICK %d, CLEAR %d, CURSOR %d, DETOUR %d, DETOUR2 %d, tables %d bytes'
      % (len(pf), len(inst), INSTALL_V3_LEN, len(tick), len(clr), len(cur), len(det), len(det2), len(tb)))
print('v4: CLRDET %d, UVDET %d, FHOOK %d, FHASH %d, descriptors %d, ranges %d bytes'
      % (len(cld), len(uvd), len(fhk), len(fhs), len(fd), len(fr)))
print('variables: ' + ', '.join('%s 0x%X' % (n, V[n]) for n in _vars + _vars4))
print('B 0x%X, UV hash 0x%08X, CL hash 0x%08X' % (B, UV_HASH, CL_HASH))
print('SHA256 in  %s' % sha_in)
print('SHA256 out %s' % hashlib.sha256(out).hexdigest().upper())
