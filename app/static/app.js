'use strict';
let state;
const $ = id => document.getElementById(id);
const fmt = n => new Intl.NumberFormat('ru-RU').format(n);
const short = s => s.slice(0,8)+'…'+s.slice(-6);
const labels = {reward:'Начисление',redeem:'Использование',transfer:'Перевод',approve:'Разрешение',store:'Партнёр'};
const nameOf = address => state.accounts.find(a=>a.address.toLowerCase()===address.toLowerCase())?.name || short(address);
function feedback(text, error=false){ $('feedback').textContent=text; $('feedback').className=error?'error':'ok'; }
async function api(path, body) {
  const r = await fetch('/api/'+path, body ? {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)} : {});
  const data = await r.json();
  if(!r.ok) throw new Error(typeof data.detail==='string'?data.detail:'Проверьте заполнение полей: ID не должен быть пустым, баллы должны быть целыми.');
  return data;
}
function populate(select, accounts){
  const previous=select.value; select.replaceChildren();
  for(const a of accounts){const option=document.createElement('option');option.value=a.id;option.textContent=a.name;select.append(option);}
  if(accounts.some(a=>a.id===previous)) select.value=previous;
}
function renderActor(){
  const actor=state.accounts.find(a=>a.id===$('actor').value);
  $('reward-form').hidden=!['store','outsider'].includes(actor.role);
  $('buyer-actions').hidden=actor.role!=='buyer'; $('store-form').hidden=actor.role!=='admin';
  $('wallet').replaceChildren();
  const info=document.createElement('div');info.textContent=(['store','outsider'].includes(actor.role)?(actor.enabled?'Магазин подключён. ':'Магазин не подключён. '):'')+`Баланс: ${fmt(actor.balance)} PLT · разрешено списать: ${fmt(actor.allowance)} PLT`;
  const address=document.createElement('small');address.textContent=actor.address;
  $('wallet').append(info,address);
}
function render(){
  populate($('actor'),state.accounts);
  document.querySelectorAll('.buyers').forEach(s=>populate(s,state.accounts.filter(a=>a.role==='buyer')));
  document.querySelectorAll('.stores').forEach(s=>populate(s,state.accounts.filter(a=>['store','outsider'].includes(a.role)&&a.enabled)));
  document.querySelectorAll('.stores-all').forEach(s=>populate(s,state.accounts.filter(a=>['store','outsider'].includes(a.role))));
  $('supply').textContent=fmt(state.totalSupply);$('issued').textContent=fmt(state.totalIssued);$('redeemed').textContent=fmt(state.totalRedeemed);
  $('program-address').textContent=state.programAddress;$('token-address').textContent=state.tokenAddress;
  $('chain-info').textContent=`Блок: ${state.block} · Chain ID: ${state.chainId} · PyEVM`;
  $('account-list').replaceChildren();
  for(const a of state.accounts.filter(a=>['buyer','store','outsider'].includes(a.role))){
    const row=document.createElement('div');row.className='account';
    const detail=document.createElement('div');const title=document.createElement('strong');title.textContent=a.name;
    const description=document.createElement('small');description.textContent=(a.role==='buyer'?'Покупатель':a.enabled?'Партнёр подключён':'Партнёр отключён')+' · '+short(a.address);
    detail.append(title,description);const amount=document.createElement('span');amount.className='balance';amount.textContent=fmt(a.balance)+' PLT';row.append(detail,amount);$('account-list').append(row);
  }
  $('history').replaceChildren();
  for(const h of state.history){
    const a=h.arguments;
    let participants='',amount='';
    if(h.kind==='reward'){participants=nameOf(a.store)+' → '+nameOf(a.customer);amount=fmt(a.points)+' PLT';}
    if(h.kind==='redeem'){participants=nameOf(a.customer)+' → '+nameOf(a.store);amount=fmt(a.points)+' PLT';}
    if(h.kind==='transfer'){participants=nameOf(a.from)+' → '+nameOf(a.to);amount=fmt(a.value)+' PLT';}
    if(h.kind==='approve'){participants=nameOf(a.owner)+' → программа';amount=fmt(a.value)+' PLT';}
    if(h.kind==='store'){participants=nameOf(a.store);amount=a.enabled?'Подключён':'Отключён';}
    const row=document.createElement('tr');
    for(const text of [h.block,labels[h.kind],participants,amount]){const cell=document.createElement('td');cell.textContent=text;row.append(cell);}
    const cell=document.createElement('td');const link=document.createElement('button');link.className='tx-link';link.textContent=short(h.hash);link.title=h.hash;
    link.onclick=()=>showTransaction(h.hash);cell.append(link);row.append(cell);$('history').append(row);
  }
  renderActor();
}
async function refresh(){state=await api('state');render();}
async function showTransaction(hash){try{const {timestamp, ...data}=await api('transactions/'+hash);$('tx-details').textContent=JSON.stringify(data,null,2);$('tx-dialog').showModal();}catch(e){feedback(e.message,true);}}
function bindForm(id,path,build){
  $(id).addEventListener('submit',async event=>{
    event.preventDefault(); const form=event.currentTarget; const data=Object.fromEntries(new FormData(form));const actor=$('actor').value;
    const buttons=[...document.querySelectorAll('form button')];buttons.forEach(b=>b.disabled=true);$('actor').disabled=true; feedback('Отправляем транзакцию в локальную EVM…');
    try{const result=await api(path,build(data,actor));await refresh();feedback(`Подтверждено в блоке ${result.block}. Газ: ${fmt(result.gasUsed)}. Транзакция: ${short(result.hash)}`);}
    catch(e){feedback(e.message,true);}finally{buttons.forEach(b=>b.disabled=false);$('actor').disabled=false;}
  });
}
bindForm('reward-form','reward',(d,a)=>({...d,store:a}));
bindForm('approve-form','approve',(d,a)=>({buyer:a,points:Number(d.points)}));
bindForm('redeem-form','redeem',(d,a)=>({...d,buyer:a,points:Number(d.points)}));
bindForm('transfer-form','transfer',(d,a)=>({...d,buyer:a,points:Number(d.points)}));
bindForm('store-form','store',(d,a)=>({...d,actor:a,enabled:d.enabled==='true'}));
$('actor').onchange=()=>{renderActor();feedback('');};
$('refresh').onclick=()=>refresh().catch(e=>feedback(e.message,true));
$('close-dialog').onclick=()=>$('tx-dialog').close();
for(const id of ['program-address','token-address']) $(id).onclick=async()=>{try{await navigator.clipboard.writeText($(id).textContent);feedback('Адрес скопирован.');}catch(e){feedback('Не удалось скопировать. Выделите адрес вручную.',true);}};
refresh().then(()=>{$('actor').value='store-a';renderActor();}).catch(e=>feedback('Не удалось подключиться к серверу: '+e.message,true));
