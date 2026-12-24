"""Rebuild the fixed historical edition from a reviewed Statistics Canada archive."""
import csv
from decimal import Decimal
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
TABLE = '21100142'
SHA256 = '13c3dad738714a786994cbccb4f0810d5c0232ed5538bde8c1f1c062238e85e5'
SOURCE = ROOT / 'archive' / '2026-12-24' / (TABLE+'-eng.zip')
OUTPUT = ROOT / 'web' / 'box-office' / 'survey.json'


def build(data):
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError('Review changed source before replacing the pinned release')
    with ZipFile(io.BytesIO(data)) as archive:
        lines = archive.read(TABLE+'.csv').decode('utf-8-sig')
    return extract(csv.DictReader(io.StringIO(lines)))


def extract(rows):
    venue = {'Movie theatres':'indoor', 'Drive-ins':'outdoor'}
    data = {}
    for i, row in enumerate(rows,2):
        kind, metric = row['Type of venue'], row['Summary characteristics']
        if row['GEO'] != 'Canada' or kind not in venue or metric not in ['Paid admissions', 'Average ticket prices']:
            continue
        year = row['REF_DATE']
        spot = data.setdefault(year,{}).setdefault(venue[kind],{})
        field = 'people' if metric=='Paid admissions' else 'cents'
        scale, unit = ('thousands','Number') if field=='people' else ('units','Dollars')
        if field in spot or row['SCALAR_FACTOR'].strip()!=scale or row['UOM']!=unit:
            raise ValueError('Unexpected duplicate or unit change')
        if not row['VALUE'] and row['STATUS']=='..':
            value = None
        else:
            scaled = Decimal(row['VALUE']) * (1000 if field=='people' else 100)
            if row['STATUS'] or int(scaled)!=scaled or scaled<0:
                raise ValueError('Review source flags or precision')
            value = int(scaled)
        spot[field]=[value,row['VECTOR'],i]
    if len(data)!=9 or any(set(y)!=set(venue.values()) or any(set(v)!={'people','cents'} for v in y.values()) for y in data.values()):
        raise ValueError('Incomplete national series')
    return dict(sorted(data.items()))


if __name__=='__main__':
    OUTPUT.write_text(json.dumps(build(SOURCE.read_bytes()), separators=(',',':'))+'\n')
