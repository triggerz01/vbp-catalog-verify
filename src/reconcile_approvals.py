"""Keep the 2020 registration snapshot and 2024 Tianjin records as separate evidence.

The 2024 Tianjin list can corroborate an approval number for a selected item,
but neither source establishes whether the approval is currently active.
"""

import csv
import json
import re
import unicodedata
from pathlib import Path

from parse_catalog import core_of, generic_of


NMPA_2020_URL = (
    "https://github.com/shi-yuan/nmpa-data/tree/"
    "3fb36739a06400b0300224833a4bff7c9a689694/药品/2020"
)
TIANJIN_2024_URL = (
    "https://ylbz.tj.gov.cn/xwzx/tzgg/202403/"
    "W020240301587606682356.pdf"
)


def _rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def _norm(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value or "")).casefold().replace("∶", ":")


def _register_fields(line):
    # The saved PDF text has fields delimited by " | ".  Only named fields
    # below are used; other headings in the PDF contain spaces of their own.
    return dict(cell.partition(" ")[::2] for cell in line.split(" | "))


def reconcile_approvals(con, root, get_mfr):
    """Store source records and prefer the Tianjin fields for linked approvals.

    Call after importing the historical drug rows and before selected_item rows.
    Return approval numbers whose 2020 attributes differ from the matched 2024
    Tianjin attributes.  All resulting drug rows retain status ``待核实``.
    """
    root = Path(root)
    processed = root / "data" / "processed"
    snapshot = _rows(processed / "nmpa_subset.csv")
    regional = _rows(processed / "regional_approvals.csv")
    matches = _rows(processed / "approval_match.csv")
    supply = _rows(processed / "supply_batch9.csv")
    register = json.loads((root / "data" / "raw" / "tianjin_register_extract.json").read_text(encoding="utf-8"))

    supply_by_seq = {row["seq"]: row for row in supply}
    match_sequences = [row["seq"] for row in matches]
    if (len(supply_by_seq) != len(supply)
            or len(set(match_sequences)) != len(matches)
            or set(match_sequences) != set(supply_by_seq)):
        raise ValueError("approval_match.csv and supply_batch9.csv must cover the same unique sequence numbers")

    historical_by_no = {}
    evidence = []
    for row in snapshot:
        no = row["approval_no"]
        if no in historical_by_no:
            raise ValueError(f"Duplicate approval in 2020 snapshot: {no}")
        historical_by_no[no] = row
        locator = f"nmpa_2020_{row['archive']}.zip::{row['member']}#{row['row_no']}"
        evidence.append((no, "nmpa_2020", locator, row["product_name"],
                         row["dosage_form"], row["specification"], row["manufacturer"], NMPA_2020_URL))

    # A Tianjin registration line may support more than one package of the
    # same approved drug.  Its source record is inserted only once.
    tianjin_lines = {}

    def add_tianjin_line(no, locator):
        try:
            fields = _register_fields(register[locator])
        except KeyError as exc:
            raise ValueError(f"Missing Tianjin registration extract line: {locator}") from exc
        if _norm(fields.get("批准文号")) != _norm(no):
            raise ValueError(f"Approval number differs at Tianjin extract line {locator}: {no}")
        key = (no, locator)
        record = (no, "tianjin_2024", f"PDF摘录行{locator};原表序号{fields.get('序号', '')}",
                  fields["医保目录名称"], fields["注册剂型"], fields["注册规格"],
                  fields["生产企业名称"], TIANJIN_2024_URL)
        if key in tianjin_lines and tianjin_lines[key] != record:
            raise ValueError(f"Conflicting Tianjin evidence for {no} at extract line {locator}")
        tianjin_lines[key] = record
        return fields

    for row in regional:
        add_tianjin_line(row["approval_no"], row["source_line"])

    canonical_by_no = {}
    for link in matches:
        no = link["approval_no"]
        if not no:
            continue  # An unmatched selected item remains an explicit DEMO row.
        item = supply_by_seq[link["seq"]]
        locators = [part for part in link["tianjin_source_lines"].split(";") if part]
        if not locators:
            raise ValueError(f"Linked approval {no} has no Tianjin source line")
        for locator in locators:
            fields = add_tianjin_line(no, locator)
            for source_field, item_field in (
                ("医保目录名称", "product_name"),
                ("注册剂型", "dosage_form"),
                ("注册规格", "specification"),
                ("生产企业名称", "manufacturer_raw"),
            ):
                if _norm(fields[source_field]) != _norm(item[item_field]):
                    raise ValueError(
                        f"Tianjin line {locator} differs from selected item {link['seq']} "
                        f"in {source_field}"
                    )
        # One approval can have several packaging rows.  The legal product,
        # dose, dosage form and primary enterprise must still agree.
        canonical = (item["product_name"], item["dosage_form"],
                     item["specification"], item["manufacturer_main"])
        previous = canonical_by_no.get(no)
        if previous is not None and tuple(map(_norm, previous)) != tuple(map(_norm, canonical)):
            raise ValueError(f"Contradictory Tianjin mappings for approval {no}")
        canonical_by_no[no] = canonical

    evidence.extend(tianjin_lines.values())
    for record in evidence:
        con.execute(
            "INSERT OR IGNORE INTO approval_evidence"
            "(approval_no,source_type,source_locator,product_name,dosage_form,"
            "specification,manufacturer,source_url) VALUES(?,?,?,?,?,?,?,?)",
            record,
        )

    conflicts = set()
    for no, (product, form, spec, manufacturer) in canonical_by_no.items():
        old = historical_by_no.get(no)
        if old is not None:
            before = (old["product_name"], old["dosage_form"],
                      old["specification"], old["manufacturer"])
            if tuple(map(_norm, before)) != tuple(map(_norm, (product, form, spec, manufacturer))):
                conflicts.add(no)
        generic = generic_of(product)
        updated = con.execute(
            "UPDATE drug SET generic_name=?,core_name=?,dosage_form=?,"
            "specification=?,manufacturer_id=?,status='待核实',data_kind='真实' "
            "WHERE approval_no=? AND data_kind='真实'",
            (generic, core_of(generic), form, spec, get_mfr(manufacturer), no),
        )
        if updated.rowcount != 1:
            raise ValueError(f"Missing unique real drug row for linked approval {no}")
    return conflicts
