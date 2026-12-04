import os
from pathlib import Path
import uvicorn
os.umask(0o077)
socket=Path('/run/bina-browser/browser.sock')
socket.unlink(missing_ok=True)
uvicorn.run('browser_agent.server:app',uds=str(socket),workers=1,access_log=False,log_level='warning')
