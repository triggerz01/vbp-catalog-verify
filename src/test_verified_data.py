"""核对本次提交的每条批文、供应关系与 SQLite 中的真实/模拟标记。"""
import csv
import json
import sqlite3
import zipfile
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from parse_catalog import core_of, generic_of
from parse_verified import norm
from regional_sources import regional_records
from local_supply import local_records

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    with (ROOT / "data/processed" / name).open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def main():
    con = sqlite3.connect(f"file:{ROOT / 'med_stat.sqlite'}?mode=ro", uri=True)
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='approval_evidence'").fetchone():
        raise RuntimeError("数据库尚未重建：先运行 src/build_db.py，再核验真实数据")
    assert con.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert not con.execute("PRAGMA foreign_key_check").fetchall()
    master = read("nmpa_subset.csv")
    assert len(master) == 1124
    by_member = defaultdict(list)
    approvals = {}
    for row in master:
        by_member[row["archive"], row["member"]].append(row)
        approvals[row["approval_no"]] = row
    assert len(approvals) == len(master)
    for (archive, member), records in by_member.items():
        with zipfile.ZipFile(ROOT / f"data/raw/nmpa_2020_{archive}.zip") as f:
            original = json.loads(f.read(member))
        for r in records:
            o = original[int(r["row_no"])-1]
            assert (r["approval_no"],r["product_name"],r["dosage_form"],r["specification"],r["manufacturer"]) == (
                o.get("批准文号") or o["注册证号"], o.get("产品名称") or o["产品名称（中文）"],
                o.get("剂型") or o["剂型（中文）"], o.get("规格") or o["规格（中文）"],
                o.get("生产单位") or o.get("生产厂商（中文）") or o["生产厂商（英文）"])
    register = json.loads((ROOT/"data/raw/tianjin_register_extract.json").read_text(encoding="utf-8"))
    local = read("regional_approvals.csv")
    assert len(local) == 73
    supply_rows = read("supply_batch9.csv")
    supply_by_seq = {r["seq"]:r for r in supply_rows}
    links = read("approval_match.csv")
    assert len(links) == len(supply_by_seq) == len(supply_rows) == 121
    assert {r["seq"] for r in links} == set(supply_by_seq)
    tianjin_lines = {}
    for link_row in links:
        item = supply_by_seq[link_row["seq"]]
        for line in filter(None, link_row["tianjin_source_lines"].split(";")):
            fields = dict(cell.partition(" ")[::2] for cell in register[line].split(" | "))
            assert norm(fields["批准文号"]) == norm(link_row["approval_no"])
            assert line not in tianjin_lines or tianjin_lines[line] == link_row["approval_no"]
            tianjin_lines[line] = link_row["approval_no"]
            for k, col in zip(("医保目录名称","注册剂型","注册规格","生产企业名称"),
                              ("product_name","dosage_form","specification","manufacturer_raw")):
                assert norm(fields[k]) == norm(item[col])
    for r in local:
        assert r["approval_no"] not in approvals and r["approval_no"] in register[r["source_line"]]
        approvals[r["approval_no"]] = r
        line = r["source_line"]
        assert line not in tianjin_lines or tianjin_lines[line] == r["approval_no"]
        tianjin_lines[line] = r["approval_no"]
    assert len(approvals) == 1197 and len(tianjin_lines) == 106

    historical_url = ("https://github.com/shi-yuan/nmpa-data/tree/"
                      "3fb36739a06400b0300224833a4bff7c9a689694/药品/2020")
    tianjin_url = "https://ylbz.tj.gov.cn/xwzx/tzgg/202403/W020240301587606682356.pdf"
    expected_evidence = {
        (r["approval_no"], "nmpa_2020",
         f"nmpa_2020_{r['archive']}.zip::{r['member']}#{r['row_no']}",
         r["product_name"], r["dosage_form"], r["specification"], r["manufacturer"],
         historical_url, "真实")
        for r in master
    }
    for line, no in tianjin_lines.items():
        fields = dict(cell.partition(" ")[::2] for cell in register[line].split(" | "))
        assert norm(fields["批准文号"]) == norm(no)
        expected_evidence.add(
            (no, "tianjin_2024", f"PDF摘录行{line};原表序号{fields['序号']}",
             fields["医保目录名称"], fields["注册剂型"], fields["注册规格"],
             fields["生产企业名称"], tianjin_url, "真实")
        )
    actual_evidence = set(con.execute(
        "SELECT approval_no,source_type,source_locator,product_name,dosage_form,"
        "specification,manufacturer,source_url,data_kind FROM approval_evidence"
    ))
    assert len(expected_evidence) == len(actual_evidence) == 1124 + 106
    assert actual_evidence == expected_evidence
    regional = read("regional_prices.csv")
    assert [list(r.values()) for r in regional] == [
        [str(v) for v in row] for row in [*((*r, "原表价格", "", "", "") for r in regional_records()), *local_records()]]
    assert all(Decimal(r["price"]) > 0 and r["locator"] for r in regional)
    awards = read("province_awards.csv")
    counted = Counter((r["province"],r["role"]) for r in awards)
    coverage = read("province_coverage.csv")
    assert len(coverage) == 31 and len(counted) == 62
    for r in coverage:
        assert counted[r["province"],"中选"] == int(r["national_primary"])
        assert counted[r["province"],"备供"] == int(r["national_backup"])
    assert len({(r["source"],r["locator"]) for r in awards}) == len(awards)
    # 湖北原件为扫描表，只放行名称、剂型、规格包装、单位、企业、价格可交叉核对的行。
    def terms(r, fields):
        return tuple(norm(r[f]).strip("★▲") for f in fields) + (Decimal(r["price"]),)
    official_fields = ("product_name","dosage_form","specification_or_pack","unit","enterprise")
    local_fields = ("product_name","form","specification_or_pack","unit","manufacturer")
    comparisons = {terms(r,official_fields) for r in awards + read("national_supply_pack.csv")}
    comparisons.update(terms(r,local_fields) for r in regional if r["region"] != "湖北")
    assert all(terms(r,local_fields) in comparisons for r in regional if r["region"] == "湖北")
    expected_drugs = {
        no: (no, r["generic_name"], r["core_name"], r["dosage_form"],
             r["specification"], r["manufacturer"], "待核实")
        for no, r in approvals.items()
    }
    conflicts = set()
    historical_nos = {r["approval_no"] for r in master}
    canonical_seen = {}
    for row in links:
        no = row["approval_no"]
        if not no:
            continue
        item = supply_by_seq[row["seq"]]
        generic = generic_of(item["product_name"])
        current = (no, generic, core_of(generic), item["dosage_form"],
                   item["specification"], item["manufacturer_main"], "待核实")
        if no in historical_nos:
            older = approvals[no]
            old_fields = (older["product_name"], older["dosage_form"],
                          older["specification"], older["manufacturer"])
            new_fields = (item["product_name"], item["dosage_form"],
                          item["specification"], item["manufacturer_main"])
            if tuple(map(norm, old_fields)) != tuple(map(norm, new_fields)):
                conflicts.add(no)
        if no in canonical_seen:
            assert tuple(map(norm, canonical_seen[no])) == tuple(map(norm, current))
        canonical_seen[no] = current
        expected_drugs[no] = current
    assert conflicts == {
        "国药准字H41020330", "国药准字H20205016", "国药准字H20193279",
        "国药准字H20168009", "国药准字H20203001",
    }
    actual = con.execute("SELECT approval_no,generic_name,core_name,dosage_form,specification,name,status "
                         "FROM drug JOIN manufacturer USING(manufacturer_id) WHERE drug.data_kind='真实'")
    assert set(actual) == set(expected_drugs.values())
    supply = supply_by_seq
    link = {r["seq"]:r["approval_no"] for r in links}
    assert sum(bool(no) for no in link.values()) == 105
    assert sum(not no for no in link.values()) == 16
    selected = list(con.execute("SELECT seq_no,approval_no,d.data_kind,s.price,s.product_name,m.name "
                                "FROM selected_item s JOIN drug d USING(drug_id) "
                                "JOIN manufacturer m ON m.manufacturer_id=s.manufacturer_id"))
    assert len(selected) == len(link) == len(supply) == 121
    for seq, no, kind, price, product, manufacturer in selected:
        r = supply[str(seq)]
        assert (product,manufacturer,Decimal(str(price))) == (r["product_name"],r["manufacturer_main"],Decimal(r["price"]))
        if link[str(seq)]:
            assert (no,kind)==(link[str(seq)],"真实") and no in approvals
        else:
            assert (no,kind)==(f"DEMO-B9-{seq:03}","模拟")
    evidence = read("supply_real.csv")
    regions = set()
    for r in evidence:
        item = supply[r["seq"]]
        assert r["locator"] and r["source"].startswith("https://")
        assert (r["product_name"],r["enterprise"],Decimal(r["price"]),r["unit"],r["role"]) == (
            item["product_name"],item["manufacturer_raw"],Decimal(item["price"]),item["pack_unit"],item["remark"])
        regions.add((int(r["seq"]),r["province"],"真实"))
    assert len(evidence) == 178 and len(regions) == 161
    assert regions == set(con.execute("SELECT seq_no,province,p.data_kind FROM supply_province p "
                                      "JOIN selected_item USING(selected_id)"))
    print(f"通过：{len(approvals)} 条批文原文，{len(actual_evidence)} 条分来源证据，"
          f"{len(conflicts)} 个跨年属性差异，{len(selected)} 个中选关联，"
          f"{len(evidence)} 行供应证据，{len(regions)} 对供应关系。")


if __name__ == "__main__":
    main()
