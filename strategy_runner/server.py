"""Unix socket service. No broker client, credentials, database or host Docker socket."""
import http.server
import json
import os
from pathlib import Path
import signal
import socketserver
import subprocess
import sys
import tempfile

SOCKET='/run/bina-strategies/runner.sock'
MAX_REQUEST=2_000_000

def execute(payload):
    if not isinstance(payload,dict) or set(payload)!={'code','candles','parameters'}:raise ValueError('Invalid request')
    if not isinstance(payload['code'],str) or len(payload['code'].encode())>48000:raise ValueError('Invalid code')
    if not isinstance(payload['candles'],list) or not 1<=len(payload['candles'])<=2000 or not isinstance(payload['parameters'],dict):raise ValueError('Invalid data')
    with tempfile.TemporaryDirectory() as cwd,tempfile.TemporaryFile() as output,tempfile.TemporaryFile() as errors:
        process=subprocess.Popen([sys.executable,'-I','-B',str(Path(__file__).with_name('worker.py'))],stdin=subprocess.PIPE,stdout=output,stderr=errors,cwd=cwd,env={'PATH':'/usr/local/bin:/usr/bin','PYTHONHASHSEED':'0'},start_new_session=True)
        try:
            process.communicate(json.dumps(payload,allow_nan=False).encode(),timeout=2)
            if process.returncode!=0:raise ValueError('Strategy failed or exceeded limits')
            output.seek(0);result=json.loads(output.read(8192))
            if set(result)!={'direction'} or result['direction'] not in ('CALL','PUT',None):raise ValueError('Invalid result')
            return result
        except (subprocess.TimeoutExpired,OSError,json.JSONDecodeError):raise ValueError('Strategy failed or exceeded limits') from None
        finally:
            try:os.killpg(process.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            process.wait()

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send(self,status,payload):
        body=json.dumps(payload).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    def do_GET(self):
        self.send(200,{'service':'bina-strategy-runner','data_protocol':2,'max_candles':2000,'max_request':MAX_REQUEST}) if self.path=='/health' else self.send(404,{'error':'not_found'})
    def do_POST(self):
        try:
            if self.path!='/signal':raise ValueError('Invalid path')
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=MAX_REQUEST:raise ValueError('Invalid length')
            self.connection.settimeout(4)
            payload=json.loads(self.rfile.read(length));self.send(200,execute(payload))
        except Exception:self.send(400,{'error':'strategy_failed'})

class Server(socketserver.UnixStreamServer):allow_reuse_address=True

def main():
    path=Path(SOCKET);path.parent.mkdir(parents=True,exist_ok=True);path.unlink(missing_ok=True)
    with Server(SOCKET,Handler) as server:
        os.chmod(SOCKET,0o600);server.serve_forever()
if __name__=='__main__':main()
