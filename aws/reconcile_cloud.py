"""Compare saved Glue reports against the production Athena query results."""
from decimal import Decimal
from pathlib import Path
import json

base = Path(__file__).resolve().parents[1]/'.local'
def read(name):
    return json.loads((base/(name+'.json')).read_text())

first, replay = read('loaded'), read('replay')
assert first['state']=='loaded' and replay['state']=='replay'
assert replay['controlled_then_rolled_back']==[0,1,1594]
assert first['reconcile']==replay['reconcile']
assert first['reconcile'][0][2:9]==[1596,1595,0,1,1595,0,0]
assert first['reconcile'][0][-5:]==[1596,1595,1595,1,0]
ath=read('pharma_snapshots')
def norm(rows):
    return sorted(tuple(str(Decimal(str(x)).normalize()) if isinstance(x,(int,float)) or
        (isinstance(x,str) and x.replace('.','',1).isdigit()) else str(x) for x in row) for row in rows)
for report in (first,replay):
    pg=report['queries']
    comparisons=[([r[:3] for r in pg[0]],0), (report['statuses'],1), (pg[1],2),(pg[2],3),(pg[3],4),(pg[4],5)]
    for rows,i in comparisons:
        actual=ath[i]['rows'][1:]
        if i==1:
            assert all(x[1]==x[2] for x in actual)
            actual=[r[:2] for r in actual]
        assert norm(rows)==norm(actual),(i,len(rows),len(actual))
        print(report['state'],i,len(rows),'rows matched')
