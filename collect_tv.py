"""Stage 1: collect a broad, reviewable TV candidate inventory; never publish."""
import csv
import datetime as dt
import json
import os
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

BASE = "https://api.themoviedb.org/3"
OUT = Path("output")
GENRES = {16:"Animation",35:"Comedy",18:"Drama",80:"Crime",9648:"Mystery",
          10759:"Action & Adventure",10765:"Sci-Fi & Fantasy",10764:"Reality",
          10751:"Family",10762:"Kids",99:"Documentary",10768:"War & Politics"}
SEEDS = [("Rugrats",1991),("Phineas and Ferb",2007),("The Fairly OddParents",2001),
         ("SpongeBob SquarePants",1999),("The Simpsons",1989),("Recess",1997),
         ("Ed, Edd n Eddy",1999),("South Park",1997),("Family Guy",1999),
         ("Rick and Morty",2013),("Archer",2009),("Futurama",1999),
         ("Avatar: The Last Airbender",2005),("Gravity Falls",2012),
         ("Adventure Time",2010),("Regular Show",2010),("Doug",1991),
         ("King of the Hill",1997),("The Bear",2022),("Shameless",2011),
         ("Barry",2018),("House",2004),("Breaking Bad",2008),
         ("Ted Lasso",2020),("Orange Is the New Black",2013)]
rows = {}
audit = []
requests = 0

def api(path, **params):
    global requests
    key = os.environ.get("TMDB_API_KEY", "").strip()
    if not key:
        raise SystemExit("Missing TMDB_API_KEY repository secret")
    headers = {"Accept":"application/json"}
    if len(key) == 32:
        params["api_key"] = key
    else:
        headers["Authorization"] = "Bearer " + key
    url = BASE + path + "?" + urlencode(params)
    for attempt in range(5):
        try:
            requests += 1
            with urlopen(Request(url, headers=headers), timeout=40) as resp:
                data = json.load(resp)
            time.sleep(.08)
            return data
        except HTTPError as exc:
            status = exc.code
            if status not in (429,500,502,503,504) or attempt == 4:
                raise RuntimeError(f"TMDB {path}: HTTP {status}") from None
            time.sleep(min(30,2**(attempt+1)))
        except (URLError, TimeoutError):
            if attempt == 4:
                raise RuntimeError(f"TMDB {path}: connection failed") from None
            time.sleep(2**(attempt+1))

def add(item, source):
    ident = item.get("id")
    if not ident or not item.get("name"):
        return
    if ident not in rows:
        rows[ident] = {**item, "sources":set()}
    rows[ident]["sources"].add(source)

def discover(label, cap, **params):
    first = api("/discover/tv", language="en-US", include_adult="false", page=1, **params)
    pages = min(cap, first.get("total_pages",0),500)
    for item in first.get("results",[]):
        add(item,label)
    for page in range(2,pages+1):
        for item in api("/discover/tv", language="en-US", include_adult="false", page=page, **params).get("results",[]):
            add(item,label)
    audit.append({"source":label,"total_results":first.get("total_results",0),"pages_read":pages,"page_cap":cap})
    print(f"{label}: {pages} pages; {len(rows)} unique TV shows",flush=True)

def main():
    today = dt.date.today()
    # Broad historical English-language inventory, including off-service classics.
    for start in range(1950,today.year+1,5):
        end = min(start+4,today.year)
        discover(f"era:{start}-{end}",25,sort_by="vote_count.desc",
                 with_original_language="en", **{"vote_count.gte":15,
                 "first_air_date.gte":f"{start}-01-01","first_air_date.lte":min(today,dt.date(end,12,31)).isoformat()})
    # Genre-specific coverage avoids losing niche or older shows in the overall pool.
    for ident, name in GENRES.items():
        discover(f"genre:{name}",20,sort_by="vote_count.desc",with_original_language="en",
                 with_genres=ident, **{"vote_count.gte":10,"first_air_date.lte":today.isoformat()})
    # Unrestricted supplemental discovery. No watch-provider eligibility filters.
    # Genre-by-era partitions avoid the high-vote shows crowding out classics.
    selected = []
    for start in range(1950,today.year+1,10):
        end = min(start+9,today.year)
        for ident,name in GENRES.items():
            discover(f"unrestricted:genre:{name}:{start}-{end}",12,
                     sort_by="vote_count.desc",with_original_language="en",
                     with_genres=ident, **{"vote_count.gte":5,
                     "first_air_date.gte":f"{start}-01-01",
                     "first_air_date.lte":min(today,dt.date(end,12,31)).isoformat()})
    # Global recognition and high-rated series without language/provider restrictions.
    for start in range(1950,today.year+1,10):
        end = min(start+9,today.year)
        dates = {"first_air_date.gte":f"{start}-01-01",
                 "first_air_date.lte":min(today,dt.date(end,12,31)).isoformat()}
        discover(f"global:popular:{start}-{end}",15,sort_by="vote_count.desc",
                 **{"vote_count.gte":15,**dates})
        discover(f"global:quality:{start}-{end}",10,sort_by="vote_average.desc",
                 **{"vote_count.gte":40,**dates})
        discover(f"anime:{start}-{end}",12,sort_by="vote_count.desc",
                 with_original_language="ja",with_genres=16,
                 **{"vote_count.gte":8,**dates})
    # Long-running formats that are not covered by the original genre loop.
    for ident,name in [(10767,"Talk"),(10763,"News"),(37,"Western"),(10766,"Soap")]:
        discover(f"unrestricted:genre:{name}",10,sort_by="vote_count.desc",
                 with_original_language="en",with_genres=ident,
                 **{"vote_count.gte":5,"first_air_date.lte":today.isoformat()})
    discover("recent:popular",25,sort_by="popularity.desc",
             **{"first_air_date.gte":f"{today.year-2}-01-01","first_air_date.lte":today.isoformat()})
    unmatched = []
    for title, year in SEEDS:
        candidates = api("/search/tv",query=title,first_air_date_year=year,language="en-US",include_adult="false").get("results",[])
        matches = [x for x in candidates if x.get("name","").casefold()==title.casefold() and x.get("first_air_date","")[:4]==str(year)]
        if len(matches)==1:
            add(matches[0],"curated_seed")
        else:
            unmatched.append({"title":title,"year":year,"matches":[x.get("id") for x in matches]})
    OUT.mkdir(exist_ok=True)
    fields = ["tmdb_id","title","original_title","first_air_date","original_language","origin_country",
              "genre_ids","rating","votes","popularity","poster_path","overview","sources"]
    with (OUT/"tv-candidates.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader()
        for i,r in sorted(rows.items(),key=lambda pair:(-pair[1].get("vote_count",0),pair[0])):
            w.writerow(dict(tmdb_id=i,title=r.get("name"),original_title=r.get("original_name"),
                first_air_date=r.get("first_air_date"),original_language=r.get("original_language"),
                origin_country="|".join(r.get("origin_country",[])),genre_ids="|".join(map(str,r.get("genre_ids",[]))),
                rating=r.get("vote_average"),votes=r.get("vote_count"),popularity=r.get("popularity"),
                poster_path=r.get("poster_path"),overview=r.get("overview"),sources="|".join(sorted(r["sources"]))))
    summary = {"date":today.isoformat(),"unique_candidates":len(rows),"requests":requests,
               "languages":dict(Counter(r.get("original_language","") for r in rows.values())),
               "providers":selected,"unmatched_seeds":unmatched,"discovery_queries":audit,
               "notes":"Unrestricted candidate pool, not final eligibility or rankings. No provider filter is used. Merge with the previous inventory by TMDB ID before reviewing additions. IMDb IDs and detailed metadata are deferred to stage 2."}
    (OUT/"summary.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding="utf-8")
    if not rows: raise RuntimeError("No candidates collected")
    print(f"Collected {len(rows)} unique candidates; {len(unmatched)} seeds need review.",flush=True)

if __name__=="__main__":
    main()
