import csv
import io
import math
import re
from collections import Counter
from statistics import mean

def tokens(text):
    return re.findall(r"[a-z0-9_]+", text.lower())

def retrieve(question, documents, limit=5):
    """Local lexical retrieval. All citations refer to supplied files, never the web."""
    q = Counter(tokens(question))
    candidates = []
    for meta, text in documents:
        if meta["name"].lower().endswith(".csv"):
            continue
        for i in range(0, len(text), 600):
            chunk = text[i:i+800].strip()
            if not chunk:
                continue
            terms = Counter(tokens(chunk))
            score = sum(min(v, terms[k]) for k,v in q.items()) / max(1, len(terms)) ** .5
            if score > 0:
                candidates.append((score, meta["name"], i, chunk))
    candidates.sort(key=lambda x: (-x[0],x[1],x[2]))
    return [{"source":name,"offset":offset,"excerpt":part,"score":round(score,3)}
            for score,name,offset,part in candidates[:limit]]

def as_num(value):
    try:
        number=float(value)
        return number if math.isfinite(number) else None
    except (ValueError,TypeError,OverflowError):
        return None

def profile_csv(name, text, row_limit=25000):
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    if not header:
        return {"source":name,"error":"CSV has no header"}
    if len(header)>200 or len(set(header))!=len(header) or any(not c for c in header):
        return {"source":name,"error":"CSV must have 1–200 nonempty unique column names"}
    rows=[]; malformed=0; truncated=False
    for index,r in enumerate(reader):
        if index>=row_limit:
            truncated=True
            break
        if len(r)!=len(header):
            malformed+=1
            continue
        rows.append(r)
    out=[]
    for i,col in enumerate(header):
        values=[r[i].strip() for r in rows if r[i].strip()!=""]
        numeric=[as_num(v) for v in values]
        stats={"name":col,"missing":len(rows)-len(values),"distinct":len(set(values))}
        if values and all(v is not None for v in numeric):
            try:
                avg=mean(numeric)
            except OverflowError:
                avg=None
            stats.update({"type":"numeric","min":min(numeric),"max":max(numeric),"mean":avg})
        else:
            stats.update({"type":"text","top_values":Counter(values).most_common(3)})
        out.append(stats)
    return {"source":name,"rows":len(rows),"columns":len(header),
        "duplicate_rows":len(rows)-len(set(tuple(r) for r in rows)),
        "malformed_rows":malformed,"truncated":truncated,"fields":out}
