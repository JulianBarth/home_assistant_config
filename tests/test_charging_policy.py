"""Household-first car control, Next Trip requests and quantity-aware purchases."""
from datetime import datetime, timedelta, timezone
import json
import re
import unittest
from types import SimpleNamespace

from test_battery_control import AUTOMATIONS, COORDINATOR, SCRIPTS, SENSORS
from test_operational_fixes import TemplateRig
from seasonal_model import economic_charge_plan, instant


class CarPolicyTests(unittest.TestCase):
    def rig(self, mode='Eco'):
        rig = TemplateRig('2026-11-15T10:00:00+01:00')
        rig.states.update({'select.wattpilot_charging_mode': mode,
            'binary_sensor.wattpilot_33175380_stecker': 'on',
            'sensor.wattpilot_charging_power': '0',
            'sensor.reading_energy_main_meter':'500',
            'sensor.reading_energy_inverter_ac_output':'0',
            'sensor.wattpilot_carconnected': 'ready',
            'input_boolean.battery_charging_active': 'off',
            'input_boolean.manual_battery_charge': 'off',
            'input_boolean.car_smart_charging_on': 'on',
            'sensor.house_consumption': '500',
            'sensor.house_consumption_smoothed': '500',
            'sensor.reading_max_allowed_discharge_power': '10000',
            'sensor.car_battery_loan_power': '0'})
        return rig

    def test_default_and_next_trip_arm_before_power_or_charging_status(self):
        for mode in ('Default', 'Next Trip'):
            rig = self.rig(mode)
            self.assertTrue(rig.truth(rig.render(SENSORS['Car Charging Stable']['state'])))
        self.assertNotIn('delay_on', SENSORS['Car Charging Stable'])
        self.assertEqual(SENSORS['Car Charging Stable']['delay_off'], {'seconds': 45})

    def test_actual_eco_power_engages_protection_without_boost(self):
        rig = self.rig()
        self.assertFalse(rig.truth(rig.render(SENSORS['Car Charging Stable']['state'])))
        rig.states['sensor.wattpilot_charging_power'] = '6000'
        self.assertTrue(rig.truth(rig.render(SENSORS['Car Charging Stable']['state'])))
        rig.states['binary_sensor.car_charging_stable'] = 'on'
        self.assertEqual(rig.render(SENSORS['Battery Control Mode']['state']), 'car_charging_only')
        self.assertAlmostEqual(float(rig.render(SENSORS['Discharge Limit Percentage']['state'])), 5.2)

    def test_only_eco_can_receive_a_bounded_battery_contribution(self):
        rig = self.rig()
        rig.states['sensor.car_boost_energy_budget'] = '2400'
        self.assertEqual(float(rig.render(SENSORS['Car Battery Loan Power']['state'])), 1500)
        rig.states['sensor.car_boost_energy_budget'] = '400'
        self.assertEqual(float(rig.render(SENSORS['Car Battery Loan Power']['state'])), 400)
        for mode in ('Default', 'Next Trip', 'unknown'):
            rig.states['select.wattpilot_charging_mode'] = mode
            self.assertEqual(float(rig.render(SENSORS['Car Battery Loan Power']['state'])), 0)

    def test_grid_charge_or_disabled_control_removes_eco_loan(self):
        for entity,value in [('input_boolean.battery_charging_active','on'),
                             ('input_boolean.manual_battery_charge','on'),
                             ('input_boolean.car_smart_charging_on','off'),
                             ('binary_sensor.grid_control_ready','off')]:
            rig=self.rig();rig.states['sensor.car_boost_energy_budget']='2000'
            rig.states[entity]=value
            self.assertEqual(float(rig.render(SENSORS['Car Battery Loan Power']['state'])),0)

    def test_tariff_boundary_cannot_reuse_a_purchase_plan_at_a_different_price(self):
        rig=self.rig()
        rig.states.update({'sensor.reutlingen_energy_model':rig.when.isoformat(),
                           'sensor.tibber_cached_energy_prices':'.20'})
        rig.attrs.update({('sensor.reutlingen_energy_model','inputs_ready'):True,
                         ('sensor.reutlingen_energy_model','battery'):{
                             'economic_profitable':True,'economic_current_price_ct':20}})
        text=SENSORS['Battery Charging Is Profitable Enhanced']['state']
        self.assertTrue(rig.truth(rig.render(text)))
        rig.states['sensor.tibber_cached_energy_prices']='.30'
        self.assertFalse(rig.truth(rig.render(text)))

    def test_economical_quantity_is_not_overridden_by_a_percentile_tier(self):
        rig=self.rig()
        rig.states.update({'sensor.reutlingen_energy_model':rig.when.isoformat(),
            'sensor.tibber_cached_energy_prices':'.20',
            'binary_sensor.battery_charging_is_profitable_enhanced':'on',
            'sensor.tibber_energy_price_percentile_next_12_hours':'95'})
        rig.attrs.update({('sensor.reutlingen_energy_model','inputs_ready'):True,
            ('sensor.reutlingen_energy_model','battery'):{
                'max_grid_target':100,'calculated_target':100,
                'economic_target_soc':60,'price_bridge_target':100}})
        self.assertEqual(float(rig.render(SENSORS['Battery Optimization Data']['state'])),60)

    def test_used_energy_is_subtracted_from_old_model_budget(self):
        rig = self.rig()
        rig.states.update({'sensor.reutlingen_energy_model': rig.when.isoformat(),
            'sensor.batterie_soc': '70','sensor.reading_energy_battery_soc_scaled': '7000',
            'input_number.battery_capacity_wh': '10000', 'input_number.car_boost_min_soc': '30',
            'input_number.car_boost_floor_margin_pct': '10'})
        rig.attrs.update({('sensor.reutlingen_energy_model','inputs_ready'):True,
            ('sensor.reutlingen_energy_model','discharge_efficiency'):.95,
            ('sensor.reutlingen_energy_model','car'):{'soc':80,'budget_wh':2000}})
        self.assertEqual(float(rig.render(SENSORS['Car Boost Energy Budget']['state'])), 1050)
        rig.states['sensor.reading_energy_battery_soc_scaled'] = '5800'
        self.assertEqual(float(rig.render(SENSORS['Car Boost Energy Budget']['state'])), 0)
        rig.states['sensor.reutlingen_energy_model'] = (rig.when-timedelta(hours=1)).isoformat()
        self.assertEqual(float(rig.render(SENSORS['Car Boost Energy Budget']['state'])), 0)

    def test_house_load_drop_reduces_allowance_before_smoother_catches_up(self):
        rig = self.rig('Default')
        rig.states.update({'binary_sensor.car_charging_stable':'on',
                           'sensor.house_consumption_smoothed':'3000'})
        self.assertEqual(float(rig.render(SENSORS['Discharge Limit Percentage']['state'])), 5.2)

    def test_prearmed_car_does_not_bypass_the_household_reserve(self):
        rig=self.rig('Next Trip')
        rig.states.update({'binary_sensor.car_charging_stable':'on',
                           'sensor.reading_energy_battery_soc_scaled':'1500'})
        self.assertEqual(float(rig.render(SENSORS['Discharge Limit Percentage']['state'])),1)

    def test_stale_house_load_cannot_preserve_a_car_allowance_after_raw_power_loss(self):
        rig=self.rig('Default')
        rig.states['binary_sensor.car_charging_stable']='on'
        rig.states['sensor.reading_energy_inverter_ac_output']='unavailable'
        self.assertEqual(float(rig.render(SENSORS['Discharge Limit Percentage']['state'])),1)

    def test_watchdog_has_no_independent_hardware_writer(self):
        watchdog = next(x for x in AUTOMATIONS if x['alias']=='Discharge Limit Watchdog')
        self.assertIn({'event':'battery_control_tick'}, watchdog['action'])
        self.assertFalse(any(x.get('service')=='script.turn_on' for x in watchdog['action']))
        self.assertEqual(COORDINATOR['mode'],'queued')

    def test_native_autonomous_discharge_is_disabled_when_managed(self):
        rig = self.rig()
        rig.states['switch.wattpilot_discharge_pv_battery'] = 'on'
        guard = next(x for x in AUTOMATIONS if x['alias']=='Disable Unbudgeted Native Battery Discharge')
        self.assertTrue(rig.condition(guard['condition']))
        rig.run(guard['action'])
        self.assertEqual(rig.states('switch.wattpilot_discharge_pv_battery'),'off')

    def test_initial_defaults_are_applied_once_without_activating_a_trip(self):
        rig=self.rig();rig.states['input_boolean.charging_household_policy_initialized']='off'
        migration=next(a for a in AUTOMATIONS if a['alias']=='Initialize Household Charging Policy')
        self.assertTrue(rig.condition(migration['condition']))
        rig.run(migration['action'])
        self.assertEqual(rig.states('input_number.battery_surplus_safety_margin_wh'),'700')
        self.assertEqual(rig.states('input_number.car_boost_charging_current_a'),'6')
        self.assertEqual(rig.states('input_datetime.car_next_trip_ready_by'),'07:00:00')
        self.assertFalse(rig.condition(migration['condition']))
        self.assertNotIn('select.select_option',rig.calls)

    def test_logger_preserves_normalized_forecast_vintage_and_native_car_mode(self):
        rig=self.rig();rig.env.globals['trigger']=SimpleNamespace(id='periodic')
        rig.attrs[('sensor.solcast_pv_forecast_prognose_heute','detailedForecast')]=[
            {'period_start':rig.when,'pv_estimate':2,'pv_estimate10':1}]
        logger=next(a for a in AUTOMATIONS if a['alias']=='Battery Algorithm State Logger')
        message=next(a['data']['message'] for a in logger['action'] if a.get('service')=='notify.battery_log')
        record=json.loads(rig.render(message))
        self.assertEqual(record['schema'],3)
        self.assertEqual(record['car']['wallbox_mode'],'Eco')
        self.assertEqual(record['planning_inputs']['forecast'][0]['period_start'],str(rig.when))


class NextTripTests(unittest.TestCase):
    def rig(self, unit='Wh'):
        rig=TemplateRig('2026-11-15T18:00:00+01:00')
        rig.states.update({'input_number.car_next_trip_energy_kwh':'20',
            'input_datetime.car_next_trip_ready_by':'07:30:00',
            'select.wattpilot_charging_mode':'Eco'})
        rig.attrs[('number.wattpilot_next_trip_charging','unit_of_measurement')]=unit
        rig.attrs[('select.wattpilot_charging_mode','options')]=['Default','Eco','Next Trip']
        rig.env.globals['device_id']=lambda entity:'charger-device'
        rig.env.filters['regex_match'] = lambda value, pattern: re.match(pattern, value) is not None
        return rig

    def test_energy_conversion_and_time_reach_native_services_before_mode(self):
        for unit,expected in [('Wh',20000),('kWh',20)]:
            rig=self.rig(unit)
            rig.run(SCRIPTS['car_set_next_trip']['sequence'])
            self.assertEqual(float(rig.states('number.wattpilot_next_trip_charging')),expected)
            self.assertEqual(rig.next_trip_time,'07:30:00')
            self.assertEqual(rig.states('select.wattpilot_charging_mode'),'Next Trip')
            self.assertLess(rig.calls.index('wattpilot.set_next_trip'),rig.calls.index('select.select_option'))
            self.assertEqual(rig.states('switch.wattpilot_remain_in_eco_mode'),'on')

    def test_invalid_energy_unknown_units_or_grid_loss_cannot_start(self):
        for entity,value in [('input_number.car_next_trip_energy_kwh','0'),
            ('input_number.car_next_trip_energy_kwh','nan'),
            ('input_number.car_next_trip_energy_kwh','101'),
            ('input_datetime.car_next_trip_ready_by','unavailable'),
            ('binary_sensor.grid_control_ready','off')]:
            rig=self.rig();rig.states[entity]=value
            rig.run(SCRIPTS['car_set_next_trip']['sequence'])
            self.assertEqual(rig.calls,[])
        rig=self.rig('km');rig.run(SCRIPTS['car_set_next_trip']['sequence'])
        self.assertEqual(rig.calls,[])

    def test_explicit_trip_values_are_applied_together_and_remembered(self):
        rig = self.rig()
        rig.env.globals.update(requested_time='06:15:00', requested_energy_kwh=30)
        rig.run(SCRIPTS['car_set_next_trip']['sequence'])
        self.assertEqual(rig.next_trip_time, '06:15:00')
        self.assertEqual(rig.states('number.wattpilot_next_trip_charging'), '30000.0')
        self.assertEqual(rig.states('input_datetime.car_next_trip_ready_by'), '06:15:00')
        self.assertEqual(float(rig.states('input_number.car_next_trip_energy_kwh')), 30)

    def test_invalid_explicit_values_do_not_fall_back_to_old_settings(self):
        for field, value in [('requested_time', '27:00:00'),
                             ('requested_time', '07:59:60'),
                             ('requested_time', ''),
                             ('requested_energy_kwh', 4.5),
                             ('requested_energy_kwh', 0)]:
            with self.subTest(field=field, value=value):
                rig = self.rig()
                rig.env.globals[field] = value
                rig.run(SCRIPTS['car_set_next_trip']['sequence'])
                self.assertEqual(rig.calls, [])

    def test_return_to_eco_releases_cheap_grid_claim(self):
        rig=self.rig();rig.states['select.wattpilot_charging_mode']='Next Trip'
        rig.states['input_boolean.car_cheap_grid_active']='on'
        rig.run(SCRIPTS['car_return_to_eco']['sequence'])
        self.assertEqual(rig.states('select.wattpilot_charging_mode'),'Eco')
        self.assertEqual(rig.states('input_boolean.car_cheap_grid_active'),'off')

    def test_grid_loss_during_native_confirmation_cannot_activate_next_trip(self):
        self.assert_grid_loss_cannot_activate('sensor.car_next_trip_charger_time')

    def test_grid_loss_during_final_switch_write_cannot_activate_next_trip(self):
        self.assert_grid_loss_cannot_activate('switch.wattpilot_remain_in_eco_mode')

    def assert_grid_loss_cannot_activate(self, after_entity):
        rig = self.rig()

        class GridLossStates(type(rig.states)):
            def __setitem__(self, entity, value):
                super().__setitem__(entity, value)
                if entity == after_entity:
                    super().__setitem__('binary_sensor.grid_control_ready', 'off')

        rig.states = GridLossStates(rig.states)
        rig.env.globals['states'] = rig.states
        rig.run(SCRIPTS['car_set_next_trip']['sequence'])
        self.assertNotIn('select.select_option', rig.calls)
        self.assertEqual(rig.states('select.wattpilot_charging_mode'), 'Eco')


class ReconnectWatchdogTests(unittest.TestCase):
    def watchdog(self, entry_id):
        rig = TemplateRig()
        rig.when = datetime.now(timezone.utc)
        rig.states['select.wattpilot_charging_mode'] = 'unavailable'
        rig.env.globals['config_entry_id'] = lambda entity: entry_id
        automation = next(a for a in AUTOMATIONS if a['alias'] == 'Wattpilot Reconnect Watchdog')
        if rig.condition(automation['condition']):
            rig.run(automation['action'])
        return rig

    def test_reload_uses_the_resolved_entry_id(self):
        rig = self.watchdog('charger-entry')
        calls = [data for service, data in rig.service_data if service == 'homeassistant.reload_config_entry']
        self.assertEqual(calls, [{'entry_id': 'charger-entry'}])

    def test_missing_entry_does_not_issue_a_reload(self):
        rig = self.watchdog(None)
        self.assertNotIn('homeassistant.reload_config_entry', rig.calls)

    def test_recovery_requires_current_mode_and_fresh_power(self):
        rig = TemplateRig()
        rig.env.globals['outage_started'] = rig.when.isoformat()
        mode = SimpleNamespace(state='Eco', last_reported=rig.when+timedelta(seconds=5))
        power = SimpleNamespace(state='0', last_reported=rig.when-timedelta(seconds=1))
        rig.when += timedelta(seconds=10)

        class Reports(type(rig.states)):
            select = SimpleNamespace(wattpilot_charging_mode=mode)
            sensor = SimpleNamespace(wattpilot_charging_power=power)

        rig.env.globals['states'] = Reports(rig.states)
        monitor = next(a for a in AUTOMATIONS if a['alias'] == 'Log Wattpilot Outage and Recovery')
        wait = next(step['wait_template'] for step in monitor['action'] if 'wait_template' in step)
        self.assertFalse(rig.truth(rig.render(wait)))
        power.last_reported = rig.when-timedelta(seconds=3)
        self.assertTrue(rig.truth(rig.render(wait)))
        power.state = 'unavailable'
        self.assertFalse(rig.truth(rig.render(wait)))


class Profile:
    def __init__(self, when, watts):self.when,self.profile=when,watts
    def energy(self,start,end,*args):
        cursor,total=start,0
        while cursor<end:
            slot=int((cursor-self.when).total_seconds()//900)
            stop=min(end,self.when+timedelta(minutes=15*(slot+1)))
            total+=self.profile[slot]*(stop-cursor).total_seconds()/3600
            cursor=stop
        return total


class EconomicQuantityTests(unittest.TestCase):
    def plan(self, prices, load=None, solar=None, soc=15):
        when=instant('2026-11-15T00:00:00+01:00')
        settings={'prices':[dict(startsAt=(when+timedelta(minutes=15*i)).isoformat(),total=p)
                            for i,p in enumerate(prices)]}
        demand=Profile(when,load if load is not None else [1000]*len(prices))
        pv=Profile(when,solar if solar is not None else [0]*len(prices))
        return economic_charge_plan(settings,demand,pv,when,10000,15,soc,.95,.95)

    def test_low_purchase_price_can_cover_real_future_household_demand(self):
        p=self.plan([.10]+[.50]*15)
        self.assertTrue(p['economic_profitable'])
        self.assertTrue(0<p['economic_charge_now_wh']<=1500)
        self.assertLessEqual(p['economic_target_soc'],30)

    def test_single_peak_cannot_justify_energy_without_consumption(self):
        self.assertFalse(self.plan([.10,.90]+[.20]*14,load=[0]*16)['economic_profitable'])
        p=self.plan([.10,.90]+[.10]*14,load=[0,1000]+[0]*14)
        self.assertLessEqual(p['economic_charge_now_wh'],300)

    def test_losses_and_wear_reject_a_small_price_spread(self):
        self.assertFalse(self.plan([.43]+[.48]*15)['economic_profitable'])
        self.assertFalse(self.plan([.40]*16)['economic_profitable'])

    def test_existing_battery_and_upcoming_solar_reduce_grid_purchases(self):
        self.assertFalse(self.plan([.10]+[.50]*7,soc=90)['economic_profitable'])
        self.assertFalse(self.plan([.10]+[.50]*7,solar=[0,8000,8000]+[0]*5)['economic_profitable'])

    def test_waits_for_a_cheaper_verified_window(self):
        self.assertFalse(self.plan([.40]+[.10]*4+[.60]*11)['economic_profitable'])

    def test_insufficient_tariff_horizon_does_not_enable_speculation(self):
        p=self.plan([.10,.50])
        self.assertFalse(p['economic_profitable'])
        self.assertEqual(p['economic_status'],'insufficient_tariff_horizon')


if __name__=='__main__':unittest.main()
