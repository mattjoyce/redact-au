"""Synthetic tests for au_id_patterns.json (all values invented; checksummed ones
are generated from repeated-digit bodies so they are clearly synthetic).

The v1 verbatim check compares a fixed copy of the v1 regexes with redact_au.v1.REGEXES.

Run:  .venv/bin/pytest tests/test_au_patterns.py
  or  .venv/bin/python tests/test_au_patterns.py   (prints the v1 catch table)

No note data is read by this file.
"""
import os
import re
import sys

from redact_au import v1 as deid_v1
from redact_au.au_patterns import engine
from redact_au.au_patterns import validators as V

HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------------------
# v1 REGEXES, fixed copy.
# case_v1_block_is_verbatim() compares them with redact_au.v1.REGEXES.
# ---------------------------------------------------------------------------
# ---- BEGIN VERBATIM COPY ----
STREET_TYPES = (r"Street|St|Road|Rd|Avenue|Ave|Drive|Dr|Court|Ct|Place|Pl|Crescent|Cres|"
                r"Lane|Ln|Parade|Pde|Way|Close|Cl|Terrace|Tce|Highway|Hwy|Boulevard|Blvd|"
                r"Circuit|Cct|Grove|Gr|Square|Sq|Esplanade|Esp|Rise|View|Walk|Track")
STATES = r"NSW|VIC|QLD|ACT|SA|WA|TAS|NT"

# (regex, placeholder) in priority order.
REGEXES = [
    (re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"), "[EMAIL]"),
    (re.compile(r"\b(?:https?://|www\.)\S+", re.I), "[URL]"),
    (re.compile(r"\b(?:D\.?O\.?B\.?|date of birth|born(?: on)?)\s*[:\-]?\s*"
                r"\d{1,2}[/.\- ](?:\d{1,2}|[A-Za-z]{3,9})[/.\- ]\d{2,4}", re.I), "[DATE_OF_BIRTH]"),
    (re.compile(r"(?<!\w)(?:\+?61[ -]?|0)[2-478](?:[ -]?\d){8}(?!\d)"), "[PHONE]"),
    (re.compile(r"(?<!\w)(?:1300|1800)(?:[ -]?\d){6}(?!\d)|(?<!\w)13(?:[ -]?\d){4}(?!\d)"), "[PHONE]"),
    (re.compile(r"(?<![\d/.])\d{4}[ -]\d{4}(?![\d/.])"), "[PHONE]"),
    (re.compile(r"\b(?:(?:Unit|Apt|Apartment|Flat|Lot)\s*\d+[A-Za-z]?,?\s*)?\d+[A-Za-z]?(?:\s*/\s*\d+[A-Za-z]?)?"
                r"(?:-\d+)?\s+(?:[A-Z][a-zA-Z'-]+\s+){1,3}(?:" + STREET_TYPES + r")\b\.?"), "[ADDRESS]"),
    (re.compile(r"\b(?:[A-Z][a-zA-Z'-]+\s+){1,3}(?:" + STATES + r")\s*\d{4}\b"), "[LOCATION]"),
    (re.compile(r"(?<![\w.])\d{6,}(?![\w.])"), "[IDENTIFIER]"),
    (re.compile(r"\b[A-Z]{1,4}-?\d{5,}\b"), "[IDENTIFIER]"),
]
# ---- END VERBATIM COPY ----



# ---------------------------------------------------------------- data ----
def mk_medicare():
    f8 = "20000000"
    return f8 + V.medicare_check_digit(f8)            # 9 digits


def mk_luhn16(prefix):
    body = prefix + "000000000"
    return body + V.luhn_check_digit(body)


MC = mk_medicare()
M10, M11 = MC + "1", MC + "12"
IHI, HPII, HPIO = mk_luhn16("800360"), mk_luhn16("800361"), mk_luhn16("800362")
ABN = V.complete_abn("111111111")
TFN9 = next(x for x in (V.complete_tfn(str(d) * 8) for d in range(1, 10)) if x)
TFN8 = next(x for x in (V.complete_tfn(str(d) * 7) for d in range(1, 10)) if x)
ACN = "11111111" + V.acn_check_digit("11111111")
PSTEM, PLOC = "111111", "1"
PROV = PSTEM + PLOC + V.provider_number_check_char(PSTEM, PLOC)
PROV2 = "222222" + "A" + V.provider_number_check_char("222222", "A")


def g4(d):
    return " ".join(d[i:i + 4] for i in range(0, len(d), 4))


def g333(d):
    return f"{d[0:3]} {d[3:6]} {d[6:9]}"


def abn_group(d):
    return f"{d[0:2]} {d[2:5]} {d[5:8]} {d[8:11]}"


# POSITIVES: (pattern_id, full text, identifier core substring that must be fully covered)
POS = []


def P(pid, core, template="{}"):
    POS.append((pid, template.format(core), core))


# Medicare
P("medicare_card", M10); P("medicare_card", f"{M10[:4]} {M10[4:9]} {M10[9]}")
P("medicare_card", f"{M10[:4]}-{M10[4:9]}-{M10[9]}"); P("medicare_card", M11)
P("medicare_card", f"{M11[:4]} {M11[4:9]} {M11[9]} {M11[10]}")
P("medicare_card", f"{M10[:4]} {M10[4:9]} {M10[9]}", "Medicare no: {}.")
P("medicare_card", M10, "medicare card number {} on file")
# IHI / HPI
for pid, v, lab in (("ihi", IHI, "IHI"), ("hpii", HPII, "HPI-I"), ("hpio", HPIO, "HPI-O")):
    P(pid, v); P(pid, g4(v)); P(pid, v[:4] + "-" + v[4:8] + "-" + v[8:12] + "-" + v[12:]); P(pid, g4(v), lab + ": {}")
P("ihi", g4(IHI), "ihi {} lowercase label")
# My Aged Care
P("my_aged_care_id", "AC00000001"); P("my_aged_care_id", "ac00000001"); P("my_aged_care_id", "AC 00000001")
P("my_aged_care_id", "AC-00000001"); P("my_aged_care_id", "AC00000001", "Aged Care ID: {}")
# DVA (context)
P("dva_file_number", "NXX000001", "DVA file no {}"); P("dva_file_number", "nxx 000001", "dva number: {}")
P("dva_file_number", "VWW00001A", "veteran file number {}"); P("dva_file_number", "QSM123456", "Gold card {} noted")
# CRN
P("centrelink_crn", "111222333A"); P("centrelink_crn", "111 222 333A"); P("centrelink_crn", "111-222-333A")
P("centrelink_crn", "111222333b"); P("centrelink_crn", "111 222 333A", "CRN: {}"); P("centrelink_crn", "111 222 333a", "pension card {} seen")
# Ahpra
P("ahpra_registration", "MED0000000001"); P("ahpra_registration", "med0000000001"); P("ahpra_registration", "MED 0000000001")
P("ahpra_registration", "NMW-0000000001"); P("ahpra_registration", "NMW0000000001", "AHPRA reg: {}")
# Medicare provider
P("medicare_provider_number", PROV); P("medicare_provider_number", PROV.lower()); P("medicare_provider_number", PROV2)
P("medicare_provider_number", PROV, "Provider no. {}"); P("medicare_provider_number", PROV[:6] + " " + PROV[6:])
# ABN
P("abn", ABN); P("abn", abn_group(ABN)); P("abn", ABN[:2] + "-" + ABN[2:5] + "-" + ABN[5:8] + "-" + ABN[8:])
P("abn", abn_group(ABN), "ABN {}"); P("abn", abn_group(ABN), "abn: {} (sole trader)")
# TFN / ACN
P("tfn", TFN9); P("tfn", g333(TFN9)); P("tfn", TFN9[:3] + "-" + TFN9[3:6] + "-" + TFN9[6:]); P("tfn", g333(TFN9), "TFN: {}")
P("tfn", f"{TFN8[:3]} {TFN8[3:6]} {TFN8[6:]}"); P("tfn", g333(TFN9), "tax file number {} provided")
P("acn", ACN); P("acn", g333(ACN)); P("acn", ACN[:3] + "-" + ACN[3:6] + "-" + ACN[6:]); P("acn", g333(ACN), "ACN {}")
# Tier B
P("ndis_number", "400 000 001", "NDIS no: {}"); P("ndis_number", "400000001", "NDIS participant number {}")
P("ndis_number", "400-000-001", "ndis # {}"); P("ndis_number", "400000001", "NDIS number is {}")
P("pbs_prescriber_number", "123456", "PBS prescriber number {}"); P("pbs_prescriber_number", "1234567", "prescriber no: {}")
P("pbs_prescriber_number", PROV, "Prescriber number {}")
P("private_health_member", "12345678", "Medibank member number {}"); P("private_health_member", "A1234567", "HCF membership no. {}")
P("private_health_member", "000012345", "private health insurance no {}"); P("private_health_member", "123456789", "bupa card {}")
P("hospital_ur_mrn", "1234567", "UR {}"); P("hospital_ur_mrn", "1234567", "URN: {}"); P("hospital_ur_mrn", "00123456", "MRN {}")
P("hospital_ur_mrn", "1234567", "medical record number {}"); P("hospital_ur_mrn", "1234567", "U.R. no {}"); P("hospital_ur_mrn", "1234567", "mrn: {}")
P("driver_licence", "12345678", "driver licence number {}"); P("driver_licence", "AB123456", "DL no: {}")
P("driver_licence", "87654321", "driver's license {}"); P("driver_licence", "12345678", "licence {}")
P("passport", "N0000001", "passport {}"); P("passport", "PA0000001", "Passport no {}"); P("passport", "n0000001", "passport number: {}")
P("generic_labelled_id", "1234567", "client ID {}"); P("generic_labelled_id", "12345678", "member no {}")
P("generic_labelled_id", "123456789", "card no. {}"); P("generic_labelled_id", "12345678", "Account number: {}")
# Tier C phones
for v in ("(02) 9000 0000", "(02)9000 0000", "02 9000 0000", "0290000000", "(07) 3000-0000", "08-9000-0000"):
    P("phone_au_landline", v); 
P("phone_au_landline", "(02) 9000 0000", "ph {}"); P("phone_au_landline", "(03) 9000 0000", "phone: {} work")
for v in ("0400 000 000", "0400000000", "04 0000 0000", "0400-000-000", "+61 400 000 000", "+61 (0)400 000 000", "+61400000000", "+61 4 0000 0000"):
    P("phone_au_mobile", v)
P("phone_au_mobile", "0400 000 000", "mob: {}"); P("phone_au_mobile", "0400 000 000", "ph {} lowercase")
for v in ("+61 2 9000 0000", "+61 (0)2 9000 0000", "+61290000000"):
    P("phone_au_intl_landline", v)
for v in ("1300 000 000", "1800 000 000", "1300000000", "1800-000-000"):
    P("phone_13_1300_1800", v)
P("phone_13_1300_1800", "1800 000 000", "freecall {}")
P("phone_13_short", "13 11 14", "call {}"); P("phone_13_short", "131114", "phone {}"); P("phone_13_short", "13 11 14", "helpline: {}")
for v in ("PO Box 123", "P.O. Box 123", "GPO Box 1234", "locked bag 5", "Locked Bag 5000", "PO BOX 12", "po box 99"):
    P("po_box", v)
for v in ("12 smith street", "3/45 high st", "12 SMITH STREET", "4/12 george road", "12 mary-ann avenue", "unit 4, 12 george road", "12a green crescent"):
    P("street_address_ci", v)
P("street_address_ci", "7 oak ave", "lot {}")
for v in ("12 SMITH DRIVE", "7 OAK CLOSE", "45 HIGH STREET", "3/9 PINE COURT", "22 BLUE VIEW"):
    P("street_address_caps", v)
for v in ("NSW 2000", "nsw 2000", "VIC 3000", "QLD 4000", "SA 5000", "WA 6000", "TAS 7000", "ACT 2600", "NT 0800", "NSW, 2000", "NSW2000"):
    P("state_postcode", v)
P("state_postcode", "NSW 2000", "lives near NSW 2000 area")
for v in ("postcode 2000", "Post code: 3000", "postal code 6000", "POSTCODE: 0800"):
    P("postcode_labelled", v)
for v in ("DOB 3 March 1941", "d.o.b 3 March 1941", "D.O.B. 3rd March 1941", "born on 3 Mar 41", "DOB: 3rd of March 1941", "date of birth 03 march 1941", "DOB:3 Mar 1941", "DOB - 3 September 1941"):
    P("dob_text_month", v)
for v in ("DOB is 3/3/1941", "birthdate: 03-03-41", "D O B 3.3.41", "DOB 3/3/41"):
    P("dob_numeric_labelled", v)
for v in ("DOB March 1941", "DOB 03/1941", "dob: Mar 1941"):
    P("dob_month_year", v)
for v in ("DOB 1941", "date of birth: 1941", "d.o.b. 1941"):
    P("dob_year_only", v)
for v in ("born in 1941", "Born 1941", "born in 2005"):
    P("born_in_year", v)

# NEGATIVES per pattern: texts that this specific pattern must not match
NEG = {
    "medicare_card": [M10[:8] + str((int(M10[8]) + 1) % 10) + M10[9:], "1" + M10[1:], "7" + M10[1:], "BP 2000 0000 00",
                      "2000 0000", "20000000000000", "ref 12345678 901"],
    "ihi": [IHI[:5] + "3" + IHI[6:], "8003630000000000", IHI[:-1] + str((int(IHI[-1]) + 1) % 10), "800360000000"],
    "hpii": [HPII[:-1] + str((int(HPII[-1]) + 1) % 10), "8003600000000000", "80036100000000"],
    "hpio": [HPIO[:-1] + str((int(HPIO[-1]) + 1) % 10), "8003610000000000"],
    "my_aged_care_id": ["AC0000001", "AC000000012", "ACT00000001", "back 00000001", "AC 1234"],
    "dva_file_number": ["NXX000001", "DVA file no NSW2000", "veteran VIC3000", "DVA NSM12", "file no NXX000001234"],
    "centrelink_crn": ["111 222 333 mg", "111222333ml", "11122233A", "1112223334A", "111 222 333 A", "dose 500000000g/day/"],
    "ahpra_registration": ["MED000000001", "ME0000000001", "MED00000000012", "MED 12 345"],
    "medicare_provider_number": [PROV[:7] + ("A" if PROV[7] != "A" else "B"), "123456", "1111111", "11111111", "I11111A1",
                                 "100000 mg"],
    "abn": [ABN[:-1] + str((int(ABN[-1]) + 1) % 10), "11111111111", "12 345 678", "$1,234,567,890"],
    "tfn": [TFN9[:-1] + str((int(TFN9[-1]) + 3) % 10), "123456781", "000 000 000", "1,234,567,890", "ph 1300 123 456 789"],
    "acn": [ACN[:-1] + str((int(ACN[-1]) + 1) % 10), g333("12345678" + str((int(V.acn_check_digit("12345678")) + 1) % 10)), "12345678"],
    "ndis_number": ["NDIS 400000001", "invoice 400000001", "NDIS plan 400000001", "NDIS number 4000000", "participant 400000001"],
    "pbs_prescriber_number": ["prescriber 123456", "PBS 123456", "prescriber number 12", "prescriber number 123456789012"],
    "private_health_member": ["Medibank 12345678", "member number 12345678", "HCF no 12345", "private health 12345678"],
    "hospital_ur_mrn": ["UR 1234", "your 1234567", "MRN", "MRN 12", "patient 1234567", "URL 1234567"],
    "driver_licence": ["licence class C", "driver licence number ABCDEF", "licence 1234", "12345678"],
    "passport": ["N0000001", "passport N000", "passport photo N0000001x", "passport PA00000012"],
    "generic_labelled_id": ["client id 12", "card no 123", "client 12345678", "member of 12345678 groups"],
    "phone_au_landline": ["120/80", "02/10/2025 10:30", "BP 02 9000", "0900 0000", "(02) 9000", "04 0000 0000", "2 90000000"],
    "phone_au_mobile": ["04/10/2025 10:30", "04 12 2025 10:30", "0400 000", "0500 000 000", "1400 000 000", "04 12 2025 1030 hrs"],
    "phone_au_intl_landline": ["+61 5 9000 0000", "+61 2 9000", "61 2 9000 0000"],
    "phone_13_1300_1800": ["1300 hrs", "1300 120/80", "1900 000 000", "1300 00", "13:00 000 000"],
    "phone_13_short": ["13 11 14", "called on 13 12 25", "13 11 14 mg", "call 13 11 145"],
    "po_box": ["PO box", "box 123", "PO Box", "post office 123", "Locked Bag"],
    "street_address_ci": ["5 minutes to walk", "2 mm elevation ST", "3 units per day", "walked 100 metres down the road",
                          "10 mg at night", "2 days at street", "1 hour st", "12 st", "12 drive", "5 min walk"],
    "street_address_caps": ["2 DAYS TO CLOSE", "5 MG PER DAY WAY", "120 BEATS PER MINUTE WALK", "12 ST", "3 UNITS AT DRIVE"],
    "state_postcode": ["NSW 3000", "NSW 20001", "WA 1200", "act 2600", "SA 2000", "2000 NSW", "NT 12", "ACT 2700", "QLD 2000", "VIC 12/80"],
    "postcode_labelled": ["postcode 12", "postcode 0100", "postcode", "bare 2000", "postcode 20001", "postcode 9a00"],
    "dob_text_month": ["DOB 3 March", "dob unknown", "dobutamine 5 mcg", "born at 0900", "3 March 1941", "DOB 3 Foo 1941"],
    "dob_numeric_labelled": ["3/3/1941", "DOB", "DOB 3/3", "dob 120/80"],
    "dob_month_year": ["March 1941", "DOB", "DOB 3 March 1941x"],
    "dob_year_only": ["1941", "DOB 12", "DOB 1941/03", "DOB 2030"],
    "born_in_year": ["born in 2030", "born at 0900", "born 3 March", "born in 194", "unborn 1941", "born in 19411"],
}
# Fix: the DOB negative that is intentionally a different shape
NEG["dob_month_year"] = ["March 1941", "DOB", "DOB 3 March 1941"]

# Clinical / benign near-misses: NO pattern may fire on any of these.
CLINICAL = [
    "BP 120/80 mmHg", "BP 140/90, HR 88, RR 16, SpO2 97%, temp 37.2", "BGL 5.6 mmol/L at 0730", "BSL 6.1 pre-meal, 9.8 post",
    "Paracetamol 500 mg QID, ibuprofen 400 mg TDS", "Given 1000 mg IV at 13:30", "Review at 1300 hrs", "Review at 1300 hrs 120 80",
    "Appointment 04/10/2025 at 10:30", "Seen on 4 October 2025", "Seen 04.10.2025", "Visit 04 12 2025 10:30", "Visit 1 of 3 on 12 12 25",
    "called on 13 12 25", "DOB not recorded", "date of birth unknown", "weight 72.5 kg, height 165 cm", "Fluids 1500 mL over 24 hours",
    "eGFR 45, INR 2.5, HbA1c 7.2%", "walked 20 m with frame, 2 steps", "Insulin 12 units at 0800", "Lantus 22 units nocte",
    "Time 0900-1700", "visit 08:00-08:30", "2 x 500 mg tablets", "pulse 72 resp 16 sat 98 % on 2 L", "Barthel score 85/100",
    "GCS 15", "mobilised 5 minutes to walk", "2 mm ST elevation", "rate 60 mL/hr", "dose 0.5 mg then 0.25 mg",
    "cost $1,234,567,890", "ratio 1:2 at 100000 ml", "Room 12 bed 3", "temp 38.1 at 0200 and 0600", "4 5 6 7 8 9",
    "walked 100 metres down the road", "took 3 tablets", "NT dressing changed, act as directed", "total 123456 steps",
    "weights 72 74 75 kg", "ECG ST depression 1 mm", "sats 94% RA, 02 sats ok", "Hb 120 g/L, Plt 250, WCC 8.0", "0900 0000 0000",
]

# ------------------------------------------------------------ runner ----
doc, PATS = engine.load_patterns()
BY = {p.id: p for p in PATS}
RESULTS = []   # (name, ok)


def check(name, ok):
    RESULTS.append((name, bool(ok)))
    if not ok:
        print("FAIL:", name)


def covered(p, text, core):
    i = text.index(core)
    return any(s <= i and e >= i + len(core) for s, e in p.spans(text))


def case_v1_block_is_verbatim():
    key = lambda rs: [(rx.pattern, rx.flags, ph) for rx, ph in rs]
    check("v1 REGEXES equal redact_au.v1.REGEXES", key(REGEXES) == key(deid_v1.REGEXES))


def case_json_shape():
    need = {"id", "description", "regex", "flags", "placeholder", "validator", "tier", "requires_context", "context_regex",
            "source_url", "source_checked", "false_positive_risks"}
    check("json version == 1", doc["version"] == 1)
    ids = [p["id"] for p in doc["patterns"]]
    check("pattern ids unique", len(ids) == len(set(ids)))
    for p in doc["patterns"]:
        check(f"{p['id']}: has all required fields", need <= set(p))
        check(f"{p['id']}: source_url non-empty or heuristic", bool(p["source_url"]) or p["format_status"] == "heuristic")
        check(f"{p['id']}: context fields consistent", p["requires_context"] == (p["context_regex"] is not None))


def case_validator_known_vectors():
    # Published/documentary example values (identify no person): used only to check algorithms.
    check("Luhn: HL7 AU IHI example", V.ihi_ok("8003608833357361"))
    check("Luhn: HL7 AU HPI-I example", V.hpii_ok("8003619900015717"))
    check("ABN: ABR worked example", V.abn_ok("51 824 753 556"))
    check("ACN: ASIC example 004 085 616", V.acn_ok("004 085 616"))
    check("Provider no.: HL7 AU example 2426621B", V.medicare_provider_ok("2426621B"))
    check("TFN: secondary-source example 123 456 782", V.tfn_ok("123 456 782"))
    check("ABN rejects off-by-one", not V.abn_ok("51 824 753 557"))
    check("ACN rejects off-by-one", not V.acn_ok("004 085 617"))
    check("postcode ranges", V.postcode_ok("2000") and not V.postcode_ok("0100") and V.state_postcode_ok("NSW 2000") and not V.state_postcode_ok("NSW 3000"))


def case_positives():
    for pid, text, core in POS:
        check(f"POS {pid}: [{text}]", covered(BY[pid], text, core))


def case_negatives():
    for pid, texts in NEG.items():
        for t in texts:
            if pid == "dob_month_year" and t == "DOB 3 March 1941":
                pass  # full-date form belongs to dob_text_month; month-year pattern may not take it
            check(f"NEG {pid}: [{t}]", not BY[pid].spans(t) or (pid == "street_address_ci" and False))


def case_every_pattern_has_cases():
    for p in PATS:
        check(f"{p.id}: has positive cases", any(pid == p.id for pid, _, _ in POS))
        check(f"{p.id}: has negative cases", bool(NEG.get(p.id)))


def case_clinical_no_fire():
    for t in CLINICAL:
        hit = [p.id for p in PATS if p.spans(t)]
        check(f"CLINICAL [{t}] fires none (got {hit})", not hit)


def case_context_required():
    for p in PATS:
        if not p["requires_context"] if isinstance(p, dict) else not p.d["requires_context"]:
            continue
        # a bare core with no label must not fire
        for pid, text, core in POS:
            if pid == p.id:
                check(f"{p.id}: bare core without label does not fire [{core}]", not p.spans(core))
                break


def case_placeholders_not_matched():
    t = ("Spoke to [CLIENT] about [IDENTIFIER] and [PHONE] at [ADDRESS] in [LOCATION], DOB [DATE_OF_BIRTH], "
         "[NURSE] [STAFF] [PERSON] [EMAIL] [URL] NSW")
    m = engine.mask_placeholders(t)
    check("mask keeps length", len(m) == len(t))
    check("no pattern fires on masked placeholder text", not [p.id for p in PATS if p.spans(m)])
    check("no pattern fires even unmasked", not [p.id for p in PATS if p.spans(t)])


# ---------------------------------------------------------------- v1 ----
def v1_coverage(text, core):
    """Fraction of core's alphanumeric characters covered by union of v1 regex spans."""
    i = text.index(core)
    cov = set()
    for rx, _lab in REGEXES:
        for m in rx.finditer(text):
            cov.update(range(m.start(), m.end()))
    idx = [k for k in range(i, i + len(core)) if core[k - i].isalnum()]
    return sum(k in cov for k in idx) / len(idx) if idx else 0.0


def v1_table():
    rows = []
    for p in PATS:
        cases = [(t, c) for pid, t, c in POS if pid == p.id]
        full = part = none = 0
        for t, c in cases:
            f = v1_coverage(t, c)
            if f >= 0.999:
                full += 1
            elif f > 0:
                part += 1
            else:
                none += 1
        n = len(cases)
        verdict = "fully" if full == n else ("not at all" if none == n else "partly")
        rows.append((p.id, p.tier, n, full, part, none, verdict))
    return rows


def run_all():
    RESULTS.clear()
    for fn in (case_v1_block_is_verbatim, case_json_shape, case_validator_known_vectors, case_positives, case_negatives,
               case_every_pattern_has_cases, case_clinical_no_fire, case_context_required, case_placeholders_not_matched):
        fn()
    return [n for n, ok in RESULTS if not ok]


def test_au_patterns():
    failed = run_all()
    assert not failed, failed


def main():
    run_all()
    rows = v1_table()
    print("\nv1 REGEXES vs synthetic positives (case-level: full / partial / none)")
    print(f"{'pattern':28s} {'tier':4s} {'n':>3s} {'full':>5s} {'part':>5s} {'none':>5s}  verdict")
    for r in rows:
        print(f"{r[0]:28s} {r[1]:4s} {r[2]:3d} {r[3]:5d} {r[4]:5d} {r[5]:5d}  v1 catches {r[6]}")
    ok = sum(1 for _, o in RESULTS if o)
    bad = len(RESULTS) - ok
    print(f"\nTESTS: {ok} passed, {bad} failed, {len(RESULTS)} total")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
