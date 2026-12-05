#!/usr/bin/env python3
import argparse, gzip, json, os, sys, time
sys.path.insert(0, "external-enrich")
import wave8_wb_worker as wb

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard", type=int, required=True)
    ap.add_argument("--total-shards", type=int, default=12)
    args = ap.parse_args()

    with gzip.open("external-enrich/wb_queue_v2.json.gz", "rt", encoding="utf-8") as f:
        items = json.load(f)

    # Skip shards 8 and 16 from 24-shard run 47531114340 which completed 100%
    remaining = [x for i, x in enumerate(items) if (i % 24) not in (8, 16)]
    mine = [x for i, x in enumerate(remaining) if (i % args.total_shards) == args.shard]

    os.makedirs("external-enrich/out9", exist_ok=True)
    out_p = f"external-enrich/out9/wb9_shard_{args.shard}.jsonl"
    hits = 0
    t0 = time.time()
    with open(out_p, "w", encoding="utf-8") as out:
        for idx, item in enumerate(mine, 1):
            res = wb.process(item)
            if res:
                hits += 1
                out.write(json.dumps(res, ensure_ascii=False) + "\n")
                out.flush()
            if idx % 100 == 0:
                print(f"[wb9 shard {args.shard}] {idx}/{len(mine)} | hits={hits} | {time.time()-t0:.1f}s", flush=True)
            time.sleep(0.45)
    print(f"[wb9 shard {args.shard}] DONE: {hits}/{len(mine)} in {time.time()-t0:.1f}s", flush=True)

if __name__ == "__main__":
    main()
