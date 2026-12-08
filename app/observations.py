"""Optional diagnostic numbers. They never participate in voting or sizing."""
import math
import re


def finite(value):
    if isinstance(value,bool) or not isinstance(value,(int,float)):return False
    try:return math.isfinite(value)
    except (ValueError,OverflowError):return False


def clean_observations(values):
    if not isinstance(values,dict):return {}
    out={}
    for key,item in list(values.items())[:80]:
        if not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}',key) or not isinstance(item,dict):continue
        value=item.get('value');previous=item.get('previous')
        if not finite(value):continue
        out[key]={'value':float(value),'previous':float(previous) if finite(previous) else None}
    return out


def from_series(values):
    out={}
    for key,value in values.items():
        seq=value if isinstance(value,list) else [value]
        if seq:out[key]={'value':seq[-1],'previous':seq[-2] if len(seq)>1 else None}
    return clean_observations(out)
