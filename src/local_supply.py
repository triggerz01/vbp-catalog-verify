"""保持地方供应附件的原价口径、企业、标记和合并单元格。"""
import json
from pathlib import Path
from decimal import Decimal
from lxml import html
from openpyxl import load_workbook
import pdfplumber

RAW = Path(__file__).resolve().parents[1] / "data/raw"


def local_records():
    sources = json.loads((RAW/"local_source_urls.json").read_text(encoding="utf-8"))
    for filename,url in sources.items():
        if filename == "hubei_checked_extract.json":
            for r in json.loads((RAW/filename).read_text(encoding="utf-8")):
                yield "湖北",r["name"],r["form"],r["spec"],"",r["unit"],r["firm"],"",r["price"],r["role"],url,f"附件{r['annex']}/序{r['seq']}","中选价格","","","扫描件；仅录入六字段有同品规旁证的行"
        elif filename == "jiangsu_extract.json":
            for i, row in enumerate(json.loads((RAW/filename).read_text(encoding="utf-8")), 1):
                name,form,pack,material,unit,firm,app,price = row
                yield "江苏",name,form,pack,"",unit,firm,app,price,"残缺规格中选",url,f"p1/数据行{i}","企业申报价格",material,"",""
        elif filename.endswith(".pdf"):
            with pdfplumber.open(RAW/filename) as doc:
                for p,page in enumerate(doc.pages,1):
                    for i,row in enumerate(page.extract_table()[1:],2):
                        seq,name,form,pack,material,unit,firm,price,role = [s.replace("\n","") for s in row]
                        yield "福建",name,form,pack,"",unit,firm,"",price,role,url,f"p{p}/行{i}","中选价格",material,"",""
        elif filename.endswith(".html"):
            tree=html.fromstring((RAW/filename).read_text(encoding="utf-8"))
            for tb in tree.xpath("//table"):
                title=tb.xpath("preceding::p[normalize-space(.)!=''][1]")[0].text_content()
                if "（重庆）" not in title or "供应清单" not in title:continue
                role="第二备供" if "第二备供" in title else "备供" if "备供" in title else "中选"
                for i,tr in enumerate(tb.xpath(".//tr"),1):
                    c=[td.text_content().strip() for td in tr.xpath("td|th")]
                    name,form,pack,material,unit,firm,price=c[-7:]
                    yield "重庆",name,form,pack,"",unit,firm,"",price,role,url,f"{title}/行{i}","原表价格",material,"",""
        else:
            book=load_workbook(RAW/filename,data_only=True)
            for sheet in book:
                # 只展开 XLSX 中有显式合并范围的单元格。
                inherited={}
                for group in sheet.merged_cells.ranges:
                    for row,col in group.cells:
                        inherited[row,col]=sheet.cell(group.min_row,group.min_col).value
                for i in range(4,sheet.max_row+1):
                    c=[inherited.get((i,j), sheet.cell(i,j).value) for j in range(1,12)]
                    seq,name,form,pack=c[:4]
                    if not name:
                        assert not any(c)
                        continue
                    material=code=note=""
                    if filename.startswith("guangdong"):
                        area="广东"
                        role={"guangdong_primary.xlsx":"中选","guangdong_backup.xlsx":"备供","guangdong_second.xlsx":"第二备供"}[filename]
                        material,unit,firm,code,price,note=c[4:10]
                        basis="挂网价格" if role=="第二备供" else "中选价格"
                    elif filename.startswith("xizang"):
                        area="西藏"
                        material,unit,firm,price,role,note=c[4:10]
                        basis="中选价格"
                    else:
                        area="青海"
                        if sheet.title=="青海中选供应清单":
                            role="中选"
                            unit,firm,price=c[4:7]
                        else:
                            role="第二备供" if "第二" in sheet.title else "备供"
                            material,unit,firm,price=c[4:8]
                        basis="企业申报价" if role=="第二备供" else "中选价格"
                    assert all((name,form,pack,unit,firm,role)) and Decimal(str(price))>0, (filename,i,c)
                    yield area,name,form,pack,"",unit,firm,"",str(price),role,url,f"{sheet.title}!{i}",basis,material or "",str(code or "").strip(),note or ""
            book.close()
