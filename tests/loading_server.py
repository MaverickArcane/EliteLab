"""Isolated, synthetic loading-desk browser server."""
from pathlib import Path
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.preview_loading import build_core,serve
from modules.loading.module import Loading
from test_loading import fixture

with tempfile.TemporaryDirectory() as directory:
    core=build_core(directory)
    for ns,data in fixture().items():core.store.update(ns,data)
    board=Loading(core)
    board.save({'owner':board.view()['owner'],'revision':0,'mode':'load','targets':{'gold':20000,'palladium':5000}})
    def update(q):
        for ns in ('journal','trade','party'):
            if ns in q:core.store.update(ns,q[ns])
        return board.view()
    core.http.route('/test/state',update,method='POST')
    core.http.mount('/test-shell',str(Path(__file__).resolve().parents[1]/'web'))
    core.http.mount('/test-files',str(Path(__file__).resolve().parent))
    serve(core,board,lambda:None,0)
