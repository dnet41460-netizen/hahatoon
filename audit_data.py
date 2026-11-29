import collections
import importlib.util
import pathlib
import re
import sys

spec = importlib.util.spec_from_file_location('boviid_server', 'server.py')
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p=pathlib.Path(sys.argv[1]); book=mod.read_workbook(p.read_bytes(),p.name)['sheets']
def rows(name): return book.get(name,{}).get('rows',[])
def norm(v): return re.sub(r'[^A-Z0-9А-ЯЁ]+','',str(v or '').upper())
def col(row, name): return row.get(name,'')
registry=rows('Реестр'); byinv=collections.defaultdict(list); byinj=collections.defaultdict(list)
for r in registry:
    byinv[norm(col(r,'Инв. №'))].append(r)
    if norm(col(r,'ИНЖ')): byinj[norm(col(r,'ИНЖ'))].append(r)
collisions={k:v for k,v in byinv.items() if k and len(v)>1 and len({norm(col(x,'ИНЖ')) for x in v})>1}
invalid_inj=[r for r in registry if not re.fullmatch(r'(?:KZT\d{9}|T\d{9})',norm(col(r,'ИНЖ')))]
vets=rows('Ветжурнал'); unresolved=[]; ambiguous=[]
for r in vets:
    name=str(col(r,'Животное') or '').strip()
    if not name: unresolved.append(r); continue
    if re.search(r'\d',name): continue
    hits=[a for a in registry if norm(col(a,'Кличка'))==norm(name)]
    if len(hits)==0: unresolved.append(r)
    elif len(hits)>1: ambiguous.append((r,hits))
milk=rows('Контрольные дойки'); empty_milk=[r for r in milk if col(r,'Milk (kg)') in ('',None)]; zeros=[r for r in milk if str(col(r,'Milk (kg)')) in ('0','0.0')]; high=[r for r in milk if isinstance(col(r,'Milk (kg)'),(int,float)) and col(r,'Milk (kg)')>80]
semen=rows('Осеменения'); no_us=[r for r in semen if not col(r,'Дата УЗИ') or not col(r,'Результат УЗИ')]
calv=rows('Отёлы'); reg_ids={norm(col(r,'Инв. №')) for r in registry}; calves=[r for r in calv if norm(col(r,'Инв. № телёнка')) and norm(col(r,'Инв. № телёнка')) not in reg_ids]
exits=rows('Выбытие'); exit_missing=[r for r in exits if norm(col(r,'ИНЖ')) not in byinj]
for sheet, field in [('Реестр','Порода'),('Реестр','Группа'),('Быки','Кличка'),('Отёлы','Пол телёнка')]:
    counts=collections.Counter(str(col(r,field) or '<empty>').strip() for r in rows(sheet))
    print(sheet,field,'distinct=',len(counts),'top=',counts.most_common(25))
print('registry',len(registry),'unique_inventory',len(byinv),'inventory_collisions',len(collisions),'collision_examples',[(k,[(col(x,'Инв. №'),col(x,'ИНЖ'),col(x,'Дата рождения')) for x in v[:3]]) for k,v in list(collisions.items())[:12]])
print('invalid_inj',len(invalid_inj),'examples',[(col(r,'Инв. №'),col(r,'ИНЖ')) for r in invalid_inj[:20]])
print('vet_without_direct_id',len(unresolved),'ambiguous_name_matches',len(ambiguous),'examples',[(col(r,'Животное'),len(h)) for r,h in ambiguous[:15]])
print('milk',len(milk),'empty',len(empty_milk),'zeros',len(zeros),'high>80',len(high),'high_examples',[(col(r,'Animal ID'),col(r,'Test date'),col(r,'Milk (kg)')) for r in high[:12]])
print('semen_without_ultrasound',len(no_us),'calving_calves_not_registry',len(calves),'exits_without_inj_match',len(exit_missing))
