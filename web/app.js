(function(){
  'use strict';
  const C=window.TintaCore,$=id=>document.getElementById(id),STORAGE='tinta-draft-v1';
  let published=C.withProfiles(window.TINTA_BOOTSTRAP.config);
  let config=C.clone(published),status=window.TINTA_BOOTSTRAP.status||{sources:[]},dirty=false,token='',configSha='',editing=null;
  try{const draft=JSON.parse(localStorage.getItem(STORAGE)||'null');if(draft&&draft.repository===C.REPOSITORY){config=C.restoreDraft(published,draft);dirty=JSON.stringify(config)!==JSON.stringify(published);}}catch{}
  const repoUrl='https://github.com/'+C.REPOSITORY;
  let activeProfile=localStorage.getItem('tinta-profile-v1')||config.default_profile;
  function active(){return config.profiles.find(x=>x.id===activeProfile)||config.profiles[0];}
  function viewConfig(){return C.profileConfig(config,active().id);}
  function profileStatus(){return (status.profiles||[]).find(x=>x.id===active().id)||(active().id===config.default_profile?status:{sources:[]});}

  function node(tag,props={},...children){const n=document.createElement(tag);for(const[key,value]of Object.entries(props)){if(key==='class')n.className=value;else if(key==='text')n.textContent=value;else if(key.startsWith('on'))n.addEventListener(key.slice(2),value);else if(key==='checked')n.checked=value;else if(key==='disabled')n.disabled=value;else n.setAttribute(key,String(value));}for(const child of children.flat()){if(child!==null&&child!==undefined)n.append(child instanceof Node?child:document.createTextNode(String(child)));}return n;}
  function notice(text,type=''){const n=$('notice');n.textContent=text;n.className='notice '+type;n.hidden=false;}
  function reportFor(id){return(profileStatus().sources||[]).find(x=>x.id===id);}
  function timeLabel(value){if(!value)return'Pendiente de primera generación';try{return new Intl.DateTimeFormat('es',{dateStyle:'medium',timeStyle:'short'}).format(new Date(value));}catch{return value;}}
  function languageLabel(code){if(code==='auto')return'Idioma original';try{return new Intl.DisplayNames(['es'],{type:'language'}).of(code)+' · '+code;}catch{return code;}}
  function markDirty(){dirty=true;try{localStorage.setItem(STORAGE,JSON.stringify(config));}catch{}render();}
  function button(text,callback,classes=''){return node('button',{class:'button '+classes,type:'button',onclick:callback},text);}
  async function copy(text){try{await navigator.clipboard.writeText(text);notice('Enlace copiado. Pégalo en QuickRSS → Feeds → Add feed.');}catch{const field=node('textarea',{readonly:'',rows:2},text);document.body.append(field);field.select();try{document.execCommand('copy');notice('Enlace copiado.');}catch{notice('Copia esta dirección: '+text);}field.remove();}}
  function download(name,text,type){const url=URL.createObjectURL(new Blob([text],{type}));const a=node('a',{href:url,download:name});document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  function render(){
    activeProfile=active().id;
    $('profile-select').replaceChildren(...config.profiles.map(profile=>node('option',{value:profile.id},profile.name)));
    $('profile-select').value=activeProfile;
    $('profile-name').textContent=active().name;
    $('combined-balance').checked=active().combined.balance_sources===true;

    $('source-count').textContent=active().sources.length;$('metric-sources').textContent=active().sources.filter(x=>x.enabled).length;
    $('metric-articles').textContent=(profileStatus().sources||[]).reduce((sum,x)=>sum+(x.published||0),0)||'—';
    $('draft-state').textContent=dirty?'Cambios sin publicar':'Configuración publicada';$('draft-state').className='saved-label'+(dirty?' dirty':'');
    $('connect').textContent=token?'Desconectar GitHub':'Conectar GitHub';
    $('last-updated').textContent=status.updated_at?'Actualizado '+timeLabel(status.updated_at):'Se genera al publicar o actualizar';
    $('combined-limit').value=active().combined.limit;$('combined-order').value=active().combined.order;
    $('actions-link').href=repoUrl+'/actions/workflows/medios.yml';
    $('source-list').replaceChildren(...active().sources.map(source=>{
      const report=reportFor(source.id),card=node('article',{class:'source-card'+(source.enabled?'':' disabled')});
      const toggle=node('input',{type:'checkbox',checked:source.enabled,'aria-label':'Activar '+source.name,onchange:event=>{source.enabled=event.target.checked;markDirty();}});
      card.append(node('div',{class:'card-heading'},node('div',{class:'source-monogram','aria-hidden':'true'},source.name.slice(0,2).toUpperCase()),node('div',{class:'card-title'},node('h3',{},source.name),node('small',{},languageLabel(source.language))),node('label',{class:'switch'},toggle,node('span',{'aria-hidden':'true'}))));
      card.append(node('div',{class:'source-url',title:source.urls.join('\n')},source.urls[0]||'Sin dirección'));
      const chips=node('div',{class:'chips'});const ranked=Object.entries(source.weights).filter(([,v])=>v>0).sort((a,b)=>b[1]-a[1]);for(const [topic]of ranked.slice(0,4))chips.append(node('span',{class:'chip'},C.TOPICS[topic]));chips.append(node('span',{class:'chip green'},source.images?'Foto principal':'Solo texto'));card.append(chips);
      card.append(node('div',{class:'card-stats'},node('span',{},node('strong',{},report?.published??'—'),' artículos'),node('span',{},'Hasta ',node('strong',{},source.limit)),node('span',{},source.days+' días')));
      card.append(node('div',{class:'card-actions'},button('Editar parámetros',()=>openEditor(source.id)),button('Copiar RSS',()=>copy(C.feedUrl(viewConfig(),source.id)))));return card;
    }));
    if(!active().sources.length)$('source-list').append(node('p',{class:'empty-message'},'Agrega tu primer medio para empezar.'));
    const links=[{name:'Todos los medios',url:C.feedUrl(viewConfig())},...active().sources.filter(x=>x.enabled).map(x=>({name:x.name,url:C.feedUrl(viewConfig(),x.id)}))];
    $('link-list').replaceChildren(...links.map(link=>node('div',{class:'link-row'},node('div',{},node('strong',{},link.name),node('code',{},link.url)),button('Copiar enlace',()=>copy(link.url)))));
    $('activity-list').replaceChildren(...(profileStatus().sources||[]).map(report=>{
      const card=node('article',{class:'activity-card'},node('div',{class:'activity-title'},node('h2',{},report.name),node('span',{class:'chip '+(report.errors?.length?'':'green')},report.errors?.length?'Con avisos':report.published?'Disponible':'Sin artículos')),
        node('p',{},`${report.published||0} publicados · ${report.available||0} guardados · ${report.images||0} fotos · ${report.queued||0} pendientes · ${timeLabel(report.updated_at)}`));
      for(const error of report.errors||[])card.append(node('div',{class:'activity-error'},error));return card;
    }));
    if(!(profileStatus().sources||[]).length)$('activity-list').append(node('p',{class:'empty-message'},'La actividad aparecerá después de la primera generación.'));
  }
  function switchTab(tab){for(const n of document.querySelectorAll('.tab-panel'))n.hidden=n.id!=='tab-'+tab;for(const n of document.querySelectorAll('.nav-item'))n.classList.toggle('active',n.dataset.tab===tab);$('crumb').textContent={sources:'Mis medios',links:'Enlaces para Kindle',activity:'Actividad'}[tab];location.hash=tab;}
  for(const n of document.querySelectorAll('[data-tab]'))n.addEventListener('click',()=>switchTab(n.dataset.tab));
  function openEditor(id=null){
    editing=id;const source=id?C.clone(active().sources.find(x=>x.id===id)):C.defaultSource();const form=$('source-form');form.reset();
    $('source-dialog-title').textContent=id?'Editar medio':'Agregar medio';$('source-form-error').hidden=true;
    for(const name of ['name','id','language','limit','days','mode','order'])form.elements.namedItem(name).value=source[name];
    form.elements.namedItem('id').readOnly=!!id;form.elements.namedItem('urls').value=source.urls.join('\n');form.elements.namedItem('urls').readOnly=false;
    form.elements.namedItem('link_selector').value=source.link_selector||'';
    form.elements.namedItem('include').value=source.include.join('\n');form.elements.namedItem('exclude').value=source.exclude.join('\n');form.elements.namedItem('keywords').value=Object.entries(source.keywords).map(([key,value])=>key+': '+value).join('\n');
    form.elements.namedItem('images').checked=source.images;form.elements.namedItem('exclude_sports').checked=source.excluded_topics.includes('deportes');
    $('topic-weights').replaceChildren(...Object.entries(C.TOPICS).map(([topic,label])=>{
      const out=node('output',{},source.weights[topic]||0);const slider=node('input',{type:'range',name:'weight_'+topic,min:0,max:5,value:source.weights[topic]||0,'aria-label':'Prioridad de '+label,oninput:event=>{out.textContent=event.target.value;}});return node('label',{class:'topic-control'},node('span',{class:'topic-line'},label,out),slider);
    }));
    $('delete-source').hidden=!id;$('source-dialog').showModal();
  }
  $('profile-select').onchange=event=>{activeProfile=event.target.value;localStorage.setItem('tinta-profile-v1',activeProfile);render();};
  let editingProfile=null;
  function openProfile(isNew){editingProfile=isNew?null:active().id;const form=$('profile-form');form.reset();form.elements.namedItem('name').value=isNew?'':active().name;form.elements.namedItem('id').value=isNew?'':active().id;form.elements.namedItem('id').readOnly=!isNew;$('profile-error').hidden=true;$('profile-dialog').showModal();}
  $('profile-new').onclick=()=>openProfile(true);$('profile-rename').onclick=()=>openProfile(false);
  $('profile-form').elements.namedItem('name').oninput=event=>{if(!editingProfile)$('profile-form').elements.namedItem('id').value=C.slug(event.target.value);};
  $('profile-form').onsubmit=event=>{event.preventDefault();try{const data=new FormData(event.target),name=String(data.get('name')).trim(),id=String(data.get('id')).trim();const next=C.clone(config);if(editingProfile)next.profiles.find(x=>x.id===editingProfile).name=name;else next.profiles.push({id,name,sources:[],combined:{title:name+' · Todos',limit:100,order:'recent',balance_sources:true}});C.validate(next);config=next;activeProfile=id;$('profile-dialog').close();markDirty();notice('Biblioteca guardada en borrador. Publica los cambios para generar su enlace.');}catch(error){$('profile-error').textContent=error.message;$('profile-error').hidden=false;}};
  $('add-source').onclick=()=>openEditor();$('add-empty').onclick=()=>openEditor();
  $('source-form').elements.namedItem('name').addEventListener('input',event=>{if(!editing)$('source-form').elements.namedItem('id').value=C.slug(event.target.value);});
  for(const close of document.querySelectorAll('[data-close]'))close.addEventListener('click',()=>$(close.dataset.close).close());
  $('source-form').addEventListener('submit',event=>{event.preventDefault();try{
    const data=new FormData(event.target),old=editing?active().sources.find(x=>x.id===editing):C.defaultSource();
    const source={...old,name:String(data.get('name')).trim(),id:String(data.get('id')).trim(),link_selector:String(data.get('link_selector')||'').trim(),urls:String(data.get('urls')).split('\n').map(x=>x.trim()).filter(Boolean),language:String(data.get('language')).trim(),limit:Number(data.get('limit')),days:Number(data.get('days')),mode:data.get('mode'),order:data.get('order'),images:data.has('images'),include:C.words(data.get('include')),exclude:C.words(data.get('exclude')),keywords:C.keywordMap(data.get('keywords')),weights:Object.fromEntries(Object.keys(C.TOPICS).map(topic=>[topic,Number(data.get('weight_'+topic))])),excluded_topics:data.has('exclude_sports')?['deportes']:[]};
    const next=C.clone(config);const index=next.profiles.find(x=>x.id===activeProfile).sources.findIndex(x=>x.id===editing);if(index>=0)next.profiles.find(x=>x.id===activeProfile).sources[index]=source;else next.profiles.find(x=>x.id===activeProfile).sources.push(source);C.validate(next);config=next;$('source-dialog').close();markDirty();notice('Borrador guardado. Pulsa «Publicar cambios» para enviarlo al generador.');
  }catch(error){$('source-form-error').textContent=error.message;$('source-form-error').hidden=false;}});
  $('delete-source').onclick=()=>{const source=active().sources.find(x=>x.id===editing);if(!confirm('¿Quitar '+source.name+' de la configuración? Su enlace dejará de actualizarse al publicar.'))return;active().sources=active().sources.filter(x=>x.id!==editing);$('source-dialog').close();markDirty();};
  $('combined-limit').onchange=event=>{const value=Number(event.target.value);if(!Number.isInteger(value)||value<1||value>500){notice('Elige entre 1 y 500 artículos.','error');event.target.value=active().combined.limit;return;}active().combined.limit=value;markDirty();};
  $('combined-balance').onchange=event=>{active().combined.balance_sources=event.target.checked;markDirty();};
  $('combined-order').onchange=event=>{active().combined.order=event.target.value;markDirty();};
  $('copy-combined').onclick=()=>copy(C.feedUrl(viewConfig()));$('download-opml').onclick=()=>download('feeds.opml',C.opml(viewConfig()),'text/x-opml;charset=utf-8');
  $('export-config').onclick=()=>download('sources.json',JSON.stringify(config,null,2)+'\n','application/json;charset=utf-8');$('import-config').onclick=()=>$('import-file').click();
  $('import-file').onchange=async event=>{const file=event.target.files[0];if(!file)return;try{if(file.size>1024*1024)throw Error('El archivo de configuración supera 1 MiB.');const raw=JSON.parse(await file.text());if(raw.repository&&raw.repository!==C.REPOSITORY)throw Error('El archivo corresponde a otro repositorio.');const next=C.restoreDraft(config,raw,active().id);config=next;markDirty();notice('Configuración importada como borrador. Revisa los medios antes de publicarla.');}catch(error){notice(error.message,'error');}event.target.value='';};
  async function github(path,options={}){const response=await fetch('https://api.github.com/repos/'+C.REPOSITORY+'/'+path,{...options,headers:{Accept:'application/vnd.github+json','X-GitHub-Api-Version':'2026-03-10',...(token?{Authorization:'Bearer '+token}:{}),...(options.body?{'Content-Type':'application/json'}:{})},referrerPolicy:'no-referrer'});const text=await response.text();let body;try{body=text?JSON.parse(text):null;}catch{body=null;}if(!response.ok){const message=response.status===401?'El token no es válido o ha vencido.':response.status===403?'GitHub no permite esta acción. Revisa los permisos del token para este repositorio.':response.status===409?'La configuración cambió en GitHub. Recarga y revisa antes de publicar.':body?.message||'GitHub respondió HTTP '+response.status;throw Error(message);}return body;}
  $('connect').onclick=()=>{if(token){token='';$('github-token').value='';render();notice('GitHub desconectado de esta pestaña.');return;}$('github-error').hidden=true;$('github-dialog').showModal();};
  $('github-form').onsubmit=async event=>{event.preventDefault();const input=$('github-token');token=input.value.trim();input.value='';const submit=event.target.querySelector('[type=submit]');submit.disabled=true;try{const info=await github('contents/sources.json?ref=main');configSha=info.sha;$('github-dialog').close();render();notice('GitHub conectado. Puedes publicar los cambios de esta configuración.');}catch(error){token='';$('github-error').textContent=error.message;$('github-error').hidden=false;}finally{submit.disabled=false;}};
  $('publish').onclick=async()=>{if(!dirty){notice('No hay cambios pendientes. Para actualizar noticias, usa «Generar ahora» en Actividad.');return;}if(!token){$('github-error').hidden=true;$('github-dialog').showModal();return;}
    $('publish').disabled=true;try{C.validate(config);const latest=await github('contents/sources.json?ref=main');config=C.mergeProfiles(published,config,JSON.parse(C.decode64(latest.content)));const result=await github('contents/sources.json',{method:'PUT',body:JSON.stringify({message:'Actualizar medios y preferencias de Tinta RSS',content:C.encode64(JSON.stringify(config,null,2)+'\n'),sha:latest.sha,branch:'main'})});configSha=result.content.sha;published=C.clone(config);dirty=false;localStorage.removeItem(STORAGE);render();notice('Configuración publicada. GitHub iniciará la generación; los enlaces se actualizarán cuando termine.');}catch(error){notice(error.message,'error');}finally{$('publish').disabled=false;}};
  async function refreshStatus(){try{const raw=new URL('status.json',config.public_base).href+'?t='+Date.now();const response=await fetch(raw,{cache:'no-store',referrerPolicy:'no-referrer'});if(!response.ok)throw Error('Todavía no hay una generación publicada.');status=await response.json();render();notice('Estado actualizado.');}catch(error){notice(error.message,'warn');}}
  $('refresh-status').onclick=refreshStatus;
  $('run-now').onclick=async()=>{if(!token){$('github-error').hidden=true;$('github-dialog').showModal();return;}$('run-now').disabled=true;try{await github('actions/workflows/medios.yml/dispatches',{method:'POST',body:JSON.stringify({ref:'main'})});notice('Actualización solicitada. Puedes seguir el avance en «Ver ejecuciones en GitHub».');}catch(error){notice(error.message+' También puedes iniciarla desde la página de GitHub.','error');}finally{$('run-now').disabled=false;}};
  window.addEventListener('pagehide',()=>{token='';});
  render();switchTab(['sources','links','activity'].includes(location.hash.slice(1))?location.hash.slice(1):'sources');
  if(dirty)notice('Hay un borrador guardado en este navegador. Todavía no se ha publicado.','warn');
  if(window.TINTA_BOOTSTRAP.preview){for(const id of ['connect','publish','run-now','refresh-status'])$(id).disabled=true;notice('Vista previa: puedes probar los formularios y exportar tu configuración. La publicación y los enlaces cortos se habilitarán al aprobar la incorporación del programa.','warn');}
})();
