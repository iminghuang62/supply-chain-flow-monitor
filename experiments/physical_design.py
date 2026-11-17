r"""Phase 11: freeze source, then benchmark indexes on a separate MySQL server.

py -m experiments.physical_design freeze
py -m experiments.physical_design run --mysqld "C:\Program Files\MySQL\MySQL Server 26.7\bin\mysqld.exe"
"""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import re
import socket
import statistics
import subprocess
import sys
import time

import mysql.connector

from analytics.phase9_common import digest, immutable, serializable
from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.mysql_connection import connect_project_database
from pipeline.mysql_runtime import isolated_mysql_socket
from pipeline.scope import ROOT


BASE = ROOT / "reports/generated/phase11"
LAB_DATABASE = "phase11_lab"
WARMUPS = 2
REPEATS = 7
SEED = 20261114
SETTINGS = ["version", "version_comment", "sql_mode", "innodb_buffer_pool_size",
            "innodb_page_size", "optimizer_switch", "innodb_stats_persistent",
            "innodb_stats_persistent_sample_pages", "tmp_table_size", "max_heap_table_size",
            "sort_buffer_size", "join_buffer_size", "innodb_flush_log_at_trx_commit",
            "sync_binlog", "character_set_server", "collation_server"]
INDEXES = {
    "fact_pc": ("trade_flows", "p11_fact_pc", "port_id,commodity_id", ["port_id","commodity_id"]),
    "fact_pcp": ("trade_flows", "p11_fact_pcp", "port_id,commodity_id,period_id", ["port_id","commodity_id","period_id"]),
    "fact_cpp": ("trade_flows", "p11_fact_cpp", "commodity_id,port_id,period_id", ["commodity_id","port_id","period_id"]),
    "mart_pc": ("port_commodity_monthly", "p11_mart_pc", "port_id,commodity_id", ["port_id","commodity_id"]),
    "mart_pcp": ("port_commodity_monthly", "p11_mart_pcp", "port_id,commodity_id,period_id", ["port_id","commodity_id","period_id"]),
    "mart_period": ("port_commodity_monthly", "p11_mart_period", "period_id,port_id,commodity_id", ["period_id","port_id","commodity_id"]),
    "forecast_version": ("flow_forecasts", "p11_forecast_version", "model_version,summary_id", ["model_version","summary_id"]),
    "anomaly_signed": ("flow_anomalies", "p11_anomaly_signed", "is_anomaly,anomaly_score DESC,forecast_id", ["is_anomaly","anomaly_score","forecast_id"]),
    "anomaly_abs": ("flow_anomalies", "p11_anomaly_abs", "is_anomaly,(ABS(anomaly_score)) DESC,forecast_id", ["is_anomaly","ABS(anomaly_score)","forecast_id"]),
    "fact_period": ("trade_flows", "p11_fact_period", "period_id,port_id,country_id,commodity_id", ["period_id","port_id","country_id","commodity_id"]),
    "fact_port_period": ("trade_flows", "p11_fact_port_period", "port_id,period_id,country_id,commodity_id", ["port_id","period_id","country_id","commodity_id"]),
}


def identifier(value):
    if not re.fullmatch(r"[A-Za-z0-9_]+",value):
        raise ValueError("Unsafe SQL identifier.")
    return "`"+value+"`"


def scalar_settings(c):
    with c.cursor() as cur:
        cur.execute("SELECT "+",".join("@@"+name for name in SETTINGS))
        return serializable(dict(zip(SETTINGS,cur.fetchone())))


def index_inventory(c):
    with c.cursor() as cur:
        cur.execute("""SELECT table_name,index_name,non_unique,seq_in_index,column_name,collation,expression,index_type,is_visible
            FROM information_schema.statistics WHERE table_schema=DATABASE() ORDER BY table_name,index_name,seq_in_index""")
        entries=cur.fetchall()
    grouped={}
    for table,name,nonunique,seq,column,direction,expression,kind,visible in entries:
        index=grouped.setdefault((table,name),{"table":table,"name":name,"unique":not bool(nonunique),
                                             "columns":[],"directions":[],"expressions":[],"type":kind,"visible":visible})
        index["columns"].append(column);index["directions"].append(direction);index["expressions"].append(expression)
    return list(grouped.values())


def machine():
    result={"platform":platform.platform(),"processor":platform.processor(),"logical_cpus":os.cpu_count(),"python":sys.version}
    if os.name=="nt":
        import ctypes
        class Memory(ctypes.Structure):
            _fields_=[("length",ctypes.c_ulong),("load",ctypes.c_ulong)]+[(name,ctypes.c_ulonglong) for name in
                ("total_physical","available_physical","total_pagefile","available_pagefile","total_virtual","available_virtual","extended")]
        mem=Memory();mem.length=ctypes.sizeof(mem)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            result["physical_memory_bytes"]=mem.total_physical
    return result


def row_line(row):
    return (json.dumps(row,default=str,ensure_ascii=False,separators=(",",":"))+"\n").encode("utf-8")


def report(number,title,body,metadata):
    result={"phase":f"11.{number}","status":"complete","checked_at_utc":datetime.now(timezone.utc).isoformat(),**serializable(metadata)}
    atomic_write(ROOT/f"reports/phase11_{number}_results.json",json_bytes(result))
    atomic_write(ROOT/f"reports/phase11_{number}_report.md",(f"# Phase 11.{number}: {title}\n\n"+body+"\n").encode())
    return result


def freeze():
    from dotenv import load_dotenv
    load_dotenv(ROOT/".env",override=False)
    selection_bytes=(ROOT/"reports/phase10_final_query_set.json").read_bytes()
    selection=json.loads(selection_bytes)
    stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder=BASE/"snapshots"/stamp
    folder.mkdir(parents=True)
    frozen_sql={}
    paths=[q["sql_file"] for q in selection["queries"]]+["queries/validation/01_monthly_trend_facts.sql","queries/validation/03_yoy_declines_facts.sql"]
    for path in paths:
        content=(ROOT/path).read_bytes()
        chosen=next((q for q in selection["queries"] if q["sql_file"]==path),None)
        if chosen and digest(content)!=chosen["sql_sha256"]:
            raise ValueError("Selected Phase 10 SQL changed after validation.")
        immutable(folder/path,content);frozen_sql[path]=digest(content)
    immutable(folder/"query_set.json",selection_bytes)
    c=connect_project_database()
    tables={}
    try:
        c.start_transaction(isolation_level="REPEATABLE READ",consistent_snapshot=True,readonly=True)
        settings=scalar_settings(c)
        inventory=index_inventory(c)
        with c.cursor() as cur:
            cur.execute("SELECT DATABASE(),@@port,@@session.time_zone,@@transaction_isolation")
            database,source_port,zone,isolation=cur.fetchone()
            cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE() AND table_type='BASE TABLE' ORDER BY table_name")
            names=[r[0] for r in cur.fetchall()]
            cur.execute("""SELECT table_name,constraint_name,constraint_type FROM information_schema.table_constraints
                WHERE table_schema=DATABASE() ORDER BY table_name,constraint_name""")
            constraints=cur.fetchall()
        for table in names:
            with c.cursor() as cur:
                cur.execute("SHOW CREATE TABLE "+identifier(table));ddl=cur.fetchone()[1]
                pk=next(i["columns"] for i in inventory if i["table"]==table and i["name"]=="PRIMARY")
                cur.execute("SELECT * FROM "+identifier(table)+" ORDER BY "+",".join(identifier(x) for x in pk))
                columns=[column[0] for column in cur.description]
                count=0;logical=hashlib.sha256()
                path=folder/(table+".jsonl.gz")
                with path.open("wb") as raw,gzip.GzipFile(fileobj=raw,mode="wb",mtime=0) as output:
                    while True:
                        batch=cur.fetchmany(1000)
                        if not batch:break
                        for row in batch:
                            line=row_line(row);output.write(line);logical.update(line);count+=1
            tables[table]={"ddl":ddl,"primary_key":pk,"columns":columns,"rows":count,
                           "logical_sha256":logical.hexdigest(),"compressed_sha256":digest(path.read_bytes())}
            print(f"Frozen {table}: {count:,} rows",flush=True)
    finally:c.rollback();c.close()
    model=json.loads((ROOT/"reports/phase10_6_query_results.json").read_bytes())["outputs"][0]["parameters"]["model_version"]
    common={"port_code":None,"hs2_code":None,"start_ym":201901,"end_ym":202512,"row_limit":20,
            "selected_ym":202503,"model_version":model,"minimum_streak":3,"diversification_dimension":"country"}
    protocol={"warmups":WARMUPS,"measured_repeats":REPEATS,"seed":SEED,
              "timing":"perf_counter around cursor.execute plus full fetchall; excludes hashing, EXPLAIN, DDL and ANALYZE",
              "cache":"warmed, one dedicated server; no cache flushing; same connection and fixed settings",
              "statistics":"ANALYZE TABLE after restore and index changes; persistent stats recorded",
              "order":"baseline first and last; candidate designs shuffled with fixed seed; cases shuffled within measured rounds",
              "equivalence":"every timed/warm result compared to baseline rows by canonical SHA-256",
              "space":"mysql.innodb_index_stats size pages times innodb_page_size after ANALYZE",
              "retention":"no required or redundant indexes removed; optional designs need >=15% and >=1ms median improvement, no >=15% and >=1ms regression; every retained candidate must appear in an improved actual plan",
              "source_mutations":False,"common_parameters":common}
    manifest={"snapshot_id":stamp,"source_database":database,"source_port":source_port,"source_zone":zone,
              "source_isolation":isolation,"settings":settings,"machine":machine(),"tables":tables,
              "baseline_indexes":inventory,"constraints":constraints,"frozen_sql_sha256":frozen_sql,
              "query_set_sha256":digest(selection_bytes),"protocol":protocol}
    manifest["data_sha256"]=digest(json_bytes({t:{"rows":x["rows"],"logical_sha256":x["logical_sha256"]} for t,x in tables.items()}))
    immutable(folder/"manifest.json",json_bytes(manifest))
    atomic_write(BASE/"latest_snapshot.json",json_bytes({"path":folder.relative_to(ROOT).as_posix(),"manifest_sha256":digest(json_bytes(manifest))}))
    body=f"""**Complete:** froze all {len(tables)} source tables, the seven selected Phase 10 queries and both reconciliation companions.

Data SHA-256: `{manifest['data_sha256']}`. Snapshot directory: `{folder.relative_to(ROOT).as_posix()}`.
Counts include {tables['trade_flows']['rows']:,} facts, {tables['port_commodity_monthly']['rows']:,} summaries and {tables['flow_anomalies']['rows']:,} scores. Each table has a deterministic primary-key-ordered row checksum and a compressed snapshot checksum; complete CREATE TABLE definitions are retained.

The inventory records every original index and all primary, unique, foreign-key and CHECK constraint names. All original indexes are protected conservatively. The mart already has UNIQUE(port_id,commodity_id,period_id); the fact key is UNIQUE(port_id,country_id,commodity_id,period_id). Redundant mart-index experiments remain explicit comparisons, not recommendations.

MySQL {settings['version']}, source buffer pool {settings['innodb_buffer_pool_size']} bytes. Machine, SQL mode, optimizer settings, page size, memory settings, statistics settings, query hashes and bound parameters are recorded in `manifest.json`.

## Common procedure

Use a separate local MySQL server of the same binary version and a copied dataset. Match the source buffer-pool size and SQL mode. After each design, refresh statistics, warm each case {WARMUPS} times, capture EXPLAIN ANALYZE, then measure {REPEATS} full execute-and-fetch timings. Fixed-seed case ordering reduces systematic order bias; baseline controls run before and after candidates. Report all samples, median, min/max, returned rows, result hashes, plan text, session access/sort counters, index pages and build time. These are warmed local end-to-end timings, not cold-cache or production throughput tests.

Candidates must preserve result equivalence and every original index. Retention is prespecified: require at least 15% and 1ms median improvement on a tested case, no regression of that size on another case, and reject indexes already covered by a required index prefix. Additional read evidence is required before claiming broad benefit. Write maintenance is discussed; index build time and size are measured, not write throughput.

The source connection is read-only. No source schema, index, row or server setting is changed. Reproduce: `py -m experiments.physical_design freeze`.
"""
    report(1,"frozen workload, index inventory and experiment protocol",body,
           {"snapshot_directory":folder.relative_to(ROOT).as_posix(),"data_sha256":manifest["data_sha256"],
            "table_counts":{t:x["rows"] for t,x in tables.items()},"baseline_indexes":inventory,"protocol":protocol,"source_mutations":False})
    print("Phase 11.1 complete: frozen queries, all tables, indexes, settings and timing protocol.",flush=True)
    return folder,manifest


def load_snapshot():
    latest=json.loads((BASE/"latest_snapshot.json").read_bytes())
    folder=(ROOT/latest["path"]).resolve()
    if not folder.is_relative_to((BASE/"snapshots").resolve()):raise ValueError("Invalid snapshot path.")
    content=(folder/"manifest.json").read_bytes()
    if digest(content)!=latest["manifest_sha256"]:raise ValueError("Snapshot manifest changed.")
    manifest=json.loads(content)
    for path,sha in manifest["frozen_sql_sha256"].items():
        if digest((folder/path).read_bytes())!=sha:raise ValueError("Frozen SQL changed.")
    for table,meta in manifest["tables"].items():
        if digest((folder/(table+".jsonl.gz")).read_bytes())!=meta["compressed_sha256"]:raise ValueError("Frozen table changed.")
    return folder,manifest


def lab_guard(c):
    if c.database!=LAB_DATABASE:raise ValueError("Index mutation allowed only in the isolated Phase 11 database.")


def restore(c,folder,manifest):
    lab_guard(c)
    with c.cursor() as cur:
        cur.execute("SET FOREIGN_KEY_CHECKS=0")
        for table,meta in manifest["tables"].items():cur.execute(meta["ddl"])
        for table,meta in manifest["tables"].items():
            placeholders=",".join(["%s"]*len(meta["columns"]))
            sql="INSERT INTO "+identifier(table)+" ("+",".join(identifier(x) for x in meta["columns"])+") VALUES ("+placeholders+")"
            batch=[]
            with gzip.open(folder/(table+".jsonl.gz"),"rt",encoding="utf-8") as stream:
                for line in stream:
                    batch.append(json.loads(line))
                    if len(batch)==500:cur.executemany(sql,batch);batch=[]
                if batch:cur.executemany(sql,batch)
            c.commit();print(f"Restored {table}: {meta['rows']:,} rows",flush=True)
        cur.execute("SET FOREIGN_KEY_CHECKS=1")
    c.commit()


def verify_data(c,manifest):
    for table,meta in manifest["tables"].items():
        sha=hashlib.sha256();count=0
        with c.cursor() as cur:
            cur.execute("SELECT * FROM "+identifier(table)+" ORDER BY "+",".join(identifier(x) for x in meta["primary_key"]))
            while True:
                batch=cur.fetchmany(1000)
                if not batch:break
                for row in batch:sha.update(row_line(row));count+=1
        if count!=meta["rows"] or sha.hexdigest()!=meta["logical_sha256"]:
            raise ValueError("Copied/final data differs from frozen source: "+table)
    c.rollback()


def protected_indexes(c,manifest):
    current={(i["table"],i["name"]):i for i in index_inventory(c)}
    for original in manifest["baseline_indexes"]:
        actual=current.get((original["table"],original["name"]))
        if actual!=original:raise ValueError("A protected baseline index changed: "+original["name"])


def analyze(c):
    with c.cursor() as cur:
        for table in ("trade_flows","port_commodity_monthly","flow_forecasts","flow_anomalies"):
            cur.execute("ANALYZE TABLE "+identifier(table));cur.fetchall()


def space(c):
    with c.cursor() as cur:
        cur.execute("SELECT @@innodb_page_size");page=cur.fetchone()[0]
        cur.execute("SELECT table_name,index_name,stat_value FROM mysql.innodb_index_stats WHERE database_name=%s AND stat_name='size' ORDER BY table_name,index_name",(LAB_DATABASE,))
        return [{"table":t,"index":i,"pages":n,"bytes":n*page} for t,i,n in cur.fetchall()]


def apply_design(c,keys,manifest):
    lab_guard(c)
    allowed={(t,n) for t,n,_,_ in INDEXES.values()}
    with c.cursor() as cur:
        for index in index_inventory(c):
            if (index["table"],index["name"]) in allowed:
                cur.execute("DROP INDEX "+identifier(index["name"])+" ON "+identifier(index["table"]))
        times={}
        for key in keys:
            table,name,columns,_=INDEXES[key]
            started=time.perf_counter()
            cur.execute("CREATE INDEX "+identifier(name)+" ON "+identifier(table)+" ("+columns+")")
            times[key]=time.perf_counter()-started
    protected_indexes(c,manifest);analyze(c)
    return times


def result_hash(rows):
    return digest(json.dumps(rows,default=str,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode())


def session_counters(c):
    with c.cursor() as cur:
        cur.execute("SHOW SESSION STATUS WHERE Variable_name IN ('Handler_read_key','Handler_read_next','Handler_read_rnd_next','Sort_rows','Sort_scan','Created_tmp_tables','Created_tmp_disk_tables')")
        return {name:int(value) for name,value in cur.fetchall()}


def cases(manifest):
    p=manifest["protocol"]["common_parameters"]
    return {
        "point_full":dict(p,port_code="2704",hs2_code="84"),
        "commodity_full":dict(p,hs2_code="84"),
        "port_year":dict(p,port_code="2704",start_ym=202501),
        "all_full":dict(p),
        "all_year":dict(p,start_ym=202501),
        "all_month":dict(p,start_ym=202503,end_ym=202503),
        "point_month":dict(p,port_code="2704",start_ym=202503,end_ym=202503),
        "anomaly_march":dict(p,selected_ym=202503),
        "anomaly_april":dict(p,selected_ym=202504),
        "anomaly_december":dict(p,selected_ym=202512),
    }


def execute_rows(c,sql,params):
    with c.cursor(dictionary=True) as cur:
        start=time.perf_counter();cur.execute(sql,params);rows=cur.fetchall();elapsed=time.perf_counter()-start
    return rows,elapsed


def measure(c,sql,params,expected,plan_file):
    for _ in range(WARMUPS):
        rows,_=execute_rows(c,sql,params)
        if result_hash(rows)!=expected:raise ValueError("Design changed warmed query results.")
    with c.cursor() as cur:
        cur.execute("EXPLAIN ANALYZE "+sql,params)
        plan="\n".join(str(r[0]) for r in cur.fetchall())
    atomic_write(plan_file,plan.encode())
    before=session_counters(c);rows,_=execute_rows(c,sql,params);after=session_counters(c)
    if result_hash(rows)!=expected:raise ValueError("Design changed query results.")
    return {"returned_rows":len(rows),"result_sha256":expected,"plan_path":plan_file.relative_to(ROOT).as_posix(),
            "session_counters_one_execution":{k:after[k]-before[k] for k in before},
            "plan_summary":[line.strip() for line in plan.splitlines() if any(word in line.lower() for word in ("index","table scan","sort","join","aggregate","materialize"))],
            "samples_seconds":[]}


def trial(c,stage,name,design,case_specs,folder,sqls,params,baselines,manifest):
    build=apply_design(c,design,manifest)
    measured={}
    for case_id,sql_key,param_key in case_specs:
        key=(case_id,sql_key,param_key)
        sql=sqls[sql_key];p=params[param_key]
        rows,_=execute_rows(c,sql,p)
        actual=result_hash(rows)
        if key not in baselines:baselines[key]=actual
        elif actual!=baselines[key]:raise ValueError("Index design changed query contents/order.")
        measured[case_id]=measure(c,sql,p,baselines[key],folder/"plans"/f"s{stage}_{name}_{case_id}.txt")
    # Interleave cases per repeat; all timing is outside EXPLAIN and hashing.
    rng=random.Random(SEED+stage)
    for repeat in range(REPEATS):
        order=list(case_specs);rng.shuffle(order)
        for case_id,sql_key,param_key in order:
            rows,elapsed=execute_rows(c,sqls[sql_key],params[param_key])
            if result_hash(rows)!=measured[case_id]["result_sha256"]:raise ValueError("Measured result differs.")
            measured[case_id]["samples_seconds"].append(elapsed)
    for entry in measured.values():
        values=entry["samples_seconds"]
        entry.update({"median_seconds":statistics.median(values),"min_seconds":min(values),"max_seconds":max(values)})
    result={"stage":stage,"design":name,"added_indexes":list(design),"build_seconds":build,
            "index_inventory":index_inventory(c),"index_space":space(c),"cases":measured}
    atomic_write(folder/"trials"/f"stage{stage}_{name}.json",json_bytes(serializable(result)))
    print(f"11.{stage} design {name}: "+", ".join(f"{k} {v['median_seconds']*1000:.2f}ms" for k,v in measured.items()),flush=True)
    return result


def stage_report(stage,results,folder):
    title={2:"time-series indexes and column order",3:"anomaly-leaderboard table indexes",4:"facts, supporting index and validated mart",5:"fact-to-dimension joins and selectivity"}[stage]
    body=["**Complete:** warmed timings and EXPLAIN ANALYZE plans saved for every tested design.","",
          "| Design | Case | Returned rows | Median ms | Min ms | Max ms |", "| --- | --- | ---: | ---: | ---: | ---: |"]
    for result in results:
        for name,entry in result["cases"].items():
            body.append(f"| {result['design']} | {name} | {entry['returned_rows']} | {entry['median_seconds']*1000:.3f} | {entry['min_seconds']*1000:.3f} | {entry['max_seconds']*1000:.3f} |")
    body += ["",f"All seven samples, access/sort counters, row hashes, raw plans, index inventories, build seconds and per-index pages are in `{folder.relative_to(ROOT).as_posix()}`.",""]
    if stage==2:
        body += ["The selected mart query already has UNIQUE(port_id,commodity_id,period_id). Its two-column and three-column trial indexes duplicate protected key prefixes. The fact draft is also tested: its required unique key has country_id between port_id and commodity_id. A commodity-first alternative is justified by commodity-only filtering; a port-first design is justified by port-only filtering. period_id is a surrogate, so its index order is not assumed to satisfy ORDER BY calendar year/month across the dimension join. Inspect the saved sort nodes.",""]
    elif stage==3:
        body += ["period_id is on port_commodity_monthly; anomaly_score is on flow_anomalies. One ordinary composite index cannot span those tables. Tested separate month/series, model-version and anomaly-filter/score indexes, then combinations. The workload orders by ABS(score), not signed score, so an ordinary signed-score index cannot directly provide the full requested ordering. An expression-index trial tests ABS(score), but cross-table tie ordering and joins can still require a sort. All tests use one explicit model version and selected months.",""]
    elif stage==4:
        body += ["The exact saved Q1 fact draft is compared with required indexes, the fact (port_id,commodity_id,period_id) supporting index, and the saved Q1 mart query. All sources must return identical ordered contents for each filter case; no query rewrite or row-limit change is permitted. Aggregation moves repeated country-level summation into the validated monthly mart, trading refresh/storage work for query-time work.",""]
    else:
        body += ["The selected country-detail query is Q2. Broad seven-year, one-year, one-month, and one-port/one-month cases vary month and port selectivity without changing SQL. Period-first and port-first fact indexes are compared with required indexes. All origin-country and commodity dimension joins remain one-to-one. There is no country filter in this frozen query, so a country-filter-specific design is not invented or claimed tested.",""]
    report(stage,title,"\n".join(body),{"experiment_directory":folder.relative_to(ROOT).as_posix(),"designs":results})


def benchmark(c,snapshot,manifest,folder):
    protected_indexes(c,manifest)
    analyze(c)
    sqls={"facts":(snapshot/"queries/validation/01_monthly_trend_facts.sql").read_text(encoding="utf-8"),
          "mart":(snapshot/"queries/01_monthly_trend.sql").read_text(encoding="utf-8"),
          "anomaly":(snapshot/"queries/06_ranked_anomalies.sql").read_text(encoding="utf-8"),
          "country":(snapshot/"queries/02_country_dependency.sql").read_text(encoding="utf-8")}
    p=cases(manifest);baselines={};all_results={}
    specifications={
        2: [("facts_point","facts","point_full"),("facts_commodity","facts","commodity_full"),("facts_port_year","facts","port_year"),
            ("mart_point","mart","point_full")],
        3: [(name,"anomaly",name) for name in ("anomaly_march","anomaly_april","anomaly_december")],
        4: [(source+"_"+case,source,case) for case in ("point_full","all_year","all_full") for source in ("facts","mart")],
        5: [(name,"country",name) for name in ("all_full","all_year","all_month","point_month")],
    }
    designs={2:{"fact_pc":["fact_pc"],"fact_pcp":["fact_pcp"],"fact_cpp":["fact_cpp"],"mart_pc":["mart_pc"],"mart_pcp":["mart_pcp"]},
             3:{"month_only":["mart_period"],"version_only":["forecast_version"],"signed_only":["anomaly_signed"],
                "absolute_only":["anomaly_abs"],"together_signed":["mart_period","forecast_version","anomaly_signed"],
                "together_absolute":["mart_period","forecast_version","anomaly_abs"]},
             4:{"fact_support":["fact_pcp"]},5:{"period_first":["fact_period"],"port_first":["fact_port_period"]}}
    for stage in (2,3,4,5):
        results=[trial(c,stage,"baseline",[],specifications[stage],folder,sqls,p,baselines,manifest)]
        candidates=list(designs[stage].items());random.Random(SEED+stage).shuffle(candidates)
        for name,keys in candidates:results.append(trial(c,stage,name,keys,specifications[stage],folder,sqls,p,baselines,manifest))
        results.append(trial(c,stage,"baseline_after",[],specifications[stage],folder,sqls,p,baselines,manifest))
        if stage==4:
            for result in results:
                for name in ("point_full","all_year","all_full"):
                    if result["cases"]["facts_"+name]["result_sha256"]!=result["cases"]["mart_"+name]["result_sha256"]:
                        raise ValueError("Fact and mart aggregate results differ.")
        stage_report(stage,results,folder);all_results[stage]=results
        print(f"Phase 11.{stage} complete.",flush=True)
    return all_results,specifications,sqls,p,baselines


def retained_plan_use(design,gains):
    return [key for key in design["added_indexes"] if any(
        re.search(r"\b"+re.escape(INDEXES[key][1])+r"\b",line)
        for name in gains for line in design["cases"][name].get("plan_summary",[]))]


def finish(c,results,specifications,sqls,params,baselines,folder,manifest):
    candidates=[];decisions=[]
    for stage,entries in results.items():
        before,after=entries[0],entries[-1]
        for design in entries[1:-1]:
            gains,regressions,redundant,supported=judge_candidate(before,after,design,manifest["baseline_indexes"])
            decisions.append({"stage":stage,"design":design["design"],"indexes":design["added_indexes"],
                              "material_gains":gains,"material_regressions":regressions,"required_prefix_redundancy":redundant,
                              "indexes_used_in_improved_plans":retained_plan_use(design,gains),"supported":supported})
            if supported:candidates.extend(design["added_indexes"])
    retained=list(dict.fromkeys(candidates))
    # Prefer a longer supported composite over its separately supported left prefix.
    retained=[key for key in retained if not any(key!=other and INDEXES[key][0]==INDEXES[other][0]
                and len(INDEXES[key][3])<len(INDEXES[other][3]) and INDEXES[other][3][:len(INDEXES[key][3])]==INDEXES[key][3]
                for other in retained)]
    # Competing signed/absolute variants are not retained together.
    if "anomaly_abs" in retained and "anomaly_signed" in retained:retained.remove("anomaly_signed")
    combined_specs=[]
    for stage,specs in specifications.items():
        combined_specs.extend((f"s{stage}_"+case,sql,parameter) for case,sql,parameter in specs)
    baseline=trial(c,6,"required_control",[],combined_specs,folder,sqls,params,{},manifest)
    combined=trial(c,6,"supported_combination",retained,combined_specs,folder,sqls,params,{},manifest)
    combined_regressions=[]
    for name,entry in combined["cases"].items():
        if entry["result_sha256"]!=baseline["cases"][name]["result_sha256"]:
            raise ValueError("Combined design changed query results.")
        old=baseline["cases"][name]["median_seconds"]
        if entry["median_seconds"]-old>=max(.001,.15*old):combined_regressions.append(name)
    if combined_regressions:
        # Do not retain an unvalidated combination merely because isolated tests won.
        retained=[];apply_design(c,[],manifest)
    else:protected_indexes(c,manifest)
    final_indexes=index_inventory(c);verify_data(c,manifest)
    data={"decisions":decisions,"retained_optional_indexes":retained,"combined_regressions":combined_regressions,
          "combined_baseline":baseline,"combined_design":combined,"final_indexes":final_indexes,
          "final_data_checksum_pass":True}
    atomic_write(folder/"decisions.json",json_bytes(serializable(data)))
    cost=["**Complete:** every tested design has actual plans, warmed samples, median/range, result checks and measured index-page space.","",
          f"Timing protocol: {WARMUPS} warmups; {REPEATS} measured rounds. Baselines run before/after candidate batches. Full execute/fetch latency includes local client transfer and decoding; hashing and EXPLAIN are outside timing.","",
          "Each trial JSON records build time and `mysql.innodb_index_stats` size pages multiplied by the configured page size. Clustered PRIMARY pages include row data; candidate secondary-index bytes are separately identified. Space is allocated B-tree pages, not a byte-perfect logical key estimate.","",
          "Additional indexes require entries on insert/delete and maintenance when indexed fields change, consume buffer-pool space and storage, and incur DDL build work. No write-throughput benchmark was performed: do not turn measured read improvements or build seconds into claimed insert/update speedups. The aggregate mart also carries refresh and storage costs. Existing key/constraint indexes remain protected even when an experimental design overlaps them.",""]
    for stage,entries in results.items():
        cost.append(f"## Stage 11.{stage}")
        for result in entries:
            extras=[r for r in result["index_space"] if r["index"].startswith("p11_")]
            cost.append(f"- {result['design']}: candidate index bytes {sum(x['bytes'] for x in extras):,}; measured build seconds {json.dumps(result['build_seconds'])}.")
    report(6,"plans, warmed timings, index space and write-cost notes","\n".join(cost),{"experiment_directory":folder.relative_to(ROOT).as_posix(),"warmups":WARMUPS,"repeats":REPEATS,"combined_controls":data})
    conclusions=["**Complete:** optional indexes are retained only in the isolated laboratory copy when the prespecified measured-workload rule supports them.","",
                 "| Stage | Candidate | Material gains | Material regressions | Required-prefix duplicate | Supported |",
                 "| --- | --- | --- | --- | --- | --- |"]
    for d in decisions:conclusions.append(f"| {d['stage']} | {d['design']} | {', '.join(d['material_gains']) or '-'} | {', '.join(d['material_regressions']) or '-'} | {', '.join(d['required_prefix_redundancy']) or '-'} | {d['supported']} |")
    conclusions += ["",f"Retained optional index keys: `{retained}`. Combined-design regression cases: `{combined_regressions}`. If the supported combination regresses, the lab reverts to required indexes only; isolated wins are not silently treated as a validated combined design.","",
                    "Plan attribution is checked conservatively in addition to the unchanged 15%/1ms rule: every candidate retained from a design must actually appear in a material-gain plan. This safeguard was added after the required-only anomaly controls showed a join-order change with no index change. A speed change without use of the trial index is not enough to attribute a benefit to that index. Original measurements and before/after plans remain retained.","",
                    "The mart already supplies the port/commodity/period key, so extra two-/three-column mart-prefix indexes are redundant. Facts have country_id inside their unique business key, which can prevent direct use of later commodity/period columns for a port-HS2 restriction. Column order can matter for commodity-only versus port-only selection. Calendar ordering is on the joined year/month, not assumed from surrogate period IDs.","",
                    "The anomaly leaderboard filters month on the mart and sorts absolute score on a different table. No ordinary index spans both. A signed-score index differs from the ABS(score) expression; even an expression index cannot necessarily satisfy cross-table tie ordering. The tested monthly/model/anomaly designs are evaluated both separately and together, with the optimizer free to choose the required indexes instead.","",
                    "Aggregation and join conclusions must be read with the per-case medians and actual plans. A new index that is unused, duplicates an existing access path, or helps a low-selectivity filter little can leave latency unchanged. Selectivity changes rows flowing into joins and aggregation, but small dimension scans, sorting and end-to-end client overhead can dominate after filtering improves.","",
                    "These are local warmed repeated measurements on one fixed copy/version/settings profile, not universal production guarantees. Seven samples and before/after controls reveal some variability; optimizer estimates and refreshed sampled statistics can also vary. No threshold is tuned after looking at results. No source index is installed or dropped by this experiment.","",
                    "See the saved plan files and per-query actual rows/loops and session access/sort counters for evidence; the summary does not infer a particular access path merely from the presence of an index. All data checksums and all protected index definitions passed after experimentation."]
    report(7,"physical-design conclusions and retained indexes","\n".join(conclusions),{"experiment_directory":folder.relative_to(ROOT).as_posix(),**data,"source_mutations":False})
    ddl=["-- Phase 11 measured optional indexes; review against the recorded workload.","-- Source database was not modified. Apply only after confirming the recorded version/settings and workload."]
    for key in retained:
        table,name,columns,_=INDEXES[key];ddl.append(f"CREATE INDEX {name} ON {table} ({columns});")
    if not retained:ddl.append("-- No optional index passed the full retention rule; retain required baseline indexes only.")
    atomic_write(ROOT/"database/phase11_supported_indexes.sql","\n".join(ddl).encode()+b"\n")
    final=["# Phase 11: Physical Design Experiments","","**Complete: steps 11.1-11.7 have reproducible measured evidence.**","",
           "| Step | Evidence |","| --- | --- |"]
    final += [f"| 11.{n} | [Report](phase11_{n}_report.md) |" for n in range(1,8)]
    final += ["",f"Experiment evidence: `{folder.relative_to(ROOT).as_posix()}`. Frozen data SHA-256: `{manifest['data_sha256']}`.",
              f"Retained optional lab index keys: `{retained}`. [Supported-index SQL](../database/phase11_supported_indexes.sql). The source database is unchanged.","",
              "Reproduce using the same server binary:","","```powershell","py -m experiments.physical_design freeze",
              'py -m experiments.physical_design run --mysqld "C:\\Program Files\\MySQL\\MySQL Server 26.7\\bin\\mysqld.exe"',"```","",
              "The runner creates a separate loopback-only server with its own datadir, copies the frozen snapshot, preserves key/constraint indexes, captures actual plans, and shuts the server down when finished. The lab data directory is retained locally for inspection; it is not the source MySQL datadir. No source credentials are stored in evidence. Timing procedure, machine/settings, query parameters, all raw samples, plans and measured page space are included.",""]
    atomic_write(ROOT/"reports/phase11_final_report.md","\n".join(final).encode())
    print(f"Phase 11.6 and 11.7 complete; retained optional lab indexes: {retained}",flush=True)
    return data


def judge_candidate(before,after,design,required):
    gains=[];regressions=[]
    for name,case in design["cases"].items():
        base=statistics.median([before["cases"][name]["median_seconds"],after["cases"][name]["median_seconds"]])
        delta=base-case["median_seconds"]
        if delta>=max(.001,.15*base):gains.append(name)
        if -delta>=max(.001,.15*base):regressions.append(name)
    redundant=[]
    for key in design["added_indexes"]:
        table,_,_,columns=INDEXES[key]
        if any(i["table"]==table and i["columns"][:len(columns)]==columns for i in required):redundant.append(key)
    used=retained_plan_use(design,gains)
    return gains,regressions,redundant,bool(gains) and not regressions and not redundant and len(used)==len(design["added_indexes"])


def run_lab(binary,refine=False):
    with isolated_mysql_socket() as mysql_socket:
        return _run_lab(binary,refine,mysql_socket)


def _run_lab(binary,refine,mysql_socket):
    snapshot,manifest=load_snapshot()
    stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder=BASE/"runs"/stamp;folder.mkdir(parents=True)
    immutable(folder/"runner_source.py",Path(__file__).read_bytes())
    immutable(folder/"experiment_constants.json",json_bytes({"indexes":INDEXES,"warmups":WARMUPS,"repeats":REPEATS,"seed":SEED}))
    parent=None
    if refine:
        latest=json.loads((BASE/"latest_run.json").read_bytes())
        parent=(ROOT/latest["directory"]).resolve()
        previous=json.loads((parent/"environment.json").read_bytes())
        local=(ROOT/previous["datadir"]).resolve()
        if not local.is_dir():raise ValueError("Prior lab datadir is unavailable.")
    else:
        local=(ROOT/"database/local"/f"phase11_{stamp}").resolve();local.mkdir(parents=True)
    if not local.is_relative_to((ROOT/"database/local").resolve()):raise ValueError("Lab path outside workspace.")
    binary=Path(binary).resolve();flags={"creationflags":subprocess.CREATE_NO_WINDOW} if os.name=="nt" else {}
    version=subprocess.check_output([str(binary),"--no-defaults","--version"],text=True,**flags).strip()
    if manifest["settings"]["version"] not in version:raise ValueError("Use the same MySQL version as the frozen source.")
    with socket.socket() as reserve:reserve.bind(("127.0.0.1",0));port=reserve.getsockname()[1]
    if port==manifest["source_port"]:raise ValueError("Lab port must differ from source.")
    server=None;c=None;log=local/"server.log"
    try:
        with log.open("ab" if refine else "wb") as output:
            if not refine:
                subprocess.run([str(binary),"--no-defaults","--initialize-insecure",f"--basedir={binary.parent.parent}",f"--datadir={local/'data'}",f"--socket={mysql_socket}"],
                               stdout=output,stderr=output,check=True,timeout=120,**flags)
            server=subprocess.Popen([str(binary),"--no-defaults",f"--basedir={binary.parent.parent}",f"--datadir={local/'data'}",
                                     f"--socket={mysql_socket}","--bind-address=127.0.0.1",f"--port={port}","--mysqlx=OFF","--skip-log-bin",
                                     f"--innodb-buffer-pool-size={manifest['settings']['innodb_buffer_pool_size']}"],stdout=output,stderr=output,**flags)
        deadline=time.monotonic()+60
        while time.monotonic()<deadline:
            if server.poll() is not None:raise RuntimeError("Lab server exited: "+log.read_text(errors="replace")[-2000:])
            try:
                c=mysql.connector.connect(host="127.0.0.1",port=port,user="root",password="",time_zone="+00:00",autocommit=False)
                break
            except mysql.connector.Error:time.sleep(.3)
        if c is None:raise RuntimeError("Lab server startup timed out.")
        with c.cursor() as cur:
            if not refine:cur.execute("CREATE DATABASE "+LAB_DATABASE)
            cur.execute("USE "+LAB_DATABASE)
            cur.execute("SET SESSION sql_mode=%s",(manifest["settings"]["sql_mode"],))
        c.database=LAB_DATABASE
        if not refine:restore(c,snapshot,manifest)
        verify_data(c,manifest);protected_indexes(c,manifest)
        lab_settings=scalar_settings(c)
        immutable(folder/"environment.json",json_bytes({"machine":machine(),"source_settings":manifest["settings"],"lab_settings":lab_settings,
                                                       "binary_version":version,"port":port,"socket":mysql_socket,"datadir":local.relative_to(ROOT).as_posix(),"snapshot":snapshot.relative_to(ROOT).as_posix(),
                                                       "parent_experiment_directory":parent.relative_to(ROOT).as_posix() if parent else None}))
        print("Copied snapshot verified; starting warmed design experiments.",flush=True)
        if refine:
            results={stage:json.loads((ROOT/f"reports/phase11_{stage}_results.json").read_bytes())["designs"] for stage in (2,3,4,5)}
            specs={2:[("facts_point","facts","point_full"),("facts_commodity","facts","commodity_full"),("facts_port_year","facts","port_year"),("mart_point","mart","point_full")],
                   3:[(name,"anomaly",name) for name in ("anomaly_march","anomaly_april","anomaly_december")],
                   4:[(source+"_"+case,source,case) for case in ("point_full","all_year","all_full") for source in ("facts","mart")],
                   5:[(name,"country",name) for name in ("all_full","all_year","all_month","point_month")]}
            sqls={"facts":(snapshot/"queries/validation/01_monthly_trend_facts.sql").read_text(encoding="utf-8"),
                  "mart":(snapshot/"queries/01_monthly_trend.sql").read_text(encoding="utf-8"),
                  "anomaly":(snapshot/"queries/06_ranked_anomalies.sql").read_text(encoding="utf-8"),
                  "country":(snapshot/"queries/02_country_dependency.sql").read_text(encoding="utf-8")}
            params=cases(manifest);baselines={}
        else:
            results,specs,sqls,params,baselines=benchmark(c,snapshot,manifest,folder)
        immutable(folder/"case_parameters.json",json_bytes(params))
        immutable(folder/"case_specifications.json",json_bytes(specs))
        finish(c,results,specs,sqls,params,baselines,folder,manifest)
        atomic_write(BASE/"latest_run.json",json_bytes({"directory":folder.relative_to(ROOT).as_posix(),"snapshot":snapshot.relative_to(ROOT).as_posix()}))
    finally:
        if c is not None:
            try:
                c.rollback()
                with c.cursor() as cur:cur.execute("SHUTDOWN")
            except mysql.connector.Error:pass
            c.close()
        if server is not None and server.poll() is None:
            try:server.wait(timeout=30)
            except subprocess.TimeoutExpired:server.terminate();server.wait(timeout=20)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["freeze","run","all","refine"])
    parser.add_argument("--mysqld",default=r"C:\Program Files\MySQL\MySQL Server 26.7\bin\mysqld.exe")
    args=parser.parse_args()
    if args.action in ("freeze","all"):freeze()
    if args.action in ("run","all","refine"):run_lab(args.mysqld,refine=args.action=="refine")


if __name__=="__main__":main()
