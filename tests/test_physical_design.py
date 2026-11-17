"""Retention-rule and snapshot precision checks without a database."""

from datetime import datetime
from decimal import Decimal
import json
import unittest

from experiments.physical_design import judge_candidate, row_line, INDEXES


class PhysicalDesignTests(unittest.TestCase):
    def record(self,first,second,index='fact_pcp'):
        plan=['Index lookup using '+INDEXES[index][1]]
        return {'added_indexes':[index],'cases':{'point':{'median_seconds':first,'plan_summary':plan},'broad':{'median_seconds':second,'plan_summary':plan}}}

    def test_material_gain_without_regression_can_qualify(self):
        base=self.record(.1,.2)
        self.assertTrue(judge_candidate(base,base,self.record(.07,.2),[])[3])

    def test_regression_disqualifies_despite_point_gain(self):
        base=self.record(.1,.2)
        gains,regressions,_,supported=judge_candidate(base,base,self.record(.07,.25),[])
        self.assertEqual(gains,['point']);self.assertEqual(regressions,['broad']);self.assertFalse(supported)

    def test_submillisecond_noise_is_not_treated_as_a_win(self):
        base=self.record(.001,.001)
        self.assertFalse(judge_candidate(base,base,self.record(.0005,.001),[])[3])

    def test_required_composite_prefix_is_redundant(self):
        base=self.record(.1,.2,index='mart_pc')
        required=[{'table':'port_commodity_monthly','columns':['port_id','commodity_id','period_id']}]
        result=judge_candidate(base,base,self.record(.05,.2,index='mart_pc'),required)
        self.assertEqual(result[2],['mart_pc']);self.assertFalse(result[3])

    def test_unused_index_is_not_credited_for_a_faster_join_plan(self):
        base=self.record(.1,.2)
        candidate=self.record(.05,.2)
        candidate['cases']['point']['plan_summary']=['Table scan using required indexes only']
        self.assertFalse(judge_candidate(base,base,candidate,[])[3])

    def test_snapshot_decimal_datetime_and_null_precision(self):
        decoded=json.loads(row_line((Decimal('12345678901234567890'),datetime(2024,1,2,3,4,5,123456),None)))
        self.assertEqual(decoded,['12345678901234567890','2024-01-02 03:04:05.123456',None])


if __name__=='__main__':unittest.main()
