"""从固定的批文快照、天津与重庆执行清单、全国第九批中选表生成核验台账。"""
import csv
import json
import re
import unicodedata
import zipfile
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import pdfplumber
from lxml import html
from regional_sources import regional_records
from local_supply import local_records
from parse_catalog import generic_of, core_of

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw"
OUT = ROOT / "data/processed"
TJ = "https://ylbz.tj.gov.cn/xwzx/tzgg/202402/W020240227639820302438.pdf"
CQ = "https://ylbzj.cq.gov.cn/zwgk_535/gstz/202403/t20240305_12997497_wap.html"
NATIONAL = "https://ybj.jiangsu.gov.cn/module/download/downfile.jsp?classid=0&filename=4ef4a28f5e2545e5b7914d6d0509c8e5.pdf"


def norm(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s or "")).casefold().replace("∶", ":")


def rows(name):
    with (OUT / name).open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write(name, fields, records):
    with (OUT / name).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(fields.split())
        writer.writerows(records)


def approvals(supply):
    scope = {norm(r["product_name"]): generic_of(r["product_name"]) for r in supply}
    allowed = {r["generic_name"] for r in rows("drug_match.csv")}
    assert set(scope.values()) <= allowed
    candidates = defaultdict(set)
    for kind in ("domestic", "import"):
        with zipfile.ZipFile(RAW / f"nmpa_2020_{kind}.zip") as archive:
            for part in archive.namelist():
                for i, r in enumerate(json.loads(archive.read(part)), 1):
                    name = r.get("产品名称") or r.get("产品名称（中文）")
                    if norm(name) not in scope:
                        continue
                    no = r.get("批准文号") or r.get("注册证号") or ""
                    form = r.get("剂型") or r.get("剂型（中文）")
                    spec = r.get("规格") or r.get("规格（中文）")
                    company = r.get("生产单位") or r.get("生产厂商（中文）") or r.get("生产厂商（英文）")
                    if company and spec and form and re.fullmatch(r"(?:国药准字)?[A-Z]{1,2}[0-9]{8}", no):
                        candidates[no].add((name, form, spec, company, kind, part, i))
    drugs = []
    index = defaultdict(set)
    for no, entries in sorted(candidates.items()):
        if len({e[:4] for e in entries}) != 1:
            continue
        name, form, spec, company, kind, part, i = min(entries)
        g = scope[norm(name)]
        drugs.append((no, name, g, core_of(g), form, spec, company, kind, part, i))
        index[tuple(map(norm, (name, spec, company)))].add((no, norm(form)))
    write("nmpa_subset.csv", "approval_no product_name generic_name core_name dosage_form specification manufacturer archive member row_no", drugs)
    # 地方维护表保留完整的申报企业组合，不把受托企业与持有人互换。
    register = json.loads((RAW/"tianjin_register_extract.json").read_text())
    official = defaultdict(list)
    for locator, line in register.items():
        fields = dict(cell.partition(" ")[::2] for cell in line.split(" | "))
        no = norm(fields.get("批准文号")).upper()
        if re.fullmatch(r"国药准字[A-Z]{1,2}[0-9]{8}", no):
            key = tuple(norm(fields[k]) for k in ("医保目录名称","注册剂型","注册规格","生产企业名称"))
            official[key].append((no,locator))
    extra = {}
    existing = {r[0] for r in drugs}
    links = []
    for r in supply:
        name, spec, company = (r[k] for k in ("product_name","specification","manufacturer_main"))
        hits = {no for no, form in index[norm(name), norm(spec), norm(company)] if form == norm(r["dosage_form"])}
        key = tuple(norm(r[k]) for k in ("product_name","dosage_form","specification","manufacturer_raw"))
        evidence = official[key] if not norm(spec).endswith("μ") else []
        hits.update(no for no,_ in evidence)
        no = next(iter(hits)) if len(hits)==1 else ""
        loc = ";".join(i for n,i in evidence if n==no)
        links.append((r["seq"],no,"唯一四字段相符" if no else "无唯一完整匹配",loc))
        if no and no not in existing:
            g=generic_of(name)
            extra[no]=(no,name,g,core_of(g),r["dosage_form"],spec,company,loc.split(";")[0])
    write("regional_approvals.csv","approval_no product_name generic_name core_name dosage_form specification manufacturer source_line",sorted(extra.values()))
    write("approval_match.csv", "seq approval_no decision tianjin_source_lines", links)


def provinces(supply):
    output = []
    def add(r, province, price, role, source, locator, basis):
        output.append((r["seq"],r["product_name"],r["manufacturer_raw"],province,price,r["pack_unit"],role,source,locator,basis))
    with pdfplumber.open(RAW / "第九批集采中选药品供应清单.pdf") as pdf:
        seen = set()
        for page, sheet in enumerate(pdf.pages,1):
            for cells in sheet.extract_table():
                if not cells[0].isdigit():
                    continue
                seq = int(cells[0])
                r = supply[seq-1]
                assert seq not in seen and int(r["seq"])==seq
                assert Decimal(cells[8])==Decimal(r["price"]) and int(cells[5])==int(r["pack_qty"])
                assert norm(cells[9])==norm(r["remark"])
                seen.add(seq)
                add(r,"天津",cells[8],r["remark"],TJ,f"p{page}/序{seq}","地方清单")
        assert len(seen)==len(supply)==121
    def package_quantity(pack, unit):
        if pack == "每瓶50ml,每盒1瓶" and unit == "盒":
            return 1
        total = 1
        previous = None
        for level in pack.split("*"):
            part = re.fullmatch(r"(\d+)(片|袋|瓶|支|粒|板|盒)/(袋|瓶|板|盒|支)", level)
            if not part or (previous is not None and previous != part[2]):
                return None
            if previous is None and part[2] not in {"片", "袋", "瓶", "支", "粒"}:
                return None
            total *= int(part[1])
            previous = part[3]
        return total if previous == unit else None

    def match(name,form,specpack,unit,mfr,price):
        spec, sep, pack = norm(specpack).partition("*")
        if not sep:
            return []
        result=[]
        for r in supply:
            if norm(name).lstrip("★▲")!=norm(r["product_name"]) or norm(form)!=norm(r["dosage_form"]):
                continue
            if norm(mfr)!=norm(r["manufacturer_raw"]) or unit!=r["pack_unit"] or Decimal(price)!=Decimal(r["price"]):
                continue
            if spec!=norm(r["specification"]):
                continue
            if package_quantity(pack, unit) == int(r["pack_qty"]):
                result.append(r)
        return result

    national = []
    with pdfplumber.open(RAW / "national_batch9.pdf") as pdf:
        for page,sheet in enumerate(pdf.pages[:17],1):
            for line,cells in enumerate(sheet.extract_table(),1):
                seq,name,form,spec,unit,mfr,price,regions=cells
                if not (seq or "").isdigit() or not all(cells):
                    continue
                national.append([v.replace("\n","") for v in cells] + [NATIONAL, f"p{page}/行{line}"])
                hits=match(name,form,spec,unit,mfr,price)
                if len(hits)==1 and hits[0]["remark"]=="中选药品":
                    for region in regions.replace("\n","").replace("（含兵团）","").split(","):
                        add(hits[0],region.strip(),price,"中选药品",NATIONAL,f"p{page}/行{line}","全国中选分配")
    write("national_prices.csv","group_no product_name form specification_or_pack unit enterprise price provinces source locator",national)
    records = [(*row, "原表价格", "", "", "") for row in regional_records()]
    records.extend(local_records())
    write("regional_prices.csv","region product_name form specification_or_pack pack_qty unit manufacturer applicant price role source locator price_basis packaging_description medical_code note",records)
    for region,name,form,spec,qty,unit,mfr,app,price,role,url,loc,basis,*_ in records:
        if not unit or (app and norm(app)!=norm(mfr)):
            continue
        hits=match(name,form,spec,unit,mfr,price)
        for r in hits:
            local_role="中选药品" if role in ("主供","中选") else "备供药品" if role=="备供" else ""
            if len(hits)==1 and r["remark"]==local_role:
                add(r,region,price,local_role,url,loc,"地方清单")
    for r in rows("province_awards.csv"):
        if r["role"] != "备供" or r["check_status"] != "分省表与总表相符":
            continue
        hits = match(r["product_name"],r["dosage_form"],r["specification_or_pack"],r["unit"],r["enterprise"],r["price"])
        if len(hits) == 1 and hits[0]["remark"] == "备供药品":
            add(hits[0],r["province"].replace("（含兵团）",""),r["price"],"备供药品",r["source"],r["locator"],"全国备供分配")
    write("supply_real.csv","seq product_name enterprise province price unit role source locator price_basis",output)


if __name__=="__main__":
    supply=rows("supply_batch9.csv")
    approvals(supply)
    provinces(supply)
