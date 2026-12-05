import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from elitelab.core.bus import EventBus
from elitelab.core.store import Store
from elitelab.core.http import Router
from modules.colonies.module import Colonies, setup

FIXTURE = Path(__file__).parent/'fixtures/journals/colonies/Journal.construction.log'


def events():
    return [json.loads(line) for line in FIXTURE.read_text().splitlines()]


class ColonyTests(unittest.TestCase):
    def setUp(self):
        bus = EventBus()
        self.core = SimpleNamespace(bus=bus, store=Store(bus), http=Router(), read_data=Mock(return_value={}),
                                    write_data=Mock(), log=Mock())
        self.core.store.update('journal', {'cmdr':'Test Builder', 'cargo':{'timestamp':'2026-11-01T10:00:05Z',
                               'items':[{'key':'steel','count':400},{'key':'gold','count':10}]}})
        self.tracker = Colonies(self.core)
        for event in events():self.tracker.on_event('',event)

    def selected(self):
        return self.tracker.view()['selected']

    def event(self, event, **values):
        self.tracker.on_event('', {'timestamp':'2026-11-01T10:00:06Z','event':event,'MarketID':123,**values})

    def test_snapshot_plus_receipt_separates_ship_and_others(self):
        p=self.selected()
        self.assertEqual(p['required'],1500);self.assertEqual(p['remaining'],1200)
        self.assertEqual(p['aboard_useful'],400);self.assertEqual(p['to_collect'],800)
        steel=next(r for r in p['rows'] if r['key']=='steel')
        self.assertEqual((steel['confirmed'],steel['local'],steel['delivered']),(200,100,300))

    def test_replay_duplicates_and_restart_do_not_add_twice(self):
        for e in events():self.tracker.on_event('',{**e,'_replay':True})
        self.assertEqual(self.selected()['remaining'],1200)
        self.core.read_data.return_value=copy.deepcopy(self.tracker.saved)
        new=Colonies(self.core)
        for e in events():new.on_event('',e)
        self.assertEqual(new.view()['selected']['remaining'],1200)

    def test_new_depot_snapshot_reconciles_local_and_friend_deliveries(self):
        e=events()[3];e['timestamp']='2026-11-01T10:00:08Z';e['ResourcesRequired'][0]['ProvidedAmount']=600
        self.tracker.on_event('',e)
        p=self.selected();self.assertEqual(p['remaining'],900);self.assertEqual(p['local_since_snapshot'],0)
        self.tracker.on_event('',events()[-1]);self.assertEqual(self.selected()['remaining'],900)

    def test_archive_cannot_rewind_snapshot_or_discard_new_live_receipt(self):
        e=events()[3];e['timestamp']='2026-11-01T10:00:08Z';e['ResourcesRequired'][0]['ProvidedAmount']=600
        self.tracker.on_event('',e)
        self.event('ColonisationContribution', timestamp='2026-11-01T10:00:09Z',Contributions=[{'Name':'steel','Amount':50}])
        self.tracker.scan_archive([FIXTURE])
        self.assertEqual(self.selected()['remaining'],850)

    def test_same_second_receipt_is_not_added_to_snapshot(self):
        self.event('ColonisationContribution',timestamp=events()[3]['timestamp'],Contributions=[{'Name':'steel','Amount':200}])
        self.assertEqual(self.selected()['remaining'],1200)

    def test_two_projects_keep_requirements_separate_and_selection_is_read_only(self):
        e=events()[3];e.update(MarketID=456,timestamp='2026-11-01T10:00:08Z')
        self.tracker.on_event('',e)
        s=self.tracker.view({'market_id':123})
        self.assertEqual(len(s['projects']),2);self.assertEqual(s['selected']['remaining'],1200)
        self.assertEqual(self.tracker.view()['selected']['market_id'],456)
        self.assertTrue(self.tracker.view({'market_id':999})['selection_missing'])

    def test_commander_switch_and_archive_scope(self):
        self.core.store.set('journal','cmdr','Another Builder')
        self.assertIsNone(self.tracker.view()['selected'])
        self.event('Commander',FID='FTEST2',Name='Another Builder')
        self.tracker.on_event('',events()[3])
        self.assertEqual(self.selected()['remaining'],1300)
        self.tracker.scan_archive([FIXTURE])
        self.assertEqual(self.selected()['remaining'],1300)
        self.assertEqual(self.tracker.view()['owner'],'FTEST2')

    def test_alt_hauler_uses_explicitly_named_source_without_merging(self):
        self.core.store.set('journal','cmdr','Alt Hauler')
        self.event('Commander',FID='FALT',Name='Alt Hauler')
        s=self.tracker.view()
        self.assertEqual(s['current_owner'],'FALT');self.assertEqual(s['owner'],'FTEST1')
        self.assertEqual(s['observer_name'],'Test Builder');self.assertEqual(s['cmdr'],'Alt Hauler')
        self.assertEqual(s['selected']['aboard_useful'],400)
        self.assertIsNone(self.tracker.view({'observer':'FALT'})['selected'])

    def test_alt_hauler_receipts_and_new_snapshot_follow_selected_depot(self):
        self.core.store.set('journal','cmdr','Alt Hauler')
        self.event('Commander',FID='FALT',Name='Alt Hauler')
        self.event('ColonisationContribution',Contributions=[{'Name':'steel','Amount':250}])
        s=self.tracker.view()
        self.assertEqual(s['owner'],'FTEST1');self.assertEqual(s['selected']['remaining'],950)
        e=events()[3];e['timestamp']='2026-11-01T10:00:08Z';e['ResourcesRequired'][0]['ProvidedAmount']=550
        self.tracker.on_event('',e)
        p=self.tracker.view({'observer':'FTEST1'})['selected']
        self.assertEqual(p['snapshot_observer'],'Alt Hauler')
        self.assertEqual(p['remaining'],950);self.assertEqual(p['local_since_snapshot'],0)
        self.tracker.on_event('',events()[-1])
        self.assertEqual(self.tracker.view({'observer':'FTEST1'})['selected']['remaining'],950)

    def test_loadgame_without_fid_retains_known_identity(self):
        self.event('LoadGame',Commander='Test Builder')
        self.assertEqual(self.tracker.view()['owner'],'FTEST1')

    def test_unknown_requirements_and_cargo_are_not_zero(self):
        self.event('ColonisationContribution',MarketID=789,Contributions=[{'Name':'steel','Amount':50}])
        p=self.tracker.view({'market_id':789})['selected']
        self.assertIsNone(p['remaining']);self.assertIsNone(p['required']);self.assertEqual(p['status'],'unknown')
        self.core.store.set('journal','cargo',{})
        self.assertIsNone(self.selected()['to_collect'])

    def test_completed_failed_and_awaiting_confirmation(self):
        self.event('ColonisationContribution',Contributions=[{'Name':'steel','Amount':700},{'Name':'ceramiccomposites','Amount':500}])
        self.assertEqual(self.selected()['status'],'awaiting_confirmation')
        e=events()[3];e.update(timestamp='2026-11-01T10:00:09Z',ConstructionComplete=True)
        for r in e['ResourcesRequired']:r['ProvidedAmount']=r['RequiredAmount']
        self.tracker.on_event('',e);self.assertEqual(self.selected()['status'],'complete')
        e.update(timestamp='2026-11-01T10:00:10Z',ConstructionComplete=False,ConstructionFailed=True)
        self.tracker.on_event('',e);self.assertEqual(self.selected()['status'],'failed')

    def test_eligible_cargo_capped_at_need_not_reserved_across_projects(self):
        self.core.store.set('journal','cargo',{'timestamp':'now','items':[
            {'key':'steel','count':1000},{'key':'ceramiccomposites','count':300,'mission_id':7},
            {'key':'ceramiccomposites','count':100,'stolen':True}]})
        p=self.selected();self.assertEqual(p['aboard_useful'],700);self.assertEqual(p['to_collect'],500)

    def test_missing_or_wrong_location_never_borrows_current_ship_location(self):
        e=events()[3];e.update(MarketID=999)
        self.tracker.on_event('',e)
        self.assertIsNone(self.tracker.view({'market_id':999})['selected']['system'])
        self.event('Docked',MarketID=999,StationName='$EXT_PANEL_ColonisationShip; Test Ship',StarSystem='Other System')
        p=self.tracker.view({'market_id':999})['selected']
        self.assertEqual((p['name'],p['system']),('Test Ship','Other System'))

    def test_invalid_snapshot_does_not_erase_known_requirements(self):
        e=events()[3];e['timestamp']='2026-11-01T10:00:08Z';e['ResourcesRequired'][0]['RequiredAmount']=-1
        self.tracker.on_event('',e);self.assertEqual(self.selected()['required'],1500)

    def test_archive_skips_partial_line_and_does_not_emit_game_events(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'Journal.test.log';p.write_text(FIXTURE.read_text()+json.dumps({'event':'Commander','Name':'Wrong'}))
            listener=Mock();self.core.bus.on('journal.*',listener)
            self.tracker.scan_archive([p]);listener.assert_not_called()
            self.assertEqual(self.tracker.view()['owner'],'FTEST1')

    def test_secondary_folder_discovers_names_and_follows_new_deliveries(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'Journal.second.log'
            rows=events();rows[2]['StationName']='Orbital Construction Site: New Name'
            p.write_text('\n'.join(json.dumps(e) for e in rows)+'\n')
            self.tracker.extra_dirs=[folder]
            before=self.core.store.get('journal');context=copy.deepcopy(self.tracker.context)
            self.tracker.poll_sources()
            self.assertEqual(self.selected()['name'],'Orbital Construction Site: New Name')
            self.assertEqual(self.selected()['remaining'],1200)
            self.tracker.poll_sources();self.assertEqual(self.selected()['remaining'],1200)
            receipt={'event':'ColonisationContribution','timestamp':'2026-11-01T10:00:10Z','MarketID':123,'Contributions':[{'Name':'steel','Amount':200}]}
            with p.open('a') as stream:stream.write(json.dumps(receipt))
            self.tracker.poll_sources();self.assertEqual(self.selected()['remaining'],1200)
            with p.open('a') as stream:stream.write('\n')
            self.tracker.poll_sources();self.assertEqual(self.selected()['remaining'],1000)
            self.assertEqual(before,self.core.store.get('journal'));self.assertEqual(context,self.tracker.context)
            # Replaced/truncated files are reread, but accepted receipts stay unique.
            p.write_text('\n'.join(json.dumps(e) for e in rows+[receipt])+'\n')
            self.tracker.poll_sources();self.assertEqual(self.selected()['remaining'],1000)

    def test_secondary_source_settings_and_missing_directory(self):
        self.core.read_data.side_effect=lambda name,default=None: {'directories':['C:/definitely-missing-colony-journals']} if name=='colonies-sources.json' else {}
        tracker=Colonies(self.core);tracker.poll_sources()
        self.assertEqual(tracker.view()['supplemental_sources'],1)
        self.assertIn('unavailable',tracker.view()['error'])

    def test_module_tools_and_namespace_only(self):
        before=self.core.store.get('journal');setup(self.core,SimpleNamespace(name='colonies'))
        for e in events():self.core.bus.emit('journal.'+e['event'],e)
        self.assertEqual(self.core.http.tools['get_colony_projects'].fn({})['selected']['remaining'],1200)
        self.assertEqual(before,self.core.store.get('journal'))
        self.assertEqual(self.core.write_data.call_args.args[1],'colonies.json')


if __name__=='__main__':unittest.main()
