"""Carrier stock targets, separate from pricing and shared crew operations."""
import copy
import math
import threading
from datetime import datetime, timezone

from elitelab.core.gamedata import norm


def quantity(value):
    return value if type(value) is int and value >= 0 else None


class Loading:
    def __init__(self, core):
        self.core = core
        self.lock = threading.RLock()
        self.saved = core.read_data('loading.json', default={}) or {}

    def context(self):
        # Do not copy the full state (markets, materials and history) for each
        # journal update. This view only needs the small hauling context.
        j = {key:self.core.store.get('journal',key) for key in (
            'cmdr','carrier','cargo','cargo_capacity','ship_name','ship','system',
            'station','docked','last_event_time','game_running','feed')}
        trade = {key:self.core.store.get('trade',key) for key in (
            'carrier_id','inventory_scan','inventory','plan')}
        trade['inventory'] = trade['inventory'] or {}
        carrier = j.get('carrier') or {}
        cmdr, cid = j.get('cmdr'), trade.get('carrier_id')
        valid = bool(cmdr and cid and carrier.get('callsign') and trade.get('inventory_scan') != 'carrier changed')
        owner = f'{str(cmdr).casefold()}:{cid}:{carrier.get("callsign", "")}' if valid else None
        return j, trade, carrier, owner

    def view(self, _q=None):
        with self.lock:
            j, trade, carrier, owner = self.context()
            manifest = copy.deepcopy(self.saved.get(owner)) if owner else None
            cargo = j.get('cargo') or {}
            cargo_known = isinstance(cargo.get('items'), list) and bool(cargo.get('timestamp'))
            rows = []
            for key, target in (manifest or {}).get('targets', {}).items():
                item = trade.get('inventory', {}).get(key, {})
                stock = quantity(item.get('stock'))
                aboard = sum(i.get('count', 0) for i in cargo.get('items', [])
                             if i.get('key') == key and not i.get('mission_id') and not i.get('stolen')) if cargo_known else None
                mode = manifest['mode']
                remaining = None if stock is None else max(0, target-stock if mode == 'load' else stock-target)
                start = manifest.get('initial', {}).get(key)
                total = target if mode == 'load' else None if start is None else max(0, start-target)
                done = None if stock is None or total is None else min(total, stock) if mode == 'load' else max(0, min(total, start-stock))
                rows.append({'key':key, 'name':item.get('name') or key.replace('_',' ').title(),
                             'target':target, 'stock':stock, 'aboard':aboard, 'remaining':remaining,
                             'to_buy': None if remaining is None or aboard is None else max(0,remaining-aboard) if mode=='load' else None,
                             'progress': 1 if remaining == 0 else None if done is None else (0 if total == 0 else done/total),
                             'at':item.get('updated_at'), 'source':item.get('source')})
            known = bool(rows) and all(r['remaining'] is not None for r in rows)
            remaining = sum(r['remaining'] for r in rows) if known else None
            aboard = sum(r['aboard'] for r in rows) if rows and cargo_known else None
            committed = sum(min(r['aboard'], r['remaining']) for r in rows) if known and cargo_known and manifest['mode']=='load' else 0
            cap = quantity(j.get('cargo_capacity'))
            runs = math.ceil(max(0, remaining-committed)/cap) if remaining is not None and cap else None
            return {'owner':owner, 'ready':bool(owner), 'manifest':manifest, 'rows':rows,
                    'remaining':remaining, 'aboard':aboard, 'committed':committed, 'runs_to_collect':runs,
                    'target_reached':known and remaining==0,
                    'carrier':{'name':carrier.get('name'), 'callsign':carrier.get('callsign'), 'system':carrier.get('system')},
                    'ship':{'name':str(j.get('ship_name') or '').strip() or j.get('ship'), 'capacity':cap, 'cargo':quantity(cargo.get('count')),
                            'system':j.get('system'), 'station':j.get('station'), 'docked':j.get('docked'), 'cargo_at':cargo.get('timestamp')},
                    'cmdr':j.get('cmdr'), 'journal_at':j.get('last_event_time'), 'game_running':j.get('game_running'),
                    'source':(trade.get('plan') or {}).get('source', ''),
                    'feed':[{k:e.get(k) for k in ('ts','event','text')} for e in (j.get('feed') or [])[:4]],
                    'friends':self.friends(manifest,trade)}

    def friends(self, manifest, trade):
        party = self.core.store.get('party') or {}
        active = party.get('mode') in ('leader','member')
        targets = (manifest or {}).get('targets',{})
        phase = 'loading' if (manifest or {}).get('mode')=='load' else 'unloading'
        plan = trade.get('plan') or {}
        operation = self.core.store.get('trade','operation') or {}
        matching_job = (manifest and plan.get('commodity') in targets
                        and plan.get('carrier_market_id')==trade.get('carrier_id')
                        and plan.get('mode')==manifest.get('mode')
                        and operation.get('stage') in (phase,'complete'))
        rows = []
        for member in (party.get('members') or [])[:128] if active else []:
            if member.get('id')==party.get('local_id'):
                continue
            seen = member.get('last_seen')
            try:
                age=(datetime.now(timezone.utc)-datetime.fromisoformat(seen.replace('Z','+00:00'))).total_seconds()
            except (ValueError,TypeError,AttributeError):
                age=None
            stale = bool(party.get('stale') or member.get('stale') or age is None or age>30 or age< -30)
            goods = [{ 'key':i.get('key'),'name':i.get('name') or i.get('key'), 'count':quantity(i.get('count')) }
                     for i in member.get('cargo',[]) if i.get('key') in targets]
            report = operation.get('reports',{}).get(member.get('id'),{}) if matching_job else {}
            credited = quantity(report.get(phase))
            rows.append({'id':member.get('id'),'cmdr':member.get('cmdr'),'ship':member.get('ship'),
                         'capacity':quantity(member.get('capacity')),'cargo_count':quantity(member.get('cargo_count')),
                         'goods':goods,'system':member.get('system'),'station':member.get('station'),
                         'activity':member.get('activity'),'docked':member.get('docked') if not stale else None,
                         'stale':stale,'last_seen':seen,'cargo_at':member.get('cargo_at'),
                         'credited':None if credited is None else {'commodity':plan['commodity'],'tonnes':credited,'phase':phase,'basis':'existing trade job'}})
        return {'mode':party.get('mode') or 'idle','active':active,'rows':rows}

    def save(self, q):
        with self.lock:
            _, trade, _, owner = self.context()
            if not owner or q.get('owner') != owner:
                raise ValueError('Commander or carrier changed. Refresh before saving this manifest.')
            previous = self.saved.get(owner, {})
            if type(q.get('revision')) is not int or q['revision'] != previous.get('revision',0):
                raise ValueError('This manifest changed in another view. Reopen the editor.')
            mode, targets = q.get('mode'), q.get('targets')
            if mode not in ('load','unload') or not isinstance(targets,dict) or not 1 <= len(targets) <= 16:
                raise ValueError('Choose load or unload and between 1 and 16 commodity targets.')
            clean = {}
            for name, target in targets.items():
                if not isinstance(name,str) or not name.strip() or len(name)>80 or quantity(target) is None or target>25000:
                    raise ValueError('Each commodity needs a whole-tonne target between 0 and 25,000.')
                key = norm(name)
                if not key or key in clean:
                    raise ValueError('Each commodity must appear only once.')
                clean[key] = target
            if sum(clean.values())>25000:
                raise ValueError('Total stock targets cannot exceed 25,000 tonnes. Allow for other cargo and services in game.')
            initial = {key:quantity(trade.get('inventory',{}).get(key,{}).get('stock')) for key in clean}
            if previous.get('mode') == mode:
                initial.update({k:v for k,v in previous.get('initial',{}).items() if k in clean})
            manifest = {'mode':mode,'targets':clean,'initial':initial,'revision':previous.get('revision',0)+1,
                        'updated_at':datetime.now(timezone.utc).isoformat()}
            candidate = {**self.saved, owner:manifest}
            self.core.write_data(candidate,'loading.json')
            self.saved = candidate
            self.publish()
            return self.view()

    def publish(self, *_):
        self.core.store.update('loading',self.view())


def setup(core, module):
    board = Loading(core)
    for key in ('carrier_id','inventory_scan','inventory','plan'):
        core.bus.on('state.trade.'+key,board.publish)
    for key in ('cmdr','carrier','cargo','cargo_capacity','ship_name','ship','system',
                'station','docked','last_event_time','game_running','feed'):
        core.bus.on('state.journal.'+key,board.publish)
    for key in ('mode','members','stale','local_id'):
        core.bus.on('state.party.'+key,board.publish)
    core.bus.on('state.trade.operation',board.publish)
    board.publish()
    core.http.route('/api/carrier-loading',board.view,tool='get_carrier_loading',module=module.name,
                    description='Multi-commodity load/unload stock targets, recorded carrier stock, separate ship cargo and remaining work. Unknown stock stays null; unloading means removal from carrier, not sale.')
    core.http.route('/api/carrier-loading',board.save,method='POST',tool='save_carrier_loading',module=module.name,
                    description='Save a commander/carrier-scoped loading manifest. Targets are desired tonnes remaining on carrier for both modes. Does not change stock, crew operations or in-game orders. Get current owner/revision first.',
                    params={'owner':{'type':'string','required':True},'revision':{'type':'integer','required':True},
                            'mode':{'type':'string','enum':['load','unload'],'required':True},
                            'targets':{'type':'object','required':True,'description':'Commodity name to desired final carrier stock, e.g. gold:20000, palladium:5000. Unload to zero to empty a commodity.'}})
