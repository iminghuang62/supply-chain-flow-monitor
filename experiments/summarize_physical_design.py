"""Interpret saved Phase 11 plans/timings and chart measured evidence only.

Run after experiments.physical_design has shut down the lab server.
"""

import gzip
import json
from pathlib import Path

from experiments.physical_design import BASE, load_snapshot, cases
from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.scope import ROOT


def append(number,body):
    path=ROOT/f"reports/phase11_{number}_report.md"
    marker="\n## Observations from the saved measurements\n"
    content=path.read_text(encoding="utf-8").split(marker)[0]
    atomic_write(path,(content+marker+"\n"+body+"\n").encode())


def plan_excerpt(entry):
    lines=(ROOT/entry["plan_path"]).read_text(encoding="utf-8").splitlines()
    access=[line.strip() for line in lines if ("lookup on f " in line or "scan on f " in line
            or "lookup on a " in line or "scan on a " in line or "lookup on m " in line or "scan on m " in line)]
    sorts=[line.strip() for line in lines if "-> Sort:" in line]
    if not access:access=[line.strip() for line in lines if "index" in line.lower() or "table scan" in line.lower()]
    return "\n".join((access[:3]+sorts[:1]))


def run():
    latest=json.loads((BASE/"latest_run.json").read_bytes())
    folder=ROOT/latest["directory"]
    snapshot,manifest=load_snapshot()
    if snapshot.relative_to(ROOT).as_posix()!=latest["snapshot"]:raise ValueError("Latest run and frozen snapshot differ.")
    results={n:json.loads((ROOT/f"reports/phase11_{n}_results.json").read_bytes())["designs"] for n in (2,3,4,5)}
    lookup={n:{r["design"]:r for r in group} for n,group in results.items()}
    def ms(stage,design,case):return lookup[stage][design]["cases"][case]["median_seconds"]*1000
    s2=["The following numbers are measured warmed execute-and-fetch medians; plan excerpts are separate instrumented executions.",""]
    for design in ("baseline","fact_pc","fact_pcp","fact_cpp","baseline_after"):
        entry=lookup[2][design]["cases"]["facts_point"]
        s2 += [f"### {design}: {ms(2,design,'facts_point'):.2f} ms for the port-HS2 fact trend", "```text",plan_excerpt(entry),"```",""]
    s2 += ["The required-only plan reads the commodity index then filters port. The port/commodity candidates reduce unrelated fact reads. The three-column candidate can drive from ordered time periods and seek port, commodity and period together, whereas the two-column candidate still joins calendar rows for the selected facts. The actual saved loops and sort nodes, rather than index names alone, establish these differences.","",
           f"Commodity-only median: required {ms(2,'baseline','facts_commodity'):.2f} ms, commodity-first alternative {ms(2,'fact_cpp','facts_commodity'):.2f} ms. A column-order alternative can improve one case and regress another; the retention rule checks both. Added mart prefixes duplicate the protected unique key and are rejected even if small timing variations appear."]
    append(2,"\n".join(s2))
    s3=[]
    for design in ("baseline","baseline_after","signed_only","absolute_only","together_absolute"):
        entry=lookup[3][design]["cases"]["anomaly_march"]
        s3 += [f"### {design}: March median {ms(3,design,'anomaly_march'):.2f} ms", "```text",plan_excerpt(entry),"```",""]
    s3 += ["The required-only controls changed join order: the initial plan starts with forecasts and probes anomalies; the later control starts by filtering anomalies before looking up forecasts. Thus part of the elapsed-time change occurs without any new index. Refreshed sampled estimates can alter that choice; cache/load variability is also not excluded. The result is not evidence that an unused month or version index caused the gain.","",
           "The anomaly expression-index plan uses its is_anomaly prefix to retrieve flagged rows, but the complete ABS(score)/ABS(residual)/cross-table tie ordering still has a Sort node. A signed-score index and the expression index both provide filtering access here; do not claim that either eliminates the full leaderboard sort. Candidates not used in a material-gain plan are excluded by the conservative attribution check."]
    append(3,"\n".join(s3))
    s4=["| Design | Case | Fact median ms | Mart median ms | Fact/mart latency ratio |",
        "| --- | --- | ---: | ---: | ---: |"]
    for design in ("baseline","fact_support","baseline_after"):
        for case in ("point_full","all_year","all_full"):
            fact=ms(4,design,"facts_"+case);mart=ms(4,design,"mart_"+case)
            s4.append(f"| {design} | {case} | {fact:.2f} | {mart:.2f} | {fact/mart:.2f} |")
    s4 += ["",f"The broad comparison reads a frozen population of {manifest['tables']['trade_flows']['rows']:,} facts versus {manifest['tables']['port_commodity_monthly']['rows']:,} preaggregated summaries. All output hashes match. The mart avoids repeated country summation and works on a smaller input, at the separate cost of storing and refreshing summaries. Client transfer/decoding still matters when returning 25,200 labeled rows; EXPLAIN instrumented server time is not interchangeable with end-to-end medians.",""]
    for design,case in (("baseline","facts_all_full"),("fact_support","facts_all_full"),("baseline","mart_all_full")):
        s4 += [f"### {design}, {case}","```text",plan_excerpt(lookup[4][design]["cases"][case]),"```",""]
    append(4,"\n".join(s4))
    def rows(table):
        with gzip.open(snapshot/(table+".jsonl.gz"),"rt",encoding="utf-8") as f:
            for line in f:yield json.loads(line)
    cols={t:{name:i for i,name in enumerate(meta["columns"])} for t,meta in manifest["tables"].items()}
    port_map={r[cols['ports']['port_id']]:r[cols['ports']['port_code']] for r in rows('ports')}
    period_map={r[cols['time_periods']['period_id']]:r[cols['time_periods']['report_year']]*100+r[cols['time_periods']['report_month']] for r in rows('time_periods')}
    parameters=cases(manifest);count={name:0 for name in ("all_full","all_year","all_month","point_month")}
    for row in rows('trade_flows'):
        ym=period_map[row[cols['trade_flows']['period_id']]];port=port_map[row[cols['trade_flows']['port_id']]]
        for name in count:
            p=parameters[name]
            if p['start_ym']<=ym<=p['end_ym'] and (p['port_code'] is None or port==p['port_code']):count[name]+=1
    s5=["Qualifying fact counts were calculated independently from the frozen snapshot, outside all timing intervals.","",
        "| Filter case | Qualifying facts | Fraction of facts | Baseline ms | Period-first ms | Port-first ms |",
        "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for case,n in count.items():
        s5.append(f"| {case} | {n:,} | {n/manifest['tables']['trade_flows']['rows']:.3%} | {ms(5,'baseline',case):.2f} | {ms(5,'period_first',case):.2f} | {ms(5,'port_first',case):.2f} |")
    s5 += ["","The selected-port/month case can use the protected fact business key after resolving dimension IDs. Extra port-first or period-first composites are not automatically better: Q2 also groups by country/commodity and performs window ranking, materialization and sorting. Small dimension scans are not by themselves a performance defect. The measured filter reductions change work substantially even where the trial index is unused.",""]
    for design in ("baseline","period_first","port_first"):
        s5 += [f"### {design}, selected port/month", "```text",plan_excerpt(lookup[5][design]["cases"]["point_month"]),"```",""]
    append(5,"\n".join(s5))
    decisions=json.loads((folder/"decisions.json").read_bytes())
    used=[d for d in decisions['decisions'] if d['supported']]
    s7=[f"Plan-attributed candidate designs passing their individual tests: `{[(d['stage'],d['design']) for d in used]}`.",
        f"Final optional indexes after the combined workload check: `{decisions['retained_optional_indexes']}`.",
        f"Combined regression cases: `{decisions['combined_regressions']}`.","",
        "The source database retains its original required indexes and data. Trial successes and final retained choices are distinct: an isolated improvement is not sufficient when the combined workload regresses. Before/after controls and all original plans remain available, including the earlier combination that failed validation. No source production index was installed by this experiment.","",
        "### Paired follow-up control and supported combination", "",
        "| Case | Required control ms | Combined candidate ms | Difference ms (positive improves) |",
        "| --- | ---: | ---: | ---: |"]
    for name,entry in decisions['combined_design']['cases'].items():
        before=decisions['combined_baseline']['cases'][name]['median_seconds']*1000
        after=entry['median_seconds']*1000
        s7.append(f"| {name} | {before:.3f} | {after:.3f} | {before-after:.3f} |")
    s7 += ["", "The follow-up control was slower than the original pass across several cases. Keep each candidate paired with its own pass's control; do not mix absolute timings across passes. Anomaly gains were smaller in the follow-up than in the isolated first-pass trials and are not a universal speed guarantee. The retained lab combination satisfies the stated no-material-regression check; production adoption still needs validation under its actual load."]
    append(7,"\n".join(s7))
    atomic_write(folder/"join_selectivity_counts.json",json_bytes(count))
    plot(results,folder)
    final=ROOT/"reports/phase11_final_report.md"
    text=final.read_text(encoding='utf-8').split('\n## Measured highlights\n')[0]
    text += ("\n## Measured highlights\n\n"
             f"The point fact trend measured {ms(2,'baseline','facts_point'):.2f} ms with required indexes and "
             f"{ms(2,'fact_pcp','facts_point'):.2f} ms with the port/commodity/period index; the required mart query was "
             f"{ms(2,'baseline','mart_point'):.2f} ms. For broad full-range output, required fact aggregation was "
             f"{ms(4,'baseline','facts_all_full')/1000:.3f} seconds versus {ms(4,'baseline','mart_all_full')/1000:.3f} seconds from the mart. "
             "These are local warmed medians, not universal speed guarantees. The saved reports include access rows/loops, join-order changes, "
             "sorts, selectivity counts, index pages and build costs.\n\n"
             f"[Measured comparison figure](../{(folder/'comparison.png').relative_to(ROOT).as_posix()}). "
             "Regenerate interpretation without rerunning timings: `py -m experiments.summarize_physical_design`.\n")
    atomic_write(final,text.encode())
    print('Saved measured plan interpretations, selectivity counts and comparison figure.')


def plot(results,folder):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    panels=[(2,'facts_point','Port-HS2 trend from facts'),(3,'anomaly_march','March anomaly leaderboard'),
            (4,'facts_all_full','Full-range fact aggregation'),(5,'point_month','Country detail: one port/month')]
    fig,axes=plt.subplots(2,2,figsize=(13,9))
    for ax,(stage,case,title) in zip(axes.flat,panels):
        entries=results[stage]
        values=[[t*1000 for t in r['cases'][case]['samples_seconds']] for r in entries]
        ax.boxplot(values,tick_labels=[r['design'] for r in entries],showfliers=True)
        ax.set(title=title,ylabel='Warmed execute + fetch (ms)')
        ax.tick_params(axis='x',rotation=40,labelsize=8)
        ax.grid(axis='y',alpha=.2)
    fig.suptitle('Phase 11 original comparison pass | 7 samples per case; required-only controls before and after')
    fig.tight_layout(rect=(0,0,1,.96));fig.savefig(folder/'comparison.png',dpi=140);plt.close(fig)


if __name__=='__main__':run()
