"""核对本次提交的每条批文、供应关系与 SQLite 中的真实/模拟标记。"""
import csv
import json
import sqlite3
import zipfile
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from parse_verified import norm
from regional_sources import regional_records
from local_supply import local_records

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    with (ROOT / "data/processed" / name).open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def main():
    con = sqlite3.connect(f"file:{ROOT / 'med_stat.sqlite'}?mode=ro", uri=True)
    assert con.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert not con.execute("PRAGMA foreign_key_check").fetchall()
    master = read("nmpa_subset.csv")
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
    register = json.loads((ROOT/"data/raw/tianjin_register_extract.json").read_text())
    local = read("regional_approvals.csv")
    supply_by_seq = {r["seq"]:r for r in read("supply_batch9.csv")}
    for link_row in read("approval_match.csv"):
        item = supply_by_seq[link_row["seq"]]
        for line in filter(None, link_row["tianjin_source_lines"].split(";")):
            fields = dict(cell.partition(" ")[::2] for cell in register[line].split(" | "))
            assert norm(fields["批准文号"]) == norm(link_row["approval_no"])
            for k, col in zip(("医保目录名称","注册剂型","注册规格","生产企业名称"),
                              ("product_name","dosage_form","specification","manufacturer_raw")):
                assert norm(fields[k]) == norm(item[col])
    for r in local:
        assert r["approval_no"] not in approvals and r["approval_no"] in register[r["source_line"]]
        approvals[r["approval_no"]] = r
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
    actual = con.execute("SELECT approval_no,generic_name,core_name,dosage_form,specification,name,status "
                         "FROM drug JOIN manufacturer USING(manufacturer_id) WHERE drug.data_kind='真实'")
    assert set(actual) == {(r["approval_no"],r["generic_name"],r["core_name"],r["dosage_form"],
                            r["specification"],r["manufacturer"],"待核实") for r in approvals.values()}
    supply = {r["seq"]:r for r in read("supply_batch9.csv")}
    link = {r["seq"]:r["approval_no"] for r in read("approval_match.csv")}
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
    assert regions == set(con.execute("SELECT seq_no,province,p.data_kind FROM supply_province p "
                                      "JOIN selected_item USING(selected_id)"))
    print(f"通过：{len(approvals)} 条批文原文，{len(selected)} 个中选关联，{len(evidence)} 行供应证据，{len(regions)} 对供应关系。")


if __name__ == "__main__":
    main()
