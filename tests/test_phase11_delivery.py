"""Delivery integrity and tamper checks using only the standard library."""

import gzip
import io
import json
from pathlib import Path
from unittest.mock import patch
import unittest
import zipfile

import experiments.verify_phase11_delivery as delivery


ZIP=zipfile.ZipFile


def encoded(value):return (json.dumps(value,indent=2,ensure_ascii=False)+'\n').encode()


def timing():
    return {'samples_seconds':[.001,.002,.003,.004,.005,.006,.007],
            'median_seconds':.004,'min_seconds':.001,'max_seconds':.007,
            'result_sha256':'a'*64,'returned_rows':1,'plan_path':'reports/generated/phase11/runs/r/plans/p.txt'}


def bundle():
    snap='reports/generated/phase11/snapshots/s';run='reports/generated/phase11/runs/r'
    row=b'[1,"100"]\n';compressed=gzip.compress(row,mtime=0)
    tables={'t':{'columns':['id','value'],'rows':1,'compressed_sha256':delivery.sha(compressed),'logical_sha256':delivery.sha(row)}}
    datahash=delivery.sha(encoded({'t':{'rows':1,'logical_sha256':delivery.sha(row)}}))
    manifest=encoded({'tables':tables,'data_sha256':datahash,'frozen_sql_sha256':{'query.sql':delivery.sha(b'SELECT 1')}})
    files={snap+'/manifest.json':manifest,snap+'/t.jsonl.gz':compressed,snap+'/query.sql':b'SELECT 1',
           run+'/plans/p.txt':b'-> Table scan (actual time=0.1..0.2 rows=1 loops=1)',
           run+'/case_specifications.json':encoded({'2':[['point','facts','point_full']]}),
           run+'/trials/stage2_baseline.json':encoded({'stage':2,'cases':{'point':timing()}}),
           'reports/generated/phase11/latest_snapshot.json':encoded({'path':snap,'manifest_sha256':delivery.sha(manifest)}),
           'reports/generated/phase11/latest_run.json':encoded({'directory':run})}
    files['reports/generated/phase11/evidence_sha256.json']=encoded({name:delivery.sha(content) for name,content in files.items()})
    return files


def make_zip(files,after_inventory=None):
    inventory={'files':{name:delivery.sha(content) for name,content in files.items()},
               'expected_experiment_counts':{'trials':1,'plans':1,'timings':7}}
    files=dict(files)
    if after_inventory:after_inventory(files)
    files['PACKAGE_SHA256.json']=encoded(inventory)
    stream=io.BytesIO()
    with ZIP(stream,'w') as archive:
        for name,content in files.items():archive.writestr(name,content)
    return stream.getvalue()


class DeliveryTests(unittest.TestCase):
    def verify(self,payload,expected=None):
        with patch.object(Path,'read_bytes',return_value=payload),patch.object(delivery.zipfile,'ZipFile',side_effect=lambda _:ZIP(io.BytesIO(payload))):
            return delivery.verify_archive(Path('fixture.zip'),expected or delivery.sha(payload))

    def test_complete_archive_verifies_without_mysql_or_extraction(self):
        result=self.verify(make_zip(bundle()))
        self.assertEqual((result['tables'],result['trials'],result['plans'],result['measured_timings']),(1,1,1,7))

    def test_wrong_published_zip_checksum_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'published checksum'):
            self.verify(make_zip(bundle()),'0'*64)

    def test_changed_inner_file_is_rejected(self):
        payload=make_zip(bundle(),lambda files:files.update({'reports/generated/phase11/runs/r/plans/p.txt':b'changed'}))
        with self.assertRaisesRegex(ValueError,'Packaged file checksum'):
            self.verify(payload)

    def test_missing_trial_cannot_claim_full_record_count(self):
        files=bundle();del files['reports/generated/phase11/runs/r/trials/stage2_baseline.json']
        # The old evidence inventory must also detect missing original members.
        with self.assertRaises((KeyError,ValueError)):
            self.verify(make_zip(files))

    def test_unsafe_member_paths_are_rejected(self):
        for name in ['../outside','/absolute','C:/outside','a\\b']:
            with self.assertRaisesRegex(ValueError,'Unsafe'):
                delivery.safe_member(name)

    def test_inconsistent_timing_summary_is_rejected(self):
        entry=timing();entry['median_seconds']=99
        with self.assertRaisesRegex(ValueError,'Timing samples'):
            delivery.check_timing(entry,b'actual time=1 rows=1')

    def test_representative_check_is_limited_and_detects_changed_plan(self):
        plan=b'actual time=0.1..0.2 rows=1 loops=1'
        records=encoded([{'review_plan_file':'p.txt','equivalence_case':'q','measurement':timing()}])
        files={'subset/p.txt':plan,'subset/representative_cases.json':records,
               'subset/checksums.json':encoded({'data_sha256':'b'*64,'files':{
                   'p.txt':delivery.sha(plan),'representative_cases.json':delivery.sha(records)}})}
        with patch.object(Path,'read_bytes',lambda path:files[path.as_posix()]):
            result=delivery.verify_representative(Path('subset'))
            self.assertIn('subset only',result['scope'])
            files['subset/p.txt']=b'changed'
            with self.assertRaisesRegex(ValueError,'checksum mismatch'):
                delivery.verify_representative(Path('subset'))


if __name__=='__main__':unittest.main()
