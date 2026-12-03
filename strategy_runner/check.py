"""CI container smoke check. Must be run with network none, no data mounts and non-root."""
import os
from pathlib import Path
import socket
from server import execute
assert os.getuid()!=0
assert not Path('/app/data').exists()
assert not os.getenv('ADMIN_PASSWORD')
try:
    socket.create_connection(('1.1.1.1',80),timeout=.2)
except OSError:pass
else:raise AssertionError('Network must be disabled')
payload=dict(code="def analyze(candles,parameters):\n return 'CALL'\n",candles=[dict(epoch=0,open=1,high=1,low=1,close=1)],parameters={})
assert execute(payload)=={'direction':'CALL'}
payload['code']="def analyze(candles,parameters):\n while True: pass\n"
try:execute(payload)
except ValueError:pass
else:raise AssertionError('CPU limit not enforced')
print('Isolated strategy container: known script executed, network disabled, CPU limit enforced, no data mount.')
