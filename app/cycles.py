"""Durable, independent operation cycles; financial stops never reset on restart/midnight."""
import time

class OperationCycles:
    def __init__(self,journal,notify=None):
        self.journal=journal;self.db=journal.db;self.notify=notify
        self.db.execute('''CREATE TABLE IF NOT EXISTS operation_cycles(
          id INTEGER PRIMARY KEY,account TEXT NOT NULL,mode TEXT NOT NULL,symbol TEXT NOT NULL,
          currency TEXT NOT NULL DEFAULT '',started REAL NOT NULL,stopped_at REAL,stop_code TEXT,stop_reason TEXT)''')
        self.db.execute('CREATE INDEX IF NOT EXISTS operation_cycle_scope ON operation_cycles(account,mode,symbol,id)')
        self.db.commit()
    def current(self,symbol):
        account=self.journal.account or '';mode=self.journal.mode
        row=self.db.execute('SELECT * FROM operation_cycles WHERE account=? AND mode=? AND symbol=? ORDER BY id DESC LIMIT 1',(account,mode,symbol)).fetchone()
        if not row:
            self.db.execute('INSERT INTO operation_cycles(account,mode,symbol,currency,started) VALUES(?,?,?,?,?)',(account,mode,symbol,self.journal.currency,time.time()));self.db.commit()
            row=self.db.execute('SELECT * FROM operation_cycles WHERE account=? AND mode=? AND symbol=? ORDER BY id DESC LIMIT 1',(account,mode,symbol)).fetchone()
        if not row['currency'] and self.journal.currency:
            self.db.execute('UPDATE operation_cycles SET currency=? WHERE id=?',(self.journal.currency,row['id']));self.db.commit();row=self.db.execute('SELECT * FROM operation_cycles WHERE id=?',(row['id'],)).fetchone()
        # Adopt only unresolved legacy contracts, never old settled results.
        self.db.execute("UPDATE orders SET cycle_id=? WHERE cycle_id=0 AND account=? AND mode=? AND symbol=? AND status IN ('pending','open','uncertain') AND (currency='' OR currency=?)",(row['id'],account,mode,symbol,row['currency']));self.db.commit()
        return dict(row)
    def metrics(self,cycle):
        rows=[dict(r) for r in self.db.execute("SELECT * FROM orders WHERE cycle_id=? AND account=? AND mode=? AND symbol=? ORDER BY settled DESC,id DESC",(cycle['id'],cycle['account'],cycle['mode'],cycle['symbol']))]
        settled=[r for r in rows if r['status']=='settled'];pending=[r for r in rows if r['status'] in ('pending','open','uncertain')]
        loss_run=0
        for r in settled:
            if r['profit']<0:loss_run+=1
            else:break
        return dict(pnl=round(sum(r['profit'] for r in settled),6),trades=sum(r['status']!='rejected' for r in rows),wins=sum(r['profit']>0 for r in settled),losses=sum(r['profit']<0 for r in settled),ties=sum(r['profit']==0 for r in settled),open_count=len(pending),open_stake=round(sum(r['stake'] for r in pending),6),consecutive_losses=loss_run)
    def stop(self,symbol,code,reason):
        cycle=self.current(symbol)
        if cycle['stop_code']:return cycle
        self.db.execute('UPDATE operation_cycles SET stopped_at=?,stop_code=?,stop_reason=? WHERE id=?',(time.time(),code,reason,cycle['id']));self.db.commit()
        self.journal.log(f'{symbol} · ciclo {cycle["id"]} parado: {reason}')
        if self.notify:self.notify(symbol,cycle['id'],reason)
        return self.current(symbol)
    def status(self,asset):
        cycle=self.current(asset.symbol);m=self.metrics(cycle);sizing=asset.sizing(m['consecutive_losses'])
        if not cycle['stop_code']:
            code=reason=None
            if cycle['currency'] and self.journal.currency and cycle['currency']!=self.journal.currency:code,reason='currency','Moeda da conta difere da moeda do ciclo. Confira a configuração.'
            elif m['pnl']>0 and m['pnl']>=asset.profit_target-1e-9:code,reason='target',f'Meta de lucro atingida: resultado {m["pnl"]:.2f}, meta {asset.profit_target:.2f}.'
            elif m['pnl']<=-asset.max_loss+1e-9:code,reason='loss',f'Perda máxima atingida: resultado {m["pnl"]:.2f}, limite {asset.max_loss:.2f}.'
            elif m['trades']>=asset.max_trades:code,reason='trades','Máximo de entradas deste ciclo atingido.'
            elif m['consecutive_losses']>=asset.max_consecutive_losses:code,reason='streak','Máximo de perdas seguidas deste par atingido.'
            elif not m['open_count'] and sizing['next_stake']>min(100,asset.max_loss)+1e-9:code,reason='stake_limit',f'Próxima entrada {sizing["next_stake"]:.2f} supera o limite individual permitido. Ajuste o martingale e confirme um novo ciclo.'
            elif not m['open_count'] and m['pnl']-sizing['next_stake'] < -asset.max_loss-1e-9:code,reason='budget',f'Margem de perda insuficiente para a próxima entrada de {sizing["next_stake"]:.2f}'+(' (martingale).' if asset.martingale_enabled else ' fixa.')
            if code:cycle=self.stop(asset.symbol,code,reason)
        return {**cycle,**m,**sizing,'stopped':bool(cycle['stop_code']),'profit_target':asset.profit_target,'max_loss':asset.max_loss}
    def entry_reason(self,asset):
        status=self.status(asset)
        if status['stopped']:return status['stop_reason']
        if status['pnl']-status['open_stake']-status['next_stake'] < -asset.max_loss-1e-9:return 'Orçamento de perda deste par insuficiente; inclui seu contrato em aberto.'
        return None
    def restart(self,asset):
        old=self.current(asset.symbol)
        if self.db.execute("SELECT 1 FROM orders WHERE account=? AND mode=? AND symbol=? AND status IN ('pending','open','uncertain')",(old['account'],old['mode'],asset.symbol)).fetchone():raise ValueError('Aguarde a liquidação/conferência do contrato deste par antes de iniciar novo ciclo.')
        self.db.execute('INSERT INTO operation_cycles(account,mode,symbol,currency,started) VALUES(?,?,?,?,?)',(old['account'],old['mode'],asset.symbol,self.journal.currency,time.time()));self.db.commit()
        cycle=self.current(asset.symbol);self.journal.log(f'Novo ciclo {cycle["id"]} de {asset.symbol}. Histórico anterior preservado.')
        return self.status(asset)
