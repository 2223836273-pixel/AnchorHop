"""Pure-Python ISO/IEC 18004 QR Code encoder (Byte mode, ECC Level M, Versions 1-12)."""

import io

from PIL import Image

from .rules import Problem

# GF(256) with primitive polynomial 0x11d (x^8 + x^4 + x^3 + x^2 + 1)
_EXP = [0] * 512
_LOG = [0] * 256
_v = 1
for _i in range(255):
    _EXP[_i] = _v
    _LOG[_v] = _i
    _v <<= 1
    if _v & 0x100:
        _v ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]

# Version -> (total_data_cw, ec_cw_per_block, ((count, data_cw), ...), align_centers)
_VERSIONS_M = {
    1: (16, 10, ((1, 16),), ()),
    2: (28, 16, ((1, 28),), (6, 18)),
    3: (44, 26, ((1, 44),), (6, 22)),
    4: (64, 18, ((2, 32),), (6, 26)),
    5: (86, 24, ((2, 43),), (6, 30)),
    6: (108, 16, ((4, 27),), (6, 34)),
    7: (124, 18, ((4, 31),), (6, 22, 38)),
    8: (154, 22, ((2, 38), (2, 39)), (6, 24, 42)),
    9: (182, 22, ((3, 36), (2, 37)), (6, 26, 46)),
    10: (216, 26, ((4, 43), (1, 44)), (6, 28, 50)),
    11: (254, 30, ((1, 50), (4, 51)), (6, 30, 54)),
    12: (290, 22, ((6, 36), (2, 37)), (6, 32, 58)),
}


def _gf_mul(a, b):
    return 0 if (a == 0 or b == 0) else _EXP[_LOG[a] + _LOG[b]]


def _rs_gen(degree):
    poly = [1]
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        factor = _EXP[i]
        for j, coef in enumerate(poly):
            nxt[j] ^= coef
            nxt[j + 1] ^= _gf_mul(coef, factor)
        poly = nxt
    return poly


def _rs_encode(data, ec_len):
    gen = _rs_gen(ec_len)
    rem = list(data) + [0] * ec_len
    for i in range(len(data)):
        coef = rem[i]
        if coef:
            for j in range(1, len(gen)):
                rem[i + j] ^= _gf_mul(gen[j], coef)
    return rem[len(data) :]


def _format_bits_m(mask_id):
    # ECC Level M = 0b00; 5-bit payload = (0b00 << 3) | mask_id
    data = mask_id & 7
    rem = data << 10
    for shift in range(14, 9, -1):
        if rem & (1 << shift):
            rem ^= 0x537 << (shift - 10)
    return ((data << 10) | rem) ^ 0x5412


def _version_bits(version):
    rem = version << 12
    for shift in range(17, 11, -1):
        if rem & (1 << shift):
            rem ^= 0x1F25 << (shift - 12)
    return (version << 12) | rem


def _choose_version(byte_len):
    for ver, (data_cap, _, _, _) in _VERSIONS_M.items():
        count_bits = 8 if ver < 10 else 16
        needed_bits = 4 + count_bits + byte_len * 8
        if needed_bits <= data_cap * 8:
            return ver
    raise Problem("二维码内容过长，请缩短配置名称后重试。")


def _encode_data(raw, version):
    data_cap, ec_len, groups, _ = _VERSIONS_M[version]
    count_bits = 8 if version < 10 else 16
    bits = []

    def push(val, width):
        for s in range(width - 1, -1, -1):
            bits.append((val >> s) & 1)

    push(0b0100, 4)  # Byte mode
    push(len(raw), count_bits)
    for b in raw:
        push(b, 8)

    max_bits = data_cap * 8
    term = min(4, max_bits - len(bits))
    push(0, term)
    while len(bits) % 8:
        bits.append(0)

    cw = []
    for i in range(0, len(bits), 8):
        byte = 0
        for bit in bits[i : i + 8]:
            byte = (byte << 1) | bit
        cw.append(byte)

    pad = (0xEC, 0x11)
    idx = 0
    while len(cw) < data_cap:
        cw.append(pad[idx & 1])
        idx += 1

    data_blocks = []
    ec_blocks = []
    pos = 0
    for count, size in groups:
        for _ in range(count):
            blk = cw[pos : pos + size]
            pos += size
            data_blocks.append(blk)
            ec_blocks.append(_rs_encode(blk, ec_len))

    interleaved = []
    max_d = max(len(b) for b in data_blocks)
    for i in range(max_d):
        for b in data_blocks:
            if i < len(b):
                interleaved.append(b[i])
    for i in range(ec_len):
        for b in ec_blocks:
            interleaved.append(b[i])
    return interleaved


def _build_template(version):
    size = 17 + 4 * version
    grid = [[None] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]

    def put(r, c, val):
        if 0 <= r < size and 0 <= c < size:
            grid[r][c] = bool(val)
            reserved[r][c] = True

    def finder(r0, c0):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = r0 + dr, c0 + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                if 0 <= dr <= 6 and 0 <= dc <= 6:
                    dark = (
                        dr in (0, 6)
                        or dc in (0, 6)
                        or (2 <= dr <= 4 and 2 <= dc <= 4)
                    )
                else:
                    dark = False
                put(r, c, dark)

    finder(0, 0)
    finder(0, size - 7)
    finder(size - 7, 0)

    # Timing patterns
    for i in range(8, size - 8):
        if not reserved[6][i]:
            put(6, i, i % 2 == 0)
        if not reserved[i][6]:
            put(i, 6, i % 2 == 0)

    # Alignment patterns (skip only the 3 corners occupied by finder patterns)
    centers = _VERSIONS_M[version][3]
    for r0 in centers:
        for c0 in centers:
            if (r0 <= 8 and c0 <= 8) or (r0 <= 8 and c0 >= size - 9) or (r0 >= size - 9 and c0 <= 8):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dark = max(abs(dr), abs(dc)) != 1
                    put(r0 + dr, c0 + dc, dark)

    # Dark module
    put(size - 8, 8, True)

    # Reserve format info areas
    for i in range(9):
        if i != 6:
            reserved[8][i] = True
            reserved[i][8] = True
    for i in range(8):
        reserved[8][size - 1 - i] = True
        reserved[size - 1 - i][8] = True

    # Version info for V >= 7
    if version >= 7:
        vbits = _version_bits(version)
        for i in range(18):
            bit = bool((vbits >> i) & 1)
            r = i // 3
            c = size - 11 + (i % 3)
            put(r, c, bit)
            put(c, r, bit)

    return grid, reserved


def _apply_format(grid, mask_id):
    size = len(grid)
    fbits = _format_bits_m(mask_id)
    coords1 = [
        (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
        (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    ]
    coords2 = [
        (size - 1, 8), (size - 2, 8), (size - 3, 8), (size - 4, 8),
        (size - 5, 8), (size - 6, 8), (size - 7, 8),
        (8, size - 8), (8, size - 7), (8, size - 6), (8, size - 5),
        (8, size - 4), (8, size - 3), (8, size - 2), (8, size - 1),
    ]
    for i in range(15):
        bit = bool((fbits >> (14 - i)) & 1)
        r1, c1 = coords1[i]
        r2, c2 = coords2[i]
        grid[r1][c1] = bit
        grid[r2][c2] = bit


_MASKS = (
    lambda r, c: (r + c) % 2 == 0,
    lambda r, c: r % 2 == 0,
    lambda r, c: c % 3 == 0,
    lambda r, c: (r + c) % 3 == 0,
    lambda r, c: (r // 2 + c // 3) % 2 == 0,
    lambda r, c: (r * c) % 2 + (r * c) % 3 == 0,
    lambda r, c: ((r * c) % 2 + (r * c) % 3) % 2 == 0,
    lambda r, c: ((r + c) % 2 + (r * c) % 3) % 2 == 0,
)


def _penalty(grid):
    size = len(grid)
    score = 0
    # Rule 1: runs of 5+
    for line_iter in (grid, [[grid[r][c] for r in range(size)] for c in range(size)]):
        for line in line_iter:
            run = 1
            for i in range(1, size):
                if line[i] == line[i - 1]:
                    run += 1
                else:
                    if run >= 5:
                        score += 3 + (run - 5)
                    run = 1
            if run >= 5:
                score += 3 + (run - 5)
    # Rule 2: 2x2 blocks
    for r in range(size - 1):
        for c in range(size - 1):
            v = grid[r][c]
            if v == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1]:
                score += 3
    # Rule 3: finder-like patterns
    p1 = [True, False, True, True, True, False, True, False, False, False, False]
    p2 = [False, False, False, False, True, False, True, True, True, False, True]
    for line_iter in (grid, [[grid[r][c] for r in range(size)] for c in range(size)]):
        for line in line_iter:
            for i in range(size - 10):
                seg = line[i : i + 11]
                if seg == p1 or seg == p2:
                    score += 40
    # Rule 4: dark ratio
    dark = sum(1 for row in grid for cell in row if cell)
    pct = dark * 100 // (size * size)
    score += (min(abs(pct - 50), abs(pct + 1 - 50)) // 5) * 10
    return score


def encode(text):
    raw = text.encode("utf-8") if isinstance(text, str) else bytes(text)
    if not raw:
        raise Problem("二维码内容不能为空。")
    version = _choose_version(len(raw))
    codewords = _encode_data(raw, version)
    bits = [(b >> s) & 1 for b in codewords for s in range(7, -1, -1)]
    base_grid, reserved = _build_template(version)
    size = len(base_grid)

    # Zigzag placement
    placed = [row[:] for row in base_grid]
    bit_i = 0
    col = size - 1
    up = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if up else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not reserved[r][c]:
                    placed[r][c] = bool(bits[bit_i]) if bit_i < len(bits) else False
                    bit_i += 1
        col -= 2
        up = not up

    best_grid = None
    best_score = None
    for mask_id, fn in enumerate(_MASKS):
        cand = [row[:] for row in placed]
        for r in range(size):
            for c in range(size):
                if not reserved[r][c] and fn(r, c):
                    cand[r][c] = not cand[r][c]
        _apply_format(cand, mask_id)
        sc = _penalty(cand)
        if best_score is None or sc < best_score:
            best_score = sc
            best_grid = cand
    return best_grid


def render_png(text, scale=6, border=4, dark=(15, 23, 42), light=(255, 255, 255)):
    matrix = encode(text)
    n = len(matrix)
    dim = (n + 2 * border) * scale
    img = Image.new("RGB", (dim, dim), light)
    px = img.load()
    for r in range(n):
        for c in range(n):
            if matrix[r][c]:
                y0 = (r + border) * scale
                x0 = (c + border) * scale
                for y in range(y0, y0 + scale):
                    for x in range(x0, x0 + scale):
                        px[x, y] = dark
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
