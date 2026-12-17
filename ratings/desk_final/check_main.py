"""Post-adjudication audit by exact anonymous text, excluding no rows from the cross-read file."""
from audit import HOME, ID, LABELS, digest, read, write
from collections import defaultdict, Counter
import json

main=HOME.parent/'visual_final'
cross=read(HOME/'adjudicated.csv')
primary=read(main/'adjudicated.csv')
texts=read(HOME/'blind_inputs.csv')
original={}
for n in range(1,19):
    original.update(read(HOME.parent.parent/'visual'/'blind'/f'batch_{n:02d}.csv'))
assert list(texts)==list(cross) and len(cross)==316
assert list(original)==list(primary) and len(primary)==360

def groups(rows):
    out=defaultdict(list)
    for i,x in rows.items():
        out[tuple(x[f] for f in ('F1','F2','article'))].append(i)
    return out

def dm(rows,ids):
    return {rows[i]['D']+rows[i]['M'] for i in ids}

g=groups(texts)
h=groups(original)
assert len(g)==79 and all(len(v)==4 for v in g.values())
comparisons=[]
same=[]
for key,ids in g.items():
    primary_ids=h[key]
    assert len(primary_ids)==3
    a,b=dm(cross,ids),dm(primary,primary_ids)
    comparisons.append(dict(cross_ids='|'.join(ids),main_ids='|'.join(primary_ids),
                            cross_DM='|'.join(sorted(a)),main_DM='|'.join(sorted(b)),
                            consistent=int(a==b and len(a)==1)))
    for i in ids:
        for j in primary_ids:
            if texts[i]['answer']==original[j]['answer']:
                mismatch=[f for f in LABELS if cross[i][f]!=primary[j][f]]
                same.append(dict(cross_id=i,main_id=j,different_fields='|'.join(mismatch)))
summary=dict(cross_sha256=digest(HOME/'adjudicated.csv'),main_sha256=digest(main/'adjudicated.csv'),
             draft_groups=len(g),matched=sum(x['consistent'] for x in comparisons),
             same_response_pairs=len(same),same_response_unique_ids=len({x['cross_id'] for x in same}),
             same_response_mismatches=sum(bool(x['different_fields']) for x in same))
write('main_dm_check.csv',list(comparisons[0]),comparisons)
write('main_answer_check.csv',['cross_id','main_id','different_fields'],same)
with (HOME/'main_check.json').open('x',encoding='utf8') as f:
    json.dump(summary,f,indent=2)
print(summary)
