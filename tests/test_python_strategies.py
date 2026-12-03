"""Python metadata never executes in the app; worker protocol/limits tested with known fixtures."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from app.python_strategy import PythonStrategy
from app.core import Journal
from app.strategies import StrategyStore
from strategy_runner.server import execute
BASE=Path(__file__).resolve().parents[1]/'app/strategy_examples/estrategia_base.py'
class PythonTests(unittest.TestCase):
    def test_example_metadata_and_store_restart_preserve_format(self):
        data=BASE.read_bytes();definition=PythonStrategy.parse(data);self.assertEqual(definition.required,60)
        j=Journal(':memory:');store=StrategyStore(j);item=store.add(data,'python');self.assertEqual(item['format'],'python');self.assertEqual(store.get(item['id']).text,definition.text);j.db.close()
    def test_metadata_validation_does_not_execute_script(self):
        with tempfile.TemporaryDirectory() as d:
            marker=Path(d)/'should-not-exist';text=BASE.read_text()+f'\nopen({str(marker)!r},"w").write("no")\n'
            PythonStrategy.parse(text.encode());self.assertFalse(marker.exists())
        with self.assertRaises(ValueError):PythonStrategy.parse(b'def analyze(x): pass')
    def test_known_worker_executes_standard_library_and_rejects_invalid_return(self):
        payload=dict(code='def analyze(candles,parameters):\n from statistics import mean\n return "CALL" if mean([c["close"] for c in candles])>0 else None\n',candles=[dict(close=1)],parameters={})
        self.assertEqual(execute(payload),{'direction':'CALL'})
        payload['code']='def analyze(candles,parameters):\n return "BUY_ALL"\n'
        with self.assertRaises(ValueError):execute(payload)
    def test_worker_cpu_and_stdout_limits_stop_bad_script(self):
        p=dict(code='def analyze(candles,parameters):\n while True: pass\n',candles=[dict(close=1)],parameters={})
        with self.assertRaises(ValueError):execute(p)
        p['code']='def analyze(candles,parameters):\n print("x"*1000000)\n return "CALL"\n'
        with self.assertRaises(ValueError):execute(p)
    def test_client_only_sends_closed_candle_window_and_parameters(self):
        from test_robot import candles
        from app.core import Settings
        definition=PythonStrategy.parse(BASE.read_bytes())
        with patch.object(definition,'request',return_value={'direction':'PUT'}) as request:
            self.assertEqual(definition.signal(candles(100),Settings()),'PUT')
            body=request.call_args.args[1];self.assertEqual(len(body['candles']),60);self.assertEqual(set(body),{'code','candles','parameters'})
    def test_compose_runner_has_no_network_or_database_mount(self):
        compose=(BASE.parents[2]/'compose.yaml').read_text().split('  strategy-runner:\n    build:')[1]
        self.assertIn('network_mode: none',compose);self.assertIn('read_only: true',compose);self.assertIn('pids_limit: 32',compose)
        self.assertNotIn('robot_data:',compose.split('volumes:\n  strategy_socket:')[0]);self.assertNotIn('env_file',compose)

    def test_unix_socket_runtime_and_python_upload_backtest_end_to_end(self):
        import os
        import threading
        from unittest.mock import AsyncMock
        from fastapi.testclient import TestClient
        from strategy_runner.server import Server,Handler
        import app.main as main
        code='''NAME = 'Python integration test'
VERSION = '1.0.0'
DESCRIPTION = 'Known fixture, never a real trade'
MIN_CANDLES = 20
def analyze(candles, parameters):
    import os
    return 'CALL' if os.getenv('BINA_TEST_SECRET') is None else 'PUT'
'''
        with tempfile.TemporaryDirectory() as d:
            socket=str(Path(d)/'runner.sock')
            try:server_instance=Server(socket,Handler)
            except PermissionError:self.skipTest('Este ambiente bloqueia sockets Unix; a integração é executada no CI Linux.')
            with server_instance as server:
                thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
                try:
                    with patch.object(main,'DATA',Path(d)/'data'),patch.dict(os.environ,{'STRATEGY_RUNNER_SOCKET':socket,'BINA_TEST_SECRET':'must-not-inherit','ADMIN_USER':'admin','ADMIN_PASSWORD':'python-integration-test-123','COOKIE_SECURE':'false'}),patch('app.main.Engine.run',new=AsyncMock()):
                        strategy=PythonStrategy.parse(code.encode());strategy.check_ready()
                        from test_robot import candles
                        from app.core import Settings
                        self.assertEqual(strategy.signal(candles(30),Settings()),'CALL')
                        with TestClient(main.app) as c:
                            h={'X-Robot-Request':'1'};c.post('/api/auth/login',headers=h,json={'username':'admin','password':'python-integration-test-123'})
                            response=c.post('/api/strategies',headers=h,files={'file':('example.py',code,'text/x-python')})
                            self.assertEqual(response.status_code,201,response.text);item=response.json();self.assertEqual(item['format'],'python')
                            self.assertEqual(c.get('/api/strategies/template?format=python').status_code,200)
                            self.assertEqual(c.get('/api/strategies/guide?format=python').status_code,200)
                            self.assertEqual(c.get('/api/strategies/'+item['id']+'/source').headers['content-type'].split(';')[0],'text/x-python')
                            self.assertEqual(c.put('/api/operations?mode=demo',headers=h,json={'assets':[{'symbol':'frxEURUSD','strategy_id':item['id']}]}).status_code,200)
                            csv='epoch,open,high,low,close\n'+'\n'.join(f'{1700000040+i*60},1,1.1,.9,1' for i in range(400))
                            result=c.post('/api/backtest',headers=h,files={'file':('history.csv',csv)},data={'symbol':'frxEURUSD','payout':'.8'})
                            self.assertEqual(result.status_code,200,result.text);self.assertEqual(result.json()['trades'],24);self.assertEqual(result.json()['strategy_info']['format'],'python')
                            self.assertFalse(main.app.state.engine.evaluating)
                finally:server.shutdown();thread.join(timeout=3)
