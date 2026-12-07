"""附件中的代表品；保持公告本身的价格单位、企业角色及地区。"""
from decimal import Decimal
from pathlib import Path
import re
import pdfplumber
from openpyxl import load_workbook

RAW = Path(__file__).resolve().parents[1] / 'data/raw'
BJ = 'https://ybj.beijing.gov.cn/tzgg2022/202403/'
HN = 'https://ybj.hunan.gov.cn/ybj/first113541/firstF/f3113607/202403/33250782/files/'
SX = 'https://ybj.shaanxi.gov.cn/zfxxgk/fdzdgknr/zcwj/202503/P020250314554768675370.pdf'
SHEETS = [
    ('beijing_primary','北京','主供',BJ+'P020240326422387080968.xlsx'),
    ('beijing_backup','北京','备供',BJ+'P020240326422387252696.xlsx'),
    ('hunan_primary','湖南','主供',HN+'ecaa865385a64b26bcaab65b6ec3a3c0.xlsx'),
    ('hunan_backup','湖南','备供',HN+'fc31131c71444ea096c1e7dfd36a239f.xlsx')]


def regional_records():
    for file,region,role,url in SHEETS:
        w=load_workbook(RAW/(file+'.xlsx'),read_only=True,data_only=True)
        for line,c in enumerate(w.active.iter_rows(min_row=4,max_col=11,values_only=True),4):
            if not c[2] or c[0] is None:
                continue
            typ=role
            if file=='beijing_primary':
                _,_,name,form,spec,qty,_,mfr,app,price,_=c
                unit=''  # 表内没有计价单位，保留转换比
            elif file=='beijing_backup':
                _,_,name,form,spec,unit,mfr,price,typ,_,_=c
                qty=app=''
            else:
                _,name,form,spec,_,unit,mfr,price,*_=c
                qty=app=''
            yield region,name,form,spec,qty,unit,mfr,app,str(Decimal(str(price))),typ.strip(),url,f'{w.active.title}!{line}'
        w.close()
    with pdfplumber.open(RAW/'shaanxi_batch9.pdf') as pdf:
        for p,page in enumerate(pdf.pages[:8],1):
            for c in page.extract_table():
                if len(c)!=10 or not (c[0] or '').isdigit():
                    continue
                seq,_,name,form,spec,unit,mfr,app,price,role=[(v or '').replace('\n','') for v in c]
                yield '陕西',name,form,spec,'',unit,mfr,app,price,role,SX,f'附件1 p{p} 序{seq}'
