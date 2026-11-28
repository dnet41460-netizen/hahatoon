const SAMPLE_ANIMALS = [
  {uid:'demo-1001',id:'DEMO-1001',inj:'DEMO-KZ-001',injStatus:'requires_review',name:'Айша',sex:'Тёлка',breed:'Голштинская',birth:'2020-04-18',birthStatus:'ok',mother:'Ару',father:'Арлан',origin:'Рождена в хозяйстве',group:'Раздой',status:'в стаде',milk:34.2,fat:3.91,protein:3.28,scc:112,history:[{type:'vaccine',date:'2026-11-18',activity:'Плановая вакцинация',result:'Выполнено'},{type:'milk',date:'2026-11-16',milk:34.2,fat:3.91,protein:3.28}]},
  {uid:'demo-1002',id:'DEMO-1002',inj:'DEMO-KZ-002',injStatus:'valid',name:'Ару',sex:'Корова',breed:'Голштинская',birth:'2020-04-20',birthStatus:'ok',mother:'',father:'',origin:'Казахстан',group:'Дойное 1',status:'в стаде',milk:31.8,fat:3.74,protein:3.21,scc:155,history:[{type:'insemination',date:'2026-11-12',bull:'Арлан',ultrasoundResult:'Стельная'},{type:'milk',date:'2026-11-16',milk:31.8}]},
  {uid:'demo-1003',id:'DEMO-1003',inj:'DEMO-KZ-003',injStatus:'valid',name:'Майра',sex:'Корова',breed:'Голштинская',birth:'2020-04-22',birthStatus:'ok',mother:'',father:'',origin:'Казахстан',group:'Дойное 2',status:'в стаде',milk:29.5,fat:3.82,protein:3.24,scc:101,history:[{type:'calving',date:'2026-03-12',calfSex:'Тёлочка',calfId:'DEMO-CALF-04'},{type:'milk',date:'2026-11-16',milk:29.5}]},
  {uid:'demo-1004',id:'DEMO-1004',inj:'DEMO-KZ-004',injStatus:'valid',name:'Күн',sex:'Тёлка',breed:'Голштинская',birth:'2020-04-26',birthStatus:'ok',mother:'',father:'',origin:'Казахстан',group:'Нетели',status:'в стаде',milk:0,history:[]},
  {uid:'demo-1005',id:'DEMO-1005',inj:'DEMO-KZ-005',injStatus:'valid',name:'Самал',sex:'Корова',breed:'Голштинская',birth:'2020-04-27',birthStatus:'ok',mother:'',father:'',origin:'Казахстан',group:'Дойное 1',status:'в стаде',milk:36.1,fat:3.88,protein:3.31,scc:178,history:[{type:'vet',date:'2026-11-15',diagnosis:'Контрольный осмотр',veterinarian:'Ветеринарная служба'},{type:'milk',date:'2026-11-16',milk:36.1}]},
  {uid:'demo-1006',id:'DEMO-1006',inj:'DEMO-KZ-006',injStatus:'valid',name:'Бота',sex:'Тёлка',breed:'Голштинская',birth:'2020-04-28',birthStatus:'ok',mother:'',father:'',origin:'Казахстан',group:'Карантин',status:'карантин',milk:0,history:[]},
  {uid:'demo-1007',id:'DEMO-1007',inj:'DEMO-KZ-007',injStatus:'valid',name:'Жұлдыз',sex:'Корова',breed:'Голштинская',birth:'2020-04-29',birthStatus:'ok',mother:'',father:'',origin:'Казахстан',group:'Дойное 2',status:'в стаде',milk:28.7,fat:3.95,protein:3.29,scc:92,history:[{type:'movement',date:'2026-09-10',from:'Раздой',to:'Дойное 2'},{type:'milk',date:'2026-11-16',milk:28.7}]},
  {uid:'demo-1008',id:'DEMO-1008',inj:'DEMO-KZ-008',injStatus:'valid',name:'Нұра',sex:'Корова',breed:'Голштинская',birth:'2020-05-12',birthStatus:'ok',mother:'',father:'',origin:'Казахстан',group:'Сухостой',status:'в стаде',milk:0,history:[{type:'exit',date:'2026-11-18',reason:'Демо-запись'}]}
];

const ROLE_TYPES = {
  'Зоотехник':['insemination','movement','exit'],
  'Ветеринар':['vet','vaccine'],
  'Оператор':['milk','calving'],
  'Руководитель':[]
};
const ROLE_DASHBOARDS={
  'Зоотехник':{eyebrow:'РАБОЧЕЕ МЕСТО · ЗООТЕХНИКА',subtitle:'Воспроизводство стада, производственные группы и оформление движения животных.',attention:'План зоотехника',taskTitle:'План зоотехника',taskPageSubtitle:'Осеменения, контрольные сроки, перемещения и оформление выбытия.',taskSubtitle:'УЗИ, перемещения и оформление выбытия по исходным данным.',taskTypes:['insemination','movement','exit'],filter:'all',
    metrics:(d,a,m)=>[{label:'Животных в стаде',value:fmt(a.filter(x=>clean(x.status)==='в стаде').length),foot:'карточек в активном стаде',icon:'♧',color:'green'},{label:'Осеменения без результата УЗИ',value:fmt(d?.missingUltrasound||0),foot:'требуют проверки результата',icon:'◉',color:'blue'},{label:'Перемещения без связи',value:fmt(d?.unlinkedMovements||0),foot:'строк не связаны с паспортом',icon:'↔',color:'amber'},{label:'Акты выбытия на сверке',value:fmt(d?.unlinkedExits||0),foot:'проверьте карточку и ИНЖ',icon:'⇧',color:'violet'}]},
  'Ветеринар':{eyebrow:'РАБОЧЕЕ МЕСТО · ВЕТЕРИНАРИЯ',subtitle:'Ветистория животных, медицинские записи и сверка связи с паспортом.',attention:'Ветеринарная сверка',taskTitle:'Ветеринарный контроль',taskPageSubtitle:'Сверяйте ветзаписи и добавляйте осмотры и ветмероприятия в паспорта.',taskSubtitle:'Неоднозначные ветзаписи и найденные проблемы идентификации.',taskTypes:['vet','vaccine'],filter:'all',
    metrics:(d,a,m)=>[{label:'Записей в ветжурнале',value:fmt(m.vetRows),foot:'строк в загруженной книге',icon:'✚',color:'green'},{label:'Ветзаписи без точного паспорта',value:fmt(d?.ambiguousVetLinks||0),foot:'выберите животное после сверки',icon:'⌁',color:'amber'},{label:'Связи, требующие проверки',value:fmt((d?.unmatchedVetLinks||0)+(d?.injReview||0)),foot:'ИНЖ или паспорт не распознаны',icon:'⚠',color:'violet'},{label:'Животных в реестре',value:fmt(a.length),foot:'доступно для просмотра истории',icon:'♧',color:'blue'}]},
  'Оператор':{eyebrow:'РАБОЧЕЕ МЕСТО · ПРОИЗВОДСТВО',subtitle:'Контрольные дойки, показатели молока и регистрация отёлов.',attention:'Контроль производства',taskTitle:'Производственные записи',taskPageSubtitle:'Вносите контрольные дойки и отёлы, сверяйте аномалии молока и карточки телят.',taskSubtitle:'Аномальные контрольные дойки и телята без карточки в реестре.',taskTypes:['milk','calving'],filter:'all',
    metrics:(d,a,m)=>[{label:'Средний удой на корову',value:m.average?`${fmt(m.average)}<small> кг</small>`:'—',foot:'по последнему контролю',icon:'◉',color:'blue'},{label:'Контрольные дойки',value:fmt(m.milkRows),foot:'строк в загруженной книге',icon:'◌',color:'green'},{label:'Дойки на проверке',value:fmt(d?.milkAnomalies||0),foot:'аномалии и пропущенные значения',icon:'⌁',color:'amber'},{label:'Телята без карточки',value:fmt(d?.calvesMissingRegistry||0),foot:'добавьте карточки после сверки',icon:'♧',color:'violet'}]},
  'Руководитель':{eyebrow:'СВОДНАЯ ПАНЕЛЬ · КОМПЛЕКС СКО',subtitle:'Общие показатели стада, производства и качества данных комплекса.',attention:'Сводка замечаний',taskTitle:'Общая очередь проверок',taskPageSubtitle:'Сводные замечания по всем направлениям. Создание записей доступно профилям специалистов.',taskSubtitle:'Общая очередь проверок по загруженным данным.',taskTypes:null,filter:'all',
    metrics:(d,a,m)=>[{label:'Животных в реестре',value:fmt(a.length),foot:'все карточки стада',icon:'♧',color:'green'},{label:'Животных в стаде',value:fmt(a.filter(x=>clean(x.status)==='в стаде').length),foot:'активные карточки',icon:'◉',color:'blue'},{label:'Замечаний в проверках',value:m.quality===null?'—':fmt(m.quality),foot:'по всем типам диагностики',icon:'⌁',color:'amber'},{label:'Карточки с пропусками',value:fmt(d?.historyIncomplete||0),foot:'история или сведения неполны',icon:'◌',color:'violet'}]}
};
const ROLE_KEYS={'Зоотехник':'zootech','Ветеринар':'vet','Оператор':'operator','Руководитель':'manager'};
const TYPE_LABELS={insemination:'Осеменение',calving:'Отёл',milk:'Контрольная дойка',vet:'Ветеринарная запись',vaccine:'Ветмероприятие',movement:'Перемещение',exit:'Выбытие'};
const TYPE_ICONS={insemination:'◉',calving:'♧',milk:'◌',vet:'✚',vaccine:'✳',movement:'↔',exit:'⇧'};
const SHEET_NAMES=['Реестр','Осеменения','Отёлы','Контрольные дойки','Ветжурнал','Ветмероприятия','Перемещения','Выбытие','Быки'];
const QUALITY_TYPES={
  inventoryCollisions:{label:'Коллизии инвентарных номеров',description:'Повторные номера с разными ИНЖ или датами рождения; карточки остаются раздельными.',rows:d=>d.inventoryCollisions||[]},
  injReview:{label:'ИНЖ требует сверки',description:'Пустые или нераспознанные идентификаторы сохранены в исходном виде.',rows:d=>d.injReview||[]},
  vetAmbiguous:{label:'Ветзаписи без однозначной привязки',description:'Выберите кандидата только после проверки ИНЖ и даты рождения.',rows:d=>(d.vetAmbiguous||[]).filter(x=>!x.resolved)},
  milkAnomalies:{label:'Аномалии контрольных доек',description:'Нули, пропуски и значения выше ожидаемого диапазона исключены из среднего удоя.',rows:d=>d.milkAnomalies||[]},
  missingUltrasound:{label:'Осеменения без результата УЗИ',description:'Найдены осеменения, которым не хватает даты проверки или её результата.',rows:d=>d.missingUltrasound||[]},
  calvesMissingRegistry:{label:'Телята не внесены в реестр',description:'Записи об отёлах с номером телёнка, которого нет в реестре.',rows:d=>d.calvesMissingRegistry||[]},
  unlinkedExits:{label:'Акты выбытия без связи',description:'Акт не удалось однозначно связать с паспортом по ИНЖ или инвентарному номеру.',rows:d=>d.unlinkedExits||[]},
  unlinkedMovements:{label:'Перемещения без связи',description:'Строка перемещения не связана с паспортом животного.',rows:d=>d.unlinkedMovements||[]},
  dateReview:{label:'Даты требуют проверки',description:'Двусмысленные даты со слешем нормализованы по формату ДД/ММ/ГГГГ и помечены.',rows:d=>d.dateReview||[]},
  unrecognizedVariants:{label:'Неизвестные варианты справочников',description:'Новые значения не подменялись автоматически; проверьте и сопоставьте их вручную.',rows:d=>Object.entries(d.unrecognizedVariants||{}).flatMap(([field,items])=>items.map(x=>({...x,field})))},
};

const state={user:null,role:'\u0417\u043e\u043e\u0442\u0435\u0445\u043d\u0438\u043a',animals:[...SAMPLE_ANIMALS],book:null,diagnostics:null,audit:[],records:{},summary:null,taskResolutions:[],isDemo:false,demoMode:true,demoAccounts:[],search:'',page:1,pageSize:15,qualityFilter:'all',taskFilter:'all',milkRange:7,herdScope:'active'};
let toastTimer=null,pendingEvent=null,modalReturnFocus=null;
const $=(selector,root=document)=>root.querySelector(selector);
const $$=(selector,root=document)=>[...root.querySelectorAll(selector)];
const esc=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const num=value=>{const parsed=Number(String(value??'').replace(',','.'));return Number.isFinite(parsed)?parsed:null};
const fmt=value=>new Intl.NumberFormat('ru-RU',{maximumFractionDigits:1}).format(value||0);
const clean=value=>String(value??'').trim().toLocaleLowerCase('ru');
const dayLabel=value=>{if(!value)return'Дата не указана';const d=new Date(value);return Number.isNaN(+d)?String(value):d.toLocaleDateString('ru-RU',{day:'2-digit',month:'short',year:'numeric'})};
const plural=(n,forms)=>{const x=Math.abs(n)%100,y=x%10;return x>10&&x<20?forms[2]:y>1&&y<5?forms[1]:y===1?forms[0]:forms[2]};

function toast(message,kind='info'){
  const node=$('#toast');node.textContent=message;node.dataset.kind=kind;node.classList.add('show');
  clearTimeout(toastTimer);toastTimer=setTimeout(()=>node.classList.remove('show'),3200);
}
async function request(url,options={}){
  const headers=new Headers(options.headers||{});
  if(options.body&&!headers.has('Content-Type')&&!(options.body instanceof FormData))headers.set('Content-Type','application/json');
  let response;
  try{response=await fetch(url,{...options,headers})}catch(error){throw new Error('Не удалось связаться с локальным сервером. Проверьте, что он запущен.')}
  const body=await response.json().catch(()=>({error:'Сервер вернул некорректный ответ'}));
  if(!response.ok){const error=new Error(body.error||`Request failed (${response.status})`);error.status=response.status;error.body=body;if(response.status===401&&state.user&&!['/api/login','/api/logout','/api/switch-account'].includes(url))handleExpiredSession();throw error}
  return body;
}
function applyServerState(data){
  state.book=data.imported?data:null;state.taskResolutions=data.taskResolutions||[];state.animals=(data.animals&&data.animals.length)?data.animals:[...SAMPLE_ANIMALS];
  state.diagnostics=data.diagnostics||null;state.audit=data.audit||[];state.records=data.records||{};state.summary=data.summary||null;state.isDemo=Boolean(data.isDemo||String(data.fileName||'').includes('Встроенный сценарий'));
  if(data.imported){$('#demoBanner').classList.remove('hidden');const title=state.isDemo?'Встроенный сценарий с аномалиями':'Книга загружена';$('#demoBanner b').textContent=title;$('#demoBanner small').textContent=state.isDemo?'Вымышленные строки показывают, как система находит спорные даты, номера и связи.':'Данные сохранены локально. Проверьте предупреждения импорта перед работой.';$('#loadDemoButton').textContent=state.isDemo?'Заново открыть сценарий':'Открыть сценарий проверки'}
  else{$('#demoBanner').classList.remove('hidden');$('#demoBanner b').textContent='Демонстрационный набор';$('#demoBanner small').textContent='Вымышленные карточки. Импортируйте книгу или откройте встроенный сценарий с ошибками данных.'}
  renderAll();if(data.imported)renderImportResult(data);
}
async function loadPersistedState(){
  try{const data=await request('/api/state');if(data.imported||data.animals?.length){applyServerState(data);$('#syncState').textContent='Локальная база загружена'}}
  catch(error){$('#syncState').textContent='Локальный сервер недоступен';toast(error.message,'error')}
}

function navigate(view){
  const target=$(`#view-${view}`);if(!target)return;
  $$('.view').forEach(node=>node.classList.toggle('active-view',node===target));
  $$('.nav-item').forEach(node=>node.classList.toggle('active',node.dataset.view===view));
  const labels={overview:'Обзор',animals:'Животные',tasks:'Задачи',analytics:'Аналитика',quality:'Качество данных',import:'Импорт данных',activity:'Журнал действий'};
  $('#breadcrumbCurrent').textContent=labels[view]||'Обзор';$('#sidebar').classList.remove('open');
  if(view==='animals')renderAnimals();if(view==='tasks')renderTasks();if(view==='activity')renderActivity();if(view==='quality')renderQuality();
}
function resetUserData(){state.animals=[];state.book=null;state.diagnostics=null;state.audit=[];state.records={};state.summary=null;state.taskResolutions=[];state.isDemo=false;state.page=1;state.user=null;state.role='';}
function showLogin(message=''){resetUserData();$('.app-shell').classList.add('hidden');$('#loginScreen').classList.remove('hidden');$('#loginError').textContent=message;}
function handleExpiredSession(){showLogin('\u0421\u0435\u0441\u0441\u0438\u044f \u0437\u0430\u0432\u0435\u0440\u0448\u0438\u043b\u0430\u0441\u044c. \u0412\u043e\u0439\u0434\u0438\u0442\u0435 \u0441\u043d\u043e\u0432\u0430.');}
function setUser(user){state.user=user;state.role=user.role;state.taskFilter=ROLE_DASHBOARDS[user.role]?.filter||'all';$('#userRoleLabel').textContent=user.role;$('#topRoleLabel').textContent=user.role;$('#userName').textContent=user.displayName;$('#userAvatar').textContent=(user.displayName||user.username).split(/\s+/).map(x=>x[0]).slice(0,2).join('').toUpperCase();$('.top-avatar').textContent=$('#userAvatar').textContent;$('#loginScreen').classList.add('hidden');$('.app-shell').classList.remove('hidden');$('#profileMenu').classList.add('hidden');renderAll()}
async function login(username,password){const data=await request('/api/login',{method:'POST',body:JSON.stringify({username,password})});resetUserData();setUser(data);await loadPersistedState()}
async function logout(){await request('/api/logout',{method:'POST',body:'{}'});showLogin('\u0412\u044b \u0432\u044b\u0448\u043b\u0438 \u0438\u0437 \u0430\u043a\u043a\u0430\u0443\u043d\u0442\u0430.')}
function renderDemoAccounts(){const demo=Boolean(state.demoMode);$('.demo-logins').classList.toggle('hidden',!demo);$('.quick-logins').classList.toggle('hidden',!demo);$('#switchAccountButton').textContent=demo?'\u0421\u043c\u0435\u043d\u0438\u0442\u044c \u0430\u043a\u043a\u0430\u0443\u043d\u0442':'\u0412\u043e\u0439\u0442\u0438 \u043f\u043e\u0434 \u0434\u0440\u0443\u0433\u0438\u043c \u0430\u043a\u043a\u0430\u0443\u043d\u0442\u043e\u043c';$('#accountDialogTitle').textContent=demo?'\u0421\u043c\u0435\u043d\u0430 \u0434\u0435\u043c\u043e-\u0430\u043a\u043a\u0430\u0443\u043d\u0442\u0430':'\u0421\u043c\u0435\u043d\u0430 \u0430\u043a\u043a\u0430\u0443\u043d\u0442\u0430';$('#accountList').innerHTML=(state.demoAccounts||[]).map(account=>`<button class="account-option" type="button" data-account="${esc(account.username)}"><b>${esc(account.displayName)}</b><span>${esc(({zootech:'\u0417\u043e\u043e\u0442\u0435\u0445\u043d\u0438\u043a',vet:'\u0412\u0435\u0442\u0432\u0440\u0430\u0447',operator:'\u041e\u043f\u0435\u0440\u0430\u0442\u043e\u0440',manager:'\u0420\u0443\u043a\u043e\u0432\u043e\u0434\u0438\u0442\u0435\u043b\u044c'})[account.role]||account.role)}</span></button>`).join('');}
async function switchAccount(username){if(!state.demoMode){await logout();return}const user=await request('/api/switch-account',{method:'POST',body:JSON.stringify({username})});resetUserData();setUser(user);$('#accountBackdrop').classList.add('hidden');await loadPersistedState()}
async function bootstrapAuth(){try{const config=await request('/api/config');state.demoMode=Boolean(config.demoMode);state.demoAccounts=config.demoAccounts||[];renderDemoAccounts();const health=await request('/health');$('#appVersion').textContent=health.version||'dev';const user=await request('/api/me');setUser(user);await loadPersistedState()}catch(error){if(error.status===401){showLogin('\u0412\u043e\u0439\u0434\u0438\u0442\u0435 \u0432 \u0441\u0438\u0441\u0442\u0435\u043c\u0443.');return}showLogin(`\u041d\u0435 \u0443\u0434\u0430\u043b\u043e\u0441\u044c \u043f\u043e\u0434\u043a\u043b\u044e\u0447\u0438\u0442\u044c\u0441\u044f \u043a BoviID: ${error.message}`)}}
function renderPermissions(){
  const canMaster=state.role==='Зоотехник';
  $$('[data-view="import"]').forEach(el=>el.classList.toggle('hidden',state.role==='Руководитель'));
  ['#addAnimalButton','#addAnimalButton2'].forEach(s=>{const el=$(s);if(el)el.classList.toggle('hidden',!canMaster)});
  const actionNames={'Зоотехник':'＋ Новая запись зоотехника','Ветеринар':'＋ Новая ветзапись','Оператор':'＋ Новая запись оператора','Руководитель':'Только просмотр'};
  $('#addTaskButton').textContent=actionNames[state.role];$('#addTaskButton').title=ROLE_TYPES[state.role].length?`Доступно: ${ROLE_TYPES[state.role].map(x=>TYPE_LABELS[x]).join(', ')}`:'Для создания записей выберите профиль специалиста';
  $('#addTaskButton').disabled=!ROLE_TYPES[state.role].length;
  const dashboard=ROLE_DASHBOARDS[state.role];$('#tasksEyebrow').textContent=dashboard.eyebrow;$('#tasksTitle').textContent=dashboard.taskTitle;$('#tasksSubtitle').textContent=dashboard.taskPageSubtitle;
  const filterOptions={'Зоотехник':[['all','Все задачи'],['repro','Осеменения'],['movement','Перемещения'],['exit','Выбытие']], 'Ветеринар':[['all','Все ветпроверки'],['vet','Ветзаписи']], 'Оператор':[['all','Все задачи'],['milk','Контрольные дойки']], 'Руководитель':[['all','Все проверки'],['vet','Ветеринария'],['repro','Воспроизводство'],['milk','Контрольные дойки']]}[state.role];
  const taskFilter=$('#taskFilter');if(taskFilter){const selected=state.taskFilter;taskFilter.innerHTML=filterOptions.map(([value,label])=>`<option value="${value}">${label}</option>`).join('');taskFilter.value=filterOptions.some(([value])=>value===selected)?selected:'all';state.taskFilter=taskFilter.value}
}

function groupCounts(){if(state.herdScope==='active'&&state.summary?.groups)return state.summary.groups;const out={};for(const animal of state.animals){if(state.herdScope==='active'&&clean(animal.status)!=='\u0432 \u0441\u0442\u0430\u0434\u0435')continue;const group=animal.group||'\u0411\u0435\u0437 \u0433\u0440\u0443\u043f\u043f\u044b';out[group]=(out[group]||0)+1}return out}
function currentHerd(){return state.animals.filter(a=>clean(a.status)==='в стаде')}
function qualityTotal(){const summary=state.diagnostics?.summary;if(!summary)return null;return ['dateReview','injReview','inventoryCollisions','ambiguousVetLinks','milkAnomalies','missingUltrasound','calvesMissingRegistry','unlinkedExits','unlinkedMovements'].reduce((sum,key)=>sum+(summary[key]||0),0)}
function milkSeries(){
  const sheets=state.book?.sheets||{};const sheet=Object.entries(sheets).find(([name])=>name.toLocaleLowerCase('ru').includes('\u0434\u043e\u0439'))?.[1];const rows=sheet?.rows||[];
  const value=(row,terms)=>{const entry=Object.entries(row).find(([key])=>terms.some(term=>key.toLocaleLowerCase('ru').includes(term)));return entry?.[1]};
  const collisions=new Set((state.diagnostics?.inventoryCollisions||[]).map(x=>String(x.inventory)));
  const valid=[];
  for(const row of rows){const id=String(value(row,['animal id','\u0438\u043d\u0432'])??'').replace(/\.0$/,'');const date=normalizeClientDate(value(row,['test date','\u0434\u0430\u0442\u0430']));const milk=num(value(row,['milk','\u0443\u0434\u043e\u0439']));if(!date||milk===null||milk<=0||milk>=80||milk===99.9||collisions.has(id))continue;valid.push({id,date,milk,fat:num(value(row,['fat','\u0436\u0438\u0440'])),protein:num(value(row,['protein','\u0431\u0435\u043b\u043e\u043a']))})}
  const allDates=[...new Set(valid.map(row=>row.date))].sort();const latest=allDates.at(-1);const start=latest?new Date(new Date(latest+'T00:00:00Z').getTime()-(state.milkRange-1)*86400000).toISOString().slice(0,10):'';const dates=allDates.filter(date=>date>=start);const selectedDates=new Set(dates);const selected=valid.filter(row=>selectedDates.has(row.date));const avg=key=>{const list=selected.map(row=>row[key]).filter(value=>value!==null&&value>0);return list.length?list.reduce((a,b)=>a+b,0)/list.length:0};
  return {average:avg('milk'),fat:avg('fat'),protein:avg('protein'),series:dates.map(date=>{const values=selected.filter(row=>row.date===date).map(row=>row.milk);return values.reduce((a,b)=>a+b,0)/values.length}),labels:dates.map(date=>new Date(date+'T00:00:00').toLocaleDateString('ru-RU',{day:'2-digit',month:'short'}))};
}
function normalizeClientDate(value){
  if(value===null||value===undefined||value==='')return'';
  if(typeof value==='number'){const d=new Date(Date.UTC(1899,11,30)+value*86400000);return d.toISOString().slice(0,10)}
  const s=String(value).trim();if(/^\d{4}-\d\d-\d\d$/.test(s))return s;
  const iso=s.match(/^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$/);if(iso)return `${iso[1]}-${iso[2].padStart(2,'0')}-${iso[3].padStart(2,'0')}`;
  const dmy=s.match(/^(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})$/);const slash=s.match(/^(\d{1,2})\/(\d{1,2})\/(\d{2,4})$/);const m=dmy||slash;if(m){let y=Number(m[3]);if(y<100)y+=y<70?2000:1900;const d=String(m[1]).padStart(2,'0'),mo=String(m[2]).padStart(2,'0');return `${y}-${mo}-${d}`}
  const d=new Date(s);return Number.isNaN(+d)?'':d.toISOString().slice(0,10);
}
function renderDonut(groups){
  const all=Object.entries(groups).sort((a,b)=>b[1]-a[1]);const shown=all.slice(0,5);const remainder=all.slice(5).reduce((sum,item)=>sum+item[1],0);if(remainder)shown.push(['\u0414\u0440\u0443\u0433\u0438\u0435',remainder]);
  const colors=['#3e7957','#75a576','#b5ca93','#d6dfc4','#a7b5ab','#8d9f91'];const total=all.reduce((sum,item)=>sum+item[1],0);let point=0;
  const parts=shown.map(([,count],i)=>{const start=point;point+=total?count/total*100:0;return `${colors[i%colors.length]} ${start.toFixed(2)}% ${point.toFixed(2)}%`});
  $('#herdDonut').style.background=parts.length?`conic-gradient(${parts.join(',')})`:'#e8ede8';$('#donutTotal').textContent=fmt(total);
  $('#herdLegend').innerHTML=shown.map(([name,count],i)=>`<div class="legend-item"><i class="legend-swatch" style="background:${colors[i%colors.length]}"></i><span>${esc(name)}</span><b>${fmt(count)}</b></div>`).join('')||'<span class="muted">\u041d\u0435\u0442 \u0434\u0430\u043d\u043d\u044b\u0445 \u043e \u0441\u0442\u0430\u0434\u0435</span>';
}
function drawMilkChart(info){
  if(!info.series.length){$('#milkChart').innerHTML='<div class="empty-state">Нет доек за выбранный период.</div>';$('#milkAxis').innerHTML='';return}
  const values=info.series,w=560,h=120,p=8,min=Math.min(...values)-1,max=Math.max(...values)+1||1;
  const pts=values.map((v,i)=>[values.length===1?w/2:p+i*(w-2*p)/(values.length-1),h-p-(v-min)/(max-min)*(h-2*p)]);
  const line=pts.map((pt,i)=>(i?'L':'M')+pt[0].toFixed(1)+' '+pt[1].toFixed(1)).join(' ');const area=`${line} L ${pts.at(-1)[0]} ${h} L ${pts[0][0]} ${h} Z`;
  const grid=[26,58,90].map(y=>`<line x1="0" y1="${y}" x2="${w}" y2="${y}" stroke="#e7ece7" stroke-dasharray="2 5"/>`).join('');
  $('#milkChart').innerHTML=`<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="Средний удой за выбранный период"><defs><linearGradient id="milkFill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#8eaa8e" stop-opacity=".17"/><stop offset="1" stop-color="#8eaa8e" stop-opacity="0"/></linearGradient></defs>${grid}<path d="${area}" fill="url(#milkFill)"/><path d="${line}" fill="none" stroke="#497b59" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>${pts.map(pt=>`<circle cx="${pt[0]}" cy="${pt[1]}" r="2.8" fill="#fff" stroke="#497b59" stroke-width="1.8"/>`).join('')}</svg>`;
  $('#milkAxis').innerHTML=info.labels.length?info.labels.map(x=>`<span>${esc(x)}</span>`).join(''):'<span>Нет контрольных доек</span>';
}

function renderDashboard(){
  const active=currentHerd(),groups=groupCounts(),milk=milkSeries(),diagnostic=state.diagnostics?.summary;
  const qTotal=qualityTotal(),sheets=state.diagnostics?.sheets||{};
  const dashboard=ROLE_DASHBOARDS[state.role]||ROLE_DASHBOARDS['Зоотехник'];
  $('#dashboardTitle').innerHTML=`\u0414\u043e\u0431\u0440\u043e\u0435 \u0443\u0442\u0440\u043e, ${esc(state.user?.displayName||'\u0410\u0439\u0433\u0435\u0440\u0438\u043c \u041a.')} <span class="wave">\u2733</span>`;$('#dashboardEyebrow').textContent=dashboard.eyebrow;$('#dashboardSubtitle').textContent=dashboard.subtitle;
  $('#attentionHeading').textContent=dashboard.attention;$('#attentionSubtitle').textContent=dashboard.taskSubtitle;
  const metricContext={average:milk.average,vetRows:Number(sheets['Ветжурнал']||0),milkRows:Number(sheets['Контрольные дойки']||0),quality:qTotal};
  const metricCards=dashboard.metrics(diagnostic,state.animals,metricContext);
  $('#metricGrid').dataset.role=ROLE_KEYS[state.role];
  $('#metricGrid').innerHTML=metricCards.map((item,i)=>`<article class="metric-card ${i===0?'metric-green':''}"><div class="metric-top"><span>${esc(item.label)}</span><span class="metric-icon ${item.color==='blue'?'icon-blue':item.color==='amber'?'icon-amber':item.color==='violet'?'icon-violet':''}">${item.icon}</span></div><div class="metric-value">${item.value}</div><div class="metric-foot"><span>${esc(item.foot)}</span><span class="sparkline spark-${item.color}">▁▂▃▄▅▆▇█</span></div></article>`).join('');
  $('#animalNavCount').textContent=fmt(state.animals.length);$('#chartMilkValue').innerHTML=milk.average?`${fmt(milk.average)} <small>кг</small>`:'Нет данных';$('#analyticsMilk').innerHTML=milk.average?`${fmt(milk.average)}<small> кг</small>`:'—';
  $('#analyticsFat').innerHTML=milk.fat?`${fmt(milk.fat)}<small>%</small>`:'—';$('#analyticsProtein').innerHTML=milk.protein?`${fmt(milk.protein)}<small>%</small>`:'—';
  $('#qualityNavCount').textContent=qTotal===null?'—':fmt(qTotal);
  $('#dataUpdatedHint').textContent=state.book?(state.isDemo?'Встроенный тестовый набор':'Загружено '+esc(state.book.fileName||'из Excel')):'Вымышленные карточки для показа интерфейса';
  $('#todayDate').textContent=new Date().toLocaleDateString('ru-RU',{day:'numeric',month:'long'}).toLocaleUpperCase('ru');
  renderDonut(groups);drawMilkChart(milk);renderEvents();renderAttention();renderGroupBars(groups);renderDataQuality();
}
function renderGroupBars(groups){const all=Object.entries(groups).sort((a,b)=>b[1]-a[1]);const rows=all.slice(0,7);const remainder=all.slice(7).reduce((sum,item)=>sum+item[1],0);if(remainder)rows.push(['\u0414\u0440\u0443\u0433\u0438\u0435',remainder]);const max=Math.max(1,...rows.map(x=>x[1]));$('#groupBars').innerHTML=rows.map(([group,count])=>`<div class="group-bar-row"><span>${esc(group)}</span><span class="group-bar-track"><i class="group-bar-fill" style="width:${count/max*100}%"></i></span><b>${fmt(count)}</b></div>`).join('')||'<p class="muted">\u041d\u0435\u0442 \u0441\u0432\u0435\u0434\u0435\u043d\u0438\u0439 \u043e \u0433\u0440\u0443\u043f\u043f\u0430\u0445.</p>'}
function renderDataQuality(){
  const required=state.summary?.passportCompletenessPercent??(state.animals.length?Math.round(state.animals.filter(a=>a.inj&&a.birth&&a.breed&&a.history?.length).length/state.animals.length*100):0);
  $('#analyticsQuality').innerHTML=state.animals.length?`${required}<small>%</small>`:'\u2014';
  const rows=[['\u0418\u041d\u0416',state.animals.filter(a=>a.injStatus==='requires_review').length],['\u0414\u0430\u0442\u0430 \u0440\u043e\u0436\u0434\u0435\u043d\u0438\u044f',state.animals.filter(a=>a.birthStatus==='review'||a.birthStatus==='invalid').length],['\u0418\u0441\u0442\u043e\u0440\u0438\u044f \u0441\u043e\u0431\u044b\u0442\u0438\u0439',state.animals.filter(a=>!a.history?.length).length],['\u0421\u0432\u044f\u0437\u044c \u0441 \u0440\u043e\u0434\u0438\u0442\u0435\u043b\u044f\u043c\u0438',state.animals.filter(a=>!a.mother&&!a.father&&!a.origin).length]];
  $('#dataQualityList').innerHTML=rows.map(([label,count])=>`<div class="quality-row"><span>${esc(label)}</span><span class="quality-track"><i style="width:${state.animals.length?count/state.animals.length*100:0}%"></i></span><b>${fmt(count)}</b></div>`).join('');
}
function getTasks(){
  const tasks=[];const d=state.diagnostics;if(!d)return [];
  const push=(list,type,title)=>{for(const item of list||[]){const batchId=state.book?.importReport?.batchId??'';const sheet=item.sheet||'';const row=Number(item.row)||0;tasks.push({type,title,item,uid:item.uid||null,taskKey:JSON.stringify([batchId,type,sheet,row])})}};
  push(d.missingUltrasound,'insemination','Нет даты или результата УЗИ');push(d.unlinkedMovements,'movement','Проверить связь перемещения');push(d.milkAnomalies,'milk','Проверить контрольную дойку');push(d.calvesMissingRegistry,'calving','Телёнок не внесён в реестр');push(d.unlinkedExits,'exit','Проверить связь акта выбытия');
  for(const row of d.vetAmbiguous||[])if(!row.resolved){const batchId=state.book?.importReport?.batchId??'';tasks.push({type:'vet',title:'\u041f\u0440\u043e\u0432\u0435\u0440\u0438\u0442\u044c \u043f\u0440\u0438\u0432\u044f\u0437\u043a\u0443 \u0432\u0435\u0442\u0437\u0430\u043f\u0438\u0441\u0438',item:row,taskKey:JSON.stringify([batchId,'vet',row.sheet||'',Number(row.row)||0])})}
  return tasks;
}
function getRoleTasks(){const types=ROLE_DASHBOARDS[state.role]?.taskTypes;const closed=new Set(state.taskResolutions.map(item=>item.taskKey));const tasks=getTasks().filter(task=>!closed.has(task.taskKey));return types?tasks.filter(task=>types.includes(task.type)):tasks}
function renderAttention(){
  const tasks=getRoleTasks().slice(0,4);$('#attentionCount').textContent=tasks.length;
  $('#attentionList').innerHTML=tasks.map(t=>`<button class="attention-item" data-quality-open="${esc(t.type)}" data-row="${esc(t.item.row)}"><span class="attention-ico ${t.type==='milk'?'amber':'red'}">${TYPE_ICONS[t.type]||'!'}</span><span class="attention-text"><b>${esc(t.title)}</b><small>${esc(t.item.inventory||t.item.value||t.item.calfId||'Строка '+t.item.row)}</small></span><span class="attention-date">Строка ${esc(t.item.row)}</span></button>`).join('')||`<div class="empty-state">${state.diagnostics?'Замечаний, требующих внимания, нет.':'Импортируйте книгу, чтобы проверить цепочки событий.'}</div>`;
}
function renderEvents(){
  const items=[...state.audit].slice(0,4);const host=$('#activityList');
  host.innerHTML=items.length?items.map(a=>`<div class="activity-item"><span class="activity-avatar">${esc((a.role||'').slice(0,1))}</span><span class="activity-text"><b>${esc(auditText(a))}</b><small>${esc(a.entityId||'')}</small></span><span class="activity-time">${esc(dayLabel(a.createdAt))}</span></div>`).join(''):`<div class="activity-empty">${state.book?'Изменений после импорта пока нет.':'Журнал появится после первого сохранения.'}</div>`;
}

function renderAnimals(){
  const query=$('#animalSearch')?.value?.trim().toLocaleLowerCase('ru')||'';const status=$('#statusFilter')?.value||'all';const group=$('#groupFilter')?.value||'all';
  const collisions=new Set((state.diagnostics?.inventoryCollisions||[]).map(x=>String(x.inventory)));
  const filtered=state.animals.filter(a=>[a.id,a.inj,a.name,a.breed,a.group].join(' ').toLocaleLowerCase('ru').includes(query)&&(status==='all'||clean(a.status)===status)&&(group==='all'||a.group===group));
  const pages=Math.max(1,Math.ceil(filtered.length/state.pageSize));state.page=Math.min(state.page,pages);const start=(state.page-1)*state.pageSize;const visible=filtered.slice(start,start+state.pageSize);
  $('#animalRows').innerHTML=visible.map((a,i)=>{const collision=collisions.has(String(a.id));const review=a.injStatus==='requires_review';return `<tr tabindex="0" role="button" data-animal-uid="${esc(a.uid)}"><td><div class="animal-cell"><span class="cow-avatar alt-${i%4}">♧</span><span><b>${esc(a.name||'Без клички')}</b><small>${esc(a.sex||'Пол не указан')} · ${esc(a.birth||'дата рождения не указана')}</small></span></div></td><td><span class="id-cell">${esc(a.id||'—')}</span><br><small>${esc(a.inj||'ИНЖ не указан')}</small>${collision?'<br><span class="table-warning">коллизия номера</span>':''}${review?'<br><span class="table-warning">ИНЖ требует сверки</span>':''}</td><td>${esc(a.breed||'Не указана')}</td><td><span class="group-pill">${esc(a.group||'Без группы')}</span></td><td class="milk-cell">${a.milk&&a.milk<80?fmt(a.milk)+' кг':'—'}${a.milk>=80?'<span class="table-warning">проверить</span>':''}</td><td><span class="status-pill ${statusClass(a.status)}">${esc(statusLabel(a.status))}</span></td><td class="row-arrow">›</td></tr>`}).join('')||'<tr><td colspan="7" class="empty-state">По вашему запросу животных не найдено.</td></tr>';
  $('#tableResultCount').textContent=filtered.length?`Показаны ${start+1}–${Math.min(start+state.pageSize,filtered.length)} из ${fmt(filtered.length)} животных`:'Животные не найдены';
  const groups=[...new Set(state.animals.map(a=>a.group).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'ru'));const gf=$('#groupFilter'),old=gf.value;gf.innerHTML='<option value="all">Все группы</option>'+groups.map(x=>`<option value="${esc(x)}">${esc(x)}</option>`).join('');if(groups.includes(old))gf.value=old;
  const first=Math.max(1,state.page-2),last=Math.min(pages,first+4);$('#animalPagination').innerHTML=`<button data-page="prev" ${state.page===1?'disabled':''} aria-label="Предыдущая страница">‹</button>${Array.from({length:last-first+1},(_,i)=>first+i).map(n=>`<button data-page="${n}" class="${n===state.page?'page-current':''}" aria-label="Страница ${n}">${n}</button>`).join('')}<button data-page="next" ${state.page===pages?'disabled':''} aria-label="Следующая страница">›</button>`;
}
function statusClass(status){const x=clean(status);return x==='в стаде'||x==='активно'?'active':x==='карантин'?'quarantine':'departed'}
function statusLabel(status){return status||'Не указан'}

function parentLinkMarkup(value){
  const key=clean(value);if(!key)return esc(value);
  const candidates=state.animals.filter(a=>[a.name,a.inj,a.id].some(v=>clean(v)===key));
  return candidates.length===1?`<button type="button" class="parent-link" data-open-uid="${esc(candidates[0].uid)}">${esc(value)} \u2197</button>`:esc(value)+(candidates.length?` <small>(\u043d\u0435\u0441\u043a\u043e\u043b\u044c\u043a\u043e \u043a\u0430\u0440\u0442\u043e\u0447\u0435\u043a)</small>`:` <small>(\u0441\u0432\u044f\u0437\u044c \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u0430)</small>`);
}
function renderLactationChart(animal){
  const source=(animal.milkRecords||[]).filter(x=>x.milk!==null&&x.milk>0&&x.milk<80&&x.anomaly!=="implausible_high"&&x.dim!==null&&x.dim!==undefined&&x.dim!=="").sort((a,b)=>String(a.date||"").localeCompare(String(b.date||"")));
  if(!source.length)return `<section class="passport-lactations"><h3 class="passport-subtitle">\u041a\u0440\u0438\u0432\u0430\u044f \u0443\u0434\u043e\u044f \u043f\u043e \u043b\u0430\u043a\u0442\u0430\u0446\u0438\u044f\u043c</h3><p class="muted">\u0412 \u0438\u0441\u0445\u043e\u0434\u043d\u044b\u0445 \u0434\u0430\u043d\u043d\u044b\u0445 \u043d\u0435\u0442 DIM (\u0434\u043d\u0435\u0439 \u043b\u0430\u043a\u0442\u0430\u0446\u0438\u0438); \u0433\u0440\u0430\u0444\u0438\u043a \u043d\u0435 \u043f\u043e\u0441\u0442\u0440\u043e\u0435\u043d.</p></section>`;
  const groups=[];let previousDim=null,current=null;
  for(const row of source){const dim=Number(row.dim);if(previousDim!==null&&dim<previousDim){current=null}if(!current){current={rows:[]};groups.push(current)}current.rows.push({...row,dim});previousDim=dim}
  return `<section class="passport-lactations"><h3 class="passport-subtitle">\u041a\u0440\u0438\u0432\u0430\u044f \u0443\u0434\u043e\u044f \u043f\u043e \u043b\u0430\u043a\u0442\u0430\u0446\u0438\u044f\u043c</h3>${groups.map((group,index)=>{const values=group.rows.map(x=>Number(x.milk));const min=Math.min(...values),max=Math.max(...values),span=max-min||1;const points=group.rows.map((x,i)=>[18+(Number(x.dim)/Math.max(305,...group.rows.map(item=>Number(item.dim))))*540,94-((Number(x.milk)-min)/span)*70]);const path=points.map((pt,i)=>`${i?'L':'M'}${pt[0].toFixed(1)} ${pt[1].toFixed(1)}`).join(' ');const average=values.reduce((a,b)=>a+b,0)/values.length;return `<div class="lactation-chart"><div><b>\u041b\u0430\u043a\u0442\u0430\u0446\u0438\u044f ${index+1}</b><small>${fmt(average)} \u043a\u0433 \u0441\u0440\u0435\u0434\u043d\u0435\u0435 \u00b7 ${group.rows.length} \u0438\u0437\u043c\u0435\u0440\u0435\u043d\u0438\u0439</small></div><svg viewBox="0 0 580 110" role="img" aria-label="\u0423\u0434\u043e\u0439 \u043f\u043e DIM"><line x1="18" y1="96" x2="562" y2="96" stroke="#e7ece7"/><path d="${path}" fill="none" stroke="#497b59" stroke-width="2"/>${points.map(([x,y])=>`<circle cx="${x}" cy="${y}" r="2.5" fill="#497b59"/>`).join('')}</svg><small>DIM \u2014 \u0434\u0435\u043d\u044c \u043b\u0430\u043a\u0442\u0430\u0446\u0438\u0438</small></div>`}).join('')}<p class="muted">\u0413\u0440\u0430\u043d\u0438\u0446\u0430 \u0441\u0435\u0433\u043c\u0435\u043d\u0442\u0430 \u043e\u043f\u0440\u0435\u0434\u0435\u043b\u044f\u0435\u0442\u0441\u044f \u043f\u043e \u0441\u043d\u0438\u0436\u0435\u043d\u0438\u044e DIM; \u0441\u0432\u0435\u0440\u044c\u0442\u0435 \u0433\u0440\u0430\u0444\u0438\u043a \u0441 \u0437\u0430\u043f\u0438\u0441\u044f\u043c\u0438 \u043e\u0431 \u043e\u0442\u0451\u043b\u0430\u0445.</p></section>`;
}
function openPassport(uid){
  const animal=state.animals.find(a=>a.uid===uid);if(!animal)return;
  const canEdit=state.role==='Зоотехник',canRecord=ROLE_TYPES[state.role].length>0;
  const history=[...(animal.history||[])].sort((a,b)=>String(b.date||'').localeCompare(String(a.date||'')));
  const collision=(state.diagnostics?.inventoryCollisions||[]).find(x=>String(x.inventory)===String(animal.id));
  const fields=[['ИНЖ',animal.inj||'Не указан',animal.injStatus==='requires_review'?'requires-review':''],['Инвентарный номер',animal.id],['Порода',animal.breed||'Не указана'],['Пол',animal.sex||'Не указан'],['Дата рождения',animal.birth||'Не указана',animal.birthStatus==='review'?'requires-review':''],['Группа',animal.group||'Не указана'],['Мать',animal.mother||'Не указана','parent-link'],['Отец',animal.father||'Не указан','parent-link'],['Происхождение',animal.origin||'Не указано'],['Последний контрольный удой',animal.milk&&animal.milk<80?fmt(animal.milk)+' кг':'Нет корректных данных']];
  $('#modalContent').innerHTML=`<div class="passport-head"><span class="passport-cow">♧</span><span><h2>${esc(animal.name||'Животное № '+animal.id)}</h2><p>Цифровой паспорт · ${esc(animal.uid)} · <span class="status-pill ${statusClass(animal.status)}">${esc(statusLabel(animal.status))}</span></p></span></div>${collision?`<div class="inline-warning"><b>Инвентарный номер используется повторно</b><span>В реестре есть ${collision.animals.length} карточки № ${esc(animal.id)}. Эта карточка идентифицирована отдельно.</span></div>`:''}<h3 class="passport-subtitle">Основные сведения</h3><div class="passport-fields">${fields.map(([label,value,klass=''])=>`<div class="passport-field ${klass}"><small>${esc(label)}</small><b>${klass==='parent-link'?parentLinkMarkup(value):esc(value)}</b></div>`).join('')}</div>${renderLactationChart(animal)}<h3 class="passport-subtitle">История животного <span class="heading-count">${history.length}</span></h3><div class="passport-timeline">${history.length?history.map(event=>`<div class="timeline-item"><b>${esc(eventTitle(event))}</b><small>${esc(dayLabel(event.date))} · ${esc(eventDetail(event))}${event.sourceSheet?` \u00b7 \u0438\u0441\u0442\u043e\u0447\u043d\u0438\u043a: ${esc(event.sourceSheet)}, \u0441\u0442\u0440\u043e\u043a\u0430 ${esc(event.sourceRow??event.row??"\u2014")}`:event.role?` \u00b7 \u0432\u043d\u0435\u0441\u0435\u043d\u043e: ${esc(event.role)}`:""}${event.manuallyLinked?` \u00b7 \u043f\u0440\u0438\u0432\u044f\u0437\u0430\u043d\u043e \u0432\u0440\u0443\u0447\u043d\u0443\u044e`:""}</small>${event.recordId&&ROLE_TYPES[state.role].includes(event.type)?`<button class="mini-action timeline-edit" data-edit-record="${event.recordId}">Изменить запись</button>`:''}</div>`).join(''):'<p class="muted">События по этому паспорту не найдены. Записи с неоднозначной связью показаны в «Качестве данных».</p>'}</div><div class="modal-actions">${canRecord?'<button class="button button-light" id="addRecordButton">＋ Добавить запись</button>':''}${canEdit?'<button class="button button-light" id="printPassport">Печать паспорта</button><button class="button button-primary" id="editAnimalButton">Изменить сведения</button>':''}</div>`;
  openModal();$('#printPassport')?.addEventListener('click',printPassport);$('#editAnimalButton')?.addEventListener('click',()=>openAnimalForm(animal));$('#addRecordButton')?.addEventListener('click',()=>openEventForm(animal.uid));
}
function eventTitle(event){return event.activity||event.diagnosis||eventTitleMap(event.type)}
function eventTitleMap(type){return TYPE_LABELS[type]||'Событие'}
function eventDetail(event){switch(event.type){case'milk':return `${event.milk??'—'} кг молока${event.fat?`, жир ${event.fat}%`:''}${event.protein?`, белок ${event.protein}%`:''}`;case'insemination':return `Бык: ${event.bull||'не указан'}${event.ultrasoundResult?`; УЗИ: ${event.ultrasoundResult}`:'; результат УЗИ отсутствует'}`;case'calving':return `${event.calfSex||'Пол телёнка не указан'}${event.calfId?`, № ${event.calfId}`:''}${event.calfWeight?`, ${event.calfWeight} кг`:''}`;case'vet':return `${event.medicine||''}${event.dose?' · '+event.dose:''}${event.veterinarian?' · '+event.veterinarian:''}`;case'vaccine':return `${event.method||''}${event.result?' · '+event.result:''}`;case'movement':return `${event.from||'—'} → ${event.to||'—'}${event.reason?' · '+event.reason:''}`;case'exit':return `${event.exitType||''}${event.reason?' · '+event.reason:''}${event.act?' · акт '+event.act:''}`;default:return event.result||event.reason||''}}

function openModal(){modalReturnFocus=document.activeElement;$('#modalBackdrop').classList.remove('hidden');setTimeout(()=>$('#modalContent input, #modalContent select, #modalContent button')?.focus(),0)}
function closeModal(){if(!$('#modalBackdrop').classList.contains('hidden')){$('#modalBackdrop').classList.add('hidden');pendingEvent=null;modalReturnFocus?.focus?.()}}
function printPassport(){document.body.classList.add('printing-passport');window.print();setTimeout(()=>document.body.classList.remove('printing-passport'),500)}

function openAnimalForm(animal=null){
  if(state.role!=='Зоотехник'){toast('Основные сведения редактирует зоотехник','warning');return}
  const editing=Boolean(animal);const fields=[['id','Инвентарный номер',animal?.id],['injOriginal','ИНЖ',animal?.injOriginal||animal?.inj],['name','Кличка',animal?.name],['breed','Порода',animal?.breedOriginal||animal?.breed],['birth','Дата рождения',animal?.birthOriginal||animal?.birth],['group','Группа',animal?.groupOriginal||animal?.group],['mother','Мать',animal?.mother],['father','Отец',animal?.father],['origin','Происхождение',animal?.origin]];
  $('#modalContent').innerHTML=`<div class="eyebrow">РЕЕСТР ЖИВОТНЫХ</div><h2 class="modal-title">${editing?'Изменить карточку':'Новая карточка животного'}</h2><p class="heading-sub">Заполните основные сведения. Сомнительные значения останутся отмеченными для сверки.</p><form id="animalForm" class="form-grid">${fields.map(([key,label,value])=>`<label class="form-field"><span>${label}${['id','name'].includes(key)?' *':''}</span><input name="${key}" value="${esc(value||'')}" ${['id','name'].includes(key)?'required':''} ${editing&&key==='id'?'readonly':''} autocomplete="off"></label>`).join('')}<label class="form-field"><span>Статус</span><select name="status">${['в стаде','карантин','выбыла','выбракована','выбыла (продажа)'].map(x=>`<option ${clean(animal?.status)===clean(x)?'selected':''}>${x}</option>`).join('')}</select></label><div class="form-actions"><button type="button" class="button button-light" data-close-modal>Отмена</button><button class="button button-primary" type="submit">${editing?'Сохранить изменения':'Создать паспорт'}</button></div></form>`;
  openModal();$('#animalForm').addEventListener('submit',e=>saveAnimal(e,animal));
}
async function saveAnimal(event,existing){
  event.preventDefault();const form=event.currentTarget;const data=Object.fromEntries(new FormData(form));data.uid=existing?.uid;
  const button=form.querySelector('[type=submit]');button.disabled=true;button.textContent='Сохраняем…';
  try{const result=await request(existing?`/api/animals/${encodeURIComponent(existing.uid)}`:'/api/animals',{method:existing?'PUT':'POST',body:JSON.stringify(data)});if(existing){state.animals=state.animals.map(a=>a.uid===existing.uid?{...a,...result.animal}:a)}else state.animals.unshift(result.animal);state.audit.unshift(result.audit);closeModal();renderAll();toast(existing?'Карточка обновлена':'Паспорт создан','success')}
  catch(error){button.disabled=false;button.textContent=existing?'Сохранить изменения':'Создать паспорт';toast(error.message,'error')}
}

function eventOptions(selected=''){return ROLE_TYPES[state.role].map(type=>`<option value="${type}" ${type===selected?'selected':''}>${TYPE_LABELS[type]}</option>`).join('')}
function eventFields(type){
  const defs={
    insemination:[['bull','Бык / код производителя','text'],['ultrasoundDate','Дата УЗИ','date'],['ultrasoundResult','Результат УЗИ','text']],
    calving:[['calfId','Инвентарный номер телёнка','text'],['calfSex','Пол телёнка','select'],['calfWeight','Вес телёнка, кг','number'],['lactation','Номер лактации','number'],['calvingCourse','Ход отёла','text']],
    milk:[['milk','Удой за сутки, кг','number'],['fat','Жир, %','number'],['protein','Белок, %','number'],['scc','Соматические клетки, тыс./мл','number']],
    vet:[['diagnosis','Диагноз / причина осмотра','text'],['medicine','Препарат','text'],['dose','Доза','text'],['courseDays','Курс, дней','number'],['milkWaitDays','Ожидание по молоку, дней','number']],
    vaccine:[['activity','Мероприятие','text'],['method','Препарат / метод','text'],['batch','Серия препарата','text'],['result','Результат','text']],
    movement:[['from','Из группы','text'],['to','В группу','text'],['reason','Основание','text']],
    exit:[['exitType','Вид выбытия','selectExit'],['reason','Причина выбытия','text'],['act','Номер акта','text'],['weight','Живой вес, кг','number']]
  };
  return (defs[type]||[]).map(([name,label,kind])=>{let input='';if(kind==='select')input='<select name="calfSex"><option value="">Выберите пол</option><option>Тёлочка</option><option>Бычок</option></select>';else if(kind==='selectExit')input='<select name="exitType"><option>Продажа</option><option>Выбраковка</option><option>Падёж</option></select>';else input=`<input name="${name}" type="${kind}" ${kind==='number'?'step="any"':''} ${['milk','diagnosis','activity','to','reason','bull'].includes(name)?'required':''}>`;return `<label class="form-field"><span>${label}</span>${input}</label>`}).join('');
}
function openEventForm(preselectedUid='',existing=null){
  if(!ROLE_TYPES[state.role].length){toast('В выбранном профиле нет прав на создание записей','warning');return}
  const animals=state.animals;const date=new Date().toISOString().slice(0,10);
  $('#modalContent').innerHTML=`<div class="eyebrow">ИСТОРИЯ ЖИВОТНОГО</div><h2 class="modal-title">${existing?'Изменить запись':'Новая запись'}</h2><p class="heading-sub">Сохранение отразится в паспорте и журнале действий.</p><form id="eventForm"><div class="form-grid"><label class="form-field"><span>Тип записи</span><select name="type" id="eventType" ${existing?'disabled':''}>${eventOptions(existing?.type)}</select></label><label class="form-field"><span>Найти животное по кличке, номеру или ИНЖ</span><input id="animalPickerSearch" type="search" autocomplete="off" placeholder="Например, номер ошейника" ${existing?'disabled':''}><select name="uid" id="eventAnimalSelect" required ${existing?'disabled':''}><option value="">Выберите животное</option>${animals.map(a=>`<option value="${esc(a.uid)}" ${a.uid===(existing?.uid||preselectedUid)?'selected':''}>${esc(a.name||a.id)} · № ${esc(a.id)}</option>`).join('')}</select></label><label class="form-field"><span>Дата события</span><input name="date" type="date" value="${esc(existing?.date||date)}" required></label><div id="eventSpecificFields" class="form-grid form-subgrid"></div><div class="form-actions"><button type="button" class="button button-light" data-close-modal>Отмена</button><button class="button button-primary" type="submit">${existing?'Сохранить изменения':'Сохранить запись'}</button></div></div></form>`;
  const typeSelect=$('#eventType');const animalSelect=$('#eventAnimalSelect');const animalSearch=$('#animalPickerSearch');animalSearch?.addEventListener('input',()=>{const query=animalSearch.value.trim().toLocaleLowerCase('ru');const selected=animalSelect.value;const matches=animals.filter(a=>[a.name,a.id,a.inj,a.injOriginal].join(' ').toLocaleLowerCase('ru').includes(query));animalSelect.innerHTML='<option value="">Выберите животное</option>'+matches.map(a=>`<option value="${esc(a.uid)}">${esc(a.name||a.id)} · № ${esc(a.id)}</option>`).join('');if(matches.some(a=>a.uid===selected))animalSelect.value=selected});const renderFields=()=>{$('#eventSpecificFields').innerHTML=eventFields(typeSelect.value);if(existing)for(const [key,value] of Object.entries(existing)){const input=$(`#eventSpecificFields [name="${key}"]`);if(input&&value!==null&&value!==undefined)input.value=value}};typeSelect.addEventListener('change',renderFields);renderFields();openModal();$('#eventForm').addEventListener('submit',event=>submitEvent(event,false,existing));
}
async function submitEvent(event,confirmed=false,existing=null){
  event?.preventDefault?.();const form=$('#eventForm');if(!form)return;const values=Object.fromEntries(new FormData(form));values.confirmed=confirmed;
  try{const result=await request(existing?`/api/records/${existing.recordId}`:'/api/events',{method:existing?'PUT':'POST',body:JSON.stringify(values)});const animal=state.animals.find(a=>a.uid===result.record.uid);if(animal){animal.history=(animal.history||[]).filter(x=>x.recordId!==result.record.recordId);animal.history.push(result.record);if(result.animal)Object.assign(animal,result.animal);else if(result.record.type==='exit')animal.status='выбыла'}state.records[result.record.uid]=[...(state.records[result.record.uid]||[]).filter(x=>x.recordId!==result.record.recordId),result.record];state.audit.unshift(result.audit);if(result.animalAudit)state.audit.unshift(result.animalAudit);closeModal();renderAll();toast(existing?'Запись обновлена':'Запись добавлена в паспорт','success')}
  catch(error){if(error.status===409&&error.body?.needsConfirmation){pendingEvent=values;showExitReview(error.body.readiness);return}toast(error.message,'error')}
}
function showExitReview(readiness){
  $('#modalContent').innerHTML=`<div class="eyebrow">КОНТРОЛЬ ПЕРЕД ВЫБЫТИЕМ</div><h2 class="modal-title">Проверьте паспорт</h2><p class="heading-sub">${esc(readiness.animal)} · решение фиксируется в журнале действий.</p><div class="exit-check-list">${readiness.checks.map(x=>`<div class="exit-check ${x.ok?'ok':'missing'}"><span>${x.ok?'✓':'!'}</span>${esc(x.label)}<b>${x.ok?'Есть':'Не найдено'}</b></div>`).join('')}</div><div class="inline-warning"><b>Дополнительная функция BoviID</b><span>Сверка помогает заметить неполные сведения до передачи документов на продажу или выбраковку. Решение остаётся за специалистом.</span></div><div class="form-actions"><button type="button" class="button button-light" data-close-modal>Вернуться к паспорту</button><button type="button" class="button button-primary" id="confirmExitButton">Подтвердить выбытие</button></div>`;
  $('#confirmExitButton').addEventListener('click',()=>{const values=pendingEvent;closeModal();openEventForm(values.uid);const form=$('#eventForm');const typeSelect=$('#eventType');typeSelect.value=values.type;typeSelect.dispatchEvent(new Event('change'));for(const [key,value] of Object.entries(values))if(form.elements[key]&&key!=='confirmed')form.elements[key].value=value;submitEvent(null,true)});
}

function rowAnimal(item){
  if(item.uid)return state.animals.find(a=>a.uid===item.uid);
  const id=String(item.inventory??item.calfId??item.value??'').replace(/\.0$/,'').match(/^\d+/)?.[0];if(!id)return null;
  const candidates=state.animals.filter(a=>String(a.id)===id);return candidates.length===1?candidates[0]:null;
}
function qualityEntries(filter){
  const d=state.diagnostics;if(!d)return[];
  if(filter==='all')return Object.entries(QUALITY_TYPES).flatMap(([key,conf])=>conf.rows(d).map(item=>({key,label:conf.label,item})));
  const conf=QUALITY_TYPES[filter];return conf?conf.rows(d).map(item=>({key:filter,label:conf.label,item})):[];
}
function renderQuality(){
  const d=state.diagnostics;const summary=d?.summary;
  const cards=[['Повторные номера',summary?.inventoryCollisions],['ИНЖ на сверке',summary?.injReview],['Неоднозначные ветзаписи',summary?.ambiguousVetLinks],['Дыры в истории', (summary?.missingUltrasound||0)+(summary?.calvesMissingRegistry||0)+(summary?.unlinkedExits||0)]];
  $('#qualitySummary').innerHTML=cards.map(([label,value])=>`<button class="quality-kpi" data-quality-shortcut="${label==='Повторные номера'?'inventoryCollisions':label==='ИНЖ на сверке'?'injReview':label==='Неоднозначные ветзаписи'?'vetAmbiguous':'all'}"><span>${esc(label)}</span><b>${value===undefined?'—':fmt(value)}</b></button>`).join('');
  const filter=state.qualityFilter;const entries=qualityEntries(filter);const conf=QUALITY_TYPES[filter];$('#qualityTitle').textContent=conf?.label||'Проблемные записи';$('#qualityDescription').textContent=conf?.description||(d?'Все замечания из проверки книги.':'Загрузите книгу или откройте встроенный тестовый набор.');
  $('#qualityRows').innerHTML=entries.slice(0,800).map(({key,label,item})=>qualityRow(key,label,item)).join('')||`<tr><td colspan="5" class="empty-state">${d?'Для выбранного типа замечаний нет.':'Данные ещё не загружены.'}</td></tr>`;
  $('#qualityResultCount').textContent=`${fmt(entries.length)} ${plural(entries.length,['запись','записи','записей'])}${entries.length>800?' · показаны первые 800':''}`;
}
function qualityRow(key,label,item){
  const sheet=item.sheet||key;const row=item.row??'—';const raw=item.value??item.inventory??item.inj??item.calfId??item.field??'';
  const detail=[];if(item.normalized)detail.push(`предложено: ${item.normalized}`);if(item.date)detail.push(`дата: ${item.date}`);if(item.type==='implausible_high')detail.push(`удой ${item.value} кг, исключён из среднего`);if(item.type==='zero')detail.push('нулевое значение');if(item.type==='missing_or_invalid')detail.push('удой отсутствует или не распознан');if(item.field)detail.push(`${item.field}, ${item.count} строк`);if(item.animals)detail.push(item.animals.map(a=>`${a.name||'Без клички'} · ИНЖ ${a.inj||'—'} · ${a.birth||'—'}`).join(' / '));if(item.reason)detail.push(item.reason==='requires_inj_link'?'совпала кличка у нескольких животных':'связь не найдена');if(item.calfId)detail.push(`телёнок № ${item.calfId} не найден в реестре`);if(item.bull)detail.push(`бык: ${item.bull}`);
  let candidates=[];if(key==='vetAmbiguous')candidates=item.candidates||[];else if(key==='inventoryCollisions')candidates=(item.animals||[]).map(x=>state.animals.find(a=>a.sourceRow===x.row)).filter(Boolean).map(a=>({uid:a.uid,inventory:a.id,inj:a.inj,name:a.name,birth:a.birth}));
  const pick=candidates.length?`<select class="quality-candidate" aria-label="Выбрать животное"><option value="">Кандидат…</option>${candidates.map(a=>`<option value="${esc(a.uid)}">${esc(a.name||'Без клички')} · № ${esc(a.inventory||'—')} · ${esc(a.inj||'ИНЖ не указан')} · ${esc(a.birth||'')}</option>`).join('')}</select>`:'';
  const link=key==='vetAmbiguous'&&!item.resolved&&['Зоотехник','Ветеринар'].includes(state.role)?`<button class="mini-action" data-link-row="${esc(row)}" data-link-sheet="${esc(sheet)}">Связать</button>`:item.resolved?`<span class="resolved-mark">Связано</span>`:'';
  const animal=rowAnimal(item);const jump=animal?`<button class="icon-link" data-open-uid="${esc(animal.uid)}" aria-label="Открыть паспорт">↗</button>`:'';
  return `<tr><td><b class="quality-label">${esc(label)}</b></td><td>${esc(sheet)}<br><small>строка ${esc(row)}</small></td><td class="raw-value">${esc(raw||'—')}</td><td class="quality-detail">${esc(detail.join(' · ')||'Проверьте исходную строку')}</td><td class="quality-actions">${pick}${link}${jump}</td></tr>`;
}
async function linkVetRecord(button){
  const row=Number(button.dataset.linkRow),sheet=button.dataset.linkSheet;const select=button.parentElement.querySelector('.quality-candidate');const uid=select?.value;if(!uid){toast('Выберите кандидата с подходящим ИНЖ и датой рождения','warning');return}
  button.disabled=true;try{const result=await request('/api/links',{method:'POST',body:JSON.stringify({sheet,row,uid})});applyServerState(result.state);toast('Ветзапись привязана к выбранному паспорту','success')}catch(error){button.disabled=false;toast(error.message,'error')}
}

async function closeTask(taskKey){const task=getTasks().find(item=>item.taskKey===taskKey);if(!task)return;const note=window.prompt('\u0427\u0442\u043e \u043f\u0440\u043e\u0432\u0435\u0440\u0438\u043b\u0438 \u0438\u043b\u0438 \u0438\u0441\u043f\u0440\u0430\u0432\u0438\u043b\u0438? \u041c\u043e\u0436\u043d\u043e \u043e\u0441\u0442\u0430\u0432\u0438\u0442\u044c \u043f\u0443\u0441\u0442\u044b\u043c.','');if(note===null)return;try{const result=await request('/api/task-resolutions',{method:'POST',body:JSON.stringify({type:task.type,sheet:task.item.sheet||'',row:Number(task.item.row),note})});state.taskResolutions=result.taskResolutions||[];state.audit=result.audit||state.audit;renderAll();toast('\u0417\u0430\u0434\u0430\u0447\u0430 \u0437\u0430\u043a\u0440\u044b\u0442\u0430 \u0438 \u0441\u043e\u0445\u0440\u0430\u043d\u0435\u043d\u0430','success')}catch(error){toast(error.message,'error')}}

function renderTasks(){
  const tasks=getRoleTasks();let filtered=tasks;if(state.taskFilter==='vet')filtered=tasks.filter(x=>['vet','vaccine'].includes(x.type));if(state.taskFilter==='repro')filtered=tasks.filter(x=>x.type==='insemination');if(state.taskFilter==='movement')filtered=tasks.filter(x=>x.type==='movement');if(state.taskFilter==='exit')filtered=tasks.filter(x=>x.type==='exit');if(state.taskFilter==='milk')filtered=tasks.filter(x=>x.type==='milk');
  $('#taskList').innerHTML=filtered.slice(0,300).map(task=>{const animal=rowAnimal(task.item);return `<div class="task-row"><span class="task-type-icon task-${task.type==='milk'?'amber':'red'}">${TYPE_ICONS[task.type]||'!'}</span><span class="task-row-main"><b>${esc(task.title)}</b><small>${esc(task.item.inventory||task.item.value||task.item.calfId||'\u0421\u0442\u0440\u043e\u043a\u0430 '+task.item.row)} | ${esc(task.item.sheet||'')}${animal?` | <button class="text-link" data-open-uid="${esc(animal.uid)}">\u041e\u0442\u043a\u0440\u044b\u0442\u044c \u043f\u0430\u0441\u043f\u043e\u0440\u0442</button>`:''}</small></span>${state.role!=='Руководитель'?`<span class="task-owner"><button class="button button-light task-resolve" data-resolve-task="${esc(task.taskKey)}">\u0417\u0430\u043a\u0440\u044b\u0442\u044c</button></span>`:''}</div>`}).join('')||`<div class="empty-state">${state.diagnostics?'\u0412 \u044d\u0442\u043e\u0439 \u043e\u0447\u0435\u0440\u0435\u0434\u0438 \u043d\u0435\u0442 \u043e\u0442\u043a\u0440\u044b\u0442\u044b\u0445 \u0437\u0430\u043c\u0435\u0447\u0430\u043d\u0438\u0439.':'\u0418\u043c\u043f\u043e\u0440\u0442\u0438\u0440\u0443\u0439\u0442\u0435 \u043a\u043d\u0438\u0433\u0443, \u0447\u0442\u043e\u0431\u044b \u043f\u043e\u0441\u0442\u0440\u043e\u0438\u0442\u044c \u043e\u0447\u0435\u0440\u0435\u0434\u044c \u0441\u0432\u0435\u0440\u043a\u0438.'}</div>`;
  const summary=state.diagnostics?.summary||{},sheets=state.diagnostics?.sheets||{};
  const labels={
    'Зоотехник':['Акты выбытия на сверке','Осеменения без УЗИ','Перемещения без связи','Осеменения в исходной книге'],
    'Ветеринар':['Ветзаписи без паспорта','ИНЖ требуют сверки','Неполные истории','Связано вручную'],
    'Оператор':['Дойки на проверке','Телята без карточки','Контрольные дойки','Отёлы в исходной книге'],
    'Руководитель':['Акты на сверке','Без результата УЗИ','Пропуски и аномалии','Связано вручную']
  }[state.role];
  ['taskUrgentLabel','taskTodayLabel','taskWeekLabel','taskResolvedLabel'].forEach((id,index)=>{$(`#${id}`).textContent=labels[index]});
  let values;
  if(state.role==='Зоотехник')values=[summary.unlinkedExits||0,summary.missingUltrasound||0,summary.unlinkedMovements||0,sheets['Осеменения']||0];
  else if(state.role==='Ветеринар')values=[summary.ambiguousVetLinks||0,summary.injReview||0,summary.historyIncomplete||0,summary.resolvedVetLinks||0];
  else if(state.role==='Оператор')values=[summary.milkAnomalies||0,summary.calvesMissingRegistry||0,sheets['Контрольные дойки']||0,sheets['Отёлы']||0];
  else values=[(summary.unlinkedExits||0)+(summary.inventoryCollisions||0),summary.missingUltrasound||0,(summary.milkAnomalies||0)+(summary.calvesMissingRegistry||0),summary.resolvedVetLinks||0];
  ['taskUrgent','taskToday','taskWeek','taskResolved'].forEach((id,index)=>{$(`#${id}`).textContent=fmt(values[index])});
}

function auditText(entry){const actions={create:'\u0421\u043e\u0437\u0434\u0430\u043d\u0430 \u043a\u0430\u0440\u0442\u043e\u0447\u043a\u0430 \u0436\u0438\u0432\u043e\u0442\u043d\u043e\u0433\u043e',update:'\u0418\u0437\u043c\u0435\u043d\u0435\u043d\u044b \u0441\u0432\u0435\u0434\u0435\u043d\u0438\u044f \u043a\u0430\u0440\u0442\u043e\u0447\u043a\u0438',link:'\u0421\u0432\u044f\u0437\u0430\u043d\u0430 \u0438\u0441\u0445\u043e\u0434\u043d\u0430\u044f \u0437\u0430\u043f\u0438\u0441\u044c',close:'\u0417\u0430\u0434\u0430\u0447\u0430 \u0437\u0430\u043a\u0440\u044b\u0442\u0430 \u0432\u0440\u0443\u0447\u043d\u0443\u044e'};return `${actions[entry.action]||`\u0414\u043e\u0431\u0430\u0432\u043b\u0435\u043d\u0430 \u0437\u0430\u043f\u0438\u0441\u044c \u00ab${TYPE_LABELS[entry.entity]||entry.entity}\u00bb`} \u00b7 ${entry.role||'\u0421\u043e\u0442\u0440\u0443\u0434\u043d\u0438\u043a'}`}
function renderActivity(){
  const filter=$('#activityFilter')?.value||'all';const list=state.audit.filter(a=>filter==='all'||(filter==='animal'&&a.entity==='animal')||(filter==='record'&&Object.hasOwn(TYPE_LABELS,a.entity))||(filter==='link'&&a.action==='link'));
  $('#fullActivityList').innerHTML=list.map(a=>`<div class="full-activity-item"><span class="activity-avatar">${esc((a.role||'?').slice(0,1))}</span><span class="activity-text"><b>${esc(auditText(a))}</b><small>${esc(JSON.stringify(a.changes||{}))}</small></span><span>${esc(a.role||'')}</span><span>${esc(new Date(a.createdAt).toLocaleString('ru-RU'))}</span></div>`).join('')||'<div class="empty-state">Изменений пока нет. Создание и корректировка записей появятся в этом журнале.</div>';
}

function exportCsv(rows,filename,headers){
  if(!rows.length){toast('Нет данных для выгрузки','warning');return}
  const csv='\ufeff'+[headers,...rows.map(row=>headers.map(h=>row[h]??''))].map(line=>line.map(value=>'"'+String(value??'').replace(/"/g,'""')+'"').join(';')).join('\r\n');
  const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));const link=document.createElement('a');link.href=url;link.download=filename;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);toast('Файл CSV сохранён','success');
}
function exportAnimals(){const headers=['Инвентарный номер','ИНЖ','Кличка','Пол','Порода','Дата рождения','Группа','Статус','Средний контрольный удой'];const rows=state.animals.map(a=>({'Инвентарный номер':a.id,'ИНЖ':a.injOriginal||a.inj,'Кличка':a.name,'Пол':a.sex,'Порода':a.breed,'Дата рождения':a.birth,'Группа':a.group,'Статус':a.status,'Средний контрольный удой':a.avgMilk||a.milk}));exportCsv(rows,'boviid-реестр.csv',headers)}
function exportAudit(){const headers=['Дата','Роль','Действие','Объект','Идентификатор','Изменения'];const rows=state.audit.map(x=>({'Дата':x.createdAt,'Роль':x.role,'Действие':x.action,'Объект':TYPE_LABELS[x.entity]||x.entity,'Идентификатор':x.entityId,'Изменения':JSON.stringify(x.changes||{})}));exportCsv(rows,'boviid-журнал-действий.csv',headers)}
function exportQuality(){const entries=qualityEntries('all'),headers=['Проверка','Лист','Строка','Исходное значение','Детали'];const rows=entries.map(x=>({'Проверка':x.label,'Лист':x.item.sheet||x.key,'Строка':x.item.row,'Исходное значение':x.item.value??x.item.inventory??x.item.inj??x.item.calfId??x.item.field,'Детали':JSON.stringify(x.item)}));exportCsv(rows,'boviid-качество-данных.csv',headers)}
function exportAnalytics(){const diagnostics=state.diagnostics?.summary||{};const rows=Object.entries(diagnostics).map(([key,value])=>({'Показатель':key,'Значение':value}));exportCsv(rows,'boviid-сводка.csv',['Показатель','Значение'])}

function renderImportResult(data){
  const names=SHEET_NAMES;const counts=data.diagnostics?.sheets||{};const warnings=data.warnings||[];const total=data.animals?.length||0;const problem=qualityTotal();const normalized=data.normalizationReport?.normalizedRows||0;const review=data.normalizationReport?.reviewRows||0;
  $('#importResult').classList.remove('hidden');$('#importResult').innerHTML=`<h3>Импорт завершён</h3><p>${esc(data.fileName)} · ${fmt(total)} ${plural(total,['карточка','карточки','карточек'])} животных</p><div class="import-result-grid"><div class="import-result-card"><b>${fmt(Object.keys(data.sheets||{}).length)}/9</b><small>листов найдено</small></div><div class="import-result-card"><b>${fmt(problem||0)}</b><small>замечаний в проверках</small></div><div class="import-result-card"><b>${fmt(data.diagnostics?.summary?.inventoryCollisions||0)}</b><small>коллизий инвентарных номеров</small></div><div class="import-result-card"><b>${fmt(normalized)}</b><small>строк нормализовано автоматически</small></div><div class="import-result-card"><b>${fmt(review)}</b><small>записей требуют ручной сверки</small></div></div><div class="import-sheet-list">${names.map(n=>`<div class="sheet-item"><i>${counts[n]!==undefined?'✓':'!'}</i>${esc(n)}<small>${counts[n]===undefined?'лист не найден':fmt(counts[n])+' строк'}</small></div>`).join('')}</div>${warnings.length?`<div class="import-warnings">${warnings.map(esc).join('<br>')}</div>`:''}<div class="modal-actions"><button class="button button-light" data-view="quality">Разобрать замечания</button><button class="button button-primary" data-view="overview">Открыть обзор</button></div>`;
}
async function importFile(file){
  if(!file)return;if(!/\.(xlsx|csv)$/i.test(file.name)){toast('Выберите файл .xlsx или .csv','warning');return}
  $('#importResult').classList.add('hidden');$('.upload-button').textContent='Проверяем файл…';$('.upload-button').setAttribute('aria-busy','true');
  try{const form=new FormData();form.append('file',file);const data=await request('/api/import',{method:'POST',body:form});applyServerState(data);navigate('import');renderImportResult(data);toast(`Импортировано: ${fmt(data.animals.length)} карточек`,'success')}
  catch(error){$('#importResult').classList.remove('hidden');$('#importResult').innerHTML=`<h3>Файл не загружен</h3><p>${esc(error.message)}</p><p>Исходные данные не изменены.</p>`;toast(error.message,'error')}
  finally{$('.upload-button').textContent='Выбрать файл';$('.upload-button').removeAttribute('aria-busy')}
}
async function loadDemo(){
  const button=$('#loadDemoButton');button.disabled=true;button.textContent='Готовим сценарий…';
  try{const data=await request('/api/demo');applyServerState({...data,isDemo:true});navigate('quality');toast('Тестовый набор загружен','success')}
  catch(error){toast(error.message,'error')}
  finally{button.disabled=false;button.textContent=state.isDemo?'Заново открыть сценарий':'Открыть сценарий'}
}

function wire(){
  document.addEventListener('click',event=>{
    const resolve=event.target.closest('[data-resolve-task]');if(resolve){closeTask(resolve.dataset.resolveTask);return}
    const nav=event.target.closest('[data-view]');if(nav){event.preventDefault();navigate(nav.dataset.view);return}
    const uidButton=event.target.closest('[data-open-uid]');if(uidButton){openPassport(uidButton.dataset.openUid);return}
    const animalRow=event.target.closest('[data-animal-uid]');if(animalRow){openPassport(animalRow.dataset.animalUid);return}
    const close=event.target.closest('[data-close-modal]');if(close){closeModal();return}
    const link=event.target.closest('[data-link-row]');if(link){linkVetRecord(link);return}
    const editRecord=event.target.closest('[data-edit-record]');if(editRecord){const record=Object.values(state.records).flat().find(x=>String(x.recordId)===editRecord.dataset.editRecord);if(record)openEventForm(record.uid,record);else toast('Редактировать можно только записи, добавленные в прототипе','warning');return}
    const shortcut=event.target.closest('[data-quality-shortcut]');if(shortcut){state.qualityFilter=shortcut.dataset.qualityShortcut;$('#qualityFilter').value=state.qualityFilter;renderQuality();navigate('quality');return}
    const issue=event.target.closest('[data-quality-open]');if(issue){state.qualityFilter=issue.dataset.qualityOpen==='vet'?'vetAmbiguous':issue.dataset.qualityOpen==='milk'?'milkAnomalies':issue.dataset.qualityOpen==='insemination'?'missingUltrasound':issue.dataset.qualityOpen==='movement'?'unlinkedMovements':issue.dataset.qualityOpen==='calving'?'calvesMissingRegistry':'unlinkedExits';$('#qualityFilter').value=state.qualityFilter;navigate('quality');return}
    const page=event.target.closest('[data-page]');if(page&&!page.disabled){const max=Math.max(1,Math.ceil(state.animals.length/state.pageSize));state.page=page.dataset.page==='next'?Math.min(max,state.page+1):page.dataset.page==='prev'?Math.max(1,state.page-1):Number(page.dataset.page);renderAnimals();return}
  });
  $('#mobileMenu').addEventListener('click',()=>$('#sidebar').classList.toggle('open'));
  $('#loginForm').addEventListener('submit',async event=>{event.preventDefault();$('#loginError').textContent='';try{await login($('#loginUsername').value,$('#loginPassword').value)}catch(error){$('#loginError').textContent=error.message}});
  $$('[data-login]').forEach(button=>button.addEventListener('click',()=>{const username=button.dataset.login;$('#loginUsername').value=username;$('#loginPassword').value='boviid123';$('#loginForm').requestSubmit()}));
  $('#profileMenuButton').addEventListener('click',()=>{const menu=$('#profileMenu');menu.classList.toggle('hidden');$('#profileMenuButton').setAttribute('aria-expanded',String(!menu.classList.contains('hidden')))});
  $('#switchAccountButton').addEventListener('click',()=>{ $('#profileMenu').classList.add('hidden'); if(!state.demoMode){logout();return} $('#accountBackdrop').classList.remove('hidden');renderDemoAccounts() });
  $('#closeAccounts').addEventListener('click',()=>$('#accountBackdrop').classList.add('hidden'));
  $('#accountBackdrop').addEventListener('click',event=>{if(event.target===$('#accountBackdrop'))$('#accountBackdrop').classList.add('hidden')});
  $('#accountList').addEventListener('click',event=>{const option=event.target.closest('[data-account]');if(option)switchAccount(option.dataset.account).catch(error=>toast(error.message,'error'))});
  $('#logoutButton').addEventListener('click',()=>logout().catch(error=>toast(error.message,'error')));
  $('#brandLink')?.addEventListener('click',event=>{event.preventDefault();navigate('overview')});
  $('#noticeButton').addEventListener('click',()=>navigate('tasks'));
  $('#closeBanner').addEventListener('click',()=>$('#demoBanner').classList.add('hidden'));
  $('#loadDemoButton').addEventListener('click',loadDemo);
  $('#addAnimalButton').addEventListener('click',()=>openAnimalForm());$('#addAnimalButton2').addEventListener('click',()=>openAnimalForm());
  $('#addTaskButton').addEventListener('click',()=>openEventForm());
  $('#searchToggle').addEventListener('click',()=>{const row=$('#searchRow');row.classList.toggle('hidden');if(!row.classList.contains('hidden'))$('#globalSearch').focus()});
  $('#globalSearch').addEventListener('input',event=>{state.page=1;$('#animalSearch').value=event.target.value;navigate('animals');renderAnimals()});
  $('#globalSearch').addEventListener('keydown',event=>{if(event.key==='Escape')$('#searchRow').classList.add('hidden')});
  $('#animalSearch').addEventListener('input',()=>{state.page=1;renderAnimals()});$('#statusFilter').addEventListener('change',()=>{state.page=1;renderAnimals()});$('#groupFilter').addEventListener('change',()=>{state.page=1;renderAnimals()});
  $('#clearFilters').addEventListener('click',()=>{$('#animalSearch').value='';$('#globalSearch').value='';$('#statusFilter').value='all';$('#groupFilter').value='all';state.page=1;renderAnimals()});
  $('#exportButton').addEventListener('click',exportAnimals);$('#animalExport').addEventListener('click',exportAnimals);$('#analyticsExport').addEventListener('click',exportAnalytics);$('#activityExport').addEventListener('click',exportAudit);$('#qualityExport').addEventListener('click',exportQuality);
  $('#fileInput').addEventListener('change',event=>importFile(event.target.files[0]));const drop=$('#dropZone');drop.addEventListener('dragover',event=>{event.preventDefault();drop.classList.add('dragover')});drop.addEventListener('dragleave',()=>drop.classList.remove('dragover'));drop.addEventListener('drop',event=>{event.preventDefault();drop.classList.remove('dragover');importFile(event.dataTransfer.files[0])});
  $('#modalClose').addEventListener('click',closeModal);$('#modalBackdrop').addEventListener('click',event=>{if(event.target===$('#modalBackdrop'))closeModal()});document.addEventListener('keydown',event=>{if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k'){event.preventDefault();$('#searchRow').classList.remove('hidden');$('#globalSearch').focus();return}if(event.key==='Escape'){closeModal();$('#searchRow').classList.add('hidden')}if(event.key==='Enter'&&event.target.matches('[data-animal-uid]'))openPassport(event.target.dataset.animalUid)});
  $('#herdPeriod').addEventListener('change',event=>{state.herdScope=event.target.value;renderDashboard()});$('#milkPeriod').addEventListener('change',event=>{state.milkRange=Number(event.target.value);renderDashboard()});
  $('#taskFilter').addEventListener('change',event=>{state.taskFilter=event.target.value;renderTasks()});$('#activityFilter').addEventListener('change',renderActivity);$('#qualityFilter').addEventListener('change',event=>{state.qualityFilter=event.target.value;renderQuality()});
}

function renderAll(){renderPermissions();renderDashboard();renderAnimals();renderTasks();renderActivity();renderQuality();}
function init(){wire();bootstrapAuth()}
init();
