"""Build DzAPI fix v5 from v4 (dzclient_api.dll.patched-v4, SHA256 672CF4F8A1284031...).

v5 = v4 (byte-identical except the end of INSTALL, a few PE header fields and one added section) plus

  D. Korean (IME) typing in the Battle.net game-name boxes of Game.dll 1.28.5.
     CEditBox keeps an "IME allowed" flag at +0x204 (its constructor Game+0x130660 sets 1). When a box takes
     the keyboard focus (Game+0x131EF0) the game calls OsIMEEnable(flag) (Game+0xBA8B0), which binds the
     window's input context (ImmAssociateContext(hwnd, saved HIMC)) or unbinds it (NULL). With flag 0 the
     IME is off for as long as that box has the focus, so Hangul cannot be typed there. Three glue panels
     clear the flag of their name box right after they look it up:
         mov dword [eax+0x204], 0          (C7 80 04 02 00 00  00 00 00 00)
       - Game+0x3095C9  Battle.net custom game "create" panel  (CreateGameNameEditBox: the game name)
       - Game+0x309B6D  Battle.net custom game "join" panel    (JoinGameNameEditBox: join by name)
       - Game+0x309DE9  Battle.net "load game" panel           (GameSettingsPanel / CreateGameNameEditBox)
     v5 changes the low byte of that immediate (site+6) from 0 to 1, in memory only, so the panels leave
     the flag as the constructor set it and these boxes work like the chat boxes (same class and IME
     code; the composition and candidate frames are made by the constructor for every box).
     The other boxes the game turns the IME off for (account name, password, e-mail, profile name, LAN
     player name, port, add friend) are left alone.
       - all three sites must hold exactly the 10 bytes above, otherwise nothing is changed (state 3)
       - VirtualProtect comes from Game.dll's own import table (Game+0xA6B384, KERNEL32!VirtualProtect);
         the page (all three bytes are in Game+0x309000..0x309FFF) gets its old protection back
     Runs once, at the end of INSTALL (the first frame War3 draws, long before any Battle.net panel is
     made). Nothing is hooked: no detour, no trampoline, three bytes of Game.dll's code in memory.

Layout: v4 has no room left (its block ends where .rdata starts), so the new routine V5FIX sits in a new
section ".w3fix" (RVA 0x38000, raw 0x200 bytes appended to the file, code + execute + read). INSTALL's
tail "pop ebx / pop edi / pop esi / ret" (0x239E7) moves 5 bytes down to make room for "call V5FIX".
v5 variables (past v4's, zero at load): 0x338A4 'W3F5', 0x338A8 IME state (1 started, 2 changed,
  3 bytes differ, 4 VirtualProtect missing or failed), 0x338AC sites changed (3 when done),
  0x338B0 protection the page had (and got back), 0x338B4 scratch (0x40 once the protection is restored).
  .data VirtualSize 0x8A4 -> 0x8B8. All new code is position independent (no base relocations).

usage: python -I patch_dzapi5.py <v4 dll> <output dll> <Game.dll 1.28.5.7680>
"""
import hashlib
import struct
import sys

SRC, DST, GAMEDLL = sys.argv[1], sys.argv[2], sys.argv[3]
V4_SHA256 = '672CF4F8A12840312C01B3C70358F746B222C379C24CEE446491204691BE5870'
GAME_SHA256 = '05285A28E5C55A0BE0C2948EE7E3B41426A1B6D74359B7D3EA57EA322F690420'
v4 = open(SRC, 'rb').read()
sha_in = hashlib.sha256(v4).hexdigest().upper()
assert sha_in == V4_SHA256, 'input is not DzAPI fix v4: ' + sha_in
d = bytearray(v4)

# ---------------- PE layout of v4 ----------------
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
assert [s['name'] for s in secs] == ['.text', '.rdata', '.data', '.rsrc', '.reloc'], secs
T, DA, RL = secs[0], secs[2], secs[4]
IMAGE_BASE, SECT_ALIGN, FILE_ALIGN = struct.unpack_from('<III', d, OPT + 28)
SIZE_OF_IMAGE, SIZE_OF_HEADERS = struct.unpack_from('<II', d, OPT + 56)
assert (IMAGE_BASE, SECT_ALIGN, FILE_ALIGN) == (0x10000000, 0x1000, 0x200)
assert (T['va'], T['vsz'], T['raw'], T['rsz']) == (0x1000, 0x23000, 0x400, 0x23000)
assert (DA['va'], DA['vsz'], DA['rsz']) == (0x33000, 0x8A4, 0x200) and secs[3]['va'] == 0x34000
assert (RL['va'], RL['vsz'], RL['raw'], RL['rsz']) == (0x35000, 0x2150, 0x32000, 0x2200)
assert SIZE_OF_IMAGE == 0x38000 and SIZE_OF_HEADERS == 0x400
assert len(d) == RL['raw'] + RL['rsz'] == 0x34200            # nothing after the last section (no overlay)
assert struct.unpack_from('<II', d, OPT + 96 + 8 * 4) == (0, 0)   # no certificate table
HDR_NEW = SH + 40 * NSEC                                     # where the 6th section header goes
assert HDR_NEW == 0x2E0 and HDR_NEW + 40 <= SIZE_OF_HEADERS
assert not any(d[HDR_NEW:SIZE_OF_HEADERS]), 'header slack is not empty'


def off(rva):
    for s in secs:
        if s['va'] <= rva < s['va'] + max(s['vsz'], s['rsz']):
            assert rva - s['va'] < s['rsz'], hex(rva)
            return s['raw'] + rva - s['va']
    raise ValueError(hex(rva))


def at(rva, n):
    return bytes(d[off(rva):off(rva) + n])


def put(rva, data, expect):
    o = off(rva)
    assert bytes(d[o:o + len(expect)]) == expect, 'bytes at +0x%X differ: %s' % (rva, bytes(d[o:o + len(expect)]).hex())
    d[o:o + len(data)] = data


def rel32(src_next, target):
    return struct.pack('<i', target - src_next)


def u32(v):
    return struct.pack('<I', v & 0xFFFFFFFF)


def s32(v):
    return struct.pack('<i', v)


# ---------------- v4 places this build relies on ----------------
INSTALL = 0x23840
B = 0x23848                  # INSTALL's base label: esi = address of B while INSTALL runs
TICK = 0x23A00
TAIL = 0x239E7               # v4: pop ebx / pop edi / pop esi / ret, then int3 up to TICK
V4_LAST_VAR = 0x338A0        # CL_SKIP
assert at(INSTALL, 9) == bytes.fromhex('565753e8000000005e')          # push esi/edi/ebx, call $+5, pop esi
assert at(0x23871, 2) + at(0x23878, 3) == bytes.fromhex('6a00598bd8')  # push 0 / call GetGameAddr / pop ecx / mov ebx,eax
assert at(0x23873, 5) == b'\xE8' + rel32(0x23878, 0x123A0)             # eax = Game.dll base
assert at(0x239C7, 10) == bytes.fromhex('c7863800010057334634')        # mov [esi+V4_MAGIC-B], 'W3F4'
assert at(0x239DC, 11) == bytes.fromhex('8dbe10070000') + b'\xE8' + rel32(0x239E7, 0x23D7C)   # last FHOOK call
assert at(TAIL, TICK - TAIL) == bytes.fromhex('5b5f5ec3') + b'\xCC' * (TICK - TAIL - 4)

# ---------------- Game.dll 1.28.5 facts ----------------
IME_SITES = [0x3095C9, 0x309B6D, 0x309DE9]       # mov dword [eax+0x204], 0
SITE_BYTES = bytes.fromhex('c7800402000000000000')
IMM_OFF = 6                                      # low byte of the imm32
IAT_VIRTUALPROTECT = 0xA6B384                    # Game.dll import slot of KERNEL32!VirtualProtect
PAGE_EXECUTE_READWRITE = 0x40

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


def gstr(rva):
    out = bytearray()
    while True:
        c = gat(rva + len(out), 1)
        if c == b'\0':
            return bytes(out)
        out += c


for _s in IME_SITES:
    assert gat(_s, 10) == SITE_BYTES, hex(_s)
assert len({(_s + IMM_OFF) >> 12 for _s in IME_SITES}) == 1          # the three bytes share one page
# the panels look the boxes up by these names just before (create, join, load game)
assert gat(0x309478, 5) == b'\xB9' + u32(0x6F000000 + 0xA9DD44) and gstr(0xA9DD44) == b'CreateGameNameEditBox'
assert gat(0x3099AA, 5) == b'\xB9' + u32(0x6F000000 + 0xA9E260) and gstr(0xA9E260) == b'JoinGameNameEditBox'
assert gat(0x309D7A, 5) == b'\xB9' + u32(0x6F000000 + 0xA9DD44)
assert gat(0x309484, 6) == bytes.fromhex('8986e4010000') and gat(0x3095BC, 6) == bytes.fromhex('8b86e4010000')
assert gat(0x3099BC, 6) == bytes.fromhex('898704020000') and gat(0x309B60, 6) == bytes.fromhex('8b8704020000')
assert gat(0x309D86, 6) == bytes.fromhex('8986e0010000') and gat(0x309DE1, 6) == bytes.fromhex('8b86e0010000')
# the flag's meaning: constructor sets it, the focus handler hands it to OsIMEEnable
assert gat(0x1306E1, 10) == bytes.fromhex('c7860402000001000000')    # ctor: mov dword [esi+0x204], 1
assert gat(0x131F1A, 11) == bytes.fromhex('8b8e04020000') + b'\xE8' + rel32(0x131F25, 0xBA8B0)
# no base relocation touches the site bytes (a rebased Game.dll has the same 10 bytes)
_rrva, _rsz = struct.unpack_from('<II', gd, _gopt + 96 + 8 * 5)
_blk = gat(_rrva, _rsz)
_relocs = set()
_o = 0
while _o < len(_blk):
    _page, _bsz = struct.unpack_from('<II', _blk, _o)
    if _bsz == 0:
        break
    for _i in range((_bsz - 8) // 2):
        _e = struct.unpack_from('<H', _blk, _o + 8 + 2 * _i)[0]
        if _e >> 12 == 3:
            _relocs.add(_page + (_e & 0xFFF))
    _o += _bsz
assert len(_relocs) > 100000
for _s in IME_SITES:
    assert not [x for x in range(_s - 3, _s + 10) if x in _relocs], hex(_s)
# the import slot really is KERNEL32!VirtualProtect
_irva = struct.unpack_from('<I', gd, _gopt + 96 + 8)[0]
_found = None
_o = 0
while True:
    _oft, _ts, _fc, _nm, _ft = struct.unpack_from('<5I', gat(_irva + _o, 20))
    if not _nm:
        break
    _k = 0
    while True:
        _v = struct.unpack_from('<I', gat((_oft or _ft) + 4 * _k, 4))[0]
        if not _v:
            break
        if _ft + 4 * _k == IAT_VIRTUALPROTECT:
            assert not _v & 0x80000000
            _found = (gstr(_nm).decode().lower(), gstr(_v + 2).decode())
        _k += 1
    _o += 20
assert _found == ('kernel32.dll', 'VirtualProtect'), _found

# ---------------- v5 variables and code ----------------
_vars5 = ['V5_MAGIC', 'IME_STATE', 'IME_DONE', 'IME_PROT', 'IME_TMP']
V = {n: V4_LAST_VAR + 4 + 4 * i for i, n in enumerate(_vars5)}
DATA_VSIZE = V4_LAST_VAR + 4 + 4 * len(_vars5) - DA['va']
assert V['V5_MAGIC'] == 0x338A4 and V['IME_TMP'] == 0x338B4 and DATA_VSIZE == 0x8B8
assert DA['va'] + DATA_VSIZE <= secs[3]['va']
MAGIC5 = 0x35463357          # bytes 'W3F5'
NEWSEC = 0x38000             # RVA of the new section = v4's SizeOfImage
NEWSEC_RAW = len(d)          # 0x34200
NEWSEC_RSZ = 0x200
V5FIX = NEWSEC
assert NEWSEC == RL['va'] + ((RL['vsz'] + SECT_ALIGN - 1) & ~(SECT_ALIGN - 1)) == SIZE_OF_IMAGE
FIRST = IME_SITES[0] + IMM_OFF                               # first byte changed
SPAN = IME_SITES[-1] + IMM_OFF + 1 - FIRST                   # bytes from the first to the last one, inclusive
assert IME_SITES == sorted(IME_SITES) and (FIRST, SPAN) == (0x3095CF, 0x821)

JCC = {'je': 0x4, 'jne': 0x5}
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

    def j8(self, cc, name):
        self.emit(bytes([0xEB if cc == 'jmp' else 0x70 + JCC[cc], 0]))
        self.fix8.append((len(self.b) - 1, name))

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


def mov_m_i(base, disp, imm):      # mov dword [base+disp32], imm32
    return m32([0xC7], 0, base, disp) + u32(imm)


def inc_m(base, disp):             # inc dword [base+disp32]
    return m32([0xFF], 0, base, disp)


def lea_r_m(reg, base, disp):      # lea reg, [base+disp32]
    return m32([0x8D], reg, base, disp)


def call_m(base, disp):            # call dword [base+disp32]
    return m32([0xFF], 2, base, disp)


# ---- V5FIX: called at the end of INSTALL with esi = B and ebx = Game.dll base; keeps ebx/esi/edi/ebp ----
# The site list is placed right after the code; its RVA is needed before the code is assembled, so the code
# is assembled twice (the first pass only measures it).
def build_v5fix(sites_rva):
    a = Asm(V5FIX)
    a.emit(b'\x57')                                         # push edi
    a.emit(mov_m_i(ESI, V['V5_MAGIC'] - B, MAGIC5))         # 'W3F5'
    a.emit(mov_m_i(ESI, V['IME_STATE'] - B, 1))             # started
    a.emit(lea_r_m(EDX, ESI, sites_rva - B))                # edx = site list (rva, ..., 0)
    a.label('chk')
    a.emit(b'\x8B\x02')                                     # mov eax, [edx]
    a.emit(b'\x85\xC0')                                     # test eax, eax
    a.j8('je', 'protect')
    a.emit(b'\x81\x3C\x18' + SITE_BYTES[0:4])               # cmp dword [eax+ebx], 0x020480C7   (C7 80 04 02)
    a.j8('jne', 'bad')
    a.emit(b'\x83\x7C\x18\x04\x00')                         # cmp dword [eax+ebx+4], 0          (00 00 | 00 00)
    a.j8('jne', 'bad')
    a.emit(b'\x66\x83\x7C\x18\x08\x00')                     # cmp word [eax+ebx+8], 0           (00 00)
    a.j8('jne', 'bad')
    a.emit(b'\x83\xC2\x04')                                 # add edx, 4
    a.j8('jmp', 'chk')
    a.label('bad')
    a.emit(mov_m_i(ESI, V['IME_STATE'] - B, 3))             # bytes differ: nothing is changed
    a.emit(b'\x5F\xC3')                                     # pop edi / ret
    a.label('protect')
    a.emit(mov_r_m(EAX, EBX, IAT_VIRTUALPROTECT))           # eax = Game.dll's VirtualProtect import
    a.emit(b'\x85\xC0')                                     # test eax, eax
    a.j8('je', 'vpfail')
    a.emit(lea_r_m(EDI, EBX, FIRST))                        # edi = first byte to change (Game+0x3095CF)
    a.emit(lea_r_m(EAX, ESI, V['IME_PROT'] - B))
    a.emit(b'\x50')                                         # push &IME_PROT        (lpflOldProtect)
    a.emit(b'\x6A' + bytes([PAGE_EXECUTE_READWRITE]))       # push 0x40             (flNewProtect)
    a.emit(b'\x68' + u32(SPAN))                             # push 0x821            (dwSize)
    a.emit(b'\x57')                                         # push edi              (lpAddress)
    a.emit(call_m(EBX, IAT_VIRTUALPROTECT))                 # VirtualProtect (stdcall, keeps ebx/esi/edi)
    a.emit(b'\x85\xC0')                                     # test eax, eax
    a.j8('je', 'vpfail')
    a.emit(lea_r_m(EDX, ESI, sites_rva - B))                # edx = site list again
    a.label('wr')
    a.emit(b'\x8B\x02')                                     # mov eax, [edx]
    a.emit(b'\x85\xC0')                                     # test eax, eax
    a.j8('je', 'restore')
    a.emit(b'\xC6\x44\x18' + bytes([IMM_OFF, 1]))           # mov byte [eax+ebx+6], 1   (imm32 0 -> 1)
    a.emit(inc_m(ESI, V['IME_DONE'] - B))
    a.emit(b'\x83\xC2\x04')                                 # add edx, 4
    a.j8('jmp', 'wr')
    a.label('restore')
    a.emit(lea_r_m(EAX, ESI, V['IME_TMP'] - B))
    a.emit(b'\x50')                                         # push &IME_TMP         (lpflOldProtect)
    a.emit(b'\xFF\xB6' + s32(V['IME_PROT'] - B))            # push dword [esi+IME_PROT]  (what the page had)
    a.emit(b'\x68' + u32(SPAN))                             # push 0x821
    a.emit(b'\x57')                                         # push edi
    a.emit(call_m(EBX, IAT_VIRTUALPROTECT))                 # VirtualProtect
    a.emit(mov_m_i(ESI, V['IME_STATE'] - B, 2))             # changed
    a.emit(b'\x5F\xC3')                                     # pop edi / ret
    a.label('vpfail')
    a.emit(mov_m_i(ESI, V['IME_STATE'] - B, 4))             # VirtualProtect missing or failed: nothing is changed
    a.emit(b'\x5F\xC3')
    return a.done(NEWSEC_RSZ), a.labels


_code, _ = build_v5fix(V5FIX)
SITES = V5FIX + ((len(_code) + 3) & ~3)                      # 4-aligned, after the code
code, LABELS = build_v5fix(SITES)
assert len(code) == len(_code)
table = b''.join(u32(s) for s in IME_SITES) + u32(0)
section = bytearray(b'\xCC' * NEWSEC_RSZ)
section[0:len(code)] = code
section[SITES - V5FIX:SITES - V5FIX + len(table)] = table
USED = SITES - V5FIX + len(table)
assert USED <= NEWSEC_RSZ

# ---------------- INSTALL tail: call V5FIX before the epilogue ----------------
tail = b'\xE8' + rel32(TAIL + 5, V5FIX) + bytes.fromhex('5b5f5ec3')
assert TAIL + len(tail) <= TICK
put(TAIL, tail, expect=bytes.fromhex('5b5f5ec3') + b'\xCC' * (len(tail) - 4))

# ---------------- headers: new section, sizes ----------------
hdr = b'.w3fix\0\0' + struct.pack('<IIIIIIHHI', USED, NEWSEC, NEWSEC_RSZ, NEWSEC_RAW, 0, 0, 0, 0, 0x60000020)
assert len(hdr) == 40
d[HDR_NEW:HDR_NEW + 40] = hdr
struct.pack_into('<H', d, PEOFF + 6, NSEC + 1)                                  # NumberOfSections
assert struct.unpack_from('<I', d, OPT + 4)[0] == 0x23000
struct.pack_into('<I', d, OPT + 4, 0x23000 + NEWSEC_RSZ)                        # SizeOfCode
struct.pack_into('<I', d, OPT + 56, NEWSEC + SECT_ALIGN)                        # SizeOfImage 0x39000
struct.pack_into('<I', d, DA['hdr'] + 8, DATA_VSIZE)                            # .data VirtualSize (variables)
d += section
assert len(d) == NEWSEC_RAW + NEWSEC_RSZ and NEWSEC_RAW % FILE_ALIGN == 0

out = bytes(d)
open(DST, 'wb').write(out)

# ---------------- report ----------------
diff = [i for i in range(len(v4)) if out[i] != v4[i]]


def ranges(ix):
    r = []
    for i in ix:
        if r and i == r[-1][1] + 1:
            r[-1][1] = i
        else:
            r.append([i, i])
    return r


print('built %s' % DST)
print('file size %d -> %d (+0x%X section .w3fix at file 0x%X = RVA 0x%X, used 0x%X)'
      % (len(v4), len(out), NEWSEC_RSZ, NEWSEC_RAW, NEWSEC, USED))
print('changed bytes inside the v4 part of the file:')
for a0, b0 in ranges(diff):
    print('  0x%X..0x%X (%d)' % (a0, b0, b0 - a0 + 1))
print('V5FIX %d bytes, site list at 0x%X; labels: %s'
      % (len(code), SITES, ', '.join('%s 0x%X' % (n, r) for n, r in sorted(LABELS.items(), key=lambda x: x[1]))))
print('INSTALL tail at 0x%X: %s' % (TAIL, tail.hex()))
print('variables: ' + ', '.join('%s 0x%X' % (n, V[n]) for n in _vars5))
print('Game.dll sites: ' + ', '.join('+0x%X' % s for s in IME_SITES) + ' (byte +%d: 00 -> 01), VirtualProtect span 0x%X from +0x%X'
      % (IMM_OFF, SPAN, FIRST))
print('SHA256 in  %s' % sha_in)
print('SHA256 out %s' % hashlib.sha256(out).hexdigest().upper())
