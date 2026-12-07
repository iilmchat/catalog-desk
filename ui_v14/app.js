'use strict';

const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => Array.from(root.querySelectorAll(s));
const state = { view:'dashboard', page:1, productPages:1, productTotal:0, catalogTotal:0, toastTimer:null, polling:false,
  productsSeq:0, dashboardSeq:0, favoritesSeq:0, analyticsSeq:0, changesSeq:0, searchSeq:0, collectionSeq:0,
  productSeq:0, enrichmentSeq:0, massSeq:0, automationSeq:0, batchSeq:0,
  chain:localStorage.getItem('catalog_chain')||'5ka', stores:[], profile:null, s24Page:1, s24PageSize:25, s24Total:0, s24CatalogPage:1, s24CatalogPageSize:50, s24CatalogTotal:0, s24Selected:[] };
const headings = {dashboard:'Обзор',products:'Каталог товаров',search:'Поиск по составу',enrichment:'Массовое обогащение',analytics:'Аналитика',changes:'Изменения цен',favorites:'Избранное',collection:'Сбор и импорты',s24:'S24 — каталоги наблюдений'};
function esc(v){return String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function money(v){if(v===null||v===undefined||v==='')return '—';return new Intl.NumberFormat('ru-RU',{minimumFractionDigits:2,maximumFractionDigits:2}).format(Number(v))+' ₽';}
function num(v){return new Intl.NumberFormat('ru-RU').format(Number(v||0));}
function date(v,time=true){if(!v)return '—';const d=new Date(v);if(Number.isNaN(d.getTime()))return String(v).replace('T',' ').slice(0,19);return d.toLocaleString('ru-RU',time?{day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'}:{day:'2-digit',month:'2-digit',year:'numeric'});}
function safeUrl(v){try{const u=new URL(v,location.origin);return ['http:','https:'].includes(u.protocol)?u.href:'';}catch(_){return '';}}
// Display-only labels for technical category slugs present in imported data.
// Values sent back to /api/products and /api/search always stay unchanged.
const CATEGORY_DISPLAY = Object.freeze({
  'gotovaya-eda':'Готовая еда',
  'tovary-dlya-jivotnykh':'Товары для животных',
  'ryba-moreprodukty-ikra':'Рыба, морепродукты, икра',
  'molochnye-produkty-yaytsa':'Молочные продукты, яйца',
  'voda-soki-napitki':'Вода, соки, напитки',
  'myasnaya-gastronomiya':'Мясная гастрономия',
  'khleb-i-vypechka':'Хлеб и выпечка'
});
function categoryLabel(value){const raw=String(value??'').trim();if(!raw)return '';return CATEGORY_DISPLAY[raw.toLowerCase()]||raw;}
function categoryTitle(value){const raw=String(value??'');const label=categoryLabel(raw);return label===raw?raw:`${label} · исходное значение: ${raw}`;}
function chainMark(chain=state.chain){
  if(chain==='5ka')return '5';
  const title=state.stores.find(s=>s.chain===chain)?.title||chain||'';
  const first=String(title).trim().charAt(0);
  return first?first.toUpperCase():'•';
}
function productThumb(url,mark,alt=''){
  const img=url?`<img class="product-thumb" src="${esc(url)}" loading="lazy" alt="${esc(alt)}" onerror="this.hidden=true">`:'';
  return `<span class="thumb-frame">${img}<span class="product-thumb placeholder" aria-hidden="true">${esc(mark||'•')}</span></span>`;
}
function applyDocumentTitle(){
  const store=storeTitle(state.chain);
  const profile=state.profile?.profile;
  document.title=profile?`${profile} · ${store} — Catalog Desk V16.1.0`:`${store} — Catalog Desk V16.1.0`;
}
function updateDashboardNote(){
  const note=$('#dashboard-note');if(!note)return;
  const store=storeTitle(state.chain);
  if(state.profile?.read_only){
    note.textContent=`${store} · ${state.profile.database_file||'локальная база'} · профиль только для чтения. Данные и история цен не изменяются.`;
  }else if(state.chain==='5ka'){
    note.textContent='Цены онлайн-каталога 5ka.ru для выбранного адреса доставки. Они могут отличаться от цен в физическом магазине.';
  }else{
    note.textContent=`Цены и наблюдения сети ${store}. Они могут отличаться от цен в физическом магазине.`;
  }
}
function invalidateChainScopedRequests(){
  state.productsSeq++;state.dashboardSeq++;state.favoritesSeq++;state.analyticsSeq++;state.changesSeq++;state.searchSeq++;state.collectionSeq++;
  state.productSeq++;state.enrichmentSeq++;state.massSeq++;state.automationSeq++;state.batchSeq++;
}
function toast(msg){const e=$('#toast');e.textContent=msg;e.classList.add('show');clearTimeout(state.toastTimer);state.toastTimer=setTimeout(()=>e.classList.remove('show'),3000);}
function withChain(path){if(!path.startsWith('/api/')||path.startsWith('/api/stores')||path.startsWith('/api/job')||path.startsWith('/api/s24/'))return path;return path+(path.includes('?')?'&':'?')+'chain='+encodeURIComponent(state.chain);}
async function api(path,options={}){const r=await fetch(withChain(path),options);const ct=r.headers.get('content-type')||'';const d=ct.includes('application/json')?await r.json():await r.text();if(!r.ok)throw new Error(d?.error||d||`HTTP ${r.status}`);return d;}
function post(path,body){const payload={...(body||{})};if(payload.chain===undefined)payload.chain=state.chain;return api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});}

function storeTitle(chain){return state.stores.find(s=>s.chain===chain)?.title||chain;}
function applyStoreLabels(){
  const s=state.stores.find(x=>x.chain===state.chain)||{title:'Пятёрочка',sap_codes:['35XY'],chain:'5ka'};
  const bt=$('#brand-title'),crumb=$('#crumb-store'),foot=$('#footer-store'),mark=$('#brand-mark'),sap=$('#store-sap');
  if(bt)bt.textContent=s.title;if(crumb)crumb.textContent=s.title;
  if(foot)foot.textContent=`${s.title} · SAP ${s.sap_codes[0]||'—'}`;
  if(mark)mark.textContent=chainMark(s.chain);
  if(sap)sap.textContent='SAP '+(s.sap_codes[0]||'—');
  applyDocumentTitle();
  updateDashboardNote();
}
function viewAllowed(v){if(!state.profile)return true;if(v==='s24'&&!state.profile.supports_s24)return false;if(state.profile.read_only&&['enrichment','collection'].includes(v))return false;return true;}
async function initProfile(){
  try{
    const h=await api('/api/health');state.profile=h;
    const badge=$('#profile-badge');
    if(badge){
      badge.hidden=false;badge.classList.toggle('read-only',!!h.read_only);
      badge.innerHTML=`<b>${esc(h.profile||'Профиль')}</b><span>${esc(h.database_file||'')} · ${esc(h.read_only?'только чтение':'чтение и запись')}</span>`;
      badge.title=h.database||'';
    }
    document.body.classList.toggle('profile-readonly',!!h.read_only);
    document.body.classList.toggle('profile-no-s24',!h.supports_s24);
    const c=$('#connection-status');if(c)c.innerHTML='<i></i>'+esc(h.read_only?'Локальная база · только чтение':'Локальная база подключена');
    applyDocumentTitle();
    updateDashboardNote();
  }catch(err){
    const badge=$('#profile-badge');
    if(badge){badge.hidden=false;badge.textContent='Профиль БД не определён: '+err.message;}
  }
}
async function initStoreSwitch(){
  try{
    state.stores=await api('/api/stores');
    const sel=$('#store-chain');
    if(sel){
      sel.innerHTML=state.stores.map(s=>`<option value="${esc(s.chain)}">${esc(s.title)}</option>`).join('');
      if(!state.stores.some(s=>s.chain===state.chain))state.chain=state.stores[0]?.chain||'5ka';
      sel.value=state.chain;
      sel.addEventListener('change',()=>{
        state.chain=sel.value;
        localStorage.setItem('catalog_chain',state.chain);
        state.page=1;
        invalidateChainScopedRequests();
        closeProductModal();
        const cat=$('#category-filter');if(cat){cat.value='';delete cat.dataset.signature;}
        massCategoriesReady=false;
        applyStoreLabels();
        setView(state.view);
      });
    }
    applyStoreLabels();
  }catch(err){applyStoreLabels();}
}
function setView(v){if(!Object.prototype.hasOwnProperty.call(headings,v))return;if(!viewAllowed(v))v='dashboard';state.view=v;$$('.view').forEach(e=>{const active=e.id===`view-${v}`;e.classList.toggle('active',active);e.hidden=!active;});$$('.nav-link').forEach(e=>{const active=e.dataset.view===v;e.classList.toggle('active',active);if(active)e.setAttribute('aria-current','page');else e.removeAttribute('aria-current');});$('#page-heading').textContent=headings[v];$('#sidebar').classList.remove('open');if(v==='dashboard')loadDashboard();if(v==='products')loadProducts();if(v==='search')loadSearch();if(v==='enrichment')loadMassEnrichment(true);if(v==='analytics')loadAnalytics();if(v==='changes')loadChanges();if(v==='favorites')loadFavorites();if(v==='collection')loadCollection();if(v==='s24')loadS24();}
function showDbError(err,nodeId='category-bars'){toast(err.message||'Ошибка доступа к базе');const n=$('#'+nodeId);if(n)n.innerHTML=`<div class="empty-inline">${esc(err.message)}</div>`;}

async function loadDashboard(){
  const seq=++state.dashboardSeq;
  try{
    const d=await api('/api/dashboard');
    if(seq!==state.dashboardSeq)return;
    state.catalogTotal=Number(d.products||0);
    $('#nav-product-count').textContent=num(state.catalogTotal);$('#nav-favorite-count').textContent=num(d.favorites||0);
    $('#today-chip').textContent=new Date().toLocaleDateString('ru-RU',{day:'numeric',month:'long',year:'numeric'});
    $('#last-sync').textContent=date(d.last_import,false);
    const cards=[[num(d.products),'ТОВАРОВ В БАЗЕ','Уникальные SAP + PLU','▦'],[num(d.with_discount),'СЕЙЧАС СО СКИДКОЙ','По последнему наблюдению','%'],[`${num(d.with_local_image)} / ${num(d.with_image_url)}`,'ФОТОГРАФИИ','Локально / URL','▧'],[num(d.with_details||0),'ДОП. ХАРАКТЕРИСТИКИ','Подробные карточки','＋']];
    $('#stat-grid').innerHTML=cards.map((c,i)=>`<div class="stat-card ${i===0?'stat-primary':''}"><div class="stat-label">${c[1]}</div><div class="stat-value">${c[0]}</div><div class="stat-foot">${c[2]}</div><div class="stat-icon">${c[3]}</div></div>`).join('');
    const cats=(d.category_progress||[]).filter(c=>c.files>0).sort((a,b)=>b.unique_products-a.unique_products).slice(0,9);const max=Math.max(1,...cats.map(c=>c.unique_products));
    $('#category-bars').innerHTML=cats.length?cats.map(c=>`<div class="category-row"><div class="category-name" title="${esc(categoryTitle(c.category))}">${esc(categoryLabel(c.category))}</div><div class="bar-track"><div class="bar-fill" style="width:${Math.max(1,c.unique_products/max*100)}%"></div></div><div class="category-num">${num(c.unique_products)}</div></div>`).join(''):'<div class="empty-inline">Пока нет импортированных категорий.</div>';
    const changes=d.recent_changes||[];$('#recent-changes').innerHTML=changes.length?changes.slice(0,6).map(renderRecentChange).join(''):'<div class="empty-inline">Изменений пока нет. Сделайте повторный снимок страницы.</div>';
    const exports=d.recent_exports||[];$('#recent-exports').innerHTML=exports.length?exports.slice(0,5).map(e=>`<div class="export-item"><div class="export-ico">⇧</div><div class="export-main"><strong title="${esc(e.category||'')}">${esc(e.category?categoryLabel(e.category):e.file_name)}</strong><small>${esc(e.file_name)} · стр. ${esc(e.page_number||'—')}</small></div><div class="recent-delta">${num(e.product_rows)}<small>${date(e.imported_at,false)}</small></div></div>`).join(''):'<div class="empty-inline">Импортов пока нет.</div>';
  }catch(err){if(seq===state.dashboardSeq)showDbError(err);}
}
function renderRecentChange(c){const up=Number(c.delta||0)>0;const sign=up?'+':'';return `<div class="recent-item"><div class="recent-marker ${up?'up':'down'}">${up?'↑':'↓'}</div><div class="recent-main"><strong>${esc(c.name||'Товар')} · ${esc(c.plu)}</strong><small>${esc(categoryLabel(c.category))} · ${date(c.captured_at,false)}</small></div><div class="recent-delta ${up?'up':'down'}">${c.delta===null?'Условия':sign+money(c.delta)}</div></div>`;}

let searchTimer;
function productFilters(favorites=false){return new URLSearchParams({q:$('#search-input')?.value||'',category:$('#category-filter')?.value||'',promo:$('#promo-filter')?.value||'all',sort:$('#sort-filter')?.value||'name',page:String(state.page),limit:'30',favorites:favorites?'yes':'no'});}
async function loadProducts(){
  const seq=++state.productsSeq;
  try{
    const d=await api('/api/products?'+productFilters().toString());
    if(seq!==state.productsSeq)return;
    state.productPages=d.pages||1;state.productTotal=d.total||0;
    state.catalogTotal=Number(d.catalog_total??d.total??0);
    $('#nav-product-count').textContent=num(state.catalogTotal);
    const select=$('#category-filter'),old=select.value,cats=d.categories||[],signature=cats.join('\u001f');
    if(select.dataset.signature!==signature){
      select.innerHTML='<option value="">Все категории</option>'+cats.map(c=>{
        const label=categoryLabel(c);
        return `<option value="${esc(c)}" title="${esc(categoryTitle(c))}">${esc(label)}</option>`;
      }).join('');
      select.dataset.signature=signature;
    }
    select.value=cats.includes(old)?old:'';
    $('#products-total').textContent=`${num(d.total)} товаров`;$('#products-hint').textContent=`Страница ${d.page} из ${Math.max(1,d.pages)}`;$('#page-info').textContent=`Страница ${d.page} из ${Math.max(1,d.pages)}`;
    $('#prev-page').disabled=state.page<=1;$('#next-page').disabled=state.page>=state.productPages;
    $('#products-body').innerHTML=d.items.length?d.items.map(renderProductRow).join(''):'<tr><td colspan="8" class="empty-cell">Ничего не найдено. Измените фильтр или поисковый запрос.</td></tr>';
    bindProductActions('#products-body');
  }catch(err){
    if(seq!==state.productsSeq)return;
    $('#products-body').innerHTML=`<tr><td colspan="8" class="empty-cell">${esc(err.message)}</td></tr>`;
  }
}
function renderProductRow(p){
  const image=safeUrl(p.local_image||p.image_url);const mark=chainMark(p.chain||state.chain);
  const discount=p.discount_pct!==null&&p.discount_pct!==undefined?`<span class="discount-pill">−${Number(p.discount_pct).toLocaleString('ru-RU')}%</span>`:'—';
  return `<tr class="product-row" data-product-row data-sap="${esc(p.sap_code)}" data-plu="${esc(p.plu)}" tabindex="0" title="Двойной щелчок — открыть карточку"><td><div class="product-cell">${productThumb(image,mark,p.name)}<div><div class="product-title">${esc(p.name||'Без названия')}</div><div class="product-sub" title="${esc(categoryTitle(p.categories))}">${esc(categoryLabel(p.categories))}</div></div></div></td><td class="mono">${esc(p.plu)}</td><td class="price-strong">${money(p.current_price)}</td><td class="price-muted">${p.regular_price?money(p.regular_price):'—'}</td><td>${discount}</td><td>${p.has_details?'<span class="detail-chip">Есть</span>':'<span class="muted-chip">Нет</span>'}</td><td>${num(p.observations)}</td><td><div class="row-actions"><button class="star-button ${p.is_favorite?'active':''}" title="${p.is_favorite?'Убрать из избранного':'В избранное'}" data-favorite data-sap="${esc(p.sap_code)}" data-plu="${esc(p.plu)}" data-state="${p.is_favorite?'1':'0'}">${p.is_favorite?'★':'☆'}</button><button class="view-button" data-product data-sap="${esc(p.sap_code)}" data-plu="${esc(p.plu)}">Открыть</button></div></td></tr>`;
}
function bindProductActions(root){const container=$(root);$$("[data-product]",container).forEach(b=>b.addEventListener('click',()=>openProduct(b.dataset.sap,b.dataset.plu)));$$("[data-favorite]",container).forEach(b=>b.addEventListener('click',e=>{e.stopPropagation();toggleFavorite(b.dataset.sap,b.dataset.plu,b.dataset.state!=='1',b);}));$$("tr[data-product-row]",container).forEach(row=>{const open=()=>openProduct(row.dataset.sap,row.dataset.plu);row.addEventListener('dblclick',e=>{if(e.target.closest('button,a,input,select'))return;open();});row.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();open();}});});}
async function toggleFavorite(sap,plu,enabled,button=null){
  const chain=state.chain;
  try{
    const r=await post('/api/favorite',{sap_code:sap,plu,favorite:enabled});
    if(state.chain!==chain)return;
    if(button){button.dataset.state=r.favorite?'1':'0';button.classList.toggle('active',r.favorite);button.textContent=r.favorite?'★':'☆';button.title=r.favorite?'Убрать из избранного':'В избранное';}
    else{const b=$('[data-modal-favorite]');if(b){b.dataset.state=r.favorite?'1':'0';b.classList.toggle('active',r.favorite);b.textContent=r.favorite?'★ В избранном':'☆ В избранное';}}
    const count=num((await api('/api/dashboard')).favorites||0);
    if(state.chain!==chain)return;
    $('#nav-favorite-count').textContent=count;
    if(state.view==='favorites')loadFavorites();
    toast(r.favorite?'Добавлено в избранное':'Удалено из избранного');
  }
  catch(err){toast(err.message);}
}
['search-input','category-filter','promo-filter','sort-filter'].forEach(id=>{const el=$('#'+id);el.addEventListener(id==='search-input'?'input':'change',()=>{state.page=1;if(id==='search-input'){clearTimeout(searchTimer);searchTimer=setTimeout(loadProducts,280);}else loadProducts();});});
$('#prev-page').addEventListener('click',()=>{if(state.page>1){state.page--;loadProducts();}});$('#next-page').addEventListener('click',()=>{if(state.page<state.productPages){state.page++;loadProducts();}});
$('#clear-filters').addEventListener('click',()=>{$('#search-input').value='';$('#category-filter').value='';$('#promo-filter').value='all';$('#sort-filter').value='name';state.page=1;loadProducts();});

async function loadChanges(){const seq=++state.changesSeq;try{const d=await api('/api/changes?limit=1000&direction='+encodeURIComponent($('#change-direction').value));if(seq!==state.changesSeq)return;$('#changes-body').innerHTML=d.length?d.map(c=>{const up=Number(c.delta||0)>0;const delta=c.delta===null?'—':`<span class="${up?'change-up':'change-down'}">${up?'+':''}${money(c.delta)} ${c.delta_pct!==null?`(${up?'+':''}${c.delta_pct}%)`:''}</span>`;return `<tr><td>${date(c.captured_at)}</td><td><div class="product-title">${esc(c.name||'Товар')}</div><div class="product-sub" title="${esc(c.category||'')}">${esc(categoryLabel(c.category))}</div></td><td class="mono">${esc(c.plu)}</td><td>${money(c.old_price)}</td><td class="price-strong">${money(c.new_price)}</td><td>${delta}</td><td>${esc(c.what_changed)}</td></tr>`;}).join(''):'<tr><td colspan="7" class="empty-cell">Изменений пока нет. Сделайте новый экспорт страницы позже.</td></tr>'; }catch(err){if(seq===state.changesSeq)$('#changes-body').innerHTML=`<tr><td colspan="7" class="empty-cell">${esc(err.message)}</td></tr>`;}}
$('#change-direction').addEventListener('change',loadChanges);

function drawLine(points,valueKey,colorLabel,options={}){
  const valid=(points||[]).filter(p=>p[valueKey]!==null&&p[valueKey]!==undefined&&Number.isFinite(Number(p[valueKey])));
  const format=options.format||money,axis=options.axis||(v=>Math.round(v)),unit=options.unit||'';
  if(!valid.length)return '<div class="empty-inline">Недостаточно наблюдений для графика. Он появится после второго снимка.</div>';
  if(valid.length===1)return `<div class="single-point"><b>${format(valid[0][valueKey])}</b><span>${date(valid[0].day||valid[0].captured_at,false)} · один день наблюдений</span><small>Второй снимок покажет динамику.</small></div>`;
  const W=720,H=220,L=52,R=18,T=18,B=36,vals=valid.map(x=>Number(x[valueKey])),min=Math.min(...vals),max=Math.max(...vals),span=max-min||1;
  const x=i=>L+i*(W-L-R)/(valid.length-1),y=v=>T+(max-v)*(H-T-B)/span;
  const path=valid.map((p,i)=>`${i?'L':'M'}${x(i).toFixed(1)},${y(Number(p[valueKey])).toFixed(1)}`).join(' ');
  const circles=valid.map((p,i)=>`<circle cx="${x(i)}" cy="${y(Number(p[valueKey]))}" r="3.5" fill="#fff" stroke="${colorLabel}" stroke-width="2"><title>${esc(p.day||p.captured_at)}: ${esc(format(p[valueKey]))}</title></circle>`).join('');
  const ticks=[min,(min+max)/2,max];
  return `<svg viewBox="0 0 ${W} ${H}" class="trend-svg" role="img"><defs><linearGradient id="chartFill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${colorLabel}" stop-opacity=".18"/><stop offset="1" stop-color="${colorLabel}" stop-opacity="0"/></linearGradient></defs>${ticks.map(v=>`<line x1="${L}" y1="${y(v)}" x2="${W-R}" y2="${y(v)}" stroke="#edf1ec"/><text x="${L-9}" y="${y(v)+4}" text-anchor="end" fill="#98a49b" font-size="10">${esc(axis(v))}${esc(unit)}</text>`).join('')}<path d="${path} L${x(valid.length-1)},${H-B} L${x(0)},${H-B} Z" fill="url(#chartFill)"/><path d="${path}" fill="none" stroke="${colorLabel}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>${circles}<text x="${L}" y="${H-8}" fill="#8b998e" font-size="10">${esc(valid[0].day||valid[0].captured_at)}</text><text x="${W-R}" y="${H-8}" text-anchor="end" fill="#8b998e" font-size="10">${esc(valid.at(-1).day||valid.at(-1).captured_at)}</text></svg>`;
}
function renderRanking(items,type){if(!items?.length)return '<div class="empty-inline">Пока нет изменений — нужны повторные снимки этих товаров.</div>';return items.map((x,i)=>{const up=type==='up',img=safeUrl(x.image_url);return `<div class="rank-row"><span class="rank-index">${String(i+1).padStart(2,'0')}</span>${productThumb(img,chainMark(x.chain||state.chain),x.name)}<div class="rank-main"><strong>${esc(x.name||'Товар')}</strong><small>PLU ${esc(x.plu)} · ${esc(categoryLabel(x.category))}</small></div><div class="rank-value ${type}">${type==='discount'?`−${x.discount_pct}%`:up?`+${money(x.delta)}`:`${money(x.delta)}`}<small>${type==='discount'?money(x.current_price):`${x.delta_pct??'—'}%`}</small></div></div>`;}).join('');}
async function loadAnalytics(){const seq=++state.analyticsSeq;try{const d=await api('/api/analytics'),s=d.summary||{};if(seq!==state.analyticsSeq)return;$('#analytics-kpis').innerHTML=[[num(s.products),'Товаров'],[money(s.avg_price),'Средняя текущая цена'],[`${num(s.discounted)} / ${num(s.products)}`,'Со скидкой'],[`${s.avg_discount??'—'}%`,'Средняя скидка']].map(x=>`<div class="analytics-kpi"><span>${x[1]}</span><strong>${x[0]}</strong></div>`).join('');$('#analytics-price-chart').innerHTML=drawLine(d.daily,'avg_price','#4f8d51',{format:money,axis:v=>Math.round(v).toLocaleString('ru-RU')});$('#analytics-discount-chart').innerHTML=drawLine(d.daily,'avg_discount','#d78a42',{format:v=>`${Number(v).toLocaleString('ru-RU',{maximumFractionDigits:1})}%`,axis:v=>Math.round(v),unit:'%'});$('#biggest-up').innerHTML=renderRanking(d.biggest_up,'up');$('#biggest-down').innerHTML=renderRanking(d.biggest_down,'down');$('#best-discounts').innerHTML=renderRanking(d.top_discounts,'discount');}catch(err){if(seq===state.analyticsSeq)showDbError(err,'analytics-price-chart');}}

async function loadFavorites(){
  const seq=++state.favoritesSeq;
  try{
    const d=await api('/api/favorites');
    if(seq!==state.favoritesSeq)return;
    $('#nav-favorite-count').textContent=num(d.length);
    $('#favorites-body').innerHTML=d.length?d.map(p=>{
      const img=safeUrl(p.local_image||p.image_url),mark=chainMark(p.chain||state.chain);
      return `<tr class="product-row" data-product-row data-sap="${esc(p.sap_code)}" data-plu="${esc(p.plu)}" tabindex="0" title="Двойной щелчок — открыть карточку"><td><div class="product-cell">${productThumb(img,mark,p.name)}<div><div class="product-title">${esc(p.name||'')}</div><div class="product-sub" title="${esc(categoryTitle(p.categories))}">${esc(categoryLabel(p.categories))}</div></div></div></td><td class="mono">${esc(p.plu)}</td><td class="price-strong">${money(p.current_price)}</td><td class="price-muted">${p.regular_price?money(p.regular_price):'—'}</td><td>${p.discount_pct!==null?`<span class="discount-pill">−${p.discount_pct}%</span>`:'—'}</td><td>${date(p.last_seen_at)}</td><td><div class="row-actions"><button class="star-button active" data-favorite data-sap="${esc(p.sap_code)}" data-plu="${esc(p.plu)}" data-state="1">★</button><button class="view-button" data-product data-sap="${esc(p.sap_code)}" data-plu="${esc(p.plu)}">Открыть</button></div></td></tr>`;
    }).join(''):'<tr><td colspan="7" class="empty-cell">Избранное пустое. Нажмите ☆ в каталоге, чтобы добавить товар.</td></tr>';
    bindProductActions('#favorites-body');
  }catch(err){
    if(seq!==state.favoritesSeq)return;
    $('#favorites-body').innerHTML=`<tr><td colspan="7" class="empty-cell">${esc(err.message)}</td></tr>`;
  }
}

async function loadCollection(){
  const seq=++state.collectionSeq,chain=state.chain;
  const stale=()=>seq!==state.collectionSeq||chain!==state.chain;
  try{
    const [cats,exports,pending]=await Promise.all([api('/api/categories'),api('/api/exports'),api('/api/pending')]);
    if(stale())return;
    const started=cats.filter(c=>c.files>0).length;$('#coverage-count').textContent=`${started} из ${cats.length} категорий с выгрузками`;$('#coverage-body').innerHTML=cats.length?cats.map(c=>{const pages=c.pages?.length?c.pages.join(', '):'—';const missing=c.missing_pages_estimate?.length?c.missing_pages_estimate.length:'—';const status=c.files?'Собирается':'Не начато';return `<tr><td><strong title="${esc(categoryTitle(c.category))}">${esc(categoryLabel(c.category))}</strong></td><td>${num(c.unique_products)}</td><td>${esc(pages)}${c.max_page_linked?`<div class="coverage-missing">Видимый максимум: ${c.max_page_linked}</div>`:''}</td><td>${missing}</td><td>${num(c.files)}</td><td>${date(c.last_capture,false)}</td><td><span class="status-chip ${c.files?'done':''}">${status}</span></td></tr>`;}).join(''):'<tr><td colspan="7" class="empty-cell">Категории появятся после импорта.</td></tr>';
  $('#exports-count').textContent=`${exports.length} файлов`;const pendingCount=pending.length;$('#run-import').disabled=pendingCount===0;$('#run-import').textContent=pendingCount?`Импортировать (${pendingCount})`:'Нет новых выгрузок';$('#exports-body').innerHTML=exports.length?exports.slice(0,50).map(e=>`<tr><td title="${esc(e.file_name)}">${esc(e.file_name)}</td><td title="${esc(e.category||'')}">${esc(categoryLabel(e.category||'')||'—')}</td><td>${esc(e.page_number||'—')}</td><td>${num(e.product_rows)}</td><td>${date(e.captured_at)}</td><td>${date(e.imported_at)}</td></tr>`).join(''):'<tr><td colspan="6" class="empty-cell">Файлов пока нет.</td></tr>';const pendingDetails=pending.filter(x=>x.kind==='details').length;$('#run-details-import').disabled=pendingDetails===0;$('#run-details-import').textContent=pendingDetails?`Импортировать доп. сведения (${pendingDetails})`:'Нет новых подробных карточек';if(pendingCount)$('#upload-result').hidden=true;
    await loadEnrichment();
    if(stale())return;
    await loadAutomation();
 }catch(err){if(!stale())$('#coverage-body').innerHTML=`<tr><td colspan="7" class="empty-cell">${esc(err.message)}</td></tr>`;}pollJobOnce();}
let detailQueueOffset=0, detailQueueSearchTimer=null;
async function loadEnrichment(resetQueue=true){
  const seq=++state.enrichmentSeq,chain=state.chain;
  const stale=()=>seq!==state.enrichmentSeq||chain!==state.chain;
  try{
    const d=await api('/api/enrichment/status');
    if(stale())return;
    $('#enrichment-stats').innerHTML=[[num(d.main_photos_missing),'Не скачано основных фото'],[num(d.products_without_details+d.products_with_empty_details),'Без подробных сведений'],[num(d.total_products),'Товаров в базе'],[num(d.gallery_images_missing),'Не скачано изображений галереи']].map(x=>`<div class="enrichment-stat"><strong>${x[0]}</strong><span>${x[1]}</span></div>`).join('');
    if(resetQueue)detailQueueOffset=0;
    const q=$('#detail-queue-search').value||'';
    const data=await api('/api/enrichment/queue?'+new URLSearchParams({q,limit:'20',offset:String(detailQueueOffset)}));
    if(stale())return;
    $('#detail-queue-count').textContent=`Показано ${Math.min(detailQueueOffset+data.items.length,data.total)} из ${num(data.total)}`;
    $('#detail-queue-more').disabled=detailQueueOffset+data.items.length>=data.total;
    $('#detail-queue-body').innerHTML=data.items.length?data.items.map(p=>`<tr><td><strong>${esc(p.name||'Без названия')}</strong><div class="product-sub">${esc(p.has_partial_details?'Частичные доп. сведения':'Подробная карточка ещё не загружена')}</div></td><td class="mono">${esc(p.plu)}</td><td title="${esc(p.categories||'')}">${esc(categoryLabel(p.categories)||'—')}</td><td>${money(p.current_price)}</td><td>${p.product_url?`<a class="view-button external-product-link" href="${esc(safeUrl(p.product_url))}" target="_blank" rel="noopener">Открыть на сайте ↗</a>`:'Нет ссылки'}</td></tr>`).join(''):'<tr><td colspan="5" class="empty-cell">Все товары уже имеют подробные сведения или по запросу ничего не найдено.</td></tr>';
  }catch(err){if(!stale())$('#enrichment-stats').innerHTML=`<div class="empty-inline">${esc(err.message)}</div>`;}
}
let massOffset=0,massSearchTimer=null,massCategoriesReady=false;
const taskLabels={pending:'Ожидает',opened:'Открыта',exported:'JSON сохранён',processed:'Обработано',skipped:'Пропущено'};
function renderMassSummary(s){
  const coverage=s.coverage_counts||{};
  const breakdown=[100,80,60,40,20,0]
    .filter(percent=>Number(coverage[String(percent)]||0)>0)
    .map(percent=>`<span>${percent}%: <b>${num(coverage[String(percent)])}</b></span>`).join('');
  const cards=[
    `<div class="mass-summary-card"><small>ВСЕГО ТОВАРОВ</small><strong>${num(s.total)}</strong><span>В базе магазина</span></div>`,
    `<div class="mass-summary-card mass-summary-processed"><small>ОБРАБОТАНО</small><strong>${num(s.processed)}</strong><span>Есть запись details</span><div class="mass-coverage-breakdown">${breakdown}</div></div>`,
    `<div class="mass-summary-card"><small>ОЖИДАЮТ</small><strong>${num(s.pending)}</strong><span>Нет записи details</span></div>`,
    `<div class="mass-summary-card"><small>ПРОГРЕСС</small><strong>${Number(s.processed_percent||0).toLocaleString('ru-RU')}%</strong><span>Доп. сведения импортированы</span></div>`
  ];
  $('#mass-summary').innerHTML=cards.join('');
}
function renderMassCategories(rows){
  $('#mass-category-count').textContent=`${rows.length} категорий`;
  const sorted=[...rows].sort((a,b)=>a.percent-b.percent||b.total-a.total);
  $('#mass-category-grid').innerHTML=sorted.length?sorted.map(c=>`<button class="mass-category-row" type="button" data-mass-category="${esc(c.category)}"><span class="mass-category-title" title="${esc(categoryTitle(c.category))}">${esc(categoryLabel(c.category))}</span><span class="mass-category-track"><i style="width:${Math.max(0,Math.min(100,c.percent))}%"></i></span><strong>${num(c.processed)} / ${num(c.total)}</strong><em>${Number(c.percent).toLocaleString('ru-RU')}%</em></button>`).join(''):'<div class="empty-inline">Нет данных по категориям.</div>';
}
function renderMassRow(p){
  const img=safeUrl(p.local_image||p.image_url);const status=p.task_status||'pending';const mark=chainMark(p.chain||state.chain);
  const rawCategories=(p.category_list?.length?p.category_list:[p.categories]).filter(Boolean);
  const categoryText=rawCategories.map(categoryLabel).join(', ');
  const actions=`<div class="mass-row-actions">${p.product_url?`<button class="view-button" data-mass-open data-sap="${esc(p.sap_code)}" data-plu="${esc(p.plu)}" data-url="${esc(safeUrl(p.product_url))}">Открыть ↗</button>`:'<span class="muted-chip">Нет URL</span>'}${status!=='processed'?`<button class="outline-button small" data-mass-exported data-sap="${esc(p.sap_code)}" data-plu="${esc(p.plu)}">JSON готов</button>`:''}${status==='skipped'?`<button class="outline-button small" data-mass-reset data-sap="${esc(p.sap_code)}" data-plu="${esc(p.plu)}">Вернуть</button>`:`<button class="text-button" data-mass-skip data-sap="${esc(p.sap_code)}" data-plu="${esc(p.plu)}">Пропустить</button>`}</div>`;
  const blocks=(p.detail_blocks||[]).join(' · ')||'Нет подробных сведений';
  return `<tr data-mass-row data-sap="${esc(p.sap_code)}" data-plu="${esc(p.plu)}"><td><div class="product-cell">${productThumb(img,mark,p.name)}<div><a href="#" class="product-title mass-product-link" data-mass-product>${esc(p.name||'Без названия')}</a><div class="product-sub" title="${esc(rawCategories.join(', ')||'')}">${esc(categoryText)} · ${esc(blocks)}</div></div></div></td><td class="mono">${esc(p.plu)}</td><td class="price-strong">${money(p.current_price)}</td><td><div class="mass-progress"><i><b style="width:${p.detail_percent}%"></b></i><strong>${p.detail_percent}%</strong></div></td><td><span class="mass-status ${esc(status)}">${taskLabels[status]||status}</span></td><td>${actions}</td></tr>`;
}
async function loadMassEnrichment(reset=true){
  const seq=++state.massSeq,chain=state.chain;
  const stale=()=>seq!==state.massSeq||chain!==state.chain;
  try{
    if(reset)massOffset=0;
    const params=new URLSearchParams({q:$('#mass-search')?.value||'',category:$('#mass-category-filter')?.value||'',status:$('#mass-status-filter')?.value||'pending',completeness:$('#mass-completeness-filter')?.value||'incomplete',limit:'25',offset:String(massOffset)});
    const data=await api('/api/enrichment/queue?'+params.toString());
    if(stale())return;
    renderMassSummary(data.summary||{});renderMassCategories(data.category_progress||[]);
    if(!massCategoriesReady){const opts='<option value="">Все категории</option>'+(data.categories||[]).map(c=>`<option value="${esc(c)}" title="${esc(categoryTitle(c))}">${esc(categoryLabel(c))}</option>`).join('');const sel=$('#mass-category-filter');const current=sel.value;sel.innerHTML=opts;sel.value=current;const batchSel=$('#batch-category');if(batchSel){batchSel.innerHTML=opts;}massCategoriesReady=true;}
    $('#mass-queue-total').textContent=`${num(data.total)} карточек по фильтрам`;
    $('#mass-queue-count').textContent=`Показано ${Math.min(massOffset+data.items.length,data.total)} из ${num(data.total)}`;
    $('#mass-prev').disabled=massOffset<=0;$('#mass-next').disabled=massOffset+data.items.length>=data.total;
    $('#mass-queue-body').innerHTML=data.items.length?data.items.map(renderMassRow).join(''):'<tr><td colspan="6" class="empty-cell">В этой выборке карточек нет. Выбери другой статус или категорию.</td></tr>';
    refreshBatchStatus();
  }catch(err){if(stale())return;$('#mass-queue-body').innerHTML=`<tr><td colspan="6" class="empty-cell">${esc(err.message)}</td></tr>`;toast(err.message);}
}
async function updateMassTask(button,action){
  const sap=button.dataset.sap,plu=button.dataset.plu;
  try{await post('/api/enrichment/task',{sap_code:sap,plu,action});toast(({opened:'Карточка отмечена как открытая',exported:'Отмечено: JSON сохранён',skip:'Карточка отложена',reset:'Карточка возвращена в очередь'})[action]||'Статус обновлён');await loadMassEnrichment(false);}
  catch(err){toast(err.message);}
}
$('#mass-refresh')?.addEventListener('click',()=>loadMassEnrichment(true));
$('#mass-search')?.addEventListener('input',()=>{clearTimeout(massSearchTimer);massSearchTimer=setTimeout(()=>loadMassEnrichment(true),250);});
['mass-category-filter','mass-status-filter','mass-completeness-filter'].forEach(id=>$('#'+id)?.addEventListener('change',()=>loadMassEnrichment(true)));
$('#mass-prev')?.addEventListener('click',()=>{massOffset=Math.max(0,massOffset-25);loadMassEnrichment(false);});
$('#mass-next')?.addEventListener('click',()=>{massOffset+=25;loadMassEnrichment(false);});
$('#mass-queue-body')?.addEventListener('click',e=>{
  const productLink=e.target.closest('[data-mass-product]');
  if(productLink){e.preventDefault();const row=productLink.closest('tr[data-mass-row]');if(row)openProduct(row.dataset.sap,row.dataset.plu);return;}
  const open=e.target.closest('[data-mass-open]');if(open){const url=open.dataset.url;if(url)window.open(url,'_blank','noopener');updateMassTask(open,'opened');return;}
  const exported=e.target.closest('[data-mass-exported]');if(exported){updateMassTask(exported,'exported');return;}
  const skip=e.target.closest('[data-mass-skip]');if(skip){updateMassTask(skip,'skip');return;}
  const reset=e.target.closest('[data-mass-reset]');if(reset){updateMassTask(reset,'reset');return;}
  const row=e.target.closest('tr[data-mass-row]');
  if(row&&!e.target.closest('button,a,input,select,textarea,.mass-row-actions'))openProduct(row.dataset.sap,row.dataset.plu);
});
$('#mass-category-grid')?.addEventListener('click',e=>{const row=e.target.closest('[data-mass-category]');if(row){$('#mass-category-filter').value=row.dataset.massCategory;$('#mass-status-filter').value='all';loadMassEnrichment(true);}});
$('#mass-open-next')?.addEventListener('click',async()=>{const tab=window.open('about:blank','_blank');try{const d=await api('/api/enrichment/queue?'+new URLSearchParams({status:'pending',completeness:'incomplete',limit:'1',offset:'0'}));const item=d.items?.[0];if(!item){tab?.close();toast('В очереди больше нет ожидающих карточек.');return;}const url=safeUrl(item.product_url);if(tab&&url)tab.location.href=url;else if(url)toast('Браузер заблокировал новую вкладку. Нажми «Открыть» в первой строке очереди.');await post('/api/enrichment/task',{sap_code:item.sap_code,plu:item.plu,action:'opened'});await loadMassEnrichment(true);}catch(err){tab?.close();toast(err.message);}});


async function refreshBatchStatus(){
  const seq=++state.batchSeq,chain=state.chain;
  const stale=()=>seq!==state.batchSeq||chain!==state.chain;
  try{
    const b=await api('/api/batch/status');
    if(stale())return;
    const active=!!b.active, count=Number(b.processed_count||0), limit=Number(b.max_items||25);
    const pct=Math.max(0,Math.min(100,Number(b.batch_progress_percent||0)));
    $('#batch-progress-fill').style.width=pct+'%';
    $('#batch-progress-text').textContent=`Пакет: ${num(count)} / ${num(limit)} · Всего обработано: ${num(b.processed_total||0)} / ${num(b.total_products||0)}`;
    const current=b.current_plu?`Текущий PLU ${b.current_plu}`:'';
    const reason=b.paused_reason?` · ${b.paused_reason}`:'';
    $('#batch-status-line').textContent=active?`Выполняется${current?' · '+current:''}`:(b.started_at?`Пауза/завершено${reason}`:'Пакетный режим не запущен');
    $('#batch-start').disabled=active;
    $('#batch-pause').disabled=!active;
    $('#batch-resume').disabled=active||!b.started_at||(!b.current_url&&Number(b.remaining_total||0)===0);
  }catch(err){if(stale())return;$('#batch-status-line').textContent='Не удалось получить статус пакетного режима: '+err.message;}
}
$('#batch-start')?.addEventListener('click',async()=>{
  const tab=window.open('about:blank','_blank');
  if(!tab){toast('Разреши всплывающие окна для 127.0.0.1 и повтори запуск.');return;}
  try{
    const result=await post('/api/batch/start',{limit:Number($('#batch-limit').value||25),delay_seconds:Number($('#batch-delay').value||15),category:$('#batch-category').value||''});
    if(result.first_url)tab.location.href=result.first_url;else tab.close();
    toast(`Пакет запущен: до ${result.limit} карточек, пауза ${result.delay_seconds} сек.`);
    await refreshBatchStatus();
  }catch(err){tab.close();toast(err.message);await refreshBatchStatus();}
});
$('#batch-pause')?.addEventListener('click',async()=>{try{await post('/api/batch/pause',{reason:'Пауза пользователем'});toast('Пакет приостановлен.');await refreshBatchStatus();}catch(err){toast(err.message);}});
$('#batch-resume')?.addEventListener('click',async()=>{
  const tab=window.open('about:blank','_blank');
  if(!tab){toast('Разреши всплывающие окна для 127.0.0.1 и повтори запуск.');return;}
  try{const result=await post('/api/batch/resume',{});if(result.current_url)tab.location.href=result.current_url;else tab.close();toast('Пакет продолжен.');await refreshBatchStatus();}
  catch(err){tab.close();toast(err.message);await refreshBatchStatus();}
});

function showJobCard(title){$('#job-card').hidden=false;$('#job-card').className='job-card';$('#job-title').textContent=title;$('#job-status').textContent='выполняется';$('#job-output').textContent='Подключаю задачу…';$('#run-photo-backfill').disabled=true;$('#run-details-import').disabled=true;$('#run-import').disabled=true;}
async function startBackgroundJob(path,title){try{await post(path,{});showJobCard(title);state.polling=true;pollJob();}catch(err){toast(err.message);}}
$('#run-photo-backfill').addEventListener('click',()=>startBackgroundJob('/api/photos/backfill','Дозагрузка фотографий'));
$('#run-details-import').addEventListener('click',()=>startBackgroundJob('/api/details/import','Импорт дополнительных сведений'));
$('#refresh-enrichment').addEventListener('click',()=>loadEnrichment(true));
$('#detail-queue-more').addEventListener('click',()=>{detailQueueOffset+=20;loadEnrichment(false);});
$('#detail-queue-search').addEventListener('input',()=>{clearTimeout(detailQueueSearchTimer);detailQueueSearchTimer=setTimeout(()=>loadEnrichment(true),250);});
function readFileBase64(file){return new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(String(r.result).split(',')[1]||'');r.onerror=()=>reject(new Error(`Не удалось прочитать ${file.name}`));r.readAsDataURL(file);});}
async function handleFiles(files){const list=Array.from(files||[]).filter(f=>f.name.toLowerCase().endsWith('.json'));if(!list.length)return toast('Выберите JSON-файл.');try{const payloadFiles=[];for(const file of list)payloadFiles.push({name:file.name,content_base64:await readFileBase64(file)});const result=await post('/api/upload',{files:payloadFiles});const saved=result.saved||[],skipped=result.skipped||[];const countByKind={products:0,categories:0,details:0};saved.forEach(x=>countByKind[x.kind]=(countByKind[x.kind]||0)+1);$('#upload-result').hidden=false;$('#upload-result').textContent=`Сохранено: ${saved.length}; повторов: ${skipped.length}. Каталог: ${countByKind.products||0}; доп. карточки: ${countByKind.details||0}; списки категорий: ${countByKind.categories||0}.\n${saved.map(x=>x.name).join('\n')}`;$('#run-import').disabled=(saved.length===0);if(saved.length)toast(`Файлов добавлено: ${saved.length}. Нажмите «Импортировать».`);await loadCollection();}catch(err){toast(err.message);}}
$('#file-input').addEventListener('change',e=>handleFiles(e.target.files));const drop=$('#dropzone');drop.addEventListener('dragover',e=>{e.preventDefault();drop.classList.add('dragover');});drop.addEventListener('dragleave',()=>drop.classList.remove('dragover'));drop.addEventListener('drop',e=>{e.preventDefault();drop.classList.remove('dragover');handleFiles(e.dataTransfer.files);});
$('#run-import').addEventListener('click',async()=>{try{await post('/api/import',{download_photos:$('#download-photos').checked});$('#job-card').hidden=false;$('#job-card').className='job-card';$('#job-title').textContent='Импорт запущен';$('#job-status').textContent='выполняется';$('#run-import').disabled=true;state.polling=true;pollJob();}catch(err){toast(err.message);}});
$('#open-exports-folder').addEventListener('click',async()=>{try{const d=await post('/api/open-folder',{kind:'exports'});toast('Открыта папка '+d.opened);}catch(err){toast(err.message);}});
async function pollJobOnce(){try{const j=await api('/api/job');if(j.started_at){$('#job-card').hidden=false;const done=!j.running&&j.finished_at;$('#job-card').className='job-card'+(done&&j.return_code===0?' done':done?' error':'');const jobLabels={photos:'Дозагрузка фотографий',details:'Импорт дополнительных сведений',catalog_import:'Импорт каталога'};$('#job-title').textContent=j.running?(jobLabels[j.kind]||'Фоновая задача выполняется'):done?(jobLabels[j.kind]||'Фоновая задача')+' — завершено':'Последняя задача';$('#job-status').textContent=j.running?'в работе':done?(j.return_code===0?'готово':'ошибка'):'';$('#job-output').textContent=j.error?`${j.error}\n\n${j.output||''}`:(j.output||'');if(done){$('#run-import').disabled=false;$('#run-photo-backfill').disabled=false;$('#run-details-import').disabled=false;}}}catch(_){}}
async function pollJob(){while(state.polling){await pollJobOnce();const j=await api('/api/job').catch(()=>({running:false}));if(!j.running)break;await new Promise(r=>setTimeout(r,1200));}state.polling=false;$('#run-import').disabled=false;$('#run-photo-backfill').disabled=false;$('#run-details-import').disabled=false;await Promise.all([loadDashboard(),loadCollection(),state.view==='enrichment'?loadMassEnrichment(true):Promise.resolve()]);toast('Фоновая задача завершена.');}

function nutritionEntries(n){if(!n||typeof n!=='object')return[];const labels={protein:'Белки',proteins:'Белки',белки:'Белки',fat:'Жиры',fats:'Жиры',жиры:'Жиры',carbs:'Углеводы',carbohydrates:'Углеводы',углеводы:'Углеводы',kcal:'Ккал',ккал:'Ккал',calories:'Ккал',энергетическая_ценность:'Энергетическая ценность'};const order={'Белки':0,'Жиры':1,'Углеводы':2,'Ккал':3};return Object.entries(n).filter(([k,v])=>v!==null&&v!==''&&typeof v!=='object').map(([k,v])=>({label:labels[String(k).toLowerCase()]||k,value:String(v)})).sort((a,b)=>(order[a.label]??9)-(order[b.label]??9));}
function renderAttributes(attrs){if(!attrs||typeof attrs!=='object'||!Object.keys(attrs).length)return '<div class="no-details">Характеристики пока не импортированы для этого товара.</div>';return `<div class="attribute-grid">${Object.entries(attrs).filter(([,v])=>v!==null&&v!==''&&typeof v!=='object').map(([k,v])=>`<div class="attribute-item"><span>${esc(k)}</span><strong>${esc(v)}</strong></div>`).join('')}</div>`;}
function galleryMarkup(images,productName,mark=chainMark()){
  const cleanImages=(images||[]).filter(x=>safeUrl(x.local_url||x.image_url)).map((x,i)=>({url:safeUrl(x.local_url||x.image_url),alt:x.alt||productName,position:i}));
  if(!cleanImages.length)return `<div class="hero-image-wrap"><div class="hero-image-placeholder">${esc(mark)}</div><div class="hero-image-caption">ФОТО ТОВАРА</div></div>`;
  return `<div class="product-gallery" data-gallery data-gallery-list="${esc(JSON.stringify(cleanImages))}"><div class="gallery-stage"><span class="gallery-fallback" aria-hidden="true">${esc(mark)}</span><img class="gallery-main-image" data-gallery-main src="${esc(cleanImages[0].url)}" alt="${esc(cleanImages[0].alt||productName)}" onerror="this.hidden=true;this.closest('.gallery-stage')?.classList.add('image-missing')"><span class="gallery-counter" data-gallery-counter>1 / ${cleanImages.length}</span>${cleanImages.length>1?'<button class="gallery-arrow prev" type="button" data-gallery-prev aria-label="Предыдущее фото">‹</button><button class="gallery-arrow next" type="button" data-gallery-next aria-label="Следующее фото">›</button>':''}<div class="hero-image-caption">ФОТО ТОВАРА</div></div>${cleanImages.length>1?`<div class="gallery-thumbs">${cleanImages.map((x,i)=>`<button type="button" class="gallery-thumb ${i===0?'active':''}" data-gallery-thumb="${i}" aria-label="Фото ${i+1}"><img src="${esc(x.url)}" alt="" onerror="this.parentElement.hidden=true"></button>`).join('')}</div>`:''}</div>`;
}
function bindGallery(){
  const root=$('[data-gallery]');if(!root)return;
  let imgs=[];try{imgs=JSON.parse(root.dataset.galleryList||'[]');}catch(_){}
  let index=0;const main=$('[data-gallery-main]',root),counter=$('[data-gallery-counter]',root),stage=$('.gallery-stage',root);
  const set=(next)=>{if(!imgs.length)return;index=(next+imgs.length)%imgs.length;stage?.classList.remove('image-missing');if(main){main.hidden=false;main.src=imgs[index].url;main.alt=imgs[index].alt||'';}if(counter)counter.textContent=`${index+1} / ${imgs.length}`;$$('[data-gallery-thumb]',root).forEach((b,i)=>b.classList.toggle('active',i===index));};
  main?.addEventListener('error',()=>stage?.classList.add('image-missing'));
  main?.addEventListener('load',()=>{main.hidden=false;stage?.classList.remove('image-missing');});
  $$('[data-gallery-thumb]',root).forEach(b=>b.addEventListener('click',()=>set(Number(b.dataset.galleryThumb))));
  $('[data-gallery-prev]',root)?.addEventListener('click',()=>set(index-1));
  $('[data-gallery-next]',root)?.addEventListener('click',()=>set(index+1));
  main?.addEventListener('click',()=>{if(imgs.length>1)set(index+1);});
}
function closeProductModal(){
  state.productSeq++;
  $('#product-modal').hidden=true;
}
async function openProduct(sap,plu){const seq=++state.productSeq,chain=state.chain;$('#product-modal').hidden=false;$('#product-detail').innerHTML='<div class="loading-product">Загружаем товарную карточку…</div>';try{const d=await api(`/api/product?sap=${encodeURIComponent(sap)}&plu=${encodeURIComponent(plu)}`);if(seq!==state.productSeq||chain!==state.chain)return;const p=d.product,hist=d.history||[],ext=d.details||null,q=d.quality||{};const image=safeUrl(p.image_file?`/photos/${String(p.image_file).split(/[\\/]/).pop()}`:p.image_url);const mark=chainMark(p.chain||state.chain);const galleryImages=d.images?.length?d.images:[{image_url:p.image_url,local_url:image}];const disc=p.discount_pct!==null&&p.discount_pct!==undefined?`<span class="hero-sale">−${Number(p.discount_pct).toLocaleString('ru-RU')}% скидка</span>`:'';const nutrition=nutritionEntries(ext?.nutrition||{});const attr=ext?.attributes||{};const catalogMeta=ext?.catalog_metadata||attr?._catalog_meta||{};const applicability=catalogMeta.field_applicability||{};const histPoints=hist.filter(x=>x.current_price!==null&&x.current_price!==undefined&&Number.isFinite(Number(x.current_price)));const detailsAvailable=!!(ext&&(ext.composition||ext.description||nutrition.length||Object.keys(attr).length||catalogMeta.product_class));const productUrl=safeUrl(p.product_url||ext?.product_url);const historyRows=hist.slice().reverse().slice(0,14).map(x=>`<div class="history-row-v11"><span>${date(x.captured_at)}</span><span title="${esc(x.category||'')}">${esc(categoryLabel(x.category))}</span><strong>${money(x.current_price)}</strong><em>${x.discount_pct!==null&&x.discount_pct!==undefined?`−${x.discount_pct}%`:''}</em></div>`).join('');const detailHist=(d.detail_history||[]).map(x=>`<div class="detail-snapshot-row"><span>${date(x.captured_at)}</span><small>Импорт ${date(x.imported_at)}</small></div>`).join('');
  $('#product-detail').innerHTML=`<div class="product-card-v11"><div class="product-hero-v12">${galleryMarkup(galleryImages,p.name,mark)}<div class="hero-content"><div class="hero-topline"><span class="sku-label">SAP ${esc(p.sap_code)} <b>·</b> PLU ${esc(p.plu)}</span><button class="hero-favorite ${p.is_favorite?'active':''}" data-modal-favorite data-sap="${esc(p.sap_code)}" data-plu="${esc(p.plu)}" data-state="${p.is_favorite?'1':'0'}">${p.is_favorite?'★ В избранном':'☆ В избранное'}</button></div><div class="hero-category" title="${esc(categoryTitle(p.categories))}">${esc(categoryLabel(p.categories)||'Категория не указана')}</div><h2 class="hero-title" id="modal-title">${esc(p.name||ext?.product_name||'Без названия')}</h2><div class="hero-price-panel"><div><span class="price-caption">ТЕКУЩАЯ ЦЕНА</span><div class="hero-price">${money(p.current_price)}</div>${p.regular_price&&Number(p.regular_price)>Number(p.current_price)?`<div class="hero-old-price">Обычная цена <s>${money(p.regular_price)}</s></div>`:''}</div><div class="hero-badges">${disc}${p.promo_label?`<span class="hero-promo">${esc(p.promo_label)}</span>`:''}</div></div><div class="hero-actions">${productUrl?`<a href="${esc(productUrl)}" target="_blank" rel="noopener" class="outline-button">Открыть на сайте ↗</a>`:''}<span class="detail-status ${detailsAvailable?'loaded':'missing'}">${detailsAvailable?'✓ Доп. сведения загружены':'＋ Доп. сведения не загружены'}${q.percent!==undefined?`<span class="detail-status loaded">Полнота применимых данных ${Number(q.percent)}%${q.completed!==undefined?' ('+q.completed+'/'+q.required+')':''}</span>`:''}${q.contradictions?`<span class="detail-status missing">⚠ ${esc(q.contradictions.kind)}: расхождение ${q.contradictions.difference_percent}%</span>`:''}</span>${q.classification_review_required?'<span class="detail-status missing">⚠ Категория товара не определена</span>':''}${catalogMeta.product_class?'<span class="detail-status loaded">'+esc(({food:'Пищевой',pet_food:'Корм для животных',non_food:'Непродовольственный',unknown:'Категория не определена'})[catalogMeta.product_class]||catalogMeta.product_class)+'</span>':''}${productUrl?`<button type="button" class="outline-button detail-refresh-button" data-detail-refresh>Обновить сведения ↻</button>`:''}</div><div class="hero-dates"><div><small>Первое появление</small><strong>${date(p.first_seen_at)}</strong></div><div><small>Последнее наблюдение</small><strong>${date(p.last_seen_at)}</strong></div><div><small>Первый импорт</small><strong>${date(p.first_imported_at)}</strong></div><div><small>Последний импорт</small><strong>${date(p.last_imported_at)}</strong></div></div></div></div>
    <div class="product-detail-grid"><section class="detail-panel-v11 composition-panel"><div class="detail-heading"><span class="detail-heading-icon">☷</span><div><small>ИНФОРМАЦИЯ О ТОВАРЕ</small><h3>Состав, материалы и описание</h3></div></div>${ext?.description?`<p class="product-description">${esc(ext.description)}</p>`:''}${ext?.composition?`<div class="composition-text"><strong>Пищевые ингредиенты</strong><br>${esc(ext.composition)}</div>`:''}${catalogMeta.materials_text?`<div class="composition-text"><strong>Материалы</strong><br>${esc(catalogMeta.materials_text)}</div>`:''}${!ext?.composition&&!catalogMeta.materials_text?'<div class="no-details compact-no-details">Состав или материалы не найдены на странице.</div>':''}</section><section class="detail-panel-v11 nutrition-panel"><div class="detail-heading"><span class="detail-heading-icon">◉</span><div><small>НА 100 Г / 100 МЛ</small><h3>Пищевая ценность</h3></div></div>${nutrition.length?`<div class="nutrition-grid">${nutrition.map(x=>`<div class="nutrition-item"><strong>${esc(x.value)}</strong><span>${esc(x.label)}</span></div>`).join('')}</div>`:(applicability.nutrition==='not_applicable'?'<div class="no-details compact-no-details">Не применимо к непродовольственному товару.</div>':(applicability.nutrition==='unknown'?'<div class="no-details compact-no-details">Применимость БЖУ не определена: требуется классификация товара.</div>':'<div class="no-details compact-no-details">Пищевая ценность пока не загружена.</div>'))}</section><section class="detail-panel-v11 attributes-panel"><div class="detail-heading"><span class="detail-heading-icon">▤</span><div><small>СВОЙСТВА И ПАРАМЕТРЫ</small><h3>Характеристики товара</h3></div></div>${renderAttributes(attr)}${ext?.details_text?`<details class="raw-details"><summary>Показать полный текст карточки</summary><pre>${esc(ext.details_text)}</pre></details>`:``}</section><section class="detail-panel-v11 dates-panel"><div class="detail-heading"><span class="detail-heading-icon">◷</span><div><small>КОНТРОЛЬ ИСТОРИИ</small><h3>Снимки дополнительных сведений</h3></div></div>${detailHist||'<div class="no-details compact-no-details">Подробные характеристики ещё не импортировались.</div>'}</section></div>
    <section class="detail-section-v11"><div class="section-title-row"><div><small>ДИНАМИКА ЦЕНЫ</small><h3>История стоимости</h3></div><span class="observation-count">${hist.length} наблюдений</span></div><div class="chart-wrap-v11">${drawHistoryChart(histPoints)}</div><div class="history-table-v11">${historyRows||'<div class="no-details">История цены пока пуста. Она начнёт заполняться после повторных выгрузок этого товара.</div>'}</div></section></div>`;
  bindGallery();const fav=$('[data-modal-favorite]');fav?.addEventListener('click',()=>toggleFavorite(sap,plu,fav.dataset.state!=='1',null));const refresh=$('[data-detail-refresh]');refresh?.addEventListener('click',async()=>{const tab=window.open('about:blank','_blank');if(!tab){toast('Разрешите всплывающие окна для одиночного обновления карточки');return;}tab.opener=null;try{const req=await post('/api/details/refresh/request',{chain:state.chain,sap_code:p.sap_code,plu:p.plu});const target=new URL(req.product_url);target.hash=new URLSearchParams({'catalog-desk-refresh':req.token}).toString();tab.location.replace(target.href);toast('Открыта карточка PLU '+p.plu+' для обновления сведений');}catch(err){tab.close();toast(err.message||'Не удалось открыть карточку');}});
 }catch(err){if(seq!==state.productSeq||chain!==state.chain)return;$('#product-detail').innerHTML=`<div class="empty-cell">${esc(err.message)}</div>`;}}
function drawHistoryChart(points){
  if(!points.length)return '<div class="no-details">Пока нет наблюдений цены. Первый снимок появится после импорта товара.</div>';
  const W=780,H=205,L=54,R=20,T=20,B=34;
  if(points.length===1)return `<div class="single-point history-single-point"><b>${money(points[0].current_price)}</b><span>${date(points[0].captured_at,false)} · один снимок</span><small>Недостаточно данных для графика: нужен второй снимок.</small></div>`;
  const vals=points.map(x=>Number(x.current_price)),min=Math.min(...vals),max=Math.max(...vals),span=max-min||1;
  const x=i=>L+i*(W-L-R)/(points.length-1),y=v=>T+(max-v)*(H-T-B)/span;
  const path=points.map((p,i)=>`${i?'L':'M'}${x(i)},${y(Number(p.current_price))}`).join(' ');
  return `<svg viewBox="0 0 ${W} ${H}" class="history-svg"><line x1="${L}" y1="${T}" x2="${W-R}" y2="${T}" stroke="#e9eee8"/><line x1="${L}" y1="${H-B}" x2="${W-R}" y2="${H-B}" stroke="#e9eee8"/><text x="${L-8}" y="${T+4}" text-anchor="end" fill="#8b998e" font-size="10">${max.toFixed(2)}</text><text x="${L-8}" y="${H-B+4}" text-anchor="end" fill="#8b998e" font-size="10">${min.toFixed(2)}</text><path d="${path}" fill="none" stroke="#4d8b52" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>${points.map((p,i)=>`<circle cx="${x(i)}" cy="${y(Number(p.current_price))}" r="4" fill="#fff" stroke="#4d8b52" stroke-width="2"><title>${date(p.captured_at)} · ${money(p.current_price)}</title></circle>`).join('')}<text x="${L}" y="${H-8}" fill="#8b998e" font-size="10">${date(points[0].captured_at,false)}</text><text x="${W-R}" y="${H-8}" text-anchor="end" fill="#8b998e" font-size="10">${date(points.at(-1).captured_at,false)}</text></svg>`;
}
$('#modal-close').addEventListener('click',closeProductModal);$('#product-modal').addEventListener('click',e=>{if(e.target===$('#product-modal'))closeProductModal();});document.addEventListener('keydown',e=>{if(e.key==='Escape')closeProductModal();});
document.addEventListener('click',e=>{const nav=e.target.closest('[data-view]');if(nav){e.preventDefault();setView(nav.dataset.view);return;}const goto=e.target.closest('[data-goto]');if(goto){e.preventDefault();setView(goto.dataset.goto);}});$('#refresh-button').addEventListener('click',()=>{const fn={dashboard:loadDashboard,products:loadProducts,search:loadSearch,analytics:loadAnalytics,changes:loadChanges,favorites:loadFavorites,collection:loadCollection,s24:loadS24}[state.view];fn?.();toast('Данные обновляются…');});$('#mobile-menu').addEventListener('click',()=>$('#sidebar').classList.toggle('open'));

async function loadSearch(){const q=$('#search-query')?.value||'',seq=++state.searchSeq;try{const d=await api('/api/search?q='+encodeURIComponent(q));if(seq!==state.searchSeq)return;$('#search-body').innerHTML=d.items.length?d.items.map(p=>`<tr><td><div class="product-title">${esc(p.name||'')}</div><div class="product-sub">PLU ${esc(p.plu)}</div></td><td>${esc(storeTitle(p.chain))}</td><td class="price-strong">${money(p.current_price)}</td><td>${esc(p.nutrition?.Белки||'—')}</td><td>${esc(p.nutrition?.Жиры||'—')}</td><td>${p.quality?.percent??'—'}%</td><td>${esc((p.composition||'').slice(0,110))}</td></tr>`).join(''):'<tr><td colspan="7" class="empty-cell">Ничего не найдено. Проверьте формулировку условия.</td></tr>';}catch(err){if(seq===state.searchSeq)$('#search-body').innerHTML=`<tr><td colspan="7" class="empty-cell">${esc(err.message)}</td></tr>`;}}
$('#search-run')?.addEventListener('click',loadSearch);
$('#search-query')?.addEventListener('keydown',e=>{if(e.key==='Enter')loadSearch();});

async function loadAutomation(){const seq=++state.automationSeq,chain=state.chain;const stale=()=>seq!==state.automationSeq||chain!==state.chain;try{const [schedule,errors]=await Promise.all([api('/api/schedule'),api('/api/errors')]);if(stale())return;const runs=schedule.runs||[];$('#schedule-info').textContent=(runs.length?`Последний план: ${runs[0].chain} · ${runs[0].run_date} · ${runs[0].status}`:`Сети: ${(schedule.chains||[]).map(storeTitle).join(', ')}`)+(schedule.note?` · ${schedule.note}`:'');const open=errors.filter(e=>!e.resolved);$('#errors-body').innerHTML=open.length?open.slice(0,20).map(e=>`<div class="compare-row"><strong>${esc(e.source)}</strong><span>${esc(e.chain)}</span><small>${esc(e.message)}</small><button class="outline-button small" data-error-retry="${e.id}">Готово</button></div>`).join(''):'<div class="empty-inline">Ошибок не зафиксировано.</div>';}catch(err){if(stale())return;toast(err.message);}}
$('#run-schedule')?.addEventListener('click',async()=>{try{const r=await post('/api/schedule',{});toast(`Запланировано: ${r.chain} · ${r.run_date}`);await loadAutomation();}catch(err){toast(err.message);}});
$('#run-backup')?.addEventListener('click',async()=>{try{const r=await post('/api/backup',{});toast(`Бэкап: ${r.file}`);}catch(err){toast(err.message);}});
$('#refresh-errors')?.addEventListener('click',loadAutomation);
document.addEventListener('click',async e=>{const b=e.target.closest('[data-error-retry]');if(b){try{await post('/api/errors/retry',{id:Number(b.dataset.errorRetry)});await loadAutomation();}catch(err){toast(err.message);}}});

async function runCompare(){const plu=($('#compare-plu')?.value||'').trim();if(!plu){toast('Введите PLU');return;}try{const d=await api('/api/compare?plu='+encodeURIComponent(plu));const rows=d.items||[];$('#compare-result').innerHTML=rows.length?rows.map(r=>`<div class="compare-row"><strong>${esc(storeTitle(r.chain))}</strong><span>SAP ${esc(r.sap_code)}</span><span class="compare-price">${money(r.current_price)}</span><span>${r.discount_pct!==null&&r.discount_pct!==undefined?`−${Number(r.discount_pct)}%`:'—'}</span></div>`).join(''):`<div class="empty-inline">PLU ${esc(plu)} не найден ни в одной сети.</div>`;}catch(err){toast(err.message);}}
$('#compare-run')?.addEventListener('click',runCompare);
$('#compare-plu')?.addEventListener('keydown',e=>{if(e.key==='Enter')runCompare();});


function s24Value(value){
  if(value===null||value===undefined)return '—';
  if(typeof value==='object')return JSON.stringify(value);
  return String(value);
}
function s24Status(value){
  const labels={resolved:'Resolved',pending:'Pending',invalid:'Invalid',committed:'Committed',failed:'Failed',staged:'Staged',unverified:'Unverified',verified_image:'Verified image',verified_not_image:'Not an image',collision:'Collision'};
  const cls=['resolved','committed','verified_image'].includes(value)?'done':(['pending','unverified','collision','staged'].includes(value)?'pending':'');
  return '<span class="status-chip '+cls+'">'+esc(labels[value]||value||'—')+'</span>';
}
function s24PriceSummary(fields){
  return fields?.length?fields.map(f=>'<div><b>'+esc(f.field_name)+'</b>: '+esc(s24Value(f.raw_value))+'</div>').join(''):'—';
}
function s24CategorySummary(items){
  return items?.length?items.map(c=>esc(c.label_text||s24Value(c.raw_label))).join(' / '):'—';
}
function s24AssetSummary(items){
  return items?.length?items.map(a=>esc(a.url_classification)+' · '+esc(a.verification_status)).join('<br>'):'—';
}
async function loadS24(){
  const tbody=$('#s24-observations-body');
  if(tbody)tbody.innerHTML='<tr><td colspan="9" class="empty-cell">Загружаем S24…</td></tr>';
  try{
    const params=new URLSearchParams({
      retailer:$('#s24-retailer-filter')?.value||'all',
      identity_status:$('#s24-identity-filter')?.value||'all',
      candidate_status:$('#s24-candidate-filter')?.value||'all',
      q:$('#s24-query')?.value||'',
      page:String(state.s24Page),
      page_size:String(state.s24PageSize)
    });
    const result=await Promise.all([
      api('/api/s24/summary'),
      api('/api/s24/products?'+params.toString()),
      api('/api/s24/imports?limit=50')
    ]);
    const summary=result[0], listing=result[1], imports=result[2];
    if(!summary.available){
      $('#s24-stat-grid').innerHTML='<div class="info-strip"><span>ⓘ</span><div>'+esc(summary.reason||'Схема S24 недоступна.')+'</div></div>';
      $('#s24-retailers-body').innerHTML='<tr><td colspan="10" class="empty-cell">'+esc(summary.reason||'S24 не установлен')+'</td></tr>';
      $('#s24-observations-body').innerHTML='<tr><td colspan="9" class="empty-cell">Нет доступной схемы S24.</td></tr>';
      $('#s24-imports-body').innerHTML='<tr><td colspan="7" class="empty-cell">Нет импортов S24.</td></tr>';
      $('#s24-observations-total').textContent='0 наблюдений';
      return;
    }
    const t=summary.totals||{};
    const cards=[
      [num(t.confirmed_products),'ПОДТВЕРЖДЁННЫЕ ТОВАРЫ','Уникальные ID внутри сети'],
      [num(t.observations),'НАБЛЮДЕНИЯ','Исходные записи'],
      [num(t.pending_observations),'PENDING ID','Не объединены с товарами'],
      [num(t.identity_candidates),'КАНДИДАТЫ ID','Не подтверждены'],
      [num(t.price_observations),'ЦЕНОВЫЕ ПОЛЯ','Исходные поля без семантики'],
      [num(t.verified_assets)+' / '+num(t.asset_observations),'ПРОВЕРЕНО / ASSETS','Ссылки не считаются фото']
    ];
    $('#s24-stat-grid').innerHTML=cards.map((c,i)=>'<div class="stat-card '+(i===0?'stat-primary':'')+'"><div class="stat-label">'+c[1]+'</div><div class="stat-value">'+c[0]+'</div><div class="stat-foot">'+c[2]+'</div></div>').join('');
    const retailers=summary.retailers||[];
    populateS24RetailerFilters(retailers);
    $('#s24-retailers-body').innerHTML=retailers.map(x=>{
      const contextLabel=(x.store_contexts||[]).map(s24StoreContextShort).join(' / ');
      return '<tr><td><strong>'+esc(x.title)+'</strong>'+(contextLabel?'<div class="product-sub">'+esc(contextLabel)+'</div>':'')+'</td><td><code>'+esc(x.retailer_key)+'</code></td><td>'+num(x.committed_imports)+' / '+num(x.import_count)+'</td><td>'+num(x.confirmed_products)+'</td><td>'+num(x.observations)+'</td><td>'+num(x.resolved_observations)+'</td><td>'+num(x.pending_observations)+'</td><td>'+num(x.price_observations)+'</td><td>'+num(x.verified_assets)+' / '+num(x.asset_observations)+'</td><td>'+num(x.identity_candidates)+'</td></tr>';
    }).join('');
    const importItems=imports.items||[];
    $('#s24-import-count').textContent=importItems.length+' записей';
    $('#s24-imports-body').innerHTML=importItems.length?importItems.map(x=>{
      const retailer=retailers.find(r=>r.retailer_key===x.retailer_key);
      const contextLabel=s24StoreContextShort(x.store_context);
      return '<tr><td>'+esc(retailer?.title||x.retailer_key)+'</td><td>'+esc(x.source_file_name)+(contextLabel?'<div class="product-sub">'+esc(contextLabel)+'</div>':'')+'</td><td><code>'+esc(String(x.source_sha256||'').slice(0,16))+'…</code></td><td>'+num(x.source_record_count)+'</td><td>'+num(x.committed_record_count)+'</td><td>'+s24Status(x.import_status)+'</td><td>'+date(x.imported_at_utc)+'</td></tr>';
    }).join(''):'<tr><td colspan="7" class="empty-cell">Импортов пока нет.</td></tr>';
    renderS24Observations(listing);
    await loadS24CatalogFacets();
    await loadS24Catalog();
  }catch(err){
    if(tbody)tbody.innerHTML='<tr><td colspan="9" class="empty-cell">'+esc(err.message||'Ошибка загрузки S24')+'</td></tr>';
    toast(err.message||'Ошибка загрузки S24');
  }
}
function renderS24Observations(data){
  const items=data.items||[];
  state.s24Total=Number(data.total||0);
  $('#s24-observations-total').textContent=num(state.s24Total)+' наблюдений';
  $('#s24-page-info').textContent='Страница '+(data.page||1)+' из '+Math.max(1,data.pages||1);
  $('#s24-prev-page').disabled=(data.page||1)<=1;
  $('#s24-next-page').disabled=(data.page||1)>=(data.pages||1);
  $('#s24-observations-body').innerHTML=items.length?items.map(x=>{
    return '<tr><td><code>#'+num(x.observation_id)+'</code><div class="product-sub">'+esc(x.source_file_name||'')+'</div></td>'+
      '<td>'+esc(x.retailer_key)+'</td>'+
      '<td><strong>'+esc(x.product_name||'Без названия')+'</strong><div class="product-sub">'+esc(x.brand||'')+'</div></td>'+
      '<td><code>'+esc(x.source_external_product_id||'—')+'</code></td>'+
      '<td>'+s24Status(x.identity_status)+'</td>'+
      '<td class="s24-raw-cell">'+s24PriceSummary(x.price_fields)+'</td>'+
      '<td>'+s24CategorySummary(x.categories)+'</td>'+
      '<td>'+s24AssetSummary(x.assets)+'</td>'+
      '<td><button class="outline-button small" data-s24-open="'+Number(x.observation_id)+'">Открыть</button></td></tr>';
  }).join(''):'<tr><td colspan="9" class="empty-cell">По заданным фильтрам наблюдений нет.</td></tr>';
}
async function openS24Observation(id){
  const panel=$('#s24-observation-detail');
  $('#s24-detail-title').textContent='Наблюдение #'+id;
  $('#s24-detail-content').innerHTML='<div class="empty-inline">Загружаем исходную запись…</div>';
  panel.hidden=false;
  try{
    const d=await api('/api/s24/observations/'+encodeURIComponent(id));
    const rawUrl=safeUrl(d.product_url), imageUrl=safeUrl(d.image_url);
    const priceRows=(d.price_fields||[]).map(p=>'<tr><td>'+esc(p.field_name)+'</td><td>'+esc(s24Value(p.raw_value))+'</td><td>'+esc(p.value_state)+'</td><td>'+esc(p.semantic_role)+'</td><td>'+esc(p.currency_status)+'</td></tr>').join('');
    const categoryRows=(d.categories||[]).map(c=>'<tr><td>'+esc(c.source_field)+'</td><td>'+num(c.path_position)+'</td><td>'+esc(c.label_text||s24Value(c.raw_label))+'</td></tr>').join('');
    const assetRows=(d.assets||[]).map(a=>{
      const url=safeUrl(a.asset_url);
      return '<tr><td>'+esc(a.source_field)+'</td><td>'+esc(a.url_classification)+'</td><td>'+esc(a.verification_status)+'</td><td>'+(url?'<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">Открыть URL</a>':'—')+'</td></tr>';
    }).join('');
    const candidateRows=(d.identity_candidates||[]).map(c=>'<tr><td>'+esc(c.candidate_value)+'</td><td>'+esc(c.candidate_source)+'</td><td>'+s24Status(c.candidate_status)+'</td></tr>').join('');
    const links=(rawUrl?'<a href="'+esc(rawUrl)+'" target="_blank" rel="noopener noreferrer">Страница товара ↗</a>':'<span>Ссылка на товар отсутствует</span>')+
      (imageUrl?'<a href="'+esc(imageUrl)+'" target="_blank" rel="noopener noreferrer">URL изображения ↗</a>':'<span>URL изображения отсутствует</span>');
    $('#s24-detail-content').innerHTML=
      '<div class="s24-detail-grid">'+
      '<div><small>СЕТЬ</small><strong>'+esc(d.retailer_key)+'</strong></div>'+
      '<div><small>ИДЕНТИЧНОСТЬ</small>'+s24Status(d.identity_status)+'</div>'+
      '<div><small>ВНЕШНИЙ ID</small><code>'+esc(d.source_external_product_id||'—')+'</code></div>'+
      '<div><small>CATALOG PRODUCT ID</small><code>'+esc(d.catalog_product_id??'—')+'</code></div>'+
      '<div><small>ИМПОРТ</small><span>'+esc(d.source_file_name||'—')+'</span></div>'+
      '<div><small>НАБЛЮДЕНИЕ</small><span>'+date(d.scraped_at_raw||d.created_at_utc)+'</span></div></div>'+
      '<div class="s24-link-row">'+links+'</div>'+renderS24StoreContext(d.store_context)+
      '<h3>Исходные ценовые поля</h3><div class="table-scroll"><table class="data-table"><thead><tr><th>FIELD</th><th>RAW VALUE</th><th>STATE</th><th>SEMANTIC ROLE</th><th>CURRENCY</th></tr></thead><tbody>'+(priceRows||'<tr><td colspan="5">Нет ценовых полей</td></tr>')+'</tbody></table></div>'+
      '<h3>Категории</h3><div class="table-scroll"><table class="data-table"><thead><tr><th>FIELD</th><th>POSITION</th><th>RAW LABEL</th></tr></thead><tbody>'+(categoryRows||'<tr><td colspan="3">Нет категорийных наблюдений</td></tr>')+'</tbody></table></div>'+
      '<h3>Активы</h3><div class="table-scroll"><table class="data-table"><thead><tr><th>FIELD</th><th>CLASSIFICATION</th><th>VERIFICATION</th><th>URL</th></tr></thead><tbody>'+(assetRows||'<tr><td colspan="4">Нет asset observations</td></tr>')+'</tbody></table></div>'+
      '<h3>Кандидаты идентичности</h3><div class="table-scroll"><table class="data-table"><thead><tr><th>CANDIDATE</th><th>SOURCE RULE</th><th>STATUS</th></tr></thead><tbody>'+(candidateRows||'<tr><td colspan="3">Кандидатов нет</td></tr>')+'</tbody></table></div>'+
      '<h3>Raw JSON source record</h3><pre class="s24-raw-json">'+esc(JSON.stringify(d.raw_record,null,2)||'null')+'</pre>';
    panel.scrollIntoView({behavior:'smooth',block:'start'});
  }catch(err){$('#s24-detail-content').innerHTML='<div class="empty-inline">'+esc(err.message)+'</div>';}
}
$('#s24-refresh')?.addEventListener('click',()=>{state.s24Page=1;state.s24CatalogPage=1;loadS24();});
$('#s24-search-button')?.addEventListener('click',()=>{state.s24Page=1;loadS24();});
$('#s24-query')?.addEventListener('keydown',e=>{if(e.key==='Enter'){state.s24Page=1;loadS24();}});
$('#s24-retailer-filter')?.addEventListener('change',()=>{state.s24Page=1;loadS24();});
$('#s24-identity-filter')?.addEventListener('change',()=>{state.s24Page=1;loadS24();});
$('#s24-candidate-filter')?.addEventListener('change',()=>{state.s24Page=1;loadS24();});
$('#s24-prev-page')?.addEventListener('click',()=>{if(state.s24Page>1){state.s24Page--;loadS24();}});
$('#s24-next-page')?.addEventListener('click',()=>{state.s24Page++;loadS24();});
$('#s24-detail-close')?.addEventListener('click',()=>{$('#s24-observation-detail').hidden=true;});
const s24RetailerTitles={auchan:'Ашан',globus:'Глобус',dixy:'Дикси',chizhik:'Чижик',perekrestok:'Перекрёсток','5ka':'Пятёрочка',magnit:'Магнит'};
function populateS24RetailerFilters(retailers){
 const options='<option value="all">Все сети</option>'+(retailers||[]).map(r=>{
  s24RetailerTitles[r.retailer_key]=r.title||r.retailer_key;
  return '<option value="'+esc(r.retailer_key)+'">'+esc(r.title||r.retailer_key)+'</option>';
 }).join('');
 ['#s24-catalog-retailer','#s24-retailer-filter'].forEach(selector=>{
  const select=$(selector);if(!select)return;
  const current=select.value||'all';select.innerHTML=options;
  select.value=(retailers||[]).some(r=>r.retailer_key===current)?current:'all';
 });
}
async function loadS24CatalogFacets(){
 const retailer=$('#s24-catalog-retailer')?.value||'all';
 try{
  const data=await api('/api/s24/catalog/facets?'+new URLSearchParams({retailer,limit:'250'}).toString());
  if(!data.available)throw new Error(data.reason||'Фильтры S24 недоступны');
  const category=$('#s24-catalog-category'),brand=$('#s24-catalog-brand');
  const currentCategory=category.value,currentBrand=brand.value;
  category.innerHTML='<option value="">Все категории</option>'+(data.categories||[]).map(x=>'<option value="'+esc(x.value)+'">'+esc(x.value)+' · '+num(x.product_count)+'</option>').join('');
  brand.innerHTML='<option value="">Все бренды</option>'+(data.brands||[]).map(x=>'<option value="'+esc(x.value)+'">'+esc(x.value)+' · '+num(x.product_count)+'</option>').join('');
  category.value=[...category.options].some(x=>x.value===currentCategory)?currentCategory:'';
  brand.value=[...brand.options].some(x=>x.value===currentBrand)?currentBrand:'';
  const hint=$('#s24-facets-hint');
  if(hint)hint.textContent=(data.categories_truncated||data.brands_truncated)?'Показаны наиболее частые варианты; поиск доступен по всем значениям.':'Фильтры построены по каталогу выбранных сетей.';
 }catch(err){
  $('#s24-catalog-category').innerHTML='<option value="">Все категории</option>';
  $('#s24-catalog-brand').innerHTML='<option value="">Все бренды</option>';
  const hint=$('#s24-facets-hint');if(hint)hint.textContent=err.message;
 }
}

function s24PriceFields(fields){return fields?.length?'<div class="s24-price-field-list">'+fields.map(f=>'<span><b>'+esc(f.field_name)+'</b><i>'+esc(s24Value(f.raw_value))+'</i></span>').join('')+'</div>':'<span class="muted-chip">Нет ценовых полей</span>';}
function updateS24Selection(){
 const count=state.s24Selected.length;
 $('#s24-selected-count').textContent=count?'Выбрано: '+count+' · вручную, без автообъединения':'Выберите 2–6 товаров для сравнения';
 $('#s24-compare-run').disabled=count<2||count>6;
 $$('[data-s24-select]').forEach(box=>box.checked=state.s24Selected.includes(Number(box.value)));
}
async function loadS24Catalog(){
 const body=$('#s24-catalog-body');if(!body)return;
 body.innerHTML='<tr><td colspan="8" class="empty-cell">Загружаем каталог…</td></tr>';
 const params=new URLSearchParams({retailer:$('#s24-catalog-retailer')?.value||'all',q:$('#s24-catalog-query')?.value||'',category:$('#s24-catalog-category')?.value||'',brand:$('#s24-catalog-brand')?.value||'',sort:$('#s24-catalog-sort')?.value||'recent',page:String(state.s24CatalogPage),page_size:String(state.s24CatalogPageSize)});
 try{
  const data=await api('/api/s24/catalog?'+params.toString());
  state.s24CatalogTotal=Number(data.total||0);
  $('#s24-catalog-count').textContent=num(state.s24CatalogTotal)+' подтверждённых товаров';
  $('#s24-catalog-page-info').textContent='Страница '+(data.page||1)+' из '+Math.max(1,data.pages||1);
  $('#s24-catalog-prev').disabled=(data.page||1)<=1;$('#s24-catalog-next').disabled=(data.page||1)>=(data.pages||1);
  body.innerHTML=(data.items||[]).length?data.items.map(p=>{
   const id=Number(p.catalog_product_id),title=p.product_name||'Без названия',retailer=s24RetailerTitles[p.retailer_key]||p.retailer_key;
   return '<tr><td><input class="s24-product-select" type="checkbox" data-s24-select value="'+id+'" '+(state.s24Selected.includes(id)?'checked':'')+' aria-label="Выбрать '+esc(title)+'"></td>'+
    '<td><strong>'+esc(retailer)+'</strong><div class="product-sub">'+esc(p.retailer_key)+'</div></td>'+
    '<td><button class="s24-product-name" data-s24-product="'+id+'">'+esc(title)+'</button><div class="product-sub">'+esc(p.brand||'Без бренда')+'</div></td>'+
    '<td><code>'+esc(p.external_product_id)+'</code><div class="product-sub">'+esc(p.category_slug||'Без категории')+'</div></td>'+
    '<td class="s24-catalog-price">'+s24PriceFields(p.price_fields)+'</td><td>'+num(p.observations_count)+'</td><td>'+date(p.scraped_at_raw||p.created_at_utc)+'</td>'+
    '<td><button class="outline-button small" data-s24-product="'+id+'">Карточка</button></td></tr>';
  }).join(''):'<tr><td colspan="8" class="empty-cell">Подтверждённых товаров по этим условиям нет.</td></tr>';
  updateS24Selection();
 }catch(err){body.innerHTML='<tr><td colspan="8" class="empty-cell">'+esc(err.message||'Ошибка каталога S24')+'</td></tr>';}
}
function s24DisplayValue(value){
 if(value===null)return 'null';
 if(value===undefined)return '—';
 if(typeof value==='string')return value===''?'""':value;
 if(typeof value==='object')return JSON.stringify(value);
 return String(value);
}
function s24MetaTable(rows){
 return '<div class="s24-meta-table"><table class="data-table"><tbody>'+rows.map(row=>'<tr><th>'+esc(row[0])+'</th><td>'+esc(s24DisplayValue(row[1]))+'</td></tr>').join('')+'</tbody></table></div>';
}
function renderS24PriceDetails(fields){
 if(!fields?.length)return '<div class="empty-inline">В этом наблюдении нет ценовых полей.</div>';
 return '<div class="table-scroll"><table class="data-table s24-detail-data-table"><thead><tr><th>ИСХОДНОЕ ПОЛЕ</th><th>ИСХОДНОЕ ЗНАЧЕНИЕ</th><th>СОСТОЯНИЕ</th><th>РАЗБОР</th><th>КАЧЕСТВО</th><th>РОЛЬ</th><th>ВАЛЮТА</th></tr></thead><tbody>'+
  fields.map(f=>'<tr><td><code>'+esc(f.field_name)+'</code></td><td>'+esc(s24DisplayValue(f.raw_value))+'</td><td>'+esc(s24DisplayValue(f.value_state))+'</td><td>'+esc(s24DisplayValue(f.parse_status))+(f.parsed_decimal_text!==null&&f.parsed_decimal_text!==undefined?'<div class="product-sub">'+esc(f.parsed_decimal_text)+'</div>':'')+'</td><td>'+esc(s24DisplayValue(f.value_quality))+'</td><td>'+esc(s24DisplayValue(f.semantic_role))+'</td><td>'+esc(s24DisplayValue(f.currency_code))+'<div class="product-sub">'+esc(s24DisplayValue(f.currency_status))+'</div></td></tr>').join('')+
  '</tbody></table></div>';
}
function renderS24CategoryDetails(categories){
 if(!categories?.length)return '<div class="empty-inline">В этом наблюдении нет отдельных записей категорий.</div>';
 return '<div class="table-scroll"><table class="data-table s24-detail-data-table"><thead><tr><th>ПОЛЕ ИСТОЧНИКА</th><th>ПОЗИЦИЯ</th><th>МЕТКА</th><th>ИСХОДНАЯ МЕТКА JSON</th></tr></thead><tbody>'+
  categories.map(c=>'<tr><td><code>'+esc(c.source_field)+'</code></td><td>'+num(c.path_position)+'</td><td>'+esc(s24DisplayValue(c.label_text))+'</td><td><code>'+esc(s24DisplayValue(c.raw_label))+'</code></td></tr>').join('')+
  '</tbody></table></div>';
}
function renderS24AssetDetails(assets){
 if(!assets?.length)return '<div class="empty-inline">В этом наблюдении нет записей об активах.</div>';
 return '<div class="table-scroll"><table class="data-table s24-detail-data-table"><thead><tr><th>ПОЛЕ ИСТОЧНИКА</th><th>URL</th><th>КЛАССИФИКАЦИЯ</th><th>МЕТОД</th><th>ПРОВЕРКА</th></tr></thead><tbody>'+
  assets.map(a=>{
   const href=a.asset_url?safeUrl(a.asset_url):'';
   const url=href?'<a href="'+esc(href)+'" target="_blank" rel="noopener noreferrer">'+esc(a.asset_url)+'</a>':esc(s24DisplayValue(a.asset_url));
   return '<tr><td><code>'+esc(a.source_field)+'</code></td><td class="s24-url-cell">'+url+'</td><td>'+esc(a.url_classification)+'</td><td>'+esc(a.classification_method)+'</td><td>'+esc(a.verification_status)+'</td></tr>';
  }).join('')+
  '</tbody></table></div><p class="s24-detail-note">Ссылки не загружаются интерфейсом. Статус unverified не означает, что URL ведёт на изображение.</p>';
}
function renderS24CandidateDetails(candidates){
 if(!candidates?.length)return '<div class="empty-inline">Для этого наблюдения кандидаты идентификации не зарегистрированы.</div>';
 return '<div class="table-scroll"><table class="data-table s24-detail-data-table"><thead><tr><th>ЗНАЧЕНИЕ КАНДИДАТА</th><th>ИСТОЧНИК</th><th>СТАТУС</th><th>ДОБАВЛЕН</th></tr></thead><tbody>'+
  candidates.map(c=>'<tr><td><code>'+esc(c.candidate_value)+'</code></td><td>'+esc(c.candidate_source)+'</td><td>'+esc(c.candidate_status)+'</td><td>'+date(c.created_at_utc)+'</td></tr>').join('')+
  '</tbody></table></div>';
}
function renderS24RawPayload(raw){
 if(raw===null||raw===undefined)return '<div class="empty-inline">Исходная JSON-запись отсутствует.</div>';
 let pretty;
 try{pretty=JSON.stringify(raw,null,2);}catch(_){pretty=s24DisplayValue(raw);}
 const fields=raw&&typeof raw==='object'&&!Array.isArray(raw)?Object.entries(raw):[];
 const table=fields.length?'<div class="table-scroll"><table class="data-table s24-detail-data-table"><thead><tr><th>КЛЮЧ ИСХОДНОГО JSON</th><th>ТИП</th><th>ЗНАЧЕНИЕ</th></tr></thead><tbody>'+
  fields.map(([key,value])=>'<tr><td><code>'+esc(key)+'</code></td><td>'+esc(value===null?'null':Array.isArray(value)?'array':typeof value)+'</td><td class="s24-raw-value">'+esc(s24DisplayValue(value))+'</td></tr>').join('')+
  '</tbody></table></div>':'';
 return table+'<details class="s24-json-details"><summary>Показать полный исходный JSON</summary><pre>'+esc(pretty)+'</pre></details>';
}
function s24StoreContextShort(context){
 if(!context)return '';
 return [context.store_name,context.address,'ТТ '+(context.source_store_code||'')].filter(Boolean).join(' · ');
}
function renderS24StoreContext(context){
 if(!context)return '';
 const rows=[
  ['Код торговой точки в источнике',context.source_store_code],
  ['Исходное поле',context.source_field],
  ['Тип значения в источнике',context.source_store_code_type],
  ['Наименование ТТ (справочник)',context.store_name],
  ['Адрес (справочник)',context.address],
  ['Код РЦ (справочник)',context.regional_center_code],
  ['SHA-256 подтверждённого snapshot',context.source_sha256],
  ['Записей в snapshot',context.source_record_count],
  ['Справочные сведения проверены',context.reference_checked_on]
 ];
 const references=(context.reference_sources||[]).map(source=>{
  const url=safeUrl(source.url);
  return url?'<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+esc(source.label)+' ↗</a>':'';
 }).filter(Boolean).join('');
 return '<section class="s24-store-context"><h4>Контекст торговой точки</h4>'+
  '<p class="s24-detail-note">'+esc(context.scope_note||'')+'</p>'+
  s24MetaTable(rows)+(references?'<div class="s24-link-row">'+references+'</div>':'')+'</section>';
}
function renderS24ObservationDetail(o,index){
 const observationDate=o.scraped_at_raw||o.scraped_at_utc||o.created_at_utc;
 const sourceRows=[
  ['ID наблюдения',o.observation_id],
  ['Статус идентичности',o.identity_status],
  ['Сеть в исходной записи',o.source_retailer_label],
  ['Исходное поле внешнего ID',o.source_external_id_field],
  ['Тип внешнего ID в источнике',o.source_external_id_type],
  ['Внешний ID из источника',o.source_external_product_id],
  ['Исходное значение внешнего ID (JSON)',o.source_external_id_raw_json],
  ['Дата снимка как в источнике',o.scraped_at_raw],
  ['Дата снимка UTC',o.scraped_at_utc],
  ['Статус даты снимка',o.scraped_at_status],
  ['Создано в хранилище UTC',o.created_at_utc]
 ];
 const importRows=[
  ['ID импорта',o.import_id],
  ['Файл источника',o.source_file_name],
  ['Статус импорта',o.import_status],
  ['Время импорта UTC',o.imported_at_utc],
  ['SHA-256 источника',o.source_sha256],
  ['Строк в исходном файле',o.source_record_count],
  ['Индекс записи (с нуля)',o.source_record_index]
 ];
 return '<details class="s24-observation-card" '+(index===0?'open':'')+'><summary><span class="s24-observation-summary-main"><strong>Наблюдение #'+num(o.observation_id)+'</strong><span>'+esc(date(observationDate))+'</span></span><span class="s24-observation-summary-meta"><span>'+esc(o.source_file_name||'Источник не указан')+'</span><span>'+num(o.price_fields?.length||0)+' ценовых полей</span><span>'+num(o.categories?.length||0)+' категорий</span><span>'+num(o.assets?.length||0)+' активов</span></span></summary>'+
  '<div class="s24-observation-content">'+
   renderS24StoreContext(o.store_context)+
   '<section><h4>Идентичность и исходные временные отметки</h4>'+s24MetaTable(sourceRows)+'</section>'+
   '<section><h4>Происхождение импорта</h4>'+s24MetaTable(importRows)+'</section>'+
   '<section><h4>Ценовые поля источника ('+num(o.price_fields?.length||0)+')</h4>'+renderS24PriceDetails(o.price_fields)+'</section>'+
   '<section><h4>Категорийные наблюдения ('+num(o.categories?.length||0)+')</h4>'+renderS24CategoryDetails(o.categories)+'</section>'+
   '<section><h4>Активы и ссылки ('+num(o.assets?.length||0)+')</h4>'+renderS24AssetDetails(o.assets)+'</section>'+
   '<section><h4>Кандидаты идентичности ('+num(o.identity_candidates?.length||0)+')</h4>'+renderS24CandidateDetails(o.identity_candidates)+'</section>'+
   '<section><h4>Исходные поля записи</h4>'+renderS24RawPayload(o.raw_record)+'</section>'+
  '</div></details>';
}
function renderS24DixyDetailObservation(o,index){
 const raw=o.raw_record||{};
 const sourceUrl=o.source_product_url?safeUrl(o.source_product_url):'';
 const provenance=[
  ['ID detail-наблюдения',o.detail_observation_id],
  ['Статус записи',o.detail_record_state==='enriched'?'Есть дополнительные поля':'Только ID / URL / дата'],
  ['Внешний ID источника',o.source_external_product_id],
  ['Тип внешнего ID',o.source_external_id_type],
  ['Исходное значение ID (JSON)',o.source_external_id_raw_json],
  ['Дата снимка как в источнике',o.scraped_at_raw],
  ['Дата снимка UTC',o.scraped_at_utc],
  ['Статус даты снимка',o.scraped_at_status],
  ['Создано в хранилище UTC',o.created_at_utc],
  ['Файл источника',o.source_file_name],
  ['SHA-256 источника',o.source_sha256],
  ['Строк в исходном файле',o.source_record_count],
  ['Индекс записи (с нуля)',o.source_record_index],
  ['Статус импорта',o.import_status],
  ['Время импорта UTC',o.imported_at_utc],
  ['Всего строк импорта',o.committed_record_count],
  ['Строк с detail-полями в импорте',o.enriched_record_count],
  ['Строк только с ID/URL/датой',o.identity_only_record_count]
 ];
 const fields=[
  ['Название из detail-источника','name'],
  ['Описание из detail-источника','description'],
  ['Бренд','brand'],
  ['SKU','sku'],
  ['Цена (исходное поле)','price'],
  ['Валюта, объявленная источником','price_currency'],
  ['Breadcrumbs (исходный массив)','breadcrumbs'],
  ['Рейтинг (исходное значение)','rating'],
  ['Количество отзывов','reviews_count'],
  ['Количество магазинов','stores_count']
 ].filter(([,key])=>Object.prototype.hasOwnProperty.call(raw,key));
 const sourceLink=sourceUrl?'<div class="s24-link-row"><a href="'+esc(sourceUrl)+'" target="_blank" rel="noopener noreferrer">Страница Dixy из detail-источника ↗</a></div>':'';
 const detailFields=fields.length
  ?s24MetaTable(fields.map(([label,key])=>[label,raw[key]]))
  :'<div class="empty-inline">Дополнительные поля в этой исходной записи отсутствуют.</div>';
 const stateNote=o.detail_record_state==='enriched'
  ?'<p class="s24-detail-note">Отдельный снимок detail-источника. Значения показаны как получены; каталог и его основное название не перезаписываются.</p>'
  :'<p class="s24-detail-note">В этой записи присутствуют только идентификатор, URL и временная отметка. Это не считается обогащённой карточкой.</p>';
 return '<details class="s24-detail-observation-card" '+(index===0?'open':'')+'><summary><span class="s24-observation-summary-main"><strong>Detail-наблюдение #'+num(o.detail_observation_id)+'</strong><span>'+esc(date(o.scraped_at_raw||o.scraped_at_utc||o.created_at_utc))+'</span></span><span class="s24-observation-summary-meta"><span>'+esc(o.detail_record_state==='enriched'?'Дополнительные поля':'Только ID / URL / дата')+'</span><span>'+esc(o.source_file_name||'Источник не указан')+'</span></span></summary>'+
  '<div class="s24-observation-content">'+stateNote+
   '<section><h4>Происхождение detail-снимка</h4>'+s24MetaTable(provenance)+'</section>'+
   (fields.length?'<section><h4>Исходные detail-поля</h4>'+detailFields+'</section>':'')+
   sourceLink+
   '<section><h4>Полный исходный JSON</h4>'+renderS24RawPayload(raw)+'</section>'+
  '</div></details>';
}
function renderS24ProductDetail(data){
 const p=data.product||{},rows=data.observations||[],latest=rows[0]||{};
 const retailer=s24RetailerTitles[p.retailer_key]||p.retailer_key||'—';
 const title=latest.product_name||'Товар без названия';
 const brand=latest.brand||'Не указано в источнике';
 const productUrl=latest.product_url?safeUrl(latest.product_url):'',imageUrl=latest.image_url?safeUrl(latest.image_url):'';
 $('#s24-catalog-detail-title').textContent=title+' · '+retailer;
 const overview=[
  ['Сеть',retailer],
  ['Подтверждённый ID',p.external_product_id],
  ['Тип ID при создании',p.first_external_id_type],
  ['Бренд в последнем наблюдении',brand],
  ['Единица измерения из источника',latest.uom],
  ['Category slug',latest.category_slug],
  ['Category ID',latest.category_id],
  ['Исходный тип external ID',latest.source_external_id_type],
  ['Поле external ID',latest.source_external_id_field],
  ['Всего подтверждённых наблюдений',data.observations_total],
  ['Первое появление UTC',p.first_seen_at_utc],
  ['Последнее появление UTC',p.last_seen_at_utc]
 ];
 const links='<div class="s24-link-row">'+
  (productUrl?'<a href="'+esc(productUrl)+'" target="_blank" rel="noopener noreferrer">Страница товара в источнике ↗</a>':'<span>Страница товара в источнике отсутствует</span>')+
  (imageUrl?'<a href="'+esc(imageUrl)+'" target="_blank" rel="noopener noreferrer">URL изображения (не проверен) ↗</a>':'<span>URL изображения отсутствует</span>')+
  '</div>';
 const observationHistory=rows.length?rows.map((o,index)=>renderS24ObservationDetail(o,index)).join(''):'<div class="empty-inline">Подтверждённые наблюдения не найдены.</div>';
 const detailRows=data.detail_observations||[];
 const dixyDetailSection=p.retailer_key==='dixy'&&data.detail_stream_available
  ?'<section class="s24-detail-enrichment"><div class="s24-history-section-head"><div><h3>Дополнительные сведения Dixy</h3><p class="panel-subtitle">Отдельный detail-поток; '+num(detailRows.length)+' последних записей из '+num(data.detail_observations_total||0)+'. Он не изменяет исходную историю каталога и идентичность товара.</p></div></div>'+
    (detailRows.length?detailRows.map((o,index)=>renderS24DixyDetailObservation(o,index)).join(''):'<div class="empty-inline">В хранилище пока нет detail-наблюдений для этого товара.</div>')+'</section>'
  :'';
 $('#s24-catalog-detail-content').innerHTML=
  '<section class="s24-product-overview"><h3>Сведения о товаре</h3><p class="s24-detail-note">Поля ниже отражают последний доступный снимок источника и сохранённую идентичность внутри выбранной сети. Пустые значения не восстанавливаются предположениями.</p>'+
  '<div class="s24-detail-grid">'+overview.map(row=>'<div><small>'+esc(row[0])+'</small><strong>'+esc(s24DisplayValue(row[1]))+'</strong></div>').join('')+'</div>'+links+'</section>'+
  dixyDetailSection+
  '<section class="s24-observation-history"><div class="s24-history-section-head"><div><h3>История исходных наблюдений</h3><p class="panel-subtitle">Показаны последние '+num(rows.length)+' из '+num(data.observations_total||0)+' подтверждённых наблюдений. Самое новое наблюдение раскрыто; остальные можно открыть отдельно.</p></div></div>'+
  (rows.length?observationHistory:'<div class="empty-inline">История отсутствует.</div>')+'</section>';
 $('#s24-catalog-product-detail').hidden=false;
 $('#s24-catalog-product-detail').scrollIntoView({behavior:'smooth',block:'start'});
}
async function openS24CatalogProduct(id){
 $('#s24-catalog-product-detail').hidden=false;$('#s24-catalog-detail-title').textContent='Загрузка карточки…';$('#s24-catalog-detail-content').innerHTML='<div class="empty-inline">Читаем подтверждённый ID и историю…</div>';
 try{const d=await api('/api/s24/catalog/'+encodeURIComponent(id));if(!d.available)throw new Error(d.reason||'Каталог S24 недоступен');renderS24ProductDetail(d);}
 catch(err){$('#s24-catalog-detail-content').innerHTML='<div class="empty-inline">'+esc(err.message)+'</div>';}
}
function renderS24Compare(data){
 const items=data.items||[];
 $('#s24-compare-content').innerHTML='<div class="info-strip s24-manual-note"><span>ⓘ</span><div>Сравнение сформировано из выбранных вручную записей. Система не подтверждает их эквивалентность между сетями.</div></div>'+
  '<div class="table-scroll"><table class="data-table s24-compare-table"><thead><tr><th>СЕТЬ</th><th>ТОВАР</th><th>ВНЕШНИЙ ID</th><th>НАБЛЮДЕНИЙ</th><th>ИСХОДНЫЕ ЦЕНОВЫЕ ПОЛЯ</th><th>ИСТОЧНИК</th></tr></thead><tbody>'+
  items.map(p=>'<tr><td><strong>'+esc(s24RetailerTitles[p.retailer_key]||p.retailer_key)+'</strong></td><td>'+esc(p.product_name||'Без названия')+'<div class="product-sub">'+esc(p.brand||'')+'</div></td><td><code>'+esc(p.external_product_id)+'</code></td><td>'+num(p.observations_count)+'</td><td>'+s24PriceFields(p.price_fields)+'</td><td>'+(safeUrl(p.product_url)?'<a href="'+esc(safeUrl(p.product_url))+'" target="_blank" rel="noopener noreferrer">Открыть ↗</a>':'—')+'</td></tr>').join('')+
  '</tbody></table></div>';
 $('#s24-compare-panel').hidden=false;$('#s24-compare-panel').scrollIntoView({behavior:'smooth',block:'start'});
}
async function compareS24Selected(){
 if(state.s24Selected.length<2||state.s24Selected.length>6)return;
 try{const d=await api('/api/s24/compare?ids='+encodeURIComponent(state.s24Selected.join(',')));if(!d.available)throw new Error(d.reason||'Сравнение недоступно');renderS24Compare(d);}
 catch(err){toast(err.message||'Не удалось сравнить товары');}
}
function setS24Selected(id,enabled){
 id=Number(id);if(enabled){if(state.s24Selected.length>=6){toast('Можно сравнить не более шести товаров');return;}if(!state.s24Selected.includes(id))state.s24Selected.push(id);}
 else state.s24Selected=state.s24Selected.filter(value=>value!==id);
 updateS24Selection();
}
let s24CatalogSearchTimer=null;
function runS24CatalogSearch(){state.s24CatalogPage=1;loadS24Catalog();}
$('#s24-catalog-search')?.addEventListener('click',runS24CatalogSearch);
$('#s24-catalog-query')?.addEventListener('input',()=>{
 clearTimeout(s24CatalogSearchTimer);
 s24CatalogSearchTimer=setTimeout(runS24CatalogSearch,250);
});
$('#s24-catalog-query')?.addEventListener('keydown',e=>{if(e.key==='Enter'){clearTimeout(s24CatalogSearchTimer);runS24CatalogSearch();}});
$('#s24-catalog-retailer')?.addEventListener('change',async()=>{state.s24CatalogPage=1;await loadS24CatalogFacets();loadS24Catalog();});
['s24-catalog-category','s24-catalog-brand','s24-catalog-sort'].forEach(id=>$('#'+id)?.addEventListener('change',runS24CatalogSearch));
$('#s24-catalog-page-size')?.addEventListener('change',e=>{state.s24CatalogPageSize=Number(e.target.value)||50;runS24CatalogSearch();});
$('#s24-catalog-reset')?.addEventListener('click',async()=>{
 $('#s24-catalog-retailer').value='all';$('#s24-catalog-query').value='';
 $('#s24-catalog-sort').value='recent';$('#s24-catalog-page-size').value='50';
 state.s24CatalogPageSize=50;state.s24CatalogPage=1;
 await loadS24CatalogFacets();
 $('#s24-catalog-category').value='';$('#s24-catalog-brand').value='';
 state.s24Selected=[];updateS24Selection();$('#s24-compare-panel').hidden=true;
 loadS24Catalog();
});
$('#s24-catalog-prev')?.addEventListener('click',()=>{if(state.s24CatalogPage>1){state.s24CatalogPage--;loadS24Catalog();}});
$('#s24-catalog-next')?.addEventListener('click',()=>{if(state.s24CatalogPage<Math.ceil(state.s24CatalogTotal/state.s24CatalogPageSize)){state.s24CatalogPage++;loadS24Catalog();}});
$('#s24-compare-run')?.addEventListener('click',compareS24Selected);
$('#s24-compare-clear')?.addEventListener('click',()=>{state.s24Selected=[];updateS24Selection();$('#s24-compare-panel').hidden=true;});
$('#s24-compare-close')?.addEventListener('click',()=>{$('#s24-compare-panel').hidden=true;});
$('#s24-catalog-detail-close')?.addEventListener('click',()=>{$('#s24-catalog-product-detail').hidden=true;});
document.addEventListener('change',e=>{const box=e.target.closest('[data-s24-select]');if(box)setS24Selected(box.value,box.checked);});
document.addEventListener('click',e=>{const button=e.target.closest('[data-s24-product]');if(button)openS24CatalogProduct(button.dataset.s24Product);});

document.addEventListener('click',e=>{
  const open=e.target.closest('[data-s24-open]');
  if(open)openS24Observation(open.dataset.s24Open);
});

Promise.allSettled([initProfile(),initStoreSwitch()]).finally(()=>setView('dashboard'));

setInterval(()=>{if(state.view==='enrichment')refreshBatchStatus();},5000);
