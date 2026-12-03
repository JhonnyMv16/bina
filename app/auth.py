"""Database users, scrypt passwords, hashed expiring sessions and login throttling."""
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field

COOKIE='bina_session'


class UserNotFound(LookupError):
    pass


class LoginInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    username:str=Field(min_length=1,max_length=80)
    password:str=Field(min_length=1,max_length=256)


class PasswordInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    current_password:str=Field(min_length=1,max_length=256)
    new_password:str=Field(min_length=16,max_length=256)


class CreateUserInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    username:str=Field(min_length=3,max_length=80,pattern=r'^[A-Za-z0-9_.-]+$')
    password:str=Field(min_length=16,max_length=256)
    role:Literal['admin','operator']='operator'


class UpdateUserInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    role:Literal['admin','operator']
    active:bool


class ResetUserPasswordInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    new_password:str=Field(min_length=16,max_length=256)


def hash_password(password):
    salt=secrets.token_bytes(16)
    digest=hashlib.scrypt(password.encode(),salt=salt,n=131072,r=8,p=1,maxmem=256*1024*1024)
    return 'scrypt$'+salt.hex()+'$'+digest.hex()


def verify_password(password,encoded):
    try:
        algorithm,salt,expected=encoded.split('$')
        if algorithm!='scrypt': return False
        digest=hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=131072,r=8,p=1,maxmem=256*1024*1024)
        return hmac.compare_digest(digest.hex(),expected)
    except Exception: return False


class Auth:
    def __init__(self,journal):
        self.db=journal.db
        self.db.executescript('''CREATE TABLE IF NOT EXISTS users(
          id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL, created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions(
          token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS login_attempts(ip TEXT NOT NULL, created REAL NOT NULL);
        ''')
        columns={r['name'] for r in self.db.execute('PRAGMA table_info(users)')}
        if 'role' not in columns:
            self.db.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'admin'")
        if 'active' not in columns:
            self.db.execute('ALTER TABLE users ADD COLUMN active INTEGER NOT NULL DEFAULT 1')
        self.dummy=hash_password(secrets.token_urlsafe(24))
        if not self.db.execute('SELECT 1 FROM users LIMIT 1').fetchone():
            password=os.getenv('ADMIN_PASSWORD','')
            username=os.getenv('ADMIN_USER','admin')
            if len(password)>=16 and 1<=len(username)<=80:
                self.db.execute('INSERT INTO users(username,password_hash,created) VALUES(?,?,?)',(username,hash_password(password),time.time()))
        self.db.commit()

    def login(self,username,password,ip):
        now=time.time()
        self.db.execute('DELETE FROM login_attempts WHERE created<?',(now-900,))
        self.db.execute('DELETE FROM sessions WHERE expires<?',(now,))
        count=self.db.execute('SELECT COUNT(*) FROM login_attempts WHERE ip=?',(ip,)).fetchone()[0]
        if count>=5:
            self.db.commit()
            raise ValueError('Muitas tentativas. Aguarde 15 minutos antes de tentar novamente.')
        row=self.db.execute('SELECT * FROM users WHERE username=?',(username,)).fetchone()
        valid=verify_password(password,row['password_hash'] if row else self.dummy)
        if not row or not valid or not row['active']:
            self.db.execute('INSERT INTO login_attempts VALUES(?,?)',(ip,now));self.db.commit()
            raise ValueError('Usuário ou senha inválidos.')
        self.db.execute('DELETE FROM login_attempts WHERE ip=?',(ip,))
        token=secrets.token_urlsafe(32)
        self.db.execute('INSERT INTO sessions VALUES(?,?,?)',(self.digest(token),row['id'],now+12*3600))
        self.db.commit()
        return token

    @staticmethod
    def digest(token): return hashlib.sha256(token.encode()).hexdigest()

    def user(self,token):
        if not token or len(token)>200:return None
        row=self.db.execute('SELECT users.id,users.username,users.role FROM sessions JOIN users ON users.id=sessions.user_id WHERE token_hash=? AND expires>? AND users.active=1',(self.digest(token),time.time())).fetchone()
        return dict(row) if row else None

    def logout(self,token):
        self.db.execute('DELETE FROM sessions WHERE token_hash=?',(self.digest(token or ''),));self.db.commit()

    def password(self,user_id,current,new):
        row=self.db.execute('SELECT password_hash FROM users WHERE id=?',(user_id,)).fetchone()
        if not row or not verify_password(current,row['password_hash']): raise ValueError('Senha atual inválida.')
        self.validate_password(new)
        self.db.execute('UPDATE users SET password_hash=? WHERE id=?',(hash_password(new),user_id))
        self.db.execute('DELETE FROM sessions WHERE user_id=?',(user_id,));self.db.commit()

    @staticmethod
    def validate_password(password):
        if not 16<=len(password)<=256:
            raise ValueError('A senha deve ter entre 16 e 256 caracteres.')

    def users(self):
        return [dict(row) for row in self.db.execute('SELECT id,username,role,active,created FROM users ORDER BY username COLLATE NOCASE,id')]

    def create_user(self,username,password,role='operator'):
        if not re.fullmatch(r'[A-Za-z0-9_.-]{3,80}',username):
            raise ValueError('Use de 3 a 80 letras sem acento, números, ponto, hífen ou sublinhado no usuário.')
        if role not in ('admin','operator'):
            raise ValueError('Perfil de acesso inválido.')
        self.validate_password(password)
        if self.db.execute('SELECT 1 FROM users WHERE username=? COLLATE NOCASE',(username,)).fetchone():
            raise ValueError('Esse nome de usuário já está cadastrado.')
        encoded=hash_password(password)
        try:
            cur=self.db.execute('INSERT INTO users(username,password_hash,created,role,active) VALUES(?,?,?,?,1)',(username,encoded,time.time(),role))
            self.db.commit()
        except sqlite3.IntegrityError:
            self.db.rollback()
            raise ValueError('Esse nome de usuário já está cadastrado.') from None
        return self.public_user(cur.lastrowid)

    def public_user(self,user_id):
        row=self.db.execute('SELECT id,username,role,active,created FROM users WHERE id=?',(user_id,)).fetchone()
        if not row:raise UserNotFound('Usuário não encontrado.')
        return dict(row)

    def update_user(self,user_id,role,active,actor_id):
        row=self.public_user(user_id)
        if role not in ('admin','operator'):raise ValueError('Perfil de acesso inválido.')
        if user_id==actor_id and (not active or role!='admin'):
            raise ValueError('Você não pode desativar seu próprio acesso nem remover seu perfil de administrador.')
        if row['role']=='admin' and row['active'] and (not active or role!='admin'):
            count=self.db.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND active=1").fetchone()[0]
            if count<=1:raise ValueError('Mantenha pelo menos um administrador ativo.')
        if row['role']!=role or bool(row['active'])!=active:
            self.db.execute('UPDATE users SET role=?,active=? WHERE id=?',(role,int(active),user_id))
            self.db.execute('DELETE FROM sessions WHERE user_id=?',(user_id,))
            self.db.commit()
        return self.public_user(user_id)

    def reset_password(self,user_id,new):
        self.public_user(user_id)
        self.validate_password(new)
        self.db.execute('UPDATE users SET password_hash=? WHERE id=?',(hash_password(new),user_id))
        self.db.execute('DELETE FROM sessions WHERE user_id=?',(user_id,));self.db.commit()
