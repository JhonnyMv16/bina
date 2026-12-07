"""Retrospective, account/currency-scoped strategy results from the financial ledger.

No ranking changes a plan, a cycle or an execution decision.
"""
import hashlib
import json
import math
import asyncio
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from .core import TZ,day_start


def identity(identifier,version,sha):return (identifier,version,sha)


def empty_stats():
    return dict(trades=0,wins=0,losses=0,ties=0,staked=0.,pnl=0.,gross_gain=0.,gross_loss=0.,
                open_count=0,open_stake=0.,uncertain_count=0,max_drawdown=0.,max_loss_streak=0,
                first_settled=None,last_settled=None,_peak=0.,_run=0,_daily={})


def add(stats,row,*,daily=False):
    if row['status']!='settled':
        stats['open_count']+=1;stats['open_stake']+=row['stake']
        stats['uncertain_count']+=row['status'] in ('pending','uncertain')
        return
    profit=row['profit'];stats['trades']+=1;stats['staked']+=row['stake'];stats['pnl']+=profit
    stats['wins' if profit>0 else 'losses' if profit<0 else 'ties']+=1
    stats['gross_gain']+=max(0,profit);stats['gross_loss']+=max(0,-profit)
    stats['_peak']=max(stats['_peak'],stats['pnl'])
    stats['max_drawdown']=max(stats['max_drawdown'],stats['_peak']-stats['pnl'])
    stats['_run']=stats['_run']+1 if profit<0 else 0
    stats['max_loss_streak']=max(stats['max_loss_streak'],stats['_run'])
    stamp=row['settled'];stats['first_settled']=stamp if stats['first_settled'] is None else min(stamp,stats['first_settled'])
    stats['last_settled']=stamp if stats['last_settled'] is None else max(stamp,stats['last_settled'])
    if daily:
        day=datetime.fromtimestamp(stamp,TZ).strftime('%Y-%m-%d')
        bucket=stats['_daily'].setdefault(day,dict(day=day,pnl=0.,trades=0,equity=0.))
        bucket['pnl']+=profit;bucket['trades']+=1;bucket['equity']=stats['pnl']


def finish(stats,min_trades,*,daily=False):
    out={k:round(v,4) if isinstance(v,float) else v for k,v in stats.items() if not k.startswith('_')}
    out.update(roi=round(100*stats['pnl']/stats['staked'],2) if stats['staked'] else None,
               win_rate=round(100*stats['wins']/(stats['wins']+stats['losses']),2) if stats['wins']+stats['losses'] else None,
               profit_factor=round(stats['gross_gain']/stats['gross_loss'],4) if stats['gross_loss'] else None,
               average_profit=round(stats['pnl']/stats['trades'],4) if stats['trades'] else None,
               returned=round(stats['staked']+stats['pnl'],4),eligible=stats['trades']>=min_trades)
    if daily:out['daily']=[{**d,'pnl':round(d['pnl'],4),'equity':round(d['equity'],4)} for d in stats['_daily'].values()]
    return out


def bindings(engine):
    """Current bindings only; old profile hashes can never pause a newer revision."""
    out={};errors=0;waiting=set(engine.reconnection()['waiting']);limits=engine.journal.config()
    for asset in engine.operations.get():
        try:meta=engine.strategies.metadata(asset.strategy_id,limits)
        except ValueError:errors+=1;continue
        key=identity(meta['id'],meta['version'],meta['sha256'])
        entry=out.setdefault(key,{'meta':meta,'assets':[]})
        entry['assets'].append({'symbol':asset.symbol,'active':asset.enabled and engine.is_active(asset.symbol),
                                'resuming':asset.symbol in waiting,'enabled':asset.enabled})
    return out,errors


def report(engine,days=30,min_trades=20,currency=None,*,detail=None,now=None,snapshot=None):
    j=engine.journal
    if not j.account:raise ValueError('Selecione uma conta vinculada para consultar o desempenho.')
    now=time.time() if now is None else now;start=day_start(now)-(days-1)*86400
    currencies=[r[0] for r in j.db.execute('SELECT DISTINCT currency FROM orders WHERE account=? AND mode=? ORDER BY currency',(j.account,j.mode))]
    if j.currency and j.currency not in currencies:currencies.append(j.currency)
    chosen=currency if currency is not None else j.currency or (currencies[0] if len(currencies)==1 else '' if not currencies else None)
    base=dict(account=j.account,mode=j.mode,provider=getattr(engine.broker,'provider','deriv'),currency=chosen,
              currencies=currencies,days=days,min_trades=min_trades,start=start,end=now,
              note='Resultados liquidados no período, inclusive histórico oculto. Acerto exclui empates. Ranking retrospectivo; não prevê lucro futuro. Versões e hashes separados. Aposta inclui aumentos por martingale; lucro não mede somente a qualidade do sinal.')
    if chosen is None:return {**base,'currency_required':True,'summary':finish(empty_stats(),min_trades,daily=True),'strategies':[],'best':None,'worst':None}
    links,binding_errors=bindings(engine) if snapshot is None else snapshot['bindings']
    base['pause_available']=bool(j.currency) and chosen==j.currency
    if not base['pause_available']:links={}
    groups={};total=empty_stats();invalid=0
    strategy_db=(j.shared or j).db
    kinds={r['id']:r['kind'] for r in strategy_db.execute('SELECT id,kind FROM strategies')} if snapshot is None else snapshot['kinds']

    def group(key,name,kind=None):
        if key not in groups:
            identifier,version,sha=key
            groups[key]=dict(key=hashlib.sha256(json.dumps(key).encode()).hexdigest(),strategy_id=identifier,
                name=name,version=version,sha256=sha,format=kind or kinds.get(identifier,'builtin' if identifier=='builtin:ema-rsi' else 'ai' if identifier=='builtin:ai' else 'historical'),
                engine_revision=None,_stats=empty_stats(),_pairs={})
        return groups[key]

    for key,link in links.items():
        if detail is None or key==detail:group(key,link['meta']['name'],link['meta']['format'])
    sql="""SELECT id,symbol,status,stake,profit,settled,created,strategy_id,strategy_name,strategy_version,strategy_sha256,
      EXISTS(SELECT 1 FROM consensus_votes v WHERE v.order_id=orders.id) AS consensus_available
      FROM orders WHERE account=? AND mode=? AND currency=? AND
      ((status='settled' AND settled>=? AND settled<=?) OR
       (status IN ('open','pending','uncertain') AND created<=?))"""
    params=[j.account,j.mode,chosen,start,now,now]
    if detail is not None:
        sql+=' AND strategy_id=? AND strategy_version=? AND strategy_sha256=?';params.extend(detail)
    sql+=' ORDER BY CASE WHEN status=\'settled\' THEN settled ELSE ? END,id';params.append(now+1)
    for raw in j.db.execute(sql,params):
        row=dict(raw)
        if not isinstance(row['stake'],(int,float)) or not math.isfinite(row['stake']) or row['stake']<=0 or (row['status']=='settled' and (not isinstance(row['profit'],(int,float)) or not math.isfinite(row['profit']))):
            invalid+=1;continue
        key=identity(row['strategy_id'],row['strategy_version'],row['strategy_sha256'])
        g=group(key,row['strategy_name'])
        # Always retain the recorded name, including archived/deleted versions.
        g['name']=row['strategy_name']
        if row['consensus_available'] and not g.get('_revision_read'):
            g['_revision_read']=True
            g['format']='consensus'
            try:g['engine_revision']=json.loads(j.db.execute('SELECT details FROM consensus_votes WHERE order_id=?',(row['id'],)).fetchone()[0]).get('engine_revision')
            except (ValueError,TypeError,AttributeError):pass
        add(g['_stats'],row,daily=detail is not None);add(g['_pairs'].setdefault(row['symbol'],empty_stats()),row);add(total,row,daily=True)
    items=[]
    for key,g in groups.items():
        link=links.get(key,{'assets':[]});assets=link['assets']
        pairs=[]
        for symbol in sorted(set(g['_pairs'])|{a['symbol'] for a in assets}):
            configured=next((a for a in assets if a['symbol']==symbol),None)
            pairs.append(dict(symbol=symbol,**finish(g['_pairs'].get(symbol,empty_stats()),min_trades),linked=bool(configured),
                              active=bool(configured and configured['active']),resuming=bool(configured and configured['resuming'])))
        item={k:v for k,v in g.items() if not k.startswith('_')}
        item.update(finish(g['_stats'],min_trades,daily=detail is not None),by_symbol=pairs,
                    active_count=sum(a['active'] or a['resuming'] for a in assets),linked_count=len(assets),
                    bound_symbols=[a['symbol'] for a in assets],historical_only=not bool(assets))
        items.append(item)
    items.sort(key=lambda x:(-x['pnl'],-x['trades'],x['name'],x['key']))
    eligible=[x for x in items if x['eligible']]
    best=next((x['key'] for x in eligible if x['pnl']>0),None)
    negative=[x for x in eligible if x['pnl']<0]
    worst=min(negative,key=lambda x:(x['pnl'],-x['trades'],x['name'],x['key']))['key'] if negative else None
    return {**base,'currency_required':False,'summary':finish(total,min_trades,daily=True),'strategies':items,
            'best':best,'worst':worst,'binding_errors':binding_errors,'invalid_rows':invalid,
            'small_sample_count':sum(not x['eligible'] for x in items)}


async def async_report(engine,*args,**kwargs):
    """Compute on a separate read-only WAL snapshot, keeping the trading loop free."""
    j=engine.journal
    if j.path==':memory:':return report(engine,*args,**kwargs)
    snapshot=dict(bindings=bindings(engine),kinds={r['id']:r['kind'] for r in (j.shared or j).db.execute('SELECT id,kind FROM strategies')})
    context=dict(account=j.account,mode=j.mode,currency=j.currency,shared=None)
    provider=getattr(engine.broker,'provider','deriv');path=Path(j.path).resolve().as_uri()+'?mode=ro'
    def compute():
        conn=sqlite3.connect(path,uri=True,timeout=2);conn.row_factory=sqlite3.Row
        try:
            conn.execute('PRAGMA query_only=ON');conn.execute('BEGIN')
            view=SimpleNamespace(journal=SimpleNamespace(db=conn,**context),broker=SimpleNamespace(provider=provider))
            return report(view,*args,**kwargs,snapshot=snapshot)
        finally:conn.close()
    return await asyncio.to_thread(compute)
