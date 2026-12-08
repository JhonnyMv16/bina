"""Independent presentation resets; financial orders and risk calculations stay intact."""
import time
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field


class CleanupInput(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    action:Literal['history','counters','cycle']
    symbol:str|None=Field(None,min_length=1,max_length=30,pattern=r'^[A-Za-z0-9_.-]+$')
    confirm_real:bool=False
    expected_cycle_id:int|None=Field(None,ge=1)


def reset_at(journal,symbol=None):
    row=journal.db.execute('SELECT MAX(created) FROM counter_resets WHERE account=? AND mode=? AND currency=?'+
        (' AND symbol IN (?,\'\')' if symbol else ''),(journal.account,journal.mode,journal.currency,*((symbol,) if symbol else ()))).fetchone()
    return row[0]


def reset_counters(journal,symbol=None):
    if not journal.account or not journal.currency:raise ValueError('Selecione uma conta com moeda identificada antes de zerar contadores.')
    params=(journal.account,journal.mode,journal.currency,*((symbol,) if symbol else ()))
    where=" WHERE status='settled' AND account=? AND mode=? AND currency=?"+(' AND symbol=?' if symbol else '')
    try:
        before=journal.db.total_changes
        journal.db.execute('INSERT OR IGNORE INTO counter_hidden(order_id) SELECT id FROM orders'+where,params)
        cleared=journal.db.total_changes-before
        journal.db.execute('INSERT INTO counter_resets VALUES(?,?,?,?,?) ON CONFLICT(account,mode,currency,symbol) DO UPDATE SET created=excluded.created',
            (journal.account,journal.mode,journal.currency,symbol or '',time.time()))
        journal.db.commit()
    except Exception:journal.db.rollback();raise
    return cleared


def pair_counters(journal,cycle):
    at=reset_at(journal,cycle['symbol'])
    if at is None:return {'cleared':False}
    row=journal.db.execute("""SELECT COALESCE(SUM(CASE WHEN status='settled' THEN profit ELSE 0 END),0) pnl,
        COALESCE(SUM(status<>'rejected'),0) trades,COALESCE(SUM(status='settled' AND profit>0),0) wins,
        COALESCE(SUM(status='settled' AND profit<0),0) losses,COALESCE(SUM(status='settled' AND profit=0),0) ties
        FROM orders WHERE cycle_id=? AND account=? AND mode=? AND currency=? AND symbol=?
        AND NOT EXISTS(SELECT 1 FROM counter_hidden h WHERE h.order_id=orders.id)""",
        (cycle['id'],cycle['account'],cycle['mode'],cycle['currency'],cycle['symbol'])).fetchone()
    return dict(cleared=True,reset_at=at,**dict(row))
