import http.client
import json
import socket
class Client(http.client.HTTPConnection):
    def connect(self):
        self.sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);self.sock.settimeout(2);self.sock.connect('/run/bina-strategies/runner.sock')
if __name__=='__main__':
    c=Client('runner');c.request('GET','/health');r=c.getresponse();assert r.status==200 and json.loads(r.read())['service']=='bina-strategy-runner'
