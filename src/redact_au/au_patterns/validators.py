"""Checksum validators for Australian identifiers (pure functions, no I/O).

Each validator takes the matched text (separators allowed) and returns bool.
Generators (`*_check_*`, `complete_*`) exist so tests can build clearly
synthetic, checksum-valid values without using any real identifier.

Provenance of each algorithm is recorded in au_id_patterns.json (source_url,
source_note). Summary:
  luhn (IHI/HPI-I/HPI-O) ... AU Base IG (hl7.org.au) invariants: Luhn + prefix
  abn mod 89 ............... ABR "Format of the ABN" (authoritative)
  medicare check digit ..... weights 1,3,7,9: SECONDARY sources only
  medicare provider ........ structure: Services Australia; algorithm: SECONDARY
                             (verified against HL7 AU example 2426621B)
  tfn mod 11 ............... weights 1,4,3,7,5,8,6,9,10: SECONDARY only
  acn mod 10 ............... weights 8..1 + complement: SECONDARY only
"""
import re


def digits_only(s):
    return re.sub(r"\D", "", s)


# ---------------------------------------------------------------- Luhn ----
def luhn_ok(num):
    d = digits_only(num)
    if not d:
        return False
    total = 0
    for i, ch in enumerate(reversed(d)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def luhn_check_digit(body):
    """Check digit to append to digit string `body`."""
    for c in range(10):
        if luhn_ok(body + str(c)):
            return str(c)


def _prefixed_luhn(prefix):
    def f(s):
        d = digits_only(s)
        return len(d) == 16 and d.startswith(prefix) and luhn_ok(d)
    return f


ihi_ok = _prefixed_luhn("800360")
hpii_ok = _prefixed_luhn("800361")
hpio_ok = _prefixed_luhn("800362")


# ------------------------------------------------------------ Medicare ----
_MC_W = (1, 3, 7, 9, 1, 3, 7, 9)


def medicare_check_digit(first8):
    return str(sum(int(c) * w for c, w in zip(first8, _MC_W)) % 10)


def medicare_ok(s):
    d = digits_only(s)
    if len(d) not in (10, 11) or d[0] not in "23456":
        return False
    return d[8] == medicare_check_digit(d[:8])


# ------------------------------------------------ Medicare provider no. ----
_LOC = "0123456789ABCDEFGHJKLMNPQRTUVWXY"   # 32 location characters (no I, O, S, Z)
_CHK = "YXWTLKJHFBA"                         # remainder 0..10 -> letter
_PW = (3, 5, 8, 4, 2, 1)


def provider_number_check_char(stem6, loc):
    if len(stem6) != 6 or not stem6.isdigit() or loc.upper() not in _LOC:
        return None
    tot = sum(int(c) * w for c, w in zip(stem6, _PW)) + _LOC.index(loc.upper()) * 6
    return _CHK[tot % 11]


def medicare_provider_ok(s):
    t = re.sub(r"[\s-]", "", s).upper()
    if len(t) != 8:
        return False
    return provider_number_check_char(t[:6], t[6]) == t[7]


# ----------------------------------------------------------------- ABN ----
_ABN_W = (10, 1, 3, 5, 7, 9, 11, 13, 15, 17, 19)


def abn_ok(s):
    d = digits_only(s)
    if len(d) != 11:
        return False
    n = [int(c) for c in d]
    n[0] -= 1
    return sum(a * b for a, b in zip(n, _ABN_W)) % 89 == 0


def complete_abn(nine):
    """Return an 11-digit ABN for the 9-digit identifier `nine` (first check pair solved)."""
    for chk in range(10, 100):
        cand = f"{chk:02d}{nine}"
        if abn_ok(cand):
            return cand


# ----------------------------------------------------------------- TFN ----
_TFN_W = (1, 4, 3, 7, 5, 8, 6, 9, 10)


def tfn_ok(s):
    d = digits_only(s)
    if len(d) not in (8, 9):
        return False
    d = d.zfill(9)           # 8-digit TFNs treated as zero-padded (see source_note)
    if d == "000000000":
        return False
    return sum(int(c) * w for c, w in zip(d, _TFN_W)) % 11 == 0


def complete_tfn(first8):
    for c in range(10):
        if tfn_ok(first8 + str(c)):
            return first8 + str(c)


# ----------------------------------------------------------------- ACN ----
_ACN_W = (8, 7, 6, 5, 4, 3, 2, 1)


def acn_check_digit(first8):
    r = sum(int(c) * w for c, w in zip(first8, _ACN_W)) % 10
    return str((10 - r) % 10)


def acn_ok(s):
    d = digits_only(s)
    return len(d) == 9 and d[8] == acn_check_digit(d[:8])


# ------------------------------------------------------------ postcodes ----
# Australia Post / ABS state ranges (secondary: Wikipedia "Postcodes in Australia").
_PC = {
    "NSW": [(1000, 2599), (2619, 2898), (2921, 2999)],
    "ACT": [(200, 299), (2600, 2618), (2900, 2920)],
    "VIC": [(3000, 3999), (8000, 8999)],
    "QLD": [(4000, 4999), (9000, 9999)],
    "SA": [(5000, 5999)],
    "WA": [(6000, 6797), (6800, 6999)],
    "TAS": [(7000, 7999)],
    "NT": [(800, 999)],
}


def postcode_ok(s):
    """Any valid Australian postcode range (0200-0299, 0800-0999, 1000-9999)."""
    m = re.search(r"(\d{4})\D*$", s)
    if not m:
        return False
    n = int(m.group(1))
    return any(a <= n <= b for rs in _PC.values() for a, b in rs)


def state_postcode_ok(s):
    """`STATE nnnn` where the postcode lies in that state's ranges."""
    m = re.match(r"\s*([A-Za-z]+)\W*(\d{4})\D*$", s)
    if not m:
        return False
    rs = _PC.get(m.group(1).upper())
    n = int(m.group(2))
    return bool(rs) and any(a <= n <= b for a, b in rs)


VALIDATORS = {
    "ihi": ihi_ok, "hpii": hpii_ok, "hpio": hpio_ok,
    "medicare": medicare_ok, "medicare_provider": medicare_provider_ok,
    "abn": abn_ok, "tfn": tfn_ok, "acn": acn_ok,
    "postcode": postcode_ok, "state_postcode": state_postcode_ok,
}
