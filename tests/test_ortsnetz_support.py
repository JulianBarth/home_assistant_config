"""Quotes and consent lifecycle; no network calls or physical register writes."""
import asyncio
from datetime import datetime,timedelta,timezone
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import AsyncMock

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('ortsnetz_model',ROOT/'custom_components/ortsnetz_support/model.py')
model=importlib.util.module_from_spec(spec);spec.loader.exec_module(model)


def inputs(**changes):
    now=datetime(2026,10,25,10,7,tzinfo=timezone.utc)
    x=dict(when=now.isoformat(),recommendation='charge',recommendation_age=5,
        telemetry_age=1,grid_ready=True,inverter_valid=True,master_on=True,manual=False,car_busy=False,
        capacity_kwh=8,soc=50,floor_soc=25,eta_charge=.95,eta_discharge=.95,
        ac_limit_w=5000,dc_limit_w=5200,grid_w=2000,battery_w=0,wear_eur_kwh=.02,
        export_eur_kwh=.07,reference_eur_kwh=.25,
        prices=[dict(startsAt=(now.replace(minute=0)+timedelta(minutes=15*i)).isoformat(),total=.20+i*.01) for i in range(4)])
    x.update(changes);return x


class QuoteTests(unittest.TestCase):
    def test_charge_accounts_for_grid_cost_storage_value_and_wear(self):
        q=model.quote(inputs(),'charge')
        self.assertAlmostEqual(q['energy_kwh'],.25)
        self.assertGreater(q['grid_bill_delta_eur'],0)
        self.assertLess(q['estimated_extra_eur'],q['grid_bill_delta_eur'])
        self.assertGreaterEqual(q['budget_eur'],q['grid_bill_delta_eur'])

    def test_discharge_does_not_propose_forced_export(self):
        q=model.quote(inputs(recommendation='discharge',grid_w=400),'discharge')
        self.assertLessEqual(q['power_w']*.95,400.01)
        self.assertLess(q['grid_bill_delta_eur'],0)

    def test_charge_while_exporting_accounts_for_lost_revenue(self):
        q=model.quote(inputs(grid_w=-3000),'charge')
        self.assertAlmostEqual(q['grid_bill_delta_eur'],.25/.95*.07,places=4)

    def test_no_extra_discharge_when_normal_mode_already_does_more(self):
        with self.assertRaises(ValueError):
            model.quote(inputs(recommendation='discharge',battery_w=-1500),'discharge')

    def test_negative_tariff_is_valid(self):
        x=inputs();x['prices']=[dict(r,total=-.1) for r in x['prices']]
        q=model.quote(x,'charge');self.assertLess(q['grid_bill_delta_eur'],0)

    def test_no_charge_above_95_percent(self):
        with self.assertRaises(ValueError):model.quote(inputs(soc=97),'charge')

    def test_no_discharge_below_dynamic_reserve(self):
        with self.assertRaises(ValueError):model.quote(inputs(soc=30,floor_soc=40,recommendation='discharge'),'discharge')

    def test_control_conditions_fail_closed(self):
        for k,v in [('grid_ready',False),('inverter_valid',False),('master_on',False),
                    ('manual',True),('car_busy',True),('telemetry_age',31),('recommendation_age',421),
                    ('recommendation','none')]:
            with self.subTest(k=k),self.assertRaises(ValueError):model.quote(inputs(**{k:v}),'charge')

    def test_no_zero_substitute_for_missing_invalid_or_nonfinite_values(self):
        for field in ['soc','capacity_kwh','grid_w','battery_w','eta_charge','wear_eur_kwh','reference_eur_kwh']:
            for value in [None,'unknown','unavailable','nan','inf','-inf']:
                with self.subTest(field=field,value=value),self.assertRaises(ValueError):
                    model.quote(inputs(**{field:value}),'charge')

    def test_duration_power_and_price_coverage_bounds(self):
        for minutes,power in [(0,1000),(31,1000),(15,0),(15,2001),(float('nan'),1000)]:
            with self.assertRaises(ValueError):model.quote(inputs(),'charge',power,minutes)
        with self.assertRaises(ValueError):model.quote(inputs(prices=[]),'charge')
        with self.assertRaises(ValueError):model.quote(inputs(prices=inputs()['prices'][:1]),'charge')

    def test_price_gap_is_not_silently_filled(self):
        x=inputs();x['prices'].pop(1)
        with self.assertRaises(ValueError):model.quote(x,'charge')

    def test_dst_repeated_hour_uses_offsets_and_real_elapsed_time(self):
        start=model.stamp('2026-10-25T02:45:00+02:00');end=model.stamp('2026-10-25T02:15:00+01:00')
        rows=[dict(startsAt='2026-10-25T02:45:00+02:00',total=.1),dict(startsAt='2026-10-25T02:00:00+01:00',total=.2)]
        result=model.tariff_segments(rows,start,end)
        self.assertAlmostEqual(sum(h for h,p in result),.5)

    def test_sunspec_scaling_uses_register_base_not_ac_rating(self):
        self.assertEqual(model.command_percent(1000,10000),1000)
        self.assertEqual(model.command_percent(1000,5000),2000)
        with self.assertRaises(ValueError):model.command_percent(1000,0)

    def test_accounting_does_not_bridge_missing_samples(self):
        at=datetime.now(timezone.utc)
        previous=dict(when=at.isoformat(),valid=True,grid_w=1000,battery_w=-500,price=.3,export_price=.07)
        current=dict(previous,when=(at+timedelta(seconds=10)).isoformat())
        self.assertAlmostEqual(model.interval(previous,current)['grid_bill_eur'],.3/360)
        for delay,valid in [(90,True),(10,False),(-1,True)]:
            out=model.interval(previous,dict(current,valid=valid,when=(at+timedelta(seconds=delay)).isoformat()))
            self.assertEqual(out['covered_seconds'],0)


# Small HA API doubles let lifecycle tests exercise production Engine methods.
# They deliberately do not claim to validate HA Core configuration/runtime.
def load_engine():
    modules={}
    for name in ['homeassistant','homeassistant.core','homeassistant.const','homeassistant.exceptions',
                 'homeassistant.helpers','homeassistant.helpers.discovery','homeassistant.helpers.entity_registry',
                 'homeassistant.helpers.aiohttp_client','homeassistant.helpers.event',
                 'homeassistant.helpers.storage','homeassistant.helpers.update_coordinator']:
        modules[name]=types.ModuleType(name)
    modules['homeassistant.core'].ServiceCall=object
    modules['homeassistant.core'].SupportsResponse=types.SimpleNamespace(ONLY=1,NONE=0)
    modules['homeassistant.const'].EVENT_HOMEASSISTANT_STARTED='start'
    modules['homeassistant.const'].EVENT_HOMEASSISTANT_STOP='stop'
    modules['homeassistant.exceptions'].HomeAssistantError=type('HomeAssistantError',(Exception,),{})
    modules['homeassistant.helpers.aiohttp_client'].async_get_clientsession=lambda _:None
    modules['homeassistant.helpers.event'].async_track_time_interval=lambda *a:None
    class Coordinator:
        def __init__(self,hass,*args,**kwargs):self.hass=hass
        def async_set_updated_data(self,data):self.data=data
    class Store:
        def __init__(self,*args):pass
        async def async_load(self):return {}
        async def async_save(self,x):pass
    modules['homeassistant.helpers.storage'].Store=Store
    modules['homeassistant.helpers.update_coordinator'].DataUpdateCoordinator=Coordinator
    saved={k:sys.modules.get(k) for k in modules};sys.modules.update(modules)
    try:
        spec=importlib.util.spec_from_file_location('ortsnetz_engine_test',ROOT/'custom_components/ortsnetz_support/__init__.py',submodule_search_locations=[str(ROOT/'custom_components/ortsnetz_support')])
        m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)
        return m
    finally:
        for k,v in saved.items():
            if v is None:sys.modules.pop(k,None)
            else:sys.modules[k]=v

engine_module=load_engine()

class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    def make(self):
        hass=types.SimpleNamespace(data={},bus=types.SimpleNamespace(async_fire=lambda *a:None),
            services=types.SimpleNamespace(async_call=AsyncMock()))
        e=engine_module.Engine(hass,dict(control_enabled=True,ac_limit_w=5000))
        now=datetime.now(timezone.utc)
        x=inputs(when=now.isoformat())
        x['prices']=[dict(startsAt=(now.replace(minute=now.minute//15*15,second=0,microsecond=0)+timedelta(minutes=15*i)).isoformat(),total=.2) for i in range(4)]
        e.inputs=lambda:dict(x)
        e.on=lambda _:True
        e.val=lambda entity,*a:10000 if 'discharge_power' in entity else .2
        e.append_record=AsyncMock();e.notice=AsyncMock()
        return e,x

    async def test_approval_requires_fresh_token_and_explicit_control_switch(self):
        for control,token in [(False,'same'),(True,'wrong')]:
            e,x=self.make();q=await e.make_quote(types.SimpleNamespace(data={}))
            e.settings['control_enabled']=control
            with self.assertRaises(Exception):
                await e.confirm(types.SimpleNamespace(data=dict(token=q['token'] if token=='same' else token,budget_eur=1)))
            self.assertIsNone(e.session);e.hass.services.async_call.assert_not_called()

    async def test_expired_quote_does_not_start(self):
        e,x=self.make();q=await e.make_quote(types.SimpleNamespace(data={}))
        q['expires_at']=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()
        with self.assertRaises(Exception):await e.confirm(types.SimpleNamespace(data=dict(token=q['token'],budget_eur=1)))
        self.assertIsNone(e.session)

    async def start(self):
        e,x=self.make();q=await e.make_quote(types.SimpleNamespace(data={}))
        await e.confirm(types.SimpleNamespace(data=dict(token=q['token'],budget_eur=1)))
        return e,x

    async def test_confirmation_is_single_use_and_not_a_hardware_write(self):
        e,x=await self.start();self.assertEqual(e.phase,'active')
        e.hass.services.async_call.assert_not_called()
        with self.assertRaises(Exception):await e.confirm(types.SimpleNamespace(data=dict(token='replay',budget_eur=1)))

    async def test_idle_apply_never_releases_another_controllers_settings(self):
        for enabled in (False, True):
            with self.subTest(control_enabled=enabled):
                e, _ = self.make()
                e.settings['control_enabled'] = enabled
                await e.apply(None)
                e.hass.services.async_call.assert_not_called()
                self.assertEqual(e.phase, 'idle')

    async def test_recommendation_or_safety_change_between_writes_releases(self):
        e,x=await self.start()
        async def calls(domain,service,data,**kw):
            if domain=='modbus':x['recommendation']='none'
        e.hass.services.async_call.side_effect=calls
        await e.apply(None)
        writes=[c for c in e.hass.services.async_call.call_args_list if c.args[0]=='modbus']
        self.assertEqual(len(writes),1)  # Only widening before the recommendation disappeared.
        self.assertEqual(e.phase,'idle')
        self.assertTrue(any(c.args[:2]==('script','stop_battery_charging') for c in e.hass.services.async_call.call_args_list))

    async def test_timeout_at_final_boundary_releases_without_command(self):
        e,x=await self.start();e.session['until']=datetime.now(timezone.utc).isoformat()
        await e.apply(None)
        self.assertEqual(e.phase,'idle')
        self.assertFalse(any(c.args[0]=='modbus' for c in e.hass.services.async_call.call_args_list))

    async def test_restart_never_resumes_a_session(self):
        e,x=await self.start();saved=dict(session=e.session)
        e.store.async_load=AsyncMock(return_value=saved)
        await e.restore();self.assertEqual(e.phase,'stopping')

    async def test_failed_release_retains_cleanup_intent(self):
        e,x=await self.start();await e.stop('test')
        e.hass.services.async_call.side_effect=RuntimeError('device offline')
        with self.assertRaises(RuntimeError):await e.release(None)
        self.assertEqual(e.phase,'stopping');self.assertIsNotNone(e.session)


class WindowTests(unittest.TestCase):
    def test_full_window_has_time_weighted_mean(self):
        now=datetime.now(timezone.utc)
        rows=[(now-timedelta(seconds=300-i*10),{'v':220 if i<15 else 240}) for i in range(31)]
        out=model.window_stats(rows,'v',now)
        self.assertEqual(out,{'min':220,'max':240,'avg':230})

    def test_incomplete_or_gapped_window_is_unavailable(self):
        now=datetime.now(timezone.utc)
        for rows in [[(now-timedelta(seconds=10),{'v':230}),(now,{'v':230})],
                     [(now-timedelta(seconds=310),{'v':230}),(now,{'v':230})]]:
            with self.assertRaises(ValueError):model.window_stats(rows,'v',now)

    def test_tariff_change_is_a_coverage_gap_not_wrongly_priced_energy(self):
        now=datetime.now(timezone.utc)
        a=dict(when=now.isoformat(),valid=True,price=.1)
        b=dict(when=(now+timedelta(seconds=10)).isoformat(),valid=True,price=.3)
        self.assertEqual(model.interval(a,b),{'covered_seconds':0,'gap_seconds':10})


class DeploymentBoundaryTests(unittest.IsolatedAsyncioTestCase):
    make = LifecycleTests.make
    start = LifecycleTests.start
    async def test_new_higher_reserve_revokes_discharge(self):
        e,x=self.make();x.update(recommendation='discharge',grid_w=2000)
        q=await e.make_quote(types.SimpleNamespace(data={}))
        await e.confirm(types.SimpleNamespace(data=dict(token=q['token'],budget_eur=1)))
        x['floor_soc']=70
        with self.assertRaises(ValueError):e.active_guard()

    async def test_switching_off_control_revokes_current_session(self):
        e,x=await self.start();e.settings['control_enabled']=False
        with self.assertRaises(ValueError):e.active_guard()

    async def test_failed_persist_does_not_leave_an_executable_session(self):
        e,x=self.make();q=await e.make_quote(types.SimpleNamespace(data={}))
        e.save=AsyncMock(side_effect=OSError('disk full'))
        with self.assertRaises(OSError):
            await e.confirm(types.SimpleNamespace(data=dict(token=q['token'],budget_eur=1)))
        self.assertEqual(e.phase,'idle');self.assertIsNone(e.session)
        e.hass.services.async_call.assert_not_called()

    async def test_budget_overrun_releases_before_next_write(self):
        e,x=await self.start();e.session['accounted_budget_eur']=1
        await e.apply(None)
        self.assertEqual(e.phase,'idle')
        self.assertFalse(any(c.args[0]=='modbus' for c in e.hass.services.async_call.call_args_list))

    async def test_new_higher_tariff_revokes_accepted_quote(self):
        e,x=await self.start()
        e.val=lambda entity,*a:10000 if 'discharge_power' in entity else .9
        await e.apply(None)
        self.assertEqual(e.phase,'idle')
        self.assertFalse(any(c.args[0]=='modbus' for c in e.hass.services.async_call.call_args_list))

    async def test_changed_quote_cost_requires_new_review(self):
        e,x=self.make();q=await e.make_quote(types.SimpleNamespace(data={}))
        x['prices']=[dict(r,total=.8) for r in x['prices']]
        with self.assertRaises(engine_module.HomeAssistantError):
            await e.confirm(types.SimpleNamespace(data=dict(token=q['token'],budget_eur=10)))
        self.assertIsNone(e.session);self.assertIsNone(e.pending)

    async def test_cancelled_write_cleans_up_and_propagates_cancellation(self):
        e,x=await self.start()
        async def calls(domain,service,data,**kwargs):
            if domain=='modbus':raise asyncio.CancelledError()
        e.hass.services.async_call.side_effect=calls
        with self.assertRaises(asyncio.CancelledError):await e.apply(None)
        self.assertEqual(e.phase,'idle')
        self.assertTrue(any(c.args[:2]==('script','stop_battery_charging') for c in e.hass.services.async_call.call_args_list))

    async def test_missing_physical_effect_releases_after_grace(self):
        e,x=await self.start()
        e.session['started']=(datetime.now(timezone.utc)-timedelta(seconds=91)).isoformat()
        with self.assertRaises(ValueError):e.active_guard()

    async def test_write_window_is_safe_and_uses_device_reference(self):
        e,x=await self.start();await e.apply(None)
        writes=[c.args[2] for c in e.hass.services.async_call.call_args_list if c.args[0]=='modbus']
        self.assertEqual([(w['address'],w['value']) for w in writes],[(40366,10000),(40365,64536),(40366,1000)])
        e.hass.services.async_call.reset_mock();await e.apply(None)
        e.hass.services.async_call.assert_not_called()

    async def test_unsafe_queued_normal_scripts_cannot_override_support(self):
        from test_battery_control import Rig
        for phase in ['active','stopping']:
            for script in ['hold_battery_soc','set_dynamic_discharge_limit','charge_battery_to_target']:
                rig=Rig();rig.states['sensor.ortsnetz_support_session']=phase
                before=dict(rig.registers)
                rig.run(__import__('test_battery_control').SCRIPTS[script]['sequence'])
                self.assertEqual(rig.registers,before)
                self.assertFalse(any(c=='modbus.write_register' for c in rig.calls))

    async def test_restart_interval_is_recorded_as_a_gap(self):
        e,x=self.make();now=datetime.now(timezone.utc)
        e.store.async_load=AsyncMock(return_value={'previous':dict(when=(now-timedelta(minutes=5)).isoformat(),valid=True,price=.2)})
        await e.restore()
        out=model.interval(e.previous,dict(when=now.isoformat(),valid=True,price=.2))
        self.assertEqual(out['covered_seconds'],0);self.assertGreater(out['gap_seconds'],299)


class PushAndTelemetryTests(unittest.IsolatedAsyncioTestCase):
    make = LifecycleTests.make

    async def test_push_opens_local_dialog_without_approval_action(self):
        e,x=self.make();e.settings['notify_service']='notify.example_phone'
        e.hass.services.has_service=lambda *args:True
        notice=engine_module.Engine.notice.__get__(e)
        await notice('charge','Test','Kosten zuerst prüfen')
        call=e.hass.services.async_call.call_args
        self.assertEqual(call.args[:2],('notify','example_phone'))
        payload=call.args[2]['data']
        self.assertEqual(payload['url'],'/energy-overview/ortsnetz')
        self.assertEqual(payload['actions'],[{'action':'URI','title':'Kosten prüfen','uri':'/energy-overview/ortsnetz'}])
        self.assertNotIn('token',str(payload))
        await notice('charge','Test','Wiederholung')
        self.assertEqual(e.hass.services.async_call.call_count,1)

    async def test_failed_meter_request_removes_all_old_meter_data(self):
        e,x=self.make();e.settings.update(export_eur_kwh=.07,control_enabled=False)
        e.meter={'Voltage_AC_Phase_1':230}
        e.samples.append((datetime.now(timezone.utc),dict(e.meter)))
        e.fetch=AsyncMock(side_effect=TimeoutError('offline'))
        e.recommendation=lambda:('none',0)
        await e.tick(datetime.now(timezone.utc))
        self.assertEqual(e.meter,{})
        self.assertEqual(len(e.samples),0)
        self.assertFalse(e.previous['valid'])
        self.assertEqual(e.data['error'],'Lokale Messdaten fehlen')

    async def test_two_grid_meters_are_not_silently_mixed(self):
        e,x=self.make();e.settings.update(export_eur_kwh=.07,control_enabled=False)
        m={'Enable':1,'Meter_Location_Current':0}
        e.fetch=AsyncMock(return_value={'0':m,'1':dict(m)})
        e.recommendation=lambda:('none',0)
        await e.tick(datetime.now(timezone.utc))
        self.assertEqual(e.meter,{})
        self.assertFalse(e.previous['valid'])


def load_sensors():
    names=['homeassistant.components','homeassistant.components.sensor','homeassistant.helpers.update_coordinator']
    saved={k:sys.modules.get(k) for k in names}
    mods={k:types.ModuleType(k) for k in names}
    mods['homeassistant.components.sensor'].SensorEntity=type('SensorEntity',(),{})
    class CoordinatorEntity:
        def __init__(self,coordinator):self.coordinator=coordinator
        def _handle_coordinator_update(self):pass
    mods['homeassistant.helpers.update_coordinator'].CoordinatorEntity=CoordinatorEntity
    sys.modules.update(mods)
    try:
        name='ortsnetz_engine_test.sensor'
        spec=importlib.util.spec_from_file_location(name,ROOT/'custom_components/ortsnetz_support/sensor.py')
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
    finally:
        for k,v in saved.items():
            if v is None:sys.modules.pop(k,None)
            else:sys.modules[k]=v

sensors=load_sensors()

class SensorBoundaryTests(unittest.TestCase):
    def make(self):
        now=datetime.now(timezone.utc)
        state=types.SimpleNamespace(state='grid')
        engine=types.SimpleNamespace(hass=types.SimpleNamespace(states=types.SimpleNamespace(get=lambda _:state)),
            meter={'Voltage_AC_Phase_1':230,'PowerFactor_Sum':-.8,'Current_AC_Phase_1':-1.2,'PowerReal_P_Sum':-120},
            data={'meter_at':now.isoformat()},samples=[],storage={'StateOfCharge_Relative':50},storage_at=now,
            phase='idle',history=[],totals={},settings={'fronius_url':'http://private.test','capacity_kwh':8})
        return engine,state

    def test_island_and_uncertainty_never_publish_as_public_grid_voltage(self):
        e,state=self.make();s=sensors.Meter(e,'voltage_l1','Voltage_AC_Phase_1','V','voltage')
        self.assertTrue(s.available)
        for mode in ['island','uncertain','unavailable']:
            state.state=mode;self.assertFalse(s.available);self.assertIsNone(s.native_value)

    def test_optional_corrupt_values_only_disable_affected_sensor(self):
        e,state=self.make();pf=sensors.Meter(e,'power_factor','PowerFactor_Sum',None,'power_factor')
        voltage=sensors.Meter(e,'voltage_l1','Voltage_AC_Phase_1','V','voltage')
        for bad in [None,'nan','inf',2,True]:
            e.meter['PowerFactor_Sum']=bad
            self.assertFalse(pf.available)
            self.assertTrue(voltage.available)

    def test_signed_current_is_magnitude_but_grid_power_keeps_direction(self):
        e,state=self.make()
        self.assertEqual(sensors.Meter(e,'current_l1','Current_AC_Phase_1','A','current').native_value,1.2)
        self.assertEqual(sensors.Meter(e,'grid_power','PowerReal_P_Sum','W','power').native_value,-120)

    def test_old_and_future_meter_timestamps_are_unavailable(self):
        e,state=self.make();s=sensors.Meter(e,'voltage_l1','Voltage_AC_Phase_1','V','voltage')
        for offset in [-31,31]:
            e.data['meter_at']=(datetime.now(timezone.utc)+timedelta(seconds=offset)).isoformat()
            self.assertFalse(s.available)

    def test_soc_zero_is_real_but_invalid_or_stale_soc_is_unavailable(self):
        e,state=self.make();s=sensors.StorageSOC(e)
        e.storage['StateOfCharge_Relative']=0
        self.assertTrue(s.available);self.assertEqual(s.native_value,0)
        for bad in [None,'unknown','nan','inf',101,-1,True]:
            e.storage['StateOfCharge_Relative']=bad;self.assertFalse(s.available)
        e.storage['StateOfCharge_Relative']=50
        e.storage_at=datetime.now(timezone.utc)-timedelta(seconds=91)
        self.assertFalse(s.available)

    def test_partial_startup_never_exposes_five_minute_statistics(self):
        e,state=self.make();now=datetime.now(timezone.utc)
        s=sensors.Meter(e,'voltage_l1_avg','Voltage_AC_Phase_1','V','voltage','avg')
        e.samples=[(now-timedelta(seconds=20),dict(e.meter)),(now,dict(e.meter))]
        self.assertFalse(s.available);self.assertIsNone(s.native_value)

    def test_private_settings_do_not_leak_into_card_attributes(self):
        e,state=self.make();e.data.update(e.settings)
        attributes=sensors.Support(e).extra_state_attributes
        self.assertNotIn('private.test',str(attributes))
        self.assertNotIn('capacity_kwh',attributes)


class FurtherModelCorners(unittest.TestCase):
    def test_conflicting_duplicate_tariffs_are_rejected(self):
        x=inputs();x['prices'].append(dict(x['prices'][0],total=.9))
        with self.assertRaises(ValueError):model.quote(x,'charge')

    def test_boolean_is_not_a_numeric_measurement(self):
        for v in [True,False]:
            with self.assertRaises(ValueError):model.number(v)

    def test_window_rejects_future_sample(self):
        now=datetime.now(timezone.utc)
        rows=[(now-timedelta(seconds=300-i*10),{'v':230}) for i in range(32)]
        with self.assertRaises(ValueError):model.window_stats(rows,'v',now)

    def test_integration_preserves_export_credit_sign(self):
        now=datetime.now(timezone.utc)
        x=dict(when=now.isoformat(),valid=True,grid_w=-2000,battery_w=0,price=.2,export_price=.07)
        y=dict(x,when=(now+timedelta(seconds=10)).isoformat())
        out=model.interval(x,y)
        self.assertEqual(out['import_kwh'],0);self.assertGreater(out['export_kwh'],0)
        self.assertLess(out['grid_bill_eur'],0)


class ApiAndConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    make=LifecycleTests.make

    async def test_simultaneous_confirmations_only_create_one_session(self):
        e,x=self.make();q=await e.make_quote(types.SimpleNamespace(data={}))
        call=types.SimpleNamespace(data=dict(token=q['token'],budget_eur=1))
        results=await asyncio.gather(e.confirm(call),e.confirm(call),return_exceptions=True)
        self.assertEqual(sum(isinstance(r,Exception) for r in results),1)
        self.assertEqual(e.phase,'active');self.assertIsNone(e.pending)
        e.hass.services.async_call.assert_not_called()

    async def test_push_failure_does_not_escape_the_polling_loop(self):
        e,x=self.make();e.settings['notify_service']='notify.example_phone'
        e.hass.services.has_service=lambda *a:True
        e.hass.services.async_call.side_effect=engine_module.HomeAssistantError('phone offline')
        notice=engine_module.Engine.notice.__get__(e)
        await notice('test','Test','Test')
        self.assertEqual(e.phase,'idle')

    async def test_solar_api_rejects_stale_error_and_malformed_responses(self):
        from unittest.mock import patch
        e,x=self.make();e.settings['fronius_url']='http://fronius.example'
        now=datetime.now(timezone.utc)
        good={'Head':{'Timestamp':now.isoformat(),'Status':{'Code':0}},'Body':{'Data':{'0':{'Enable':1}}}}
        class Response:
            def __init__(self,body):self.body=body
            async def __aenter__(self):return self
            async def __aexit__(self,*args):pass
            def raise_for_status(self):pass
            async def json(self,**kwargs):return self.body
        seen=[]
        class Session:
            def __init__(self,body):self.body=body
            def get(self,url,**kwargs):seen.append((url,kwargs));return Response(self.body)
        import copy
        bodies=[]
        stale=copy.deepcopy(good);stale['Head']['Timestamp']=(now-timedelta(seconds=31)).isoformat();bodies.append(stale)
        error=copy.deepcopy(good);error['Head']['Status']['Code']=1;bodies.append(error)
        bodies.extend([{}, {'Head':None}])
        for body in bodies:
            with patch.object(engine_module,'async_get_clientsession',return_value=Session(body)):
                with self.assertRaises((KeyError,TypeError,ValueError)):
                    await e.fetch('GetMeterRealtimeData.cgi')
        with patch.object(engine_module,'async_get_clientsession',return_value=Session(good)):
            self.assertEqual(await e.fetch('GetMeterRealtimeData.cgi'),good['Body']['Data'])
        self.assertTrue(all(kwargs['allow_redirects'] is False for _,kwargs in seen))

    async def test_raw_state_with_future_report_time_is_not_fresh(self):
        e,x=self.make()
        e.hass.states=types.SimpleNamespace(get=lambda _:types.SimpleNamespace(state='50',last_reported=datetime.now(timezone.utc)+timedelta(seconds=60)))
        state=engine_module.Engine.state.__get__(e)
        with self.assertRaises(ValueError):state('sensor.test',30)


class StableTelemetryTests(unittest.TestCase):
    def make(self):
        now=datetime.now(timezone.utc)
        raw={'sensor.reading_energy_inverter_ac_output':200,'sensor.fronius_dc_power_1':100,
             'sensor.fronius_dc_power_2':100,'sensor.fronius_dc_sf':0,'sensor.battery_power':0}
        values={k:types.SimpleNamespace(state=str(v),last_reported=now) for k,v in raw.items()}
        values['sensor.battery_power'].last_reported=now-timedelta(hours=1)
        e=engine_module.Engine(types.SimpleNamespace(states=types.SimpleNamespace(get=lambda id:values.get(id))),{})
        return e,values

    def test_unchanged_zero_battery_power_is_valid_with_fresh_raw_sources(self):
        e,values=self.make();self.assertEqual(e.battery_power(),0)

    def test_fresh_derived_value_cannot_mask_stale_raw_source(self):
        for id in ['sensor.fronius_dc_power_1','sensor.fronius_dc_power_2','sensor.reading_energy_inverter_ac_output']:
            e,values=self.make();values[id].last_reported=datetime.now(timezone.utc)-timedelta(seconds=90)
            values['sensor.battery_power'].last_reported=datetime.now(timezone.utc)
            with self.assertRaises(ValueError):e.battery_power()

    def test_unavailable_raw_source_never_becomes_zero_estimated_power(self):
        for bad in ['unavailable','unknown','nan','inf','65536','-1']:
            e,values=self.make();values['sensor.fronius_dc_power_1'].state=bad
            with self.assertRaises(ValueError):e.battery_power()

    def test_one_unimplemented_mppt_does_not_invalidate_valid_telemetry(self):
        for channel in (1,2):
            e,values=self.make();values[f'sensor.fronius_dc_power_{channel}'].state='65535'
            self.assertEqual(e.battery_power(),0)

    def test_both_unimplemented_mppts_cannot_establish_battery_power(self):
        e,values=self.make()
        for channel in (1,2):values[f'sensor.fronius_dc_power_{channel}'].state='65535'
        with self.assertRaises(ValueError):e.battery_power()

    def test_unimplemented_mppt_must_still_have_fresh_telemetry(self):
        e,values=self.make();values['sensor.fronius_dc_power_2'].state='65535'
        values['sensor.fronius_dc_power_2'].last_reported=datetime.now(timezone.utc)-timedelta(seconds=90)
        with self.assertRaises(ValueError):e.battery_power()
