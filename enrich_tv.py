"""Stage 2: enrich candidate inventory for eligibility, category and identity review."""
import csv
import json
from pathlib import Path
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from collect_tv import api

INPUT = Path("input/tv-candidates.csv")
OUT = Path("output")
REGION = "US"

def enrich(row):
    ident = int(row["tmdb_id"])
    try:
        d = api(f"/tv/{ident}",language="en-US",
                append_to_response="external_ids,keywords,content_ratings,watch/providers")
    except RuntimeError as exc:
        if str(exc).endswith("HTTP 404"):
            return {"tmdb_id":ident,"title":row["title"],"error":"404"}
        raise
    if d.get("id") != ident:
        raise RuntimeError(f"Unexpected TMDB ID for {ident}")
    ratings = d.get("content_ratings",{}).get("results",[])
    providers = d.get("watch/providers",{}).get("results",{}).get(REGION,{})
    return {
        "tmdb_id":ident,"title":d.get("name"),"original_title":d.get("original_name"),
        "imdb_id":d.get("external_ids",{}).get("imdb_id"),
        "first_air_date":d.get("first_air_date"),"last_air_date":d.get("last_air_date"),
        "original_language":d.get("original_language"),"origin_country":d.get("origin_country",[]),
        "genres":[g["name"] for g in d.get("genres",[])],
        "genre_ids":[g["id"] for g in d.get("genres",[])],
        "keywords":[k["name"] for k in d.get("keywords",{}).get("results",[])],
        "us_ratings":[r["rating"] for r in ratings if r.get("iso_3166_1")==REGION],
        "content_ratings":ratings,"type":d.get("type"),"status":d.get("status"),
        "number_of_seasons":d.get("number_of_seasons"),"number_of_episodes":d.get("number_of_episodes"),
        "episode_run_time":d.get("episode_run_time"),"rating":d.get("vote_average"),
        "votes":d.get("vote_count"),"popularity":d.get("popularity"),
        "poster_path":d.get("poster_path"),"backdrop_path":d.get("backdrop_path"),
        "overview":d.get("overview"),"networks":[n["name"] for n in d.get("networks",[])],
        "us_providers":{mode:[{"id":p["provider_id"],"name":p["provider_name"]} for p in providers.get(mode,[])]
                        for mode in ("flatrate","free","ads")},
        "sources":row["sources"].split("|"),
    }

def main():
    with INPUT.open(encoding="utf-8-sig",newline="") as f:
        rows=list(csv.DictReader(f))
    if not rows or len({r["tmdb_id"] for r in rows})!=len(rows):
        raise RuntimeError("Empty or non-unique candidate inventory")
    OUT.mkdir(exist_ok=True)
    result=[]; errors=[]
    with (OUT/"tv-enriched.jsonl").open("w",encoding="utf-8") as f:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for n,d in enumerate(pool.map(enrich,rows),1):
                if d.get("error"): errors.append(d)
                else:
                    result.append(d)
                    f.write(json.dumps(d,ensure_ascii=False)+"\n")
                if n%250==0 or n==len(rows):
                    print(f"Reviewed {n}/{len(rows)}; {len(errors)} missing",flush=True)
    ids=Counter(r["imdb_id"] for r in result if r["imdb_id"])
    summary={"input":len(rows),"enriched":len(result),"missing":errors,
             "missing_imdb":sum(not r["imdb_id"] for r in result),
             "duplicate_imdb_ids":{k:v for k,v in ids.items() if v>1},
             "types":dict(Counter(r["type"] for r in result)),
             "us_ratings":dict(Counter(rating for r in result for rating in r["us_ratings"])),
             "notes":"TMDB-reported IMDb links are not independent identity verification. No filtering or ranking has been applied."}
    (OUT/"enrichment-summary.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding="utf-8")
    if not result or len(errors)>len(rows)*.05:
        raise RuntimeError("Excessive missing metadata")
    print(f"Enriched {len(result)} shows; {summary['missing_imdb']} missing IMDb IDs; {len(summary['duplicate_imdb_ids'])} shared IMDb IDs",flush=True)

if __name__=="__main__":
    main()
