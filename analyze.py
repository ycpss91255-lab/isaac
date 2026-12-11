import csv, math, sys, collections
base = sys.argv[1]
jobs = ["headless-smoke","stream-smoke","stream-visual-e2e","gui-runtime","core-gpu","startuptests","pythontests-asset","pythontests-core","pythontests-sensors","nativepython"]
peak = collections.defaultdict(int); alone = {}
for r in csv.DictReader(open(f"{base}/samples/compute.csv")):
    for j in jobs:
        if f"cc818{j}-" in r["project"] or f"cc818{j}-" in r["container"]:
            peak[j] = max(peak[j], int(r["used_mib"]))
tiers = [1,2,4,8,16,32]
print("job,peak_mib,x1.25_mib,ceil_gib,tier_gib")
for j in jobs:
    p = peak[j]; need = p*1.25; c = max(1, math.ceil(need/1024)); t = next(x for x in tiers if x >= c)
    print(f"{j},{p},{need:.0f},{c},{t}")
