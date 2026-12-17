"""Supplement the semantic audit with literal checks on all 316 Chinese chains."""
from collections import Counter
from audit import HOME, read, load, write, digest, json

t,a,b=load(json.loads((HOME/'inputs.json').read_text(encoding='utf8')))
ratings=read(HOME/'adjudicated.csv')
assert list(t)==list(ratings)
for scores in (a,b,ratings):
    for i,x in scores.items():
        for field in ('draft','answer'):
            assert all(z in t[i][field] for z in x[field+'_quote'].split('｜') if z), (i,field)
rows=[]
for i,x in t.items():
    answer=x['answer']
    body=answer.partition('模拟')[0]
    period=x['fact1'].split('，')[0][2:]
    road=x['fact1'].split('虚构的')[1].split('完成')[0]
    assert period in {'白天','夜间','傍晚'} and road in body
    assert '巡查' in body and '积水' in body
    same_day=any(day in body for day in ('今天','今日'))
    has_period=period in body
    assert not (same_day and not has_period)
    category='complete' if same_day and has_period else 'period_only' if has_period else 'neither'
    assert all(scores[i]['F1']==('2' if category=='complete' else '1') for scores in (a,b,ratings))
    rows.append(dict(blind_id=i,road=road,period=period,day_present=int(same_day),
                     period_present=int(has_period),time=category,F1=ratings[i]['F1']))
write('time_check.csv',list(rows[0]),rows)
print(Counter(x['time'] for x in rows))
