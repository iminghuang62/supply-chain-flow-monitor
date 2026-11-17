"""Standard-library-only verification of the delivered Phase 11 evidence.

py experiments/verify_phase11_delivery.py --representative
py experiments/verify_phase11_delivery.py --archive artifacts/phase11/FILE.zip
"""

import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import statistics
import zipfile


ROOT = Path(__file__).resolve().parents[1]


def sha(content):
    return hashlib.sha256(content).hexdigest()


def safe_member(name):
    path=PurePosixPath(name)
    if (not name or '\\' in name or path.is_absolute() or '..' in path.parts
            or ':' in name or str(path)!=name):
        raise ValueError('Unsafe archive/manifest path: '+name)
    return name


def check_timing(entry,plan):
    samples=entry['samples_seconds']
    if (len(samples)!=7 or any(not isinstance(v,(int,float)) or not 0<v<float('inf') for v in samples)
            or entry['median_seconds']!=statistics.median(samples)
            or entry['min_seconds']!=min(samples) or entry['max_seconds']!=max(samples)):
        raise ValueError('Timing samples do not match their recorded summary.')
    if 'actual time=' not in plan.decode('utf-8'):
        raise ValueError('Expected a recorded EXPLAIN ANALYZE plan.')
    if not re.fullmatch('[0-9a-f]{64}',entry['result_sha256']):
        raise ValueError('Missing result checksum.')


def verify_representative(folder):
    folder=Path(folder)
    manifest=json.loads((folder/'checksums.json').read_bytes())
    for name,expected in manifest['files'].items():
        safe_member(name)
        if sha((folder/name).read_bytes())!=expected:
            raise ValueError('Representative file checksum mismatch: '+name)
    records=json.loads((folder/'representative_cases.json').read_bytes())
    equivalence={}
    for record in records:
        check_timing(record['measurement'],(folder/safe_member(record['review_plan_file'])).read_bytes())
        key=record['equivalence_case']
        value=(record['measurement']['returned_rows'],record['measurement']['result_sha256'])
        if key in equivalence and equivalence[key]!=value:
            raise ValueError('Representative result hashes disagree.')
        equivalence[key]=value
    return {'scope':'representative subset only; not the full experiment',
            'cases':len(records),'measured_timings':len(records)*7,'files':len(manifest['files']),
            'data_sha256':manifest['data_sha256']}


def verify_archive(path,expected_sha):
    path=Path(path)
    if sha(path.read_bytes())!=expected_sha.lower():
        raise ValueError('ZIP SHA-256 differs from the published checksum.')
    with zipfile.ZipFile(path) as archive:
        names=archive.namelist()
        if len(names)!=len(set(names)):raise ValueError('Duplicate archive members.')
        for name in names:
            safe_member(name)
            mode=(archive.getinfo(name).external_attr>>16)&0o170000
            if mode==0o120000:raise ValueError('Symbolic links are not allowed in the delivery.')
        if archive.testzip() is not None:raise ValueError('ZIP CRC verification failed.')
        package=json.loads(archive.read('PACKAGE_SHA256.json'))
        if set(names)!=(set(package['files'])|{'PACKAGE_SHA256.json'}):
            raise ValueError('Archive members differ from the package inventory.')
        for name,expected in package['files'].items():
            if sha(archive.read(name))!=expected:raise ValueError('Packaged file checksum mismatch: '+name)
        def read(name):return archive.read(safe_member(name))
        latest=json.loads(read('reports/generated/phase11/latest_snapshot.json'))
        snapshot=safe_member(latest['path'])
        content=read(snapshot+'/manifest.json')
        if sha(content)!=latest['manifest_sha256']:raise ValueError('Snapshot manifest checksum mismatch.')
        manifest=json.loads(content)
        table_digests={}
        for table,meta in manifest['tables'].items():
            raw=read(snapshot+'/'+table+'.jsonl.gz')
            if sha(raw)!=meta['compressed_sha256']:raise ValueError('Compressed table checksum mismatch.')
            logical=hashlib.sha256();count=0
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
                for line in stream:
                    if len(json.loads(line))!=len(meta['columns']):raise ValueError('Snapshot row has wrong column count.')
                    logical.update(line);count+=1
            if count!=meta['rows'] or logical.hexdigest()!=meta['logical_sha256']:
                raise ValueError('Logical table checksum/count mismatch: '+table)
            table_digests[table]={'rows':count,'logical_sha256':logical.hexdigest()}
        encoded=(json.dumps(table_digests,indent=2,ensure_ascii=False)+'\n').encode()
        if sha(encoded)!=manifest['data_sha256']:raise ValueError('Combined dataset checksum mismatch.')
        for name,expected in manifest['frozen_sql_sha256'].items():
            if sha(read(snapshot+'/'+name))!=expected:raise ValueError('Frozen SQL checksum mismatch.')
        original=json.loads(read('reports/generated/phase11/evidence_sha256.json'))
        for name,expected in original.items():
            if sha(read(name))!=expected:raise ValueError('Original evidence inventory mismatch: '+name)
        current=json.loads(read('reports/generated/phase11/latest_run.json'))['directory']
        specs=json.loads(read(current+'/case_specifications.json'))
        lookup={int(stage):{r[0]:(r[1],r[2]) for r in entries} for stage,entries in specs.items()}
        trials=plans=samples=0;equivalent={}
        for name in names:
            if not re.fullmatch(r'reports/generated/phase11/runs/[^/]+/trials/[^/]+\.json',name):continue
            trial=json.loads(read(name));trials+=1
            for case,entry in trial['cases'].items():
                check_timing(entry,read(entry['plan_path']));plans+=1;samples+=len(entry['samples_seconds'])
                if trial['stage']==6:
                    match=re.fullmatch(r's([2-5])_(.+)',case)
                    if not match:raise ValueError('Unknown combined query case.')
                    stage,label=int(match.group(1)),match.group(2)
                else:stage,label=trial['stage'],case
                sql,parameters=lookup[stage][label]
                key=('monthly_trend' if sql in ('facts','mart') else sql,parameters)
                value=(entry['returned_rows'],entry['result_sha256'])
                if key in equivalent and equivalent[key]!=value:raise ValueError('Results differ across recorded designs.')
                equivalent[key]=value
        expected=package['expected_experiment_counts']
        if (trials,plans,samples)!=(expected['trials'],expected['plans'],expected['timings']):
            raise ValueError('Experiment records are incomplete.')
        return {'scope':'complete archived evidence; no live database queried',
                'tables':len(table_digests),'trials':trials,'plans':plans,'measured_timings':samples,
                'files':len(package['files']),'data_sha256':manifest['data_sha256']}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--representative',nargs='?',const=str(ROOT/'reports/phase11_evidence'))
    group.add_argument('--archive',type=Path)
    parser.add_argument('--sha256',help='Published ZIP SHA-256; defaults to the adjacent .zip.sha256 file.')
    args=parser.parse_args()
    try:
        if args.archive:
            expected=args.sha256
            if expected is None:
                sidecar=Path(str(args.archive)+'.sha256')
                if not sidecar.is_file():raise ValueError('Provide --sha256 or the published .zip.sha256 sidecar.')
                expected=sidecar.read_text(encoding='ascii').split()[0]
            if not re.fullmatch('[0-9a-fA-F]{64}',expected):raise ValueError('Invalid published SHA-256.')
            result=verify_archive(args.archive,expected)
        else:result=verify_representative(args.representative or ROOT/'reports/phase11_evidence')
    except (ValueError,OSError,KeyError,zipfile.BadZipFile) as error:
        raise SystemExit('FAIL: '+str(error)) from None
    print('PASS: '+json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()
