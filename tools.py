"""Local administration. Stop the service before password recovery or order reconciliation."""
import argparse
import asyncio
import fcntl
import getpass
import os
import shutil
import sqlite3
import tempfile
import time
import zipfile
from pathlib import Path
import httpx
from app.broker import Deriv,BrokerError,REST
from app.core import Journal
from app.auth import hash_password
from app.integrations import Vault


def account_credentials(journal,mode,account_id=''):
    if not account_id:return journal.integration('account_'+mode,{})
    matches=[c for c in journal.integration('trading_accounts',{}).values() if c.get('mode')==mode and c.get('account_id')==account_id]
    if len(matches)!=1:raise ValueError('Conta não vinculada neste tipo. Confira o ID e --mode em Multicontas.')
    return matches[0]


async def main():
    parser=argparse.ArgumentParser(description='Administração local do BINA.')
    parser.add_argument('--mode',choices=['demo','real'],default='demo')
    parser.add_argument('--account-id',default='',help='ID exato da conta em Multicontas; não muda o tipo informado em --mode.')
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('accounts',help='Consulta metadados das contas; nunca imprime tokens.')
    rec=sub.add_parser('reconcile');rec.add_argument('order',type=int);rec.add_argument('contract',type=int)
    rec.add_argument('--confirm-statement-reviewed',action='store_true',required=True)
    none=sub.add_parser('no-purchase');none.add_argument('order',type=int)
    none.add_argument('--confirm-no-purchase-after-statement-review',action='store_true',required=True)
    reset=sub.add_parser('reset-password');reset.add_argument('username',default='admin',nargs='?')
    backup=sub.add_parser('backup');backup.add_argument('output')
    args=parser.parse_args();data_dir=Path(os.getenv('DATA_DIR','data'));data_dir.mkdir(parents=True,exist_ok=True)
    if args.command=='backup':
        if not (data_dir/'robot.sqlite3').is_file() or not (data_dir/'app.key').is_file():
            raise SystemExit('Banco ou chave ausente. Inicie o sistema e confira a pasta de dados antes do backup.')
        out=Path(args.output)
        if out.exists():raise SystemExit('O destino já existe; não será sobrescrito.')
        with tempfile.TemporaryDirectory() as tmp:
            original=sqlite3.connect(data_dir/'robot.sqlite3');copy=sqlite3.connect(Path(tmp)/'robot.sqlite3')
            original.backup(copy);copy.close();original.close()
            with zipfile.ZipFile(out,'x',zipfile.ZIP_DEFLATED) as z:
                z.write(Path(tmp)/'robot.sqlite3','robot.sqlite3')
                if (data_dir/'app.key').exists():z.write(data_dir/'app.key','app.key')
        os.chmod(out,0o600);print('Backup consistente criado. Guarde-o em local privado: inclui banco e chave de criptografia.')
        return
    if args.command=='reset-password':
        with (data_dir/'instance.lock').open('a') as lock:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise SystemExit('Pare o serviço primeiro.') from None
            db=sqlite3.connect(data_dir/'robot.sqlite3')
            row=db.execute('SELECT id FROM users WHERE username=?',(args.username,)).fetchone()
            if not row:raise SystemExit('Usuário inexistente. Inicie a aplicação uma vez para criar o administrador inicial.')
            password=getpass.getpass('Nova senha (mínimo 16 caracteres): ')
            if len(password)<16 or len(password)>256 or password!=getpass.getpass('Repita a senha: '):raise SystemExit('Senha inválida ou confirmação diferente.')
            db.execute('UPDATE users SET password_hash=? WHERE id=?',(hash_password(password),row[0]))
            db.execute('DELETE FROM sessions WHERE user_id=?',(row[0],));db.commit();db.close()
            print('Senha alterada e sessões anteriores invalidadas.')
        return
    j=Journal(str(data_dir/'robot.sqlite3'));vault=Vault(data_dir)
    try:c=account_credentials(j,args.mode,args.account_id)
    except ValueError as exc:raise SystemExit(str(exc)) from None
    b=Deriv(c.get('app_id',''),vault.decrypt(c['token_encrypted']) if c.get('token_encrypted') else '',c.get('account_id',''),args.mode,
            auth_type=c.get('auth_type','pat'),expires_at=c.get('expires_at'))
    if not b.app_id or not b.token:raise SystemExit('Cadastre App ID, ID da conta e token em Contas e segurança no dashboard.')
    if args.command=='accounts':
        b.check_authorization()
        async with httpx.AsyncClient(timeout=15,follow_redirects=False) as client:
            headers={'Authorization':'Bearer '+b.token}
            if b.auth_type=='pat':headers['Deriv-App-ID']=b.app_id
            r=await client.get(REST+'/trading/v1/options/accounts',headers=headers)
            if r.status_code!=200:raise SystemExit(f'Consulta recusada: HTTP {r.status_code}.')
            data=r.json().get('data',[]);rows=data if isinstance(data,list) else data.get('accounts',[])
            for row in rows:print({k:row[k] for k in ['account_id','id','account_type','currency','is_virtual'] if k in row})
        j.db.close();return
    with (data_dir/'instance.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise SystemExit('Pare o serviço antes de conferir o diário.') from None
        row=j.db.execute('SELECT * FROM orders WHERE id=?',(args.order,)).fetchone()
        if not row or row['status'] not in ('pending','uncertain') or row['account']!=b.account or row['mode']!=args.mode:
            raise SystemExit('Ordem inexistente, já resolvida ou de outra conta/tipo.')
        await b.open()
        try:
            if args.command=='no-purchase':
                j.update(args.order,status='rejected');j.log(f'Ordem {args.order}: operador declarou ausência de compra após conferir o extrato.')
            else:
                contract=await b.contract(args.contract)
                matches=(contract.get('underlying_symbol')==row['symbol'] and contract.get('contract_type')==row['direction'] and abs(float(contract['buy_price'])-row['stake'])<.011 and abs(float(contract['date_start'])-row['created'])<=120)
                if not matches:raise SystemExit('Contrato não corresponde à ordem; bloqueio mantido.')
                if contract.get('is_sold') in (1,True,'1'):
                    j.update(args.order,status='settled',contract_id=str(args.contract),profit=float(contract['profit']),settled=time.time())
                else:j.update(args.order,status='open',contract_id=str(args.contract))
                j.log(f'Ordem {args.order} vinculada ao contrato {args.contract} após conferência manual.')
            print('Conferência registrada. O robô continuará parado ao reiniciar.')
        finally:await b.close();j.db.close()


if __name__=='__main__':
    try:asyncio.run(main())
    except BrokerError as exc:raise SystemExit(str(exc)) from None
    except Exception:raise SystemExit('Falha na administração. Nenhuma compra foi reenviada.') from None
