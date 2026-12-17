from audit import HOME, read, write, digest
import os
paths = [HOME.parent.parent/'desk_check'/'blind'/f'batch_{i:02d}.csv' for i in range(1,17)]
columns=['blind_id','F1','F2','article','answer']
rows=[]
for p in paths:
    t = read(p)
    assert len(t) in (16,20) and list(next(iter(t.values())))==columns
    rows.extend(t.values())
assert len({r['blind_id'] for r in rows})==316
write('batches.csv',['path','sha256'],(dict(path=os.path.relpath(p,HOME),sha256=digest(p)) for p in paths))
write('blind_inputs.csv',columns,rows)
