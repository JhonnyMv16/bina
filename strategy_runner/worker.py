"""Runs inside the credential-free, network-disabled strategy container, one fresh process/call."""
import json
import sys
import resource

def apply_limits():
    resource.setrlimit(resource.RLIMIT_CPU,(1,1))
    resource.setrlimit(resource.RLIMIT_AS,(128*1024*1024,128*1024*1024))
    resource.setrlimit(resource.RLIMIT_FSIZE,(65536,65536))
    resource.setrlimit(resource.RLIMIT_NOFILE,(32,32))
    resource.setrlimit(resource.RLIMIT_NPROC,(12,12))
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))


def main():
    apply_limits()
    payload=json.load(sys.stdin)
    namespace={'__name__':'bina_strategy'}
    exec(compile(payload['code'],'<strategy>','exec'),namespace)
    result=namespace['analyze'](payload['candles'],payload['parameters'])
    if result not in ('CALL','PUT',None):raise ValueError('Invalid strategy result')
    sys.stdout.write(json.dumps({'direction':result}))
if __name__=='__main__':
    try:main()
    except BaseException:sys.stdout.write(json.dumps({'error':'strategy_failed'}));sys.exit(1)
