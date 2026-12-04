"""Add versioned Python files to the library once; never assign or start assets."""
from pathlib import Path
from .python_strategy import PythonStrategy

PACKAGES=('crt_m1.py','crt_m1_sma20.py')

def register_packaged(store):
    journal=store.journal
    for filename in PACKAGES:
        marker='packaged_strategy:'+filename+':1.0.0'
        if journal.integration(marker):continue
        try:
            raw=(Path(__file__).parent/'strategy_examples'/filename).read_bytes()
            definition=PythonStrategy.parse(raw)
            found=store.db.execute('SELECT id FROM strategies WHERE sha256=?',(definition.sha,)).fetchone()
            identifier=found['id'] if found else store.add(raw,'python')['id']
            journal.save_integration(marker,{'id':identifier,'sha256':definition.sha})
            journal.log('Biblioteca: '+definition.source['name']+' v'+definition.source['version']+' disponível. Nenhuma operação alterada ou iniciada.')
        except (ValueError,OSError):
            journal.log('Biblioteca: não foi possível cadastrar '+filename+'. Confira limite de scripts ou conflito de nome/versão; cadastros existentes preservados.')
