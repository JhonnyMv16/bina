"""Database users, scrypt passwords, hashed expiring sessions and login throttling."""
import hashlib
import hmac
import os
import secrets
import time
from pydantic import BaseModel,ConfigDict,Field

COOKIE='bina_session'


class LoginInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    username:str=Field(min_length=1,max_length=80)
    password:str=Field(min_length=1,max_length=256)


class PasswordInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    current_password:str=Field(min_length=1,max_length=256)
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
        if not row or not valid:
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
        row=self.db.execute('SELECT users.id,users.username FROM sessions JOIN users ON users.id=sessions.user_id WHERE token_hash=? AND expires>?',(self.digest(token),time.time())).fetchone()
        return dict(row) if row else None

    def logout(self,token):
        self.db.execute('DELETE FROM sessions WHERE token_hash=?',(self.digest(token or ''),));self.db.commit()

    def password(self,user_id,current,new):
        row=self.db.execute('SELECT password_hash FROM users WHERE id=?',(user_id,)).fetchone()
        if not row or not verify_password(current,row['password_hash']): raise ValueError('Senha atual inválida.')
        self.db.execute('UPDATE users SET password_hash=? WHERE id=?',(hash_password(new),user_id))
        self.db.execute('DELETE FROM sessions WHERE user_id=?',(user_id,));self.db.commit()
