import copy
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from elitelab.core.bus import EventBus
from elitelab.core.store import Store
from elitelab.core.http import Router
from modules.loading.module import Loading, setup


def fixture():
    return {'journal':{'cmdr':'Test pilot','carrier':{'callsign':'ABC-123','name':'Test Carrier','system':'Sol'},
                       'ship':'Panther Clipper Mk II','cargo_capacity':1040,'game_running':True,
                       'last_event_time':'2026-12-05T06:18:09Z',
                       'cargo':{'count':1040,'timestamp':'2026-12-05T06:18:09Z','items':[{'key':'gold','count':1040}]},
                       'station':'Test Port','system':'Sol','feed':[]},
            'trade':{'carrier_id':123,'inventory_scan':'ready','inventory':{
                'gold':{'stock':10151,'name':'Gold','updated_at':'2026-12-05T05:46:35Z','source':'observed local transfers'},
                'palladium':{'stock':784,'name':'Palladium','updated_at':'2026-12-05T04:16:21Z','source':'observed local transfers'}}}}


class LoadingTests(unittest.TestCase):
    def setUp(self):
        self.core=SimpleNamespace(store=Store(EventBus()),read_data=Mock(return_value={}),write_data=Mock())
        for ns, values in fixture().items():self.core.store.update(ns,values)
        self.board=Loading(self.core)

    def save(self, **extra):
        state=self.board.view()
        return self.board.save({'owner':state['owner'],'revision':(state['manifest'] or {}).get('revision',0),
                                'mode':'load','targets':{'gold':20000,'palladium':5000},**extra})

    def test_multi_load_separates_stock_ship_and_remaining(self):
        s=self.save()
        self.assertEqual(s['remaining'],14065)
        self.assertEqual(s['aboard'],1040)
        self.assertEqual(s['committed'],1040)
        self.assertEqual(s['runs_to_collect'],13)
        self.assertEqual(s['rows'][0]['stock'],10151)
        self.assertAlmostEqual(s['rows'][0]['progress'],10151/20000)

    def test_live_stock_changes_do_not_double_count_ship(self):
        self.save()
        inv=fixture()['trade']['inventory'];inv['gold']['stock']+=1040
        self.core.store.update('trade',{'inventory':inv})
        self.core.store.update('journal',{'cargo':{'count':0,'items':[],'timestamp':'2026-12-05T06:20:00Z'}})
        s=self.board.view();self.assertEqual(s['remaining'],13025);self.assertEqual(s['committed'],0)

    def test_unknown_stock_is_not_zero_or_an_order(self):
        self.core.store.update('trade',{'inventory':{},'orders':{'gold':{'quantity':20000}}})
        s=self.save();self.assertIsNone(s['remaining']);self.assertIsNone(s['runs_to_collect'])
        self.assertIsNone(s['rows'][0]['stock']);self.assertFalse(s['target_reached'])

    def test_unknown_cargo_and_capacity(self):
        self.core.store.update('journal',{'cargo':{},'cargo_capacity':0})
        s=self.save();self.assertIsNone(s['aboard']);self.assertIsNone(s['runs_to_collect'])

    def test_unload_targets_remaining_stock_not_sales(self):
        self.save(mode='unload',targets={'gold':1000})
        inv=fixture()['trade']['inventory'];inv['gold']['stock']=1000
        self.core.store.update('trade',{'inventory':inv})
        s=self.board.view();self.assertEqual(s['remaining'],0);self.assertTrue(s['target_reached'])
        self.assertEqual(s['rows'][0]['progress'],1);self.assertEqual(s['aboard'],1040)

    def test_owner_switch_and_stale_editor(self):
        old=self.save()
        self.core.store.update('journal',{'cmdr':'Another pilot'})
        self.assertIsNone(self.board.view()['manifest'])
        with self.assertRaises(ValueError):self.board.save({'owner':old['owner'],'revision':1,'mode':'load','targets':{'gold':100}})
        self.core.store.update('journal',{'cmdr':'Test pilot'})
        self.assertEqual(self.board.view()['manifest']['targets']['gold'],20000)
        with self.assertRaises(ValueError):self.board.save({'owner':old['owner'],'revision':0,'mode':'load','targets':{'gold':100}})

    def test_wrong_carrier_ledger_blocks_setup(self):
        self.core.store.update('trade',{'inventory_scan':'carrier changed'})
        self.assertFalse(self.board.view()['ready'])
        with self.assertRaises(ValueError):self.save()

    def test_validation_and_atomic_failure(self):
        for targets in ({},{'gold':True},{'gold':-1},{'gold':1.5},{'gold':25001},{'gold':20000,'silver':6000},{'gold':1,'Gold':2}):
            with self.subTest(targets=targets),self.assertRaises(ValueError):self.save(targets=targets)
        self.core.write_data.side_effect=OSError('disk full')
        with self.assertRaises(OSError):self.save()
        self.assertIsNone(self.board.view()['manifest'])

    def test_persistence_and_no_trade_mutation(self):
        before=self.core.store.get('trade');s=self.save()
        data,path=self.core.write_data.call_args.args
        self.assertEqual(path,'loading.json');self.assertEqual(before,self.core.store.get('trade'))
        self.core.read_data.return_value=copy.deepcopy(data)
        self.assertEqual(Loading(self.core).view()['manifest'],s['manifest'])

    def test_mission_and_stolen_goods_are_not_committed(self):
        self.core.store.update('journal',{'cargo':{'count':1040,'timestamp':'now','items':[
            {'key':'gold','count':500,'mission_id':1},{'key':'gold','count':540,'stolen':540}]}})
        self.assertEqual(self.save()['committed'],0)

    def test_unload_added_stock_reopens_empty_target(self):
        self.core.store.update('trade',{'inventory':{'gold':{'stock':0}}})
        self.save(mode='unload',targets={'gold':0})
        self.core.store.update('trade',{'inventory':{'gold':{'stock':10}}})
        s=self.board.view();self.assertFalse(s['target_reached']);self.assertEqual(s['rows'][0]['progress'],0)

    def test_module_routes_and_state_updates(self):
        bus=EventBus();self.core.bus=bus;self.core.store=Store(bus);self.core.http=Router()
        for ns, values in fixture().items():self.core.store.update(ns,values)
        setup(self.core,SimpleNamespace(name='loading'))
        get=self.core.http.tools['get_carrier_loading'].fn
        save=self.core.http.tools['save_carrier_loading'].fn
        save({'owner':get({})['owner'],'revision':0,'mode':'load','targets':{'gold':20000}})
        self.core.store.update('trade',{'inventory':{'gold':{'stock':12000}}})
        self.assertEqual(self.core.store.get('loading','remaining'),8000)
        self.assertEqual(self.core.http.tools['save_carrier_loading'].schema()['input_schema']['properties']['targets']['type'],'object')

    def test_friends_cargo_is_not_delivery_or_physical_stock(self):
        from datetime import datetime, timezone
        now=datetime.now(timezone.utc).isoformat()
        self.core.store.update('party',{'mode':'leader','local_id':'me','members':[
            {'id':'me','cmdr':'Self','last_seen':now},
            {'id':'friend','cmdr':'Friend','last_seen':now,'cargo':[{'key':'gold','count':500},{'key':'silver','count':20}],
             'work':{'loading':999},'capacity':720,'docked':True}]})
        s=self.save();f=s['friends']['rows'][0]
        self.assertEqual(len(s['friends']['rows']),1)
        self.assertEqual(f['goods'],[{'key':'gold','name':'gold','count':500}])
        self.assertFalse(f['stale']);self.assertIsNone(f['credited'])
        self.assertEqual(s['remaining'],14065)
        self.core.store.update('trade',{'plan':{'mode':'load','commodity':'gold','carrier_market_id':123},
                                      'operation':{'stage':'loading','reports':{'friend':{'loading':400}}}})
        self.assertEqual(self.board.view()['friends']['rows'][0]['credited']['tonnes'],400)
        self.core.store.update('trade',{'plan':{'mode':'load','commodity':'gold','carrier_market_id':999}})
        self.assertIsNone(self.board.view()['friends']['rows'][0]['credited'])

    def test_stale_and_missing_party_reports(self):
        self.save()
        self.core.store.update('party',{'mode':'member','local_id':'me','members':[
            {'id':'old','last_seen':'2020-01-01T00:00:00Z','docked':True},
            {'id':'unknown','last_seen':None}]})
        rows=self.board.view()['friends']['rows']
        self.assertTrue(all(r['stale'] for r in rows));self.assertIsNone(rows[0]['docked'])
        self.core.store.update('party',{'mode':'idle'})
        self.assertEqual(self.board.view()['friends']['rows'],[])

    def test_hud_preserves_unknown_and_ship_separation(self):
        from elitelab.hud_activities import loading
        s=self.save();card=loading(s)
        self.assertEqual(card.metric,'1040 t')
        self.assertIn('separate',card.note)
        s['remaining']=None;self.assertEqual(loading(s).primary,'--')


if __name__=='__main__':unittest.main()
