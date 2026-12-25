# -*- coding: utf-8 -*-
"""Convert source translation message bodies/select words into PSV layout and format."""
import re, sys, json, collections
from pathlib import Path

WORK = Path(__file__).resolve().parent.parent

BR_RE = re.compile(r'\[br(?:\s+[^\]]*)?\]', re.I)
TAG_RE = re.compile(r'\[[^\]]*\]', re.I)
MACRO_RE = re.compile(r'\[print\b[^\]]*\]', re.I)
F_TAG_RE = re.compile(r'\[/?f\b[^\]]*\]', re.I)
MACRO_MAP = {
    '[firstname]': '[print value="firstname"]',
    '[familyname]': '[print value="familyname"]',
    '[lastname]': '[print value="familyname"]',
}
WL = 640  # conservative wrap width (native box 654)
HANG_ALLOW = 58
OPEN = set('「『《【（［([{')
CLOSE = set('，。、；：！？,.!?;:）)]」』”’》〉】〕〗…—―─～~')
HANG = set('、。，．・？！）］｝」』〕〉》】〟’”ぁぃぅぇぉっゃゅょゎァィゥェォヵヶッャュョヮ…—―─～ー,.-')
ROWS_NORMAL = 4
ROWS_F = 3


class Metrics:
    def __init__(self, gof_tables):
        # gof_tables: dict font_index -> (lookup, records)
        self.adv = {}
        for size, idxs in ((28, (1, 5, 9, 14)), (42, (2, 6, 10, 15))):
            table = {}
            for ch in range(0x20, 0x10000):
                best = 0
                for fi in idxs:
                    lut, recs = gof_tables[fi]
                    gi = lut[ch] if ch < 65535 else 0
                    if gi and gi < len(recs):
                        r = recs[gi]
                        if r[2] and r[3]:
                            best = max(best, r[4] + r[2])
                if best:
                    table[ch] = best
            self.adv[size] = table
        # advances for new glyphs (max target advance across four families)
        self.new_adv = {28: 28, 42: 41}
        self.macro_width = {28: 4 * 28, 42: 4 * 41}

    def advance(self, ch, size):
        cp = ord(ch)
        return self.adv[size].get(cp, self.new_adv[size])


def _strip_soft_spaces(s):
    """Remove ASCII/fullwidth spaces that are not intentional Latin word gaps.

    Pretranslation DB sources/translations often replaced the PSV script's
    internal line breaks with a single ASCII space.  Those spaces are layout
    artifacts: keeping them shows up as mid-line gaps, leading indentation on
    wrapped lines, or an extra blank line when a trailing space wraps.  Keep a
    single space only when it sits between two ASCII alphanumerics (English
    phrases such as "Quality Season"); preserve spaces inside [tags].
    """
    pieces = re.split(r'(\[[^\]]*\])', s)
    out = []
    for piece in pieces:
        if piece.startswith('[') and piece.endswith(']'):
            out.append(piece)
            continue
        piece = piece.replace('\u3000', ' ')
        piece = re.sub(r' +', ' ', piece)
        piece = re.sub(r'(?<![A-Za-z0-9]) | (?![A-Za-z0-9])', '', piece)
        out.append(piece)
    return ''.join(out)


def clean_pc_body(raw, f_expected):
    """Return (parts, has_pc_f, unknown_tags). Converts macros, removes F tags and formatting."""
    s = raw
    # convert macros first
    for k, v in MACRO_MAP.items():
        s = s.replace(k, v)
    has_f = bool(F_TAG_RE.search(s))
    s = F_TAG_RE.sub('', s)
    s = _strip_soft_spaces(s)
    # unknown tags check (including unmatched lone brackets or KS line-comment ';')
    unknown = []
    for t in TAG_RE.findall(s):
        if not (MACRO_RE.fullmatch(t) or BR_RE.fullmatch(t)):
            unknown.append(t)
    stripped_tags = TAG_RE.sub('', s)
    if '[' in stripped_tags or ']' in stripped_tags:
        unknown.append('unmatched_bracket')
    if ';' in stripped_tags:
        unknown.append('ks_semicolon')
    parts = BR_RE.split(s)
    cleaned = []
    for p in parts:
        p = p.replace('\r', '').replace('\n', '').replace('\t', '')
        p = p.strip(' ')
        if p:
            cleaned.append(p)
    return cleaned, has_f, unknown


def normalize_visible(s):
    s = F_TAG_RE.sub('', s)
    s = s.replace('\r', '').replace('\n', '').replace('\t', '').replace(' ', '')
    return s


def atoms_for(part, metrics, size):
    """Split a part into atoms: chars or [print] macros."""
    atoms = []
    pos = 0
    for m in MACRO_RE.finditer(part):
        for ch in part[pos:m.start()]:
            atoms.append({'text': ch, 'display': ch, 'w': metrics.advance(ch, size), 'macro': False})
        atoms.append({'text': m.group(0), 'display': '<NAME>', 'w': metrics.macro_width[size], 'macro': True})
        pos = m.end()
    for ch in part[pos:]:
        atoms.append({'text': ch, 'display': ch, 'w': metrics.advance(ch, size), 'macro': False})
    return atoms


def wrap_atoms(atoms, W, HANG_ALLOW=HANG_ALLOW):
    lines = []
    cur = []
    cur_w = 0

    def flush(next_atoms):
        nonlocal cur, cur_w
        lines.append(cur)
        cur = next_atoms
        cur_w = sum(a['w'] for a in cur)

    i = 0
    while i < len(atoms):
        a = atoms[i]
        disp = a['display']
        first = disp[0] if disp else ''
        if cur and cur_w + a['w'] > W:
            # hanging punctuation allowed up to W+allow
            if first in HANG and cur_w + a['w'] <= W + HANG_ALLOW and a['w'] <= 60:
                cur.append(a)
                cur_w += a['w']
                i += 1
                continue
            moved = []
            # do not start next line with closing punctuation
            if first in CLOSE:
                while len(cur) > 1:
                    last = cur.pop()
                    cur_w -= last['w']
                    moved.insert(0, last)
                    d0 = last['display']
                    if d0 and d0[0] not in CLOSE:
                        break
            # do not end current line with opening punctuation
            while len(cur) > 1 and cur[-1]['display'] and cur[-1]['display'][0] in OPEN:
                last = cur.pop()
                cur_w -= last['w']
                moved.insert(0, last)
            if not cur:
                # cannot split: force place
                cur.append(a)
                cur_w += a['w']
                i += 1
                continue
            flush(moved)
            continue
        cur.append(a)
        cur_w += a['w']
        i += 1
    if cur:
        lines.append(cur)
    if not lines:
        lines = [[]]
    return lines



# ---------------------------------------------------------------------------
# Semantic soft wrapping (skill: pretrans-to-patch / references/layout.md)
# ---------------------------------------------------------------------------
# Break priority (lower is better):
#   0 sentence end (。！？!? optionally followed by closing quote/bracket)
#   1 clause punctuation (，、；：,;:)
#   2 natural phrase boundary: closing/opening quote-bracket, name macro, dash/ellipsis
#   3 in-sentence fallback (allowed only when higher-priority breaks cannot fit)
SENTENCE_END = set('。！？!?')
CLAUSE_END = set('，、；：,;:')
CLOSING = set('」』）】》”’')
OPENING = set('「『（【《')
START_FORBIDDEN = set('，。、；：！？,.!?;:）)」』”’》〉】〕〗］')
END_FORBIDDEN = set('「『《【（［([{')
PUNCT_RUN = set('…—―─～')
HONORIFICS = ('大人', '殿下', '陛下', '小姐', '先生', '女士', '少爷', '大小姐', '女仆长', '之母')


_PROTECTED_RE_CACHE = {}


def _get_protected_re(protected_names):
    key = tuple(sorted({n for n in (protected_names or []) if n and len(n) >= 2}, key=len, reverse=True))
    pat = _PROTECTED_RE_CACHE.get(key)
    if pat is None:
        alternatives = []
        if key:
            name_alt = '(?:' + '|'.join(re.escape(n) for n in key) + ')'
            alternatives.append('(?:' + name_alt + '(?:[·＝=・]' + name_alt + ')*)(?:' + '|'.join(HONORIFICS) + ')?')
        alternatives.append(r'[A-Za-z0-9０-９]+(?:[.\-/:：．・][A-Za-z0-9０-９]+)*[%％]?')
        alternatives.append(r'[…]{2,}|[—―─]{2,}|[～]{2,}|[！？!?]{2,}')
        pat = re.compile('|'.join(alternatives)) if alternatives else None
        _PROTECTED_RE_CACHE[key] = pat
    return pat


def _semantic_units(text, metrics, size, protected_names=None):
    """Split text into indivisible units (chars, macros, protected spans)."""
    units = []
    pos = 0
    macro_re = MACRO_RE
    protected_re = _get_protected_re(protected_names)

    def add_plain(chunk):
        if not chunk:
            return
        i = 0
        while i < len(chunk):
            m = protected_re.match(chunk, i) if protected_re else None
            if m and m.end() > m.start():
                t = m.group(0)
                units.append({'text': t, 'display': t, 'w': sum(metrics.advance(c, size) for c in t), 'macro': False, 'protected': True})
                i = m.end()
            else:
                ch = chunk[i]
                units.append({'text': ch, 'display': ch, 'w': metrics.advance(ch, size), 'macro': False, 'protected': False})
                i += 1

    while pos < len(text):
        m = macro_re.search(text, pos)
        if not m:
            add_plain(text[pos:])
            break
        add_plain(text[pos:m.start()])
        t = m.group(0)
        units.append({'text': t, 'display': '<NAME>', 'w': metrics.macro_width[size], 'macro': True, 'protected': True})
        pos = m.end()
    return units


def _boundary_tier(left, right):
    lt = left['text']
    rt = right['text']
    if left['macro'] or right['macro']:
        return 2
    lch = lt[-1] if lt else ''
    rch = rt[0] if rt else ''
    core = lt.rstrip(''.join(CLOSING))
    if core and core[-1] in SENTENCE_END:
        return 0
    if core and core[-1] in CLAUSE_END:
        return 1
    if lch in CLOSING or lch in '）)]' or rch in OPENING:
        return 2
    if lch in PUNCT_RUN or rch in PUNCT_RUN:
        return 2
    return 3


def _semantic_boundary_ok(left, right):
    if left['macro'] or right['macro']:
        return True
    lch = left['text'][-1] if left['text'] else ''
    rch = right['text'][0] if right['text'] else ''
    if rch in START_FORBIDDEN:
        return False
    if lch in END_FORBIDDEN:
        return False
    return True


def wrap_semantic(text, metrics, size, protected_names=None, width_limit=WL, max_rows=ROWS_NORMAL,
                  short_limit=None):
    """Return (lines, infos) or None. Each line is a list of unit dicts."""
    units = _semantic_units(text, metrics, size, protected_names)
    if not units:
        return [[]], [{'width': 0, 'end_tier': None}]
    n = len(units)
    prefix = [0]
    for u in units:
        prefix.append(prefix[-1] + u['w'])
    if short_limit is None:
        short_limit = 2 * size
    # boundary attributes for gap j (between units[j-1] and units[j])
    gaps = {}
    for j in range(1, n):
        left, right = units[j - 1], units[j]
        if not _semantic_boundary_ok(left, right):
            gaps[j] = None
        else:
            gaps[j] = _boundary_tier(left, right)
    solutions = []
    for k in range(1, max_rows + 1):
        if n < k:
            break
        # dp[r][i] = ((tier_sum, short_count), cuts tuple, key)
        dp = [dict() for _ in range(k + 1)]
        dp[0][0] = ((0, 0), (), ((0, 0), ()))
        for r in range(1, k + 1):
            for i, (cost, cuts, key) in dp[r - 1].items():
                for j in range(i + 1, n + 1):
                    w = prefix[j] - prefix[i]
                    if w > width_limit:
                        break
                    if j < n:
                        tier = gaps.get(j)
                        if tier is None:
                            continue
                    else:
                        tier = 0
                    short = 1 if w < short_limit else 0
                    nc = (cost[0] + tier, cost[1] + short)
                    ncuts = cuts + (j,)
                    nkey = (nc, tuple(-c for c in ncuts))
                    prev = dp[r].get(j)
                    if prev is None or nkey < prev[2]:
                        dp[r][j] = (nc, ncuts, nkey)
        if n in dp[k]:
            cuts = dp[k][n][1]
            starts = (0,) + cuts[:-1]
            lines = [units[a:b] for a, b in zip(starts, cuts)]
            infos = []
            for a, b in zip(starts, cuts):
                w = prefix[b] - prefix[a]
                tier_here = 0 if b == n else gaps.get(b, 3)
                infos.append({'width': w, 'end_tier': tier_here})
            solutions.append((sum(1 for x in infos if x.get('end_tier') == 3),
                              k, sum(x.get('end_tier') or 0 for x in infos), lines, infos))
    if solutions:
        # Prefer a layout without an in-sentence (tier-3) break even when it
        # needs one more line, as long as it still fits max_rows.  Otherwise
        # keep the fewest-line solution.
        solutions.sort(key=lambda x: (x[0], x[1], x[2]))
        return solutions[0][3], solutions[0][4]
    return None


def _join_merged_parts(parts):
    """Join hard-line parts without injecting stray ASCII spaces into CJK text."""
    if not parts:
        return ''
    out = [parts[0]]
    for p in parts[1:]:
        prev = out[-1]
        if prev and p and prev[-1].isascii() and prev[-1].isalnum() and p[0].isascii() and p[0].isalnum():
            out.append(' ')
        out.append(p)
    return ''.join(out)


def layout_body(raw, f_expected, metrics, semantic=False, protected_names=None):
    """Return dict with body text, layout info, flags.

    semantic=True applies the skill layout policy (sentence/clause boundaries
    first, protected names/numbers/macros, no font shrinking, no text edits).
    """
    parts, has_pc_f, unknown = clean_pc_body(raw, f_expected)
    if unknown:
        return {'ok': False, 'reason': 'unknown_tags', 'tags': unknown, 'raw': raw}
    if not parts:
        return {'ok': False, 'reason': 'empty_translation', 'raw': raw}
    visible_expected = normalize_visible(''.join(parts))
    use_f = f_expected  # follow PSV emphasis presence
    for attempt in range(2):
        size = 42 if use_f else 28
        max_rows = ROWS_F if use_f else ROWS_NORMAL
        for merged in (False, True):
            src_parts = [_join_merged_parts(parts)] if merged else parts
            lines_atoms = []
            infos = []
            total_rows = 0
            failed = False
            for p in src_parts:
                if semantic:
                    res = wrap_semantic(p, metrics, size, protected_names=protected_names,
                                        width_limit=WL, max_rows=max_rows)
                    if res is None:
                        # relaxed line limit up to native 654 before giving up on this attempt
                        res = wrap_semantic(p, metrics, size, protected_names=protected_names,
                                            width_limit=654, max_rows=max_rows)
                    if res is None:
                        failed = True
                        break
                    al, ai = res
                else:
                    al = wrap_atoms(atoms_for(p, metrics, size), WL)
                    ai = [{'width': sum(a['w'] for a in line), 'end_tier': None} for line in al]
                lines_atoms.extend(al)
                infos.extend(ai)
                total_rows += len(al)
            if failed:
                continue
            if total_rows <= max_rows:
                text_lines = [''.join(a['text'] for a in line) for line in lines_atoms]
                if any(tl.lstrip('\t ').startswith('*') for tl in text_lines):
                    return {'ok': False, 'reason': 'ks_label_asterisk', 'raw': raw}
                content = ('\r\n\t'.join(text_lines))
                if use_f:
                    content = '[f size="150"]' + content + '[/f]'
                body = '\r\n\t' + content + '\r\n'
                vis = normalize_visible(body)
                if vis != visible_expected:
                    return {'ok': False, 'reason': 'text_mismatch', 'expected': visible_expected, 'actual': vis, 'raw': raw}
                tiers = [x['end_tier'] for x in infos if x.get('end_tier') is not None]
                short = sum(1 for x in infos if x['width'] < 2 * size)
                return {'ok': True, 'body': body, 'lines': len(text_lines), 'use_f': use_f,
                        'merged': merged, 'widths': [x['width'] for x in infos],
                        'pc_f': has_pc_f, 'attempt': attempt, 'lines_text': text_lines,
                        'semantic': bool(semantic), 'boundary_tiers': tiers, 'short_lines': short}
        if use_f:
            use_f = False
            continue
        break
    # final overflow: greedy report at 28px
    size = 28
    lines_atoms = []
    for p in parts:
        lines_atoms.extend(wrap_atoms(atoms_for(p, metrics, size), WL))
    return {'ok': False, 'reason': 'overflow', 'rows': len(lines_atoms), 'raw': raw,
            'lines_text': [''.join(a['text'] for a in l) for l in lines_atoms]}


def convert_select_word(cn_word):
    w = cn_word.replace('\r', '').replace('\n', '')
    if '"' in w:
        # PSV stores word in a double-quoted attribute: use full-width quotes
        w = re.sub(r'"([^"]*)"', '\u201c\\1\u201d', w).replace('"', '\u201d')
    if '[' in w or ']' in w:
        return None
    return w
