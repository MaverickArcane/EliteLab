import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request

root = Path.cwd()
with tempfile.TemporaryDirectory(prefix='elitelab-journal-smoke-') as tmp:
    folder=Path(tmp)
    journals=folder/'journals'
    journals.mkdir()
    old=journals/'Journal.1.log'
    initial=b'{"event":"LoadGame","Commander":"FixturePilot","Credits":10000}\nnull\n{"event":"SmokeInitial"}\n'
    old.write_bytes(initial)
    status=journals/'Status.json'
    status.write_text('{"Balance":10000,"Flags":1}')
    env=dict(os.environ,ELITELAB_OFFLINE='1',ELITELAB_JOURNAL_DIR=str(journals),ELITELAB_SETTINGS=str(folder/'settings.json'),ELITELAB_DATA_DIR=str(folder/'data'),ELITELAB_INSTANCE_DIR=str(folder/'instance'),ELITELAB_AUTH_TOKEN='',ELITELAB_BROWSER='',ELITELAB_POLL_SECONDS='0.1')
    server_log=folder/'server.txt'
    with server_log.open('w') as log:
        server=subprocess.Popen([sys.executable,'-u','-c',"from elitelab.core import Core; Core().start(host='127.0.0.1', port=0)"],cwd=root,env=env,stdout=log,stderr=subprocess.STDOUT)
        try:
            deadline=time.monotonic()+30
            match=None
            while time.monotonic()<deadline:
                match=re.search(r'listening on (http://127\.0\.0\.1:\d+)',server_log.read_text())
                if match:
                    break
                assert server.poll() is None, 'Isolated server exited during startup'
                time.sleep(.1)
            assert match, 'Isolated server did not start'
            base=match.group(1)
            def get(path):
                with urllib.request.urlopen(base+path,timeout=3) as response:
                    return json.load(response)
            def until(path,predicate):
                stop=time.monotonic()+10
                while time.monotonic()<stop:
                    value=get(path)
                    if predicate(value):
                        return value
                    time.sleep(.05)
                raise AssertionError('Expected API state did not arrive at '+path)
            health=until('/api/health',lambda h:h['ready'])
            state=until('/api/journal',lambda s:s['cmdr']=='FixturePilot')
            print('LOCAL API SMOKE: synthetic journals, isolated server, offline providers')
            print('PASS startup with malformed record: '+json.dumps({'ready':health['ready'],'cmdr':state['cmdr']}))
            old.unlink()
            status.write_text('{"Balance":12000,"Flags":1}')
            state=until('/api/journal',lambda s:s['credits']==12000)
            print('PASS snapshot updates while journal missing: '+json.dumps({'credits':state['credits']}))
            old.write_bytes(initial+b'{"event":"SmokeRecovered"}\n')
            until('/api/events?limit=200',lambda events:any(e['event']=='SmokeRecovered' for e in events))
            for index,event in ((2,'SmokeMiddle'),(3,'SmokeLatest')):
                path=journals/f'Journal.{index}.log'
                path.write_text(json.dumps({'event':event})+'\n')
            events=until('/api/events?limit=200',lambda events:all(any(e['event']==name for e in events) for name in ('SmokeMiddle','SmokeLatest')))
            counts={name:sum(e['event']==name for e in events) for name in ('SmokeInitial','SmokeRecovered','SmokeMiddle','SmokeLatest')}
            assert all(count==1 for count in counts.values()), counts
            print('PASS journal recovery and rotation, each event delivered once: '+json.dumps(counts,sort_keys=True))
            print('PASS all API smoke assertions')
        finally:
            server.send_signal(signal.SIGINT)
            try:
                server.wait(timeout=15)
            except subprocess.TimeoutExpired:
                server.terminate()
                server.wait(timeout=10)
