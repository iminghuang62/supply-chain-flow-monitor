"""Phase 10.2-10.9: saved SQL, independent reference checks and final selection.

py -m queries.workload --step 2
py -m queries.workload                 # all numbered steps, including Q1
"""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, localcontext, ROUND_HALF_UP
import json

from analytics.explore_monthly_mart import csv_bytes
from analytics.phase9_common import digest, load_run
from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.mysql_connection import connect_project_database
from pipeline.scope import ROOT, load_frozen_scope
from pipeline.date_range import month_range


SQL = {2:"02_country_dependency.sql",3:"03_yoy_declines.sql",4:"04_persistent_declines.sql",
       5:"05_port_diversification.sql",6:"06_ranked_anomalies.sql",7:"07_forecast_differences.sql",
       "3facts":"validation/03_yoy_declines_facts.sql"}
NOTES = {
 2:{"question":"Which commodities depend most on one origin country within the selected ports and months?",
    "sources":"trade_flows, ports, commodities, countries, time_periods",
    "joins":"Facts join each dimension once by foreign key; no mart join.",
    "grouping":"Sum USD by HS2-country across selected ports/months; window totals and deterministic largest-country selection.",
    "filters":"Inclusive range, optional port/HS2, positive commodity total, one leading country per HS2, bound row limit.",
    "sorting":"Largest-country share descending, total USD descending, HS2 code.",
    "units":"USD and percent of observed selected-country import value.",
    "missing_zero":"Missing countries are not zero-filled; observed zero countries count; all-zero commodity shares are undefined and excluded."},
 3:{"question":"Which observed port-HS2 months have the largest year-over-year percentage import-value declines?",
    "sources":"Preferred: port_commodity_monthly and its dimensions; validation draft: aggregated trade_flows and dimensions.",
    "joins":"Exact same port/HS2 and calendar month index minus 12; dimension joins are one-to-one.",
    "grouping":"Mart is already monthly; the fact draft first sums observed countries by port-HS2-month.",
    "filters":"Displayed date range, optional port/HS2, positive base and negative USD change; base may precede display range.",
    "sorting":"YoY percent ascending, USD change ascending, port, HS2, period; bound row limit.",
    "units":"USD change and percentage change from same month one year earlier.",
    "missing_zero":"Missing current/base months are omitted; zero bases have undefined percentages; positive base to observed zero is -100%."},
 4:{"question":"Which port-HS2 series have maximal runs of at least three consecutive months of YoY declines?",
    "sources":"Validated monthly mart and dimensions; identical Q3 calendar-change CTE.",
    "joins":"Same exact-calendar YoY self-join as Q3, then gaps/islands grouping by calendar index minus row number.",
    "grouping":"Port-HS2 and maximal consecutive decline island; return start, end, length, worst/mean monthly percentages.",
    "filters":"Runs wholly inside selected range; optional port/HS2; minimum_streak >=3; bound row limit.",
    "sorting":"Run length descending, worst percentage ascending, port, HS2 and start.",
    "units":"Calendar months and unweighted monthly YoY percentage summaries.",
    "missing_zero":"A missing or non-declining month breaks a run. Missing months are not bridged; zero bases do not form declines."},
 5:{"question":"Which ports are most diversified by observed origin-country or commodity import-value shares?",
    "sources":"trade_flows, ports, countries, commodities, time_periods",
    "joins":"Each fact joins each dimension once; country/commodity selector is an application-validated enum.",
    "grouping":"Sum USD by port-category, then calculate port HHI, inverse HHI, counts and largest category share.",
    "filters":"Inclusive range, optional port/HS2, positive port total, one dimension per invocation, bound row limit.",
    "sorting":"HHI ascending, positive categories descending, USD total descending, port code.",
    "units":"USD; dimensionless HHI on 0-1 scale and effective count; largest-category percent.",
    "missing_zero":"Observed zero categories count as observed but have zero share. Missing categories are not invented; zero-total ports excluded as undefined."},
 6:{"question":"What are the highest-ranked flagged anomalies for one selected month and explicit model version?",
    "sources":"flow_anomalies, flow_forecasts, port_commodity_monthly, ports, commodities, time_periods",
    "joins":"Anomaly -> forecast -> summary -> dimensions; no country-level fanout.",
    "grouping":"None: one stored anomaly per forecast.",
    "filters":"Explicit model_version and selected_ym, flagged only, optional port/HS2, bound row limit.",
    "sorting":"Absolute signed score descending, absolute USD residual descending, port, HS2, period, forecast ID.",
    "units":"USD snapshot/prediction/residual; signed dimensionless training-error score; UTC scored_at.",
    "missing_zero":"Use historical actual snapshot even when zero; show current actual/revision flag separately. Unscored forecasts are not assigned zero anomaly scores."},
 7:{"question":"Which forecasts have the largest absolute USD differences from their recorded actuals, with model version?",
    "sources":"flow_forecasts, monthly mart, optional flow_anomalies and three dimensions",
    "joins":"Forecast -> summary -> dimensions; LEFT JOIN unique anomaly.forecast_id preserves unscored forecasts without multiplying rows.",
    "grouping":"None: one forecast row for the explicit version.",
    "filters":"Explicit model_version, inclusive range, optional port/HS2, bound row limit.",
    "sorting":"Absolute USD difference descending, port, HS2, period, forecast ID.",
    "units":"USD actual/prediction/difference/bounds and UTC forecast scoring time.",
    "missing_zero":"Prefer historical scored snapshot including zero; unscored rows use observed live mart actual labelled live_mart_unscored. Revision flags prevent silent substitution."}}


def quant(numerator,denominator=1):
    with localcontext() as context:
        context.prec=65
        return (Decimal(numerator)/Decimal(denominator)).quantize(Decimal('0.000000000001'),rounding=ROUND_HALF_UP)


def execute_query(c,key,params,*,columns=False):
    with c.cursor(dictionary=True) as cur:
        cur.execute((ROOT/'queries'/SQL[key]).read_text(encoding='utf-8'),params)
        result=cur.fetchall(); names=[r[0] for r in cur.description]
    return (result,names) if columns else result


def read_data(c,include_models=True):
    data={}
    with c.cursor(dictionary=True) as cur:
        cur.execute("""SELECT p.port_code,p.port_name,h.hs2_code,h.hs2_description,c.country_code,c.country_name,
            CONCAT(t.report_year,'-',LPAD(t.report_month,2,'0')) AS period,
            t.report_year*100+t.report_month AS ym,t.report_year*12+t.report_month AS month_index,
            f.general_import_value_usd AS value_usd FROM trade_flows f
            JOIN ports p USING(port_id) JOIN commodities h USING(commodity_id)
            JOIN countries c USING(country_id) JOIN time_periods t USING(period_id)""")
        data['facts']=cur.fetchall()
        cur.execute("""SELECT m.summary_id,p.port_code,p.port_name,h.hs2_code,h.hs2_description,
            CONCAT(t.report_year,'-',LPAD(t.report_month,2,'0')) AS period,
            t.report_year*100+t.report_month AS ym,t.report_year*12+t.report_month AS month_index,
            m.total_general_import_value AS value_usd FROM port_commodity_monthly m
            JOIN ports p USING(port_id) JOIN commodities h USING(commodity_id) JOIN time_periods t USING(period_id)""")
        data['mart']=cur.fetchall()
        data['forecasts'],data['anomalies']=[],[]
        if include_models:
            cur.execute('SELECT * FROM flow_forecasts'); data['forecasts']=cur.fetchall()
            cur.execute('SELECT * FROM flow_anomalies'); data['anomalies']=cur.fetchall()
    for r in data['facts']+data['mart']: r['value_usd']=int(r['value_usd'])
    return data


def selected(row,p,dates=True):
    return ((p['port_code'] is None or row['port_code']==p['port_code'])
            and (p['hs2_code'] is None or row['hs2_code']==p['hs2_code'])
            and (not dates or p['start_ym']<=row['ym']<=p['end_ym']))


def monthly_changes(data,p):
    lookup={(r['port_code'],r['hs2_code'],r['month_index']):r for r in data['mart']}
    result=[]
    for r in data['mart']:
        base=lookup.get((r['port_code'],r['hs2_code'],r['month_index']-12))
        if not selected(r,p) or not base or base['value_usd']<=0 or r['value_usd']>=base['value_usd']: continue
        result.append({**{k:r[k] for k in ('port_code','port_name','hs2_code','hs2_description','period')},
                       'base_period':base['period'],'import_value_usd':r['value_usd'],
                       'prior_year_import_value_usd':base['value_usd'],
                       'yoy_change_usd':r['value_usd']-base['value_usd'],
                       'yoy_growth_pct':quant((r['value_usd']-base['value_usd'])*100,base['value_usd'])})
    return sorted(result,key=lambda r:(r['yoy_growth_pct'],r['yoy_change_usd'],r['port_code'],r['hs2_code'],r['period']))


def oracle(key,p,data):
    result=[]
    if key==2:
        groups=defaultdict(lambda:defaultdict(int)); labels={}; names={}
        for r in data['facts']:
            if selected(r,p):
                groups[r['hs2_code']][r['country_code']]+=r['value_usd']
                labels[r['hs2_code']]=r['hs2_description']; names[r['country_code']]=r['country_name']
        for hs,values in groups.items():
            total=sum(values.values())
            if total==0: continue
            leader=min(values,key=lambda code:(-values[code],code)); top=values[leader]
            result.append({'hs2_code':hs,'hs2_description':labels[hs],'total_import_value_usd':total,
                           'observed_country_count':len(values),'positive_country_count':sum(v>0 for v in values.values()),
                           'top_country_code':leader,'top_country_name':names[leader],'top_country_value_usd':top,
                           'top_country_share_pct':quant(top*100,total),'top_country_tie_count':sum(v==top for v in values.values())})
        result.sort(key=lambda r:(-r['top_country_share_pct'],-r['total_import_value_usd'],r['hs2_code']))
    elif key==3: result=monthly_changes(data,p)
    elif key==4:
        groups=defaultdict(list)
        for r in monthly_changes(data,p): groups[(r['port_code'],r['hs2_code'])].append(r)
        for entries in groups.values():
            run=[]
            def flush():
                if len(run)<p['minimum_streak']: return
                first=run[0]
                result.append({**{k:first[k] for k in ('port_code','port_name','hs2_code','hs2_description')},
                               'decline_start':first['period'],'decline_end':run[-1]['period'],'consecutive_months':len(run),
                               'worst_yoy_growth_pct':min(r['yoy_growth_pct'] for r in run),
                               'mean_yoy_growth_pct':quant(sum(r['yoy_growth_pct'] for r in run),len(run))})
            for r in sorted(entries,key=lambda r:r['period']):
                idx=int(r['period'][:4])*12+int(r['period'][5:])
                if run:
                    previous=int(run[-1]['period'][:4])*12+int(run[-1]['period'][5:])
                    if idx!=previous+1: flush(); run=[]
                run.append(r)
            flush()
        result.sort(key=lambda r:(-r['consecutive_months'],r['worst_yoy_growth_pct'],r['port_code'],r['hs2_code'],r['decline_start']))
    elif key==5:
        groups=defaultdict(lambda:defaultdict(int)); names={}
        for r in data['facts']:
            if selected(r,p):
                category=r['country_code'] if p['diversification_dimension']=='country' else r['hs2_code']
                groups[r['port_code']][category]+=r['value_usd']; names[r['port_code']]=r['port_name']
        for port,values in groups.items():
            total=sum(values.values()); squares=sum(v*v for v in values.values())
            if total==0: continue
            result.append({'port_code':port,'port_name':names[port],'diversification_dimension':p['diversification_dimension'],
                           'total_import_value_usd':total,'observed_category_count':len(values),
                           'positive_category_count':sum(v>0 for v in values.values()),'hhi_0_to_1':quant(squares,total*total),
                           'effective_category_count':quant(total*total,squares),'largest_category_share_pct':quant(max(values.values())*100,total)})
        result.sort(key=lambda r:(r['hhi_0_to_1'],-r['positive_category_count'],-r['total_import_value_usd'],r['port_code']))
    elif key in (6,7):
        mart={r['summary_id']:r for r in data['mart']}; anomalies={r['forecast_id']:r for r in data['anomalies']}
        for f in data['forecasts']:
            r=mart[f['summary_id']]; a=anomalies.get(f['forecast_id'])
            if f['model_version']!=p['model_version'] or not selected(r,p,dates=key==7): continue
            labels={k:r[k] for k in ('port_code','port_name','hs2_code','hs2_description','period')}
            if key==6:
                if r['ym']!=p['selected_ym'] or not a or not a['is_anomaly']: continue
                result.append({'anomaly_id':a['anomaly_id'],'forecast_id':f['forecast_id'],'summary_id':r['summary_id'],**labels,
                               'model_version':f['model_version'],'actual_value_snapshot':a['actual_value_snapshot'],
                               'current_actual_usd':r['value_usd'],'actual_revised':int(a['actual_value_snapshot']!=r['value_usd']),
                               'predicted_value':f['predicted_value'],'residual_usd':a['residual'],'anomaly_score':a['anomaly_score'],
                               'direction':a['direction'],'scored_at':a['scored_at']})
            else:
                actual=a['actual_value_snapshot'] if a else r['value_usd']
                result.append({'forecast_id':f['forecast_id'],'summary_id':r['summary_id'],**labels,'model_version':f['model_version'],
                               'actual_source':'scored_snapshot' if a else 'live_mart_unscored','actual_value_usd':actual,
                               'current_actual_usd':r['value_usd'],'actual_revised':int(a is not None and actual!=r['value_usd']),
                               'predicted_value':f['predicted_value'],'difference_usd':actual-f['predicted_value'],
                               'prediction_lower_bound':f['prediction_lower_bound'],'prediction_upper_bound':f['prediction_upper_bound'],
                               'forecast_scored_at':f['scored_at']})
        if key==6: result.sort(key=lambda r:(-abs(r['anomaly_score']),-abs(r['residual_usd']),r['port_code'],r['hs2_code'],r['period'],r['forecast_id']))
        else: result.sort(key=lambda r:(-abs(r['difference_usd']),r['port_code'],r['hs2_code'],r['period'],r['forecast_id']))
    else: raise ValueError('Unknown workload query.')
    return result[:p['row_limit']]


def shared_changes_check():
    def fragment(number):
        text=(ROOT/'queries'/SQL[number]).read_text(encoding='utf-8')
        return text.split('-- BEGIN SHARED_MONTHLY_CHANGE\n')[1].split('-- END SHARED_MONTHLY_CHANGE')[0]
    if fragment(3)!=fragment(4): raise ValueError('Q4 has drifted from the shared Q3 calendar-change logic.')


def regeneration_command(number,parameters):
    """PowerShell command reproducing recorded filters without ignored metadata."""
    def quote(value):return "'"+str(value).replace("'","''")+"'"
    p=parameters
    command=f'py -m queries.workload --step {number}'
    for key,flag in [('port_code','--port-code'),('hs2_code','--hs2-code')]:
        if p.get(key) is not None:command+=' '+flag+' '+quote(p[key])
    for key,flag in [('start_ym','--start-month'),('end_ym','--end-month')]:
        value=p[key];command+=f' {flag} {value//100:04d}-{value%100:02d}'
    command+=f" --row-limit {p['row_limit']}"
    if number==4:command+=f" --minimum-streak {p['minimum_streak']}"
    if number==6:
        value=p['selected_ym'];command+=f' --month {value//100:04d}-{value%100:02d}'
    if number in (6,7):command+=' --model-version '+quote(p['model_version'])
    return command


def run_step(number,params,data=None,c=None):
    from dotenv import load_dotenv
    scope=load_frozen_scope()
    if (params['diversification_dimension'] not in ('country','commodity') or not 1<=params['row_limit']<=100000
            or params['minimum_streak']<3 or not 1<=len(params['model_version'])<=100): raise ValueError('Invalid workload parameters.')
    def period(ym):
        return f'{ym//100:04d}-{ym%100:02d}'
    dates=month_range(period(params['start_ym']),period(params['end_ym']))
    if (any(m not in scope.months for m in dates) or period(params['selected_ym']) not in scope.months
            or params['port_code'] is not None and params['port_code'] not in scope.ports
            or params['hs2_code'] is not None and params['hs2_code'] not in scope.hs2_codes):
        raise ValueError('Query parameters lie outside the frozen scope.')
    own=c is None
    if own:
        load_dotenv(ROOT/'.env',override=False); c=connect_project_database()
        c.start_transaction(isolation_level='REPEATABLE READ',consistent_snapshot=True,readonly=True)
    try:
        data=read_data(c,include_models=number in (6,7)) if data is None else data
        ports,commodities,countries,months=set(scope.ports),set(scope.hs2_codes),set(scope.country_codes),set(scope.months)
        if any(r['port_code'] not in ports or r['hs2_code'] not in commodities or r['country_code'] not in countries
               or r['period'] not in months for r in data['facts']):
            raise ValueError('Raw query population differs from the frozen scope.')
        shared_changes_check()
        variants=[params]
        if number==5: variants=[dict(params,diversification_dimension=d) for d in ('country','commodity')]
        outputs=[]
        source_comparison=None
        for variant in variants:
            actual,columns=execute_query(c,number,variant,columns=True)
            expected=oracle(number,variant,data)
            if actual!=expected:
                first=next(((a,b) for a,b in zip(actual,expected) if a!=b),None)
                raise ValueError(f'Q{number} differs from independent reference: {first}; lengths {len(actual)}/{len(expected)}')
            suffix='_'+variant['diversification_dimension'] if number==5 else ''
            path=ROOT/f'reports/generated/phase10/step_{number}/checked_output{suffix}.csv'
            if actual: content=csv_bytes(actual)
            else:
                import csv,io
                out=io.StringIO(newline=''); csv.writer(out).writerow(columns); content=out.getvalue().encode()
            atomic_write(path,content)
            outputs.append({'parameters':variant,'rows':len(actual),'path':path.relative_to(ROOT).as_posix(),
                            'sha256':digest(content),'checked_example':json.loads(json.dumps(actual[:3],default=str))})
        if number==3:
            full=dict(params,row_limit=100000)
            facts=execute_query(c,'3facts',full); mart=execute_query(c,3,full)
            if facts!=mart or mart!=oracle(3,full,data): raise ValueError('Q3 full fact-versus-mart comparison failed.')
            atomic_write(ROOT/'reports/generated/phase10/step_3/all_declines.csv',csv_bytes(mart) if mart else b'period\r\n')
            source_comparison={'compared_declines':len(mart),'mismatches':0,'preferred_source':'validated mart',
                               'fact_sql_sha256':digest((ROOT/'queries'/SQL['3facts']).read_bytes())}
    finally:
        if own: c.rollback(); c.close()
    result={'phase':f'10.{number}','status':'complete','checked_at_utc':datetime.now(timezone.utc).isoformat(),
            'read_only':True,'scope_sha256':scope.sha256,'sql_file':'queries/'+SQL[number],
            'sql_sha256':digest((ROOT/'queries'/SQL[number]).read_bytes()),'notes':NOTES[number],
            'validation':'exact rows and ordering match independent Python grouping/ranking over raw database tables',
            'outputs':outputs,'source_comparison':source_comparison,'mismatched_rows':0,
            'step10_8':'query notes and edge-case checks recorded as this query was written'}
    atomic_write(ROOT/f'reports/phase10_{number}_query_results.json',json_bytes(result))
    report=[f'# Phase 10.{number}: Q{number}', '', '**Complete: saved application SQL and independently checked output.**','']
    report += [f"**{key.replace('_',' ').title()}:** {value}\n" for key,value in NOTES[number].items()]
    report += [f"SQL: [Q{number}](../queries/{SQL[number]}). The query and its result ordering matched independent Python calculations on the same consistent read-only database snapshot.",'']
    for output in outputs:
        report += [f"Parameters: `{json.dumps(output['parameters'])}`.",
                   f"Checked rows: {output['rows']}. [Committed checked examples and parameters](phase10_{number}_query_results.json). "
                   f"Full CSV (local, Git-ignored): `{output['path']}`. "
                   f"Regenerate with `{regeneration_command(number,output['parameters'])}` using the restored validated database. "
                   "This records the exact filters/model version; see `queries/README.md` for prerequisites. "
                   "The command regenerates output from your database, not a download of the historical CSV.",'']
    if source_comparison: report += [f"All {source_comparison['compared_declines']:,} ranked and unranked decline rows match between historical fact aggregation and the validated mart. The mart is the preferred application source; retain the [fact draft](../queries/validation/03_yoy_declines_facts.sql) for reconciliation.",'']
    report += ['The separately recorded disposable-MySQL tests cover missing months, zero denominators, exact calendar joins, decline runs, version filtering and historical actual snapshots. Missing rows are never manufactured as reported zeros. This correctness check makes no unmeasured performance claim. Query notes fulfill 10.8 for this query; the final workload is selected only after all candidates are ready.','',
               'Regenerate in PowerShell using the recorded-parameter commands above. No database rows are modified.','']
    atomic_write(ROOT/f'reports/phase10_{number}_query_report.md','\n'.join(report).encode())
    print(f"Phase 10.{number} PASS: Q{number} saved; {', '.join(str(o['rows']) for o in outputs)} checked output rows; independent reference matches.",flush=True)
    return result


def finalize():
    results=[]
    for n in range(1,8):
        path=ROOT/('reports/phase10_1_trend_results.json' if n==1 else f'reports/phase10_{n}_query_results.json')
        r=json.loads(path.read_bytes())
        if r['status']!='complete' or r.get('mismatched_rows')!=0: raise ValueError(f'Query Q{n} has not passed.')
        if n==1:
            if any(digest((ROOT/path).read_bytes())!=r['query_sha256'][source] for source,path in r['query_files'].items()):
                raise ValueError('Q1 SQL changed after validation.')
        elif digest((ROOT/r['sql_file']).read_bytes())!=r['sql_sha256']: raise ValueError(f'Q{n} SQL changed after validation.')
        if n==3 and digest((ROOT/'queries'/SQL['3facts']).read_bytes())!=r['source_comparison']['fact_sql_sha256']:
            raise ValueError('Q3 fact-based SQL changed after validation.')
        results.append(r)
    tests=json.loads((ROOT/'reports/phase10_query_test_results.json').read_bytes())
    if tests['status']!='pass': raise ValueError('The isolated query edge-case tests must pass.')
    if any(f'test_q{n}_' not in tests['output'] for n in range(2,8)):
        raise ValueError('Edge-case evidence is incomplete for Q2-Q7.')
    for n in range(2,8):
        if set(NOTES[n])!={'question','sources','joins','grouping','filters','sorting','units','missing_zero'}: raise ValueError('Missing query documentation.')
    notes={'phase':'10.8','status':'complete','query_count':7,'documentation':'SQL headers and per-query reports include all required notes and checked examples',
           'isolated_edge_tests':'pass','queries':[1,2,3,4,5,6,7]}
    atomic_write(ROOT/'reports/phase10_8_documentation_results.json',json_bytes(notes))
    documentation=['# Phase 10.8: query notes and sample validation','','**Complete: notes and checks were recorded as each query was written.**','',
                   '| Candidate | Required notes | Checked evidence |','| --- | --- | --- |',
                   '| Q1 | Question, bound parameters, sources, joins, filters, monthly grain, sort, USD/kg units, missing/zero rules | Full fact/mart comparison and selected example |']
    documentation += [f"| Q{n} | All eight structured note fields plus bound parameters | [Checked examples](phase10_{n}_query_results.json) and independent calculation |" for n in range(2,8)]
    documentation += ['', 'The saved SQL headers and per-query reports state exact semantics. Ten disposable-MySQL tests passed, covering absent months, reported zeros, all-NULL weights, undefined denominators, valid -100% declines, calendar streak gaps, diversification, model-version filtering, signed-score ordering, revised actuals and unscored forecasts.','',
                      'Validation drafts are not extra workload questions. Every ranked output has deterministic ties and an explicit limit. Project data was read only.','',
                      '[Test output](phase10_query_test_results.json). Final selection follows in 10.9.','']
    atomic_write(ROOT/'reports/phase10_8_documentation_report.md','\n'.join(documentation).encode())
    selection={'phase':'10.9','status':'complete','selected_query_count':7,'selection_basis':'All seven task-defined application questions are correct and validated; five historical and two model-result queries.',
               'queries':[{'id':f'Q{n}','sql_file':('queries/01_monthly_trend.sql' if n==1 else 'queries/'+SQL[n]),
                           'sql_sha256':digest((ROOT/('queries/01_monthly_trend.sql' if n==1 else 'queries/'+SQL[n])).read_bytes()),
                           'question':('Monthly port-HS2 trend' if n==1 else NOTES[n]['question'])} for n in range(1,8)],
               'validation_companions_count_as_additional_queries':False,'Q5_dimensions':'country and commodity modes of one parameterized query',
               'use_for':['dashboard','physical-design experiments','project report']}
    atomic_write(ROOT/'reports/phase10_final_query_set.json',json_bytes(selection))
    selection_note=['# Phase 10.9: final validated query set','','**Complete: Q1-Q7 selected.**','',
                    'Seven questions cover five historical and two forecast/anomaly uses. All have saved SQL, parameter notes, units, independently checked output and missing/zero checks.','',
                    *[f"- **{r['id']}**: {r['question']} ([SQL](../{r['sql_file']}))." for r in selection['queries']], '',
                    'Q5 has country and commodity modes in one SQL file. Q1/Q3 validation drafts do not add to the count. SQL hashes are recorded in the [selected query set](phase10_final_query_set.json).','',
                    'The set supports the dashboard, physical-design experiments and report. Those later deliverables and performance measurements are not claimed complete.','']
    atomic_write(ROOT/'reports/phase10_9_selection_report.md','\n'.join(selection_note).encode())
    body=['# Phase 10: Application SQL Workload','','**Complete: seven saved, validated application queries.**','',
          '| Step | Query or deliverable | Evidence |','| --- | --- | --- |',
          '| 10.1 | Q1 monthly port-HS2 trends | [Report](phase10_1_trend_report.md) |']
    body += [f"| 10.{n} | Q{n}: {NOTES[n]['question']} | [Report](phase10_{n}_query_report.md) |" for n in range(2,8)]
    body += ['| 10.8 | Parameters, sources, joins, filters, grouping, sorting, units and missing/zero rules documented per query | [Documentation check](phase10_8_documentation_report.md) |',
             '| 10.9 | Final set: Q1-Q7, five historical and two model-result questions | [Selection report](phase10_9_selection_report.md), [query set](phase10_final_query_set.json) |','',
             'Q1 and Q3 use the validated mart after full fact-versus-mart comparisons. Q4 reuses the exact Q3 calendar-change CTE and requires at least three consecutive months; missing months break runs. Q2 and Q5 retain country-level facts. Q6 ranks absolute signed anomaly scores; Q7 ranks absolute USD differences. Both require an explicit model version and preserve historical actual snapshots.','',
             'All saved outputs and deterministic ordering matched independent Python calculations. Zero totals and zero denominators remain undefined rather than synthetic zero shares/growth. A zero actual remains observed. Q5 country and commodity modes are one parameterized query; fact validation drafts do not increase the final count.','',
             'The queries are selected for the dashboard, physical-design experiments and report. Selection is based on task coverage and correctness; no index, performance or dashboard-completion claim is made here. True/false anomaly labels remain unverified as documented in Phase 9.','',
             '## Repeat in PowerShell','','```powershell','py -m queries.workload',
             'py tests/run_mart_checks.py --mysqld "C:\\Program Files\\MySQL\\MySQL Server 26.7\\bin\\mysqld.exe" --pattern test_phase10_queries.py','```','',
             'The first command executes 10.1-10.7 in order, verifies notes/tests for 10.8, and records the seven-query selection for 10.9. Use `--step N` for one numbered step. Parameters and exact checked examples are in each JSON result. Queries only read the project database; edge cases are tested on a separate disposable server.','']
    atomic_write(ROOT/'reports/phase10_final_report.md','\n'.join(body).encode())
    print('Phase 10.8 PASS: all query notes/checks recorded. Phase 10.9 complete: seven queries selected.',flush=True)
    return selection


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--step',type=int,choices=range(1,10))
    parser.add_argument('--port-code')
    parser.add_argument('--hs2-code')
    parser.add_argument('--start-month',default='2019-01')
    parser.add_argument('--end-month',default='2025-12')
    parser.add_argument('--month',default='2025-03')
    parser.add_argument('--model-version')
    parser.add_argument('--row-limit',type=int,default=20)
    parser.add_argument('--minimum-streak',type=int,default=3)
    args=parser.parse_args()
    if args.step in (8,9): finalize(); return
    if args.step in (None,1):
        from queries.monthly_trend import run
        run(port=args.port_code or '2704',hs2=args.hs2_code or '84',start=args.start_month,end=args.end_month)
        if args.step==1:return
    if args.model_version:
        version=args.model_version
    elif args.step in (2,3,4,5):
        version='not_used_for_historical_query'
    else:
        _,_,pairs=load_run()
        version=pairs[0]['main']['model_version']
    p={'port_code':args.port_code,'hs2_code':args.hs2_code,'start_ym':int(args.start_month.replace('-','')),
       'end_ym':int(args.end_month.replace('-','')),'row_limit':args.row_limit,'minimum_streak':args.minimum_streak,
       'diversification_dimension':'country','selected_ym':int(args.month.replace('-','')),'model_version':version}
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env',override=False); c=connect_project_database()
    try:
        c.start_transaction(isolation_level='REPEATABLE READ',consistent_snapshot=True,readonly=True)
        data=read_data(c,include_models=args.step is None or args.step in (6,7))
        for number in ([args.step] if args.step else range(2,8)):run_step(number,p,data,c)
    finally:c.rollback();c.close()
    if args.step is None:finalize()


if __name__=='__main__':main()
