"""Opt-in MySQL query checks with gaps, zeros and missing weights."""

import os
import unittest
import uuid

import mysql.connector

from queries.monthly_trend import execute_trend, assert_equal
from queries.workload import execute_query, read_data, oracle, shared_changes_check
from test_database_schema import execute_file, ROOT


class MonthlyTrendQueryTests(unittest.TestCase):
    def setUp(self):
        if os.getenv("SCFM_MART_ISOLATED") != "1" or not os.getenv("SCFM_MART_TEST_PORT"):
            self.skipTest("Use the disposable MySQL runner with --pattern test_phase10_queries.py.")
        self.c=mysql.connector.connect(host="127.0.0.1",port=int(os.environ["SCFM_MART_TEST_PORT"]),user="root",password="",autocommit=False,time_zone="+00:00")
        self.database="scfm_phase10_test_"+uuid.uuid4().hex
        self.addCleanup(self.cleanup)
        with self.c.cursor() as cur:
            cur.execute(f"CREATE DATABASE {self.database}")
            cur.execute(f"USE {self.database}")
            for path in sorted((ROOT/'database/Create').glob('*.sql')):
                if int(path.name[:2]) <= 10: execute_file(cur,path)
            cur.execute("INSERT INTO ports(port_code,port_name) VALUES ('2704','Test port')")
            cur.execute("INSERT INTO commodities(hs2_code,hs2_description) VALUES ('84','Test commodity')")
            cur.execute("INSERT INTO countries(country_code,country_name) VALUES ('5700','Country A'),('1220','Country B')")
            cur.execute("INSERT INTO time_periods(report_year,report_month) VALUES (2019,1),(2019,2),(2019,3)")
            cur.execute("INSERT INTO ports(port_code,port_name) VALUES ('3901','Other port')")
            cur.execute("INSERT INTO commodities(hs2_code,hs2_description) VALUES ('29','Other commodity'),('30','Zero commodity')")
            cur.execute("INSERT INTO pipeline_runs(pipeline_name,scope_version,scope_sha256,status) VALUES ('fixture','v1',%s,'success')",('a'*64,))
            cur.execute("""INSERT INTO source_files(run_id,file_path,endpoint,request_parameters,retrieved_at,payload_sha256,http_status,raw_row_count)
                VALUES (1,'fixture.json','fixture',JSON_OBJECT(),UTC_TIMESTAMP(6),%s,200,3)""",('b'*64,))
            cur.execute("""INSERT INTO trade_flows(port_id,country_id,commodity_id,period_id,source_file_id,general_import_value_usd,
                vessel_shipping_weight_kg,air_shipping_weight_kg,containerized_vessel_shipping_weight_kg)
                VALUES (1,1,1,1,1,100,NULL,NULL,NULL),(1,2,1,1,1,200,0,NULL,0),(1,1,1,3,1,0,NULL,0,NULL)""")
            cur.execute("""INSERT INTO trade_flows(port_id,country_id,commodity_id,period_id,source_file_id,general_import_value_usd)
                VALUES (2,1,2,1,1,100),(2,1,3,1,1,0)""")
            for year,month,value in ([(2019,m,100) for m in range(4,10)] +
                                     [(2020,1,150),(2020,2,100),(2020,3,0)] +
                                     [(2020,m,0 if m==6 else 10) for m in (4,5,6,8,9)]):
                cur.execute('INSERT INTO time_periods(report_year,report_month) VALUES (%s,%s)',(year,month))
                period=cur.lastrowid
                cur.execute('''INSERT INTO trade_flows(port_id,country_id,commodity_id,period_id,source_file_id,general_import_value_usd)
                    VALUES (1,1,1,%s,1,%s)''',(period,value))
            execute_file(cur,ROOT/'database/Mart/08_1_build_port_commodity_monthly.sql')
            cur.execute('SELECT summary_id,period_id FROM port_commodity_monthly WHERE port_id=1 AND commodity_id=1')
            ids={r[1]:r[0] for r in cur.fetchall()}
            for period,version,predicted,actual,score,direction in [(1,'fixture-v1',100,300,4,'high'),
                (1,'fixture-v2',1000,300,-5,'low'),(3,'fixture-v1',50,0,-6,'low')]:
                cur.execute('''INSERT INTO flow_forecasts(summary_id,model_version,predicted_value)
                    VALUES (%s,%s,%s)''',(ids[period],version,predicted))
                forecast=cur.lastrowid
                cur.execute('''INSERT INTO flow_anomalies(forecast_id,actual_value_snapshot,residual,anomaly_score,direction,is_anomaly)
                    VALUES (%s,%s,%s,%s,%s,1)''',(forecast,actual,actual-predicted,score,direction))
            cur.execute('SELECT summary_id,commodity_id FROM port_commodity_monthly WHERE port_id=2 AND period_id=1')
            other_ids={r[1]:r[0] for r in cur.fetchall()}
            cur.execute("INSERT INTO flow_forecasts(summary_id,model_version,predicted_value) VALUES (%s,'fixture-v1',150)",(other_ids[2],))
            forecast=cur.lastrowid
            cur.execute("""INSERT INTO flow_anomalies(forecast_id,actual_value_snapshot,residual,anomaly_score,direction,is_anomaly)
                VALUES (%s,100,-50,-7,'low',1)""",(forecast,))
            cur.execute("INSERT INTO flow_forecasts(summary_id,model_version,predicted_value) VALUES (%s,'fixture-v1',10)",(other_ids[3],))
        self.c.commit()
        self.params={"port_code":"2704","hs2_code":"84","start_ym":201901,"end_ym":201903}
        self.workload={"port_code":None,"hs2_code":None,"start_ym":201901,"end_ym":202012,
            "row_limit":100,"minimum_streak":3,"diversification_dimension":"country","selected_ym":201901,"model_version":"fixture-v1"}

    def cleanup(self):
        self.c.rollback()
        with self.c.cursor() as cur: cur.execute(f"DROP DATABASE IF EXISTS {self.database}")
        self.c.close()

    def test_sources_match_and_missing_month_is_not_zero_filled(self):
        a,b=execute_trend(self.c,self.params,'facts'),execute_trend(self.c,self.params,'mart')
        assert_equal(a,b)
        self.assertEqual([r['period'] for r in b],['2019-01','2019-03'])

    def test_reported_zero_and_all_null_weights_remain_distinct(self):
        for source in ['facts','mart']:
            january,march=execute_trend(self.c,self.params,source)
            self.assertEqual(january['vessel_weight_kg'],0)
            self.assertEqual(january['vessel_weight_observed_count'],1)
            self.assertIsNone(january['air_weight_kg'])
            self.assertEqual(january['air_weight_observed_count'],0)
            self.assertEqual(march['import_value_usd'],0)
            self.assertEqual(march['observed_country_count'],1)

    def test_inclusive_filter_and_absent_series(self):
        for source in ['facts','mart']:
            rows=execute_trend(self.c,dict(self.params,start_ym=201903,end_ym=201903),source)
            self.assertEqual([r['period'] for r in rows],['2019-03'])
            self.assertEqual(execute_trend(self.c,dict(self.params,port_code='9999'),source),[])

    def test_stale_mart_is_detected(self):
        with self.c.cursor() as cur: cur.execute("UPDATE port_commodity_monthly SET total_general_import_value=301 WHERE period_id=1")
        with self.assertRaisesRegex(ValueError,'differs'):
            assert_equal(execute_trend(self.c,self.params,'facts'),execute_trend(self.c,self.params,'mart'))

    def test_q2_country_dependency_and_zero_total_exclusion(self):
        p=dict(self.workload,start_ym=201901,end_ym=201901)
        rows=execute_query(self.c,2,p)
        self.assertEqual(rows,oracle(2,p,read_data(self.c)))
        self.assertEqual([r['hs2_code'] for r in rows],['29','84'])
        self.assertEqual(rows[0]['top_country_share_pct'],100)
        self.assertEqual(rows[1]['top_country_code'],'1220')

    def test_q3_exact_calendar_base_missing_and_zero_are_not_declines(self):
        p=dict(self.workload,start_ym=202001,end_ym=202012)
        facts=execute_query(self.c,'3facts',p); mart=execute_query(self.c,3,p)
        self.assertEqual(facts,mart)
        self.assertEqual(mart,oracle(3,p,read_data(self.c)))
        periods=[r['period'] for r in mart]
        self.assertNotIn('2020-02',periods)  # prior February absent
        self.assertNotIn('2020-03',periods)  # prior March observed zero
        self.assertEqual(next(r for r in mart if r['period']=='2020-01')['yoy_growth_pct'],-50)
        self.assertEqual(next(r for r in mart if r['period']=='2020-06')['yoy_growth_pct'],-100)

    def test_q4_three_month_streak_is_not_bridged_over_missing_month(self):
        shared_changes_check()
        rows=execute_query(self.c,4,self.workload)
        self.assertEqual(rows,oracle(4,self.workload,read_data(self.c)))
        self.assertEqual(len(rows),1)
        self.assertEqual((rows[0]['decline_start'],rows[0]['decline_end'],rows[0]['consecutive_months']),('2020-04','2020-06',3))

    def test_q5_both_diversification_dimensions_match_value_shares(self):
        for dimension in ['country','commodity']:
            p=dict(self.workload,start_ym=201901,end_ym=201901,diversification_dimension=dimension)
            rows=execute_query(self.c,5,p)
            self.assertEqual(rows,oracle(5,p,read_data(self.c)))
            self.assertEqual(len(rows),2)
            if dimension=='country': self.assertEqual(rows[0]['port_code'],'2704')

    def test_q6_selected_month_and_version_do_not_mix_scores(self):
        rows=execute_query(self.c,6,self.workload)
        self.assertEqual(rows,oracle(6,self.workload,read_data(self.c)))
        self.assertEqual(len(rows),2)
        self.assertEqual((rows[0]['model_version'],rows[0]['direction']),('fixture-v1','low'))
        self.assertEqual([r['anomaly_score'] for r in rows],[-7,4])

    def test_q7_zero_snapshot_and_revised_live_actual_remain_auditable(self):
        with self.c.cursor() as cur:
            cur.execute("UPDATE port_commodity_monthly SET total_general_import_value=350 WHERE port_id=1 AND commodity_id=1 AND period_id=1")
        p=dict(self.workload,start_ym=201901,end_ym=201903)
        rows=execute_query(self.c,7,p)
        self.assertEqual(rows,oracle(7,p,read_data(self.c)))
        self.assertEqual((rows[0]['actual_value_usd'],rows[0]['current_actual_usd'],rows[0]['difference_usd'],rows[0]['actual_revised']),(300,350,200,1))
        march=next(r for r in rows if r['period']=='2019-03')
        self.assertEqual(march['actual_value_usd'],0)
        self.assertEqual(march['actual_source'],'scored_snapshot')
        unscored=next(r for r in rows if r['hs2_code']=='30')
        self.assertEqual(unscored['actual_value_usd'],0)
        self.assertEqual(unscored['actual_source'],'live_mart_unscored')


if __name__ == '__main__': unittest.main()
