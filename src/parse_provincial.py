"""解析第九批公告的全国汇总和分省原表，校验两处记载。"""
from collections import Counter
import re
from decimal import Decimal
import pdfplumber
from parse_verified import RAW, NATIONAL, write, norm

BACKUP = "https://www.hnysfww.com/data/article/1700548240218047213.pdf"
PACK = "https://www.hnysfww.com/data/article/1700548286797474029.pdf"


def clean(row):
    return [(x or "").replace("\n", "") for x in row]


def main():
    evidence = []
    for role, file, url in [("中选", "national_batch9.pdf", NATIONAL), ("备供", "national_backup.pdf", BACKUP)]:
        summary, details = Counter(), Counter()
        local_rows = []
        with pdfplumber.open(RAW/file) as doc:
            for page_no, page in enumerate(doc.pages, 1):
                title = page.extract_text().splitlines()[0]
                local = re.fullmatch(r"全国药品集中采购（(.+)）(?:中选结果表|备供情况表)", title)
                table = page.extract_table()
                for line, row in enumerate(table[1:], 2):
                    seq, name, form, pack, unit, firm, price, *province_list = clean(row)
                    assert seq.isdigit() and Decimal(price) > 0 and all([name,form,pack,unit,firm])
                    key = tuple(map(norm, (name,form,pack,unit,firm))) + (Decimal(price),)
                    if local:
                        area = local[1]
                        details[(area, key)] += 1
                        local_rows.append(((area, key), (area,role,seq,name,form,pack,unit,firm,price,url,f"p{page_no}/行{line}")))
                    else:
                        assert len(province_list)==1
                        for area in re.split("[,、，]", province_list[0]):
                            summary[(area.strip(), key)] += 1
                page.close()
        for key, record in local_rows:
            status = "分省表与总表相符" if summary[key] == details[key] else "分省表原文，未与总表逐字段吻合"
            evidence.append((*record,status))
    write("province_awards.csv", "province role local_seq product_name dosage_form specification_or_pack unit enterprise price source locator check_status", evidence)
    packs = []
    with pdfplumber.open(RAW/"national_supply_pack.pdf") as doc:
        for page_no,page in enumerate(doc.pages,1):
            for line,row in enumerate(page.extract_table()[1:],2):
                seq,name,form,pack,material,unit,firm,price=clean(row)
                assert seq.isdigit() and Decimal(price)>0 and all([name,form,pack,unit,firm])
                packs.append((seq,name,form,pack,material,unit,firm,price,PACK,f"p{page_no}/行{line}"))
    write("national_supply_pack.csv","group_no product_name dosage_form specification_or_pack packaging_description unit enterprise price source locator",packs)


if __name__=="__main__":
    main()
