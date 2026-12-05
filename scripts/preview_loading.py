"""Local loading-desk preview using read-only state from an already running EliteLab.

Only the preview's own manifest file is written. No installed app files,
journals, stock counts, existing operations or launch settings are changed.
"""
import argparse
import json
import logging
from pathlib import Path
import sys
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from elitelab.core import config
from elitelab.core.bus import EventBus
from elitelab.core.store import Store
from elitelab.core.http import Router, make_handler
from modules.loading.module import Loading


def build_core(data_dir):
    folder=Path(data_dir);folder.mkdir(parents=True,exist_ok=True)
    def read(name,default=None):
        p=folder/name
        return json.loads(p.read_text(encoding='utf-8')) if p.exists() else default
    def write(value,name):
        p=folder/name;tmp=p.with_suffix('.tmp')
        tmp.write_text(json.dumps(value,indent=2),encoding='utf-8');tmp.replace(p)
    bus=EventBus()
    return SimpleNamespace(bus=bus,store=Store(bus),http=Router(),read_data=read,write_data=write,log=logging.getLogger('loading-preview'))


def serve(core, board, refresh, port):
    config.WEB_DIR=str(ROOT/'modules'/'loading'/'web')
    config.HOST='127.0.0.1';config.AUTH_TOKEN=''
    lock=threading.RLock()
    def get(q):
        with lock:
            refresh()
            state=board.view(q)
            state['dashboard_url']=getattr(core,'dashboard_url','/')
            return state
    def save(q):
        with lock:refresh();return board.save(q)
    core.http.route('/api/carrier-loading',get,tool='get_carrier_loading')
    core.http.route('/api/carrier-loading',save,tool='save_carrier_loading',method='POST')
    core.http.mount('/modules/loading',str(ROOT/'modules'/'loading'/'web'))
    server=ThreadingHTTPServer(('127.0.0.1',port),make_handler(core))
    print(server.server_port,flush=True)
    try:server.serve_forever()
    finally:server.server_close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',default='http://127.0.0.1:8766')
    parser.add_argument('--port',type=int,default=8772)
    parser.add_argument('--data-dir',required=True)
    parser.add_argument('--targets',help='Initial targets JSON; only used if this owner has no manifest.')
    args=parser.parse_args()
    if not args.source.startswith(('http://127.0.0.1:','http://localhost:')):parser.error('Preview source must be a local EliteLab.')
    core=build_core(args.data_dir)
    core.dashboard_url=args.source
    def refresh():
        try:
            with urllib.request.urlopen(args.source.rstrip('/')+'/api/state',timeout=5) as r:state=json.load(r)
        except Exception as e:raise ValueError('The main EliteLab is unavailable. Retained values are not live.') from e
        for ns in ('journal','trade','party'):
            core.store.delete_ns(ns)
            core.store.update(ns,state.get(ns,{}))
    refresh();board=Loading(core)
    state=board.view()
    if args.targets and not state['manifest']:
        board.save({'owner':state['owner'],'revision':0,'mode':'load','targets':json.loads(args.targets)})
    serve(core,board,refresh,args.port)


if __name__=='__main__':main()
