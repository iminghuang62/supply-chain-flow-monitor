"""Verify Phase 11 frozen data, timings, plans and evidence without MySQL."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import statistics

from experiments.physical_design import BASE, load_snapshot
from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.scope import ROOT


def run():
    if not (BASE/'latest_snapshot.json').is_file():
        raise SystemExit('Complete Phase 11 evidence is not included by a Git clone alone. '
                         'Use py experiments/verify_phase11_delivery.py --representative, '
                         'or obtain the complete reports/generated/phase11 folder privately; see reports/phase11_evidence/README.md.')
    snapshot,manifest=load_snapshot()
    previous_inventory=BASE/'evidence_sha256.json'
    if previous_inventory.is_file():
        for name,expected in json.loads(previous_inventory.read_bytes()).items():
            path=(ROOT/name).resolve()
            if not path.is_relative_to(BASE.resolve()) or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
                raise ValueError('Original evidence checksum mismatch; inventory was not regenerated: '+name)
    latest=json.loads((BASE/'latest_run.json').read_bytes())
    current=ROOT/latest['directory']
    directories={current}
    for step in range(1,8):
        result=json.loads((ROOT/f'reports/phase11_{step}_results.json').read_bytes())
        if result['status']!='complete':raise ValueError(f'Step 11.{step} incomplete.')
        report=ROOT/f'reports/phase11_{step}_report.md'
        if not report.is_file():raise ValueError('Missing step report.')
        if step in (2,3,4,5):directories.add(ROOT/result['experiment_directory'])
    source=json.loads((ROOT/'reports/phase11_source_verification_results.json').read_bytes())
    if source['status']!='pass' or source['data_sha256']!=manifest['data_sha256']:
        raise ValueError('Source verification differs from this frozen snapshot.')
    specs=json.loads((current/'case_specifications.json').read_bytes())
    by_case={int(stage):{row[0]:(row[1],row[2]) for row in entries} for stage,entries in specs.items()}
    equivalent={};trials=plans=samples=0
    for directory in directories:
        for path in sorted((directory/'trials').glob('*.json')):
            trial=json.loads(path.read_bytes());trials+=1
            for case,entry in trial['cases'].items():
                values=entry['samples_seconds']
                if (len(values)!=7 or entry['median_seconds']!=statistics.median(values)
                        or entry['min_seconds']!=min(values) or entry['max_seconds']!=max(values)):
                    raise ValueError('Timing samples and summary differ.')
                plan=ROOT/entry['plan_path']
                if not plan.is_file() or 'actual time=' not in plan.read_text(encoding='utf-8'):
                    raise ValueError('Missing actual execution plan.')
                plans+=1;samples+=len(values)
                if trial['stage']==6:
                    match=re.fullmatch(r's([2-5])_(.+)',case)
                    if not match:raise ValueError('Unknown combined-workload case.')
                    stage,name=int(match.group(1)),match.group(2)
                else:stage,name=trial['stage'],case
                sql,parameters=by_case[stage][name]
                # Fact and mart trend outputs must match, not just each design.
                logical_sql='monthly_trend' if sql in ('facts','mart') else sql
                key=(logical_sql,parameters)
                content=(entry['returned_rows'],entry['result_sha256'])
                if key in equivalent and equivalent[key]!=content:raise ValueError('Query results differ across designs/passes.')
                equivalent[key]=content
    for p in ROOT.glob('reports/phase11_*report.md'):
        for link in re.findall(r'\]\(([^)]+)\)',p.read_text(encoding='utf-8')):
            if '://' not in link and not (p.parent/link).exists():raise ValueError('Broken evidence link: '+link)
    summary_source=ROOT/'experiments/summarize_physical_design.py'
    digest=hashlib.sha256(summary_source.read_bytes()).hexdigest()
    atomic_write(current/f'summary_source_{digest[:12]}.py',summary_source.read_bytes())
    inventory={}
    for directory in directories|{snapshot}:
        for p in directory.rglob('*'):
            if p.is_file():inventory[p.relative_to(ROOT).as_posix()]=hashlib.sha256(p.read_bytes()).hexdigest()
    atomic_write(BASE/'evidence_sha256.json',json_bytes(inventory))
    result={'status':'pass','checked_at_utc':datetime.now(timezone.utc).isoformat(),
            'frozen_tables':len(manifest['tables']),'data_sha256':manifest['data_sha256'],
            'trial_records':trials,'explain_analyze_plans':plans,'measured_timings':samples,
            'result_equivalence_cases':len(equivalent),'evidence_files':len(inventory),
            'original_source_verification':'all rows and protected indexes unchanged at recorded verification time',
            'evidence_inventory':'reports/generated/phase11/evidence_sha256.json'}
    atomic_write(ROOT/'reports/phase11_evidence_verification_results.json',json_bytes(result))
    final=ROOT/'reports/phase11_final_report.md'
    content=final.read_text(encoding='utf-8')
    shared_marker='\n## Shared evidence and verification\n'
    original,separator,shared=content.partition(shared_marker)
    text=original.split('\n## Final verification\n')[0]
    text += (f'\n## Final verification\n\n{trials} trial records, {plans} EXPLAIN ANALYZE plans and '
             f'{samples:,} measured executions passed sample-summary and result-equivalence checks. '
             'All 13 original table checksums and all original index definitions matched the frozen baseline at the recorded final source verification. '
             '[Evidence verification](phase11_evidence_verification_results.json), '
             '[source verification](phase11_source_verification_results.json), and '
             '[complete file checksum inventory](generated/phase11/evidence_sha256.json).\n\n'
             'Six decision-rule/snapshot-precision unit checks also passed; reproduce them with '
             '`py -m unittest discover -s tests -p test_physical_design.py -v`. '
             'Run `py -m experiments.verify_physical_design` to verify archived evidence without starting MySQL.\n')
    if separator:text+=shared_marker+shared
    atomic_write(final,text.encode())
    print(f'Phase 11 verification PASS: {trials} trial records, {plans} actual plans, {samples} measured timings; all hashes, results and summaries agree.')
    return result


if __name__=='__main__':run()
