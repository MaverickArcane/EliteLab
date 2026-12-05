"""Synthetic colony journals and HTTP controls for browser checks."""
from pathlib import Path
import sys, tempfile, json, logging
from types import SimpleNamespace
from http.server import ThreadingHTTPServer
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from elitelab.core import config
from elitelab.core.bus import EventBus
from elitelab.core.store import Store
from elitelab.core.http import Router, make_handler
from modules.colonies.module import Colonies
from test_colonies import events
ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as folder:
    bus=EventBus()
    core=SimpleNamespace(bus=bus,store=Store(bus),http=Router(),log=logging.getLogger('colonies-test'),
        read_data=lambda *a,**kw:kw.get('default'),write_data=lambda data,name:(Path(folder)/name).write_text(json.dumps(data)))
    core.store.update('journal',{'cmdr':'Test Builder','cargo':{'timestamp':'2026-11-01T10:00:05Z','items':[{'key':'steel','count':400}]}})
    board=Colonies(core)
    for e in events():board.on_event('',e)
    e=events()[3];e.update(MarketID=456,ConstructionComplete=True,ResourcesRequired=[],timestamp='2026-11-01T11:00:00Z');board.on_event('',e)
    def update(q):
        if 'journal' in q:core.store.update('journal',q['journal'])
        for e in q.get('events',[]):board.on_event('',e)
        return board.view()
    core.http.route('/api/colonies',board.view)
    core.http.route('/test/state',update,method='POST')
    core.http.mount('/modules/colonies',str(ROOT/'modules/colonies/web'))
    core.http.mount('/test-files',str(ROOT/'tests'))
    config.WEB_DIR=str(ROOT/'web');config.AUTH_TOKEN='';config.HOST='127.0.0.1'
    server=ThreadingHTTPServer(('127.0.0.1',0),make_handler(core));print(server.server_port,flush=True)
    try:server.serve_forever()
    finally:server.server_close()
