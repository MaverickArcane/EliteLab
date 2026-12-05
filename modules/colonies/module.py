"""Construction requirements from depot snapshots and subsequent local receipts."""
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import threading

from elitelab.core.gamedata import norm
from elitelab.core.watcher import journal_files


def stamp(value):
    try:
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return dt.timestamp() if dt.tzinfo else 0
    except (AttributeError, TypeError, ValueError, OverflowError):
        return 0


def amount(value):
    return value if type(value) is int and value >= 0 else None


class Colonies:
    def __init__(self, core):
        self.core = core
        self.lock = threading.RLock()
        self.saved = core.read_data('colonies.json', default={}) or {}
        self.context = {}
        self.scanning = False
        self.scan_error = None
        self.worker = None
        sources = core.read_data('colonies-sources.json', default={}) or {}
        self.extra_dirs = list(dict.fromkeys(str(Path(p).expanduser().resolve())
                               for p in sources.get('directories', []) if isinstance(p,str) and p.strip()))
        self.tails = {}
        self.source_errors = []
        self.stop = threading.Event()
        if isinstance(getattr(core, 'shutdown_callbacks', None), list):
            core.shutdown_callbacks.append(self.stop.set)

    def observe(self, ev, context, persist=False):
        event = ev.get('event')
        if event == 'Fileheader':
            context.clear()
            return
        if event in ('Commander', 'LoadGame'):
            name = ev.get('Name') if event == 'Commander' else ev.get('Commander')
            if name:
                owner = ev.get('FID') or (context.get('owner') if name.casefold() == context.get('cmdr','').casefold() else None) or ('name:' + name.casefold())
                if context.get('owner') != owner:
                    context.clear()
                context.update(owner=owner, cmdr=name)
            return
        owner = context.get('owner')
        if not owner:
            return
        if event in ('Docked', 'Location'):
            context['location'] = ev
        mid, at = ev.get('MarketID'), ev.get('timestamp')
        if type(mid) is not int or mid <= 0 or not stamp(at):
            return
        if event not in ('Docked', 'Location', 'ColonisationConstructionDepot', 'ColonisationContribution'):
            return
        with self.lock:
            profile = self.saved.setdefault(owner, {'cmdr':context['cmdr'], 'projects':{}})
            profile['cmdr'] = context['cmdr']
            projects = profile['projects']
            key = str(mid)
            if event in ('Docked', 'Location') and key not in projects:
                return
            prev = projects.get(key, {'market_id':mid, 'snapshot_at':None, 'resources':[], 'receipts':{}})
            record = copy.deepcopy(prev)
            if event == 'ColonisationConstructionDepot':
                if stamp(at) <= stamp(record.get('snapshot_at')):
                    return
                resources = ev.get('ResourcesRequired')
                if not isinstance(resources, list) or len(resources) > 128:
                    return
                rows, seen = [], set()
                for item in resources:
                    name = norm(item.get('Name', ''))
                    required, provided = amount(item.get('RequiredAmount')), amount(item.get('ProvidedAmount'))
                    if not name or name in seen or required is None or provided is None:
                        return
                    seen.add(name)
                    rows.append({'key':name, 'name':item.get('Name_Localised') or name.replace('_',' ').title(),
                                 'required':required, 'confirmed':provided})
                record.update(snapshot_at=at, resources=rows, complete=ev.get('ConstructionComplete') is True,
                              failed=ev.get('ConstructionFailed') is True)
                record['receipts'] = {k:v for k,v in record['receipts'].items() if stamp(v['at']) > stamp(at)}
            elif event == 'ColonisationContribution':
                # Snapshots include earlier receipts. Equal-second receipts are ambiguous:
                # retain the authoritative snapshot instead of risking double counting.
                if stamp(at) <= stamp(record.get('snapshot_at')):
                    return
                goods = {}
                for item in ev.get('Contributions', []):
                    name, count = norm(item.get('Name','')), amount(item.get('Amount'))
                    if not name or count is None:
                        return
                    goods[name] = goods.get(name, 0) + count
                if not goods:
                    return
                receipt = {'at':at, 'goods':goods}
                digest = hashlib.sha256(json.dumps(receipt, sort_keys=True).encode()).hexdigest()
                if digest in record['receipts']:
                    return
                record['receipts'][digest] = receipt
            location = context.get('location', {})
            if location.get('MarketID') == mid and stamp(location.get('timestamp')) >= stamp(record.get('location_at')):
                name = location.get('StationName_Localised') or location.get('StationName') or ''
                record.update(name=re.sub(r'^\$[^;]+;\s*', '', name), system=location.get('StarSystem'),
                              location_at=location.get('timestamp'))
            if record == prev:
                return
            projects[key] = record
            if persist:
                self.save()
            return True

    def save(self):
        self.core.write_data(self.saved, 'colonies.json')

    def on_event(self, name, ev):
        with self.lock:
            self.observe(ev, self.context, persist=not ev.get('_replay'))
            if not ev.get('_replay'):
                self.publish()

    def scan_archive(self, paths=None):
        with self.lock:
            self.scanning = True
            self.scan_error = None
            self.publish()
        errors = 0
        try:
            for path in journal_files() if paths is None else paths:
                context = {}
                try:
                    with open(path, encoding='utf-8', errors='replace') as stream:
                        for line in stream:
                            if not line.endswith('\n'):
                                continue  # Sync/game may still be writing this line.
                            if not any(word in line for word in ('Commander', 'LoadGame', 'Fileheader', 'Colonisation', 'Docked', 'Location')):
                                continue
                            try:
                                self.observe(json.loads(line), context)
                            except (ValueError, TypeError, AttributeError):
                                continue
                except OSError:
                    errors += 1
            with self.lock:
                self.save()
        except Exception:
            errors += 1
            self.core.log.exception('Colony archive scan failed')
        finally:
            with self.lock:
                self.scanning = False
                self.scan_error = 'Some journal history could not be read or saved.' if errors else None
                self.publish()

    def on_replay_done(self, *_):
        with self.lock:
            if self.worker and self.worker.is_alive():
                return
            self.worker = threading.Thread(target=self.follow_sources, name='colonies-history', daemon=True)
            self.worker.start()
            self.publish()

    def poll_sources(self):
        """Tail explicitly configured secondary folders without changing live ship state."""
        changed, errors = False, []
        for folder in self.extra_dirs:
            directory = Path(folder)
            if not directory.is_dir():
                errors.append(folder)
                continue
            for path in sorted(directory.glob('Journal.*.log')):
                try:
                    stat = path.stat()
                    tail = self.tails.setdefault(str(path), {'offset':0, 'context':{}, 'mtime':None})
                    if stat.st_size < tail['offset'] or (stat.st_size == tail['offset'] and stat.st_mtime_ns != tail['mtime']):
                        tail.update(offset=0, context={})
                    if stat.st_size == tail['offset']:
                        continue
                    with path.open('rb') as stream:
                        stream.seek(tail['offset'])
                        data = stream.read(8*1024*1024)
                    end = data.rfind(b'\n')
                    if end < 0:
                        continue
                    for line in data[:end].split(b'\n'):
                        if not any(word in line for word in (b'Commander', b'LoadGame', b'Fileheader', b'Colonisation', b'Docked', b'Location')):
                            continue
                        try:
                            changed = bool(self.observe(json.loads(line), tail['context'])) or changed
                        except (ValueError, TypeError, AttributeError):
                            continue
                    tail.update(offset=tail['offset']+end+1, mtime=stat.st_mtime_ns)
                except OSError:
                    errors.append(str(path))
        with self.lock:
            self.source_errors = errors
            if changed:
                self.save()
            self.publish()

    def follow_sources(self):
        self.scan_archive()
        while not self.stop.is_set():
            try:
                self.poll_sources()
            except Exception:
                self.core.log.exception('Colony supplemental journal update failed')
            watcher = getattr(self.core, 'watcher', None)
            if not self.extra_dirs or not watcher or not watcher.is_alive() or self.stop.wait(2):
                return

    def view(self, q=None):
        q = q or {}
        with self.lock:
            cmdr = self.core.store.get('journal', 'cmdr')
            owner = self.context.get('owner') if cmdr == self.context.get('cmdr') else None
            current_owner = owner
            profiles = [{'owner':key, 'cmdr':profile['cmdr'], 'project_count':len(profile['projects'])}
                        for key,profile in self.saved.items() if profile['projects'] or key == current_owner]
            if current_owner and not any(p['owner'] == current_owner for p in profiles):
                profiles.append({'owner':current_owner, 'cmdr':cmdr, 'project_count':0})
            populated = [p for p in profiles if any(r.get('snapshot_at') for r in self.saved.get(p['owner'],{}).get('projects',{}).values())]
            # A sole recorded source is useful to an alternate hauling commander,
            # but remains explicitly named and never merges their project records.
            if q.get('observer'):
                owner = q['observer']
            elif current_owner and not any(r.get('snapshot_at') for r in self.saved.get(owner,{}).get('projects',{}).values()) and len(populated) == 1:
                owner = populated[0]['owner']
            if not current_owner:
                owner = None
            records = self.saved.get(owner, {}).get('projects', {})
            cargo = self.core.store.get('journal', 'cargo') or {}
            cargo_known = bool(cargo.get('timestamp')) and isinstance(cargo.get('items'), list)
            summaries, details = [], {}
            for key, catalog_record in records.items():
                live_record = self.saved.get(current_owner,{}).get('projects',{}).get(key,{})
                record = catalog_record
                snapshot_observer = self.saved.get(owner,{}).get('cmdr')
                if stamp(live_record.get('snapshot_at')) > stamp(record.get('snapshot_at')):
                    record = {**catalog_record, **live_record}
                    snapshot_observer = cmdr
                # Same depot, two explicit local sources: keep storage isolated,
                # reconcile receipts against the newest available depot snapshot.
                receipts = list(catalog_record.get('receipts',{}).values())
                if current_owner != owner:
                    receipts += list(live_record.get('receipts',{}).values())
                local = {}
                for receipt in receipts:
                    if stamp(receipt['at']) > stamp(record.get('snapshot_at')):
                        for good, count in receipt['goods'].items():
                            local[good] = local.get(good, 0) + count
                rows = []
                for resource in record['resources']:
                    good = resource['key']
                    delivered = min(resource['required'], resource['confirmed'] + local.get(good,0))
                    remaining = max(0, resource['required'] - delivered)
                    aboard = sum(i.get('count',0) for i in cargo.get('items',[]) if i.get('key') == good
                                 and not i.get('mission_id') and not i.get('stolen')) if cargo_known else None
                    rows.append({**resource, 'local':local.get(good,0), 'delivered':delivered, 'remaining':remaining,
                                 'aboard':aboard, 'to_collect':max(0,remaining-aboard) if aboard is not None else None})
                known = bool(rows) or record.get('complete')
                needed = sum(r['remaining'] for r in rows) if known else None
                total = sum(r['required'] for r in rows) if known else None
                status = ('failed' if record.get('failed') else 'complete' if record.get('complete') else
                          'awaiting_confirmation' if needed == 0 else 'active' if known else 'unknown')
                last_delivery = max((v['at'] for v in receipts if stamp(v['at']) > stamp(record.get('snapshot_at'))), key=stamp, default=None)
                summary = {'market_id':record['market_id'], 'name':record.get('name') or 'Depot '+key,
                           'system':record.get('system'), 'status':status, 'remaining':needed, 'required':total,
                           'snapshot_at':record.get('snapshot_at'), 'snapshot_observer':snapshot_observer, 'last_delivery_at':last_delivery}
                summaries.append(summary)
                details[key] = {**summary, 'rows':sorted(rows, key=lambda r:(r['remaining']==0, -r['remaining'], r['name'])),
                                'aboard_useful':sum(min(r['aboard'],r['remaining']) for r in rows) if known and cargo_known else None,
                                'to_collect':sum(r['to_collect'] for r in rows) if known and cargo_known else None,
                                'local_since_snapshot':sum(local.values())}
            summaries.sort(key=lambda r:(r['status'] in ('complete','failed'), -stamp(r['snapshot_at']), r['market_id']))
            requested = q.get('market_id')
            selected = details.get(str(requested)) if requested else details.get(str(summaries[0]['market_id'])) if summaries else None
            return {'owner':owner, 'cmdr':cmdr, 'current_owner':current_owner, 'profiles':profiles,
                    'observer_name':self.saved.get(owner,{}).get('cmdr'), 'projects':summaries[:500], 'selected':selected,
                    'scanning':self.scanning, 'error':self.scan_error or ('A supplemental journal source is unavailable.' if self.source_errors else None),
                    'supplemental_sources':len(self.extra_dirs),
                    'selection_missing':bool(requested and selected is None), 'cargo_at':cargo.get('timestamp')}

    def publish(self, *_):
        self.core.store.update('colonies', self.view())


def setup(core, module):
    tracker = Colonies(core)
    for event in ('Fileheader','Commander','LoadGame','Location','Docked','ColonisationConstructionDepot','ColonisationContribution'):
        core.bus.on('journal.'+event, tracker.on_event)
    core.bus.on('journal.replay.done', tracker.on_replay_done)
    core.bus.on('state.journal.cargo', tracker.publish)
    core.bus.on('state.journal.cmdr', tracker.publish)
    core.http.route('/api/colonies', tracker.view, tool='get_colony_projects', module=module.name,
                    description='Construction depots from separately scoped local commander journals. The observer selector chooses whose depot records to view; ship cargo always belongs to the current commander. Defaults to current commander, or the sole recorded source if current has no projects. For each selected depot, reconciles the newest snapshot and later receipts from the chosen observer and current hauler. Returns project summaries and one depot commodity list: required, snapshot-confirmed, subsequent local deliveries, remaining, ship cargo and still to collect. Depot snapshots include others\' deliveries only as of snapshot_at; there is no remote colony feed. Cargo is not delivered. Completed/failed status requires journal evidence. Unknown requirements stay null. Read-only.',
                    params={'observer':{'type':'string','description':"Optional observer profile ID from profiles[].owner; selects that local commander's depot observations without merging records."},
                            'market_id':{'type':'integer','description':'Optional depot MarketID. Defaults to the most recently observed unfinished project, then the latest completed project.'}})
    tracker.publish()
