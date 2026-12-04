import unittest,tempfile
from pathlib import Path
from app.core import Journal,Settings
from app.integrations import Vault,Telegram,TelegramInput

class VisibilityTests(unittest.TestCase):
    def test_clear_is_scoped_preserves_ledger_risk_and_pending(self):
        j=Journal(':memory:');j.account='A';j.mode='demo'
        ids=[]
        for account,symbol,status in [('A','frxEURUSD','settled'),('A','frxGBPUSD','settled'),('A','frxEURUSD','open'),('B','frxEURUSD','settled')]:
            oid=j.reserve(account,Settings(symbol=symbol),len(ids)+1,'CALL');j.update(oid,status=status,profit=-1,settled=100);ids.append(oid)
        before=j.history();self.assertEqual(j.clear_visible_history('frxEURUSD'),1)
        self.assertEqual(j.history(),before);self.assertEqual(len(j.history(visible_only=True)),2);self.assertEqual(len(j.unresolved()),1)
        j.clear_visible_history();self.assertEqual([o['id'] for o in j.history(visible_only=True)],[ids[2]])
        j.account='B';self.assertEqual(len(j.history(visible_only=True)),1);j.db.close()
    def test_analysis_preference_suppresses_only_start_and_cancels_queued_start(self):
        with tempfile.TemporaryDirectory() as d:
            j=Journal(':memory:');t=Telegram(j,Vault(Path(d)))
            t.save(TelegramInput(enabled=True,chat_id='12345',token='123456:'+('a'*30)))
            t.emit('analysis_started','Análise iniciada','start');self.assertEqual(t.public()['queue'],1)
            t.save(TelegramInput(enabled=True,chat_id='12345',analysis_started=False))
            t.emit('analysis_started','Análise iniciada','start2');self.assertEqual(t.public()['queue'],0)
            t.emit('connection','Conexão perdida','connection');self.assertEqual(t.public()['queue'],1);j.db.close()
