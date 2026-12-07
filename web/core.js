(function (root) {
  'use strict';
  const REPOSITORY = 'AndVlz/tinta-kindle-rss';
  const TOPICS = {politica:'Política',ciencia:'Ciencia',latinoamerica:'Latinoamérica',internacional:'Internacional',economia:'Economía',deportes:'Deportes'};
  const clone = value => JSON.parse(JSON.stringify(value));
  const words = value => String(value || '').split(/[\n,]/).map(x => x.trim()).filter(Boolean);
  function slug(value) { return String(value).normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'').slice(0,40); }
  function keywordMap(value) { const result={}; for (const line of words(value)) { const match=line.match(/^(.*?):\s*(\d+(?:\.\d+)?)$/); const text=match ? match[1].trim() : line; const weight=match ? Number(match[2]) : 3; if(!text || weight<0 || weight>10) throw Error('Los pesos de palabras deben estar entre 0 y 10.'); result[text]=weight; } return result; }
  function canonical(config) {
    if(config.version===2 || Array.isArray(config.profiles)) return {
      version:2,repository:REPOSITORY,branch:'main',public_base:config.public_base || 'https://andvlz.github.io/tinta-kindle-rss/',
      default_profile:String(config.default_profile || 'principal'),
      profiles:(config.profiles||[]).map(profile=>{const value=canonical({sources:profile.sources,combined:profile.combined});return {id:String(profile.id||''),name:String(profile.name||''),sources:value.sources,combined:value.combined};})
    };
    return {
      version:1,repository:REPOSITORY,branch:'main',
      public_base:config.public_base || 'https://andvlz.github.io/tinta-kindle-rss/',
      combined:{title:String(config.combined?.title || 'Mis noticias · Todos'),limit:Number(config.combined?.limit ?? 100),order:config.combined?.order || 'recent',balance_sources:config.combined?.balance_sources===true},
      sources:(config.sources || []).map(source=>({
        id:String(source.id || ''),name:String(source.name || ''),enabled:source.enabled!==false,
        urls:Array.isArray(source.urls)?source.urls.map(String):[],link_selector:String(source.link_selector||''),
        language:String(source.language || 'auto'),limit:Number(source.limit ?? 100),days:Number(source.days ?? 7),images:source.images!==false,
        mode:source.mode || 'prioritize',order:source.order || 'recent',
        weights:Object.fromEntries(Object.keys(TOPICS).map(topic=>[topic,Number(source.weights?.[topic] ?? 0)])),
        excluded_topics:Array.isArray(source.excluded_topics)?source.excluded_topics.filter(topic=>topic in TOPICS):[],
        include:Array.isArray(source.include)?source.include.map(String):[],exclude:Array.isArray(source.exclude)?source.exclude.map(String):[],
        keywords:Object.fromEntries(Object.entries(source.keywords || {}).map(([word,value])=>[word,Number(value)]))
      }))
    };
  }
  function validate(config) {
    if(config.version===2){
      if(config.repository!==REPOSITORY)throw Error('El repositorio de esta instalación no coincide.');
      if(!Array.isArray(config.profiles)||config.profiles.length<1||config.profiles.length>10)throw Error('Configura entre 1 y 10 bibliotecas.');
      const ids=new Set();
      for(const profile of config.profiles){
        if(!/^[a-z0-9][a-z0-9-]{0,39}$/.test(profile.id)||ids.has(profile.id))throw Error('Cada biblioteca necesita un identificador único válido.');
        if(!profile.name?.trim()||profile.name.length>100)throw Error('Escribe un nombre de hasta 100 caracteres para la biblioteca.');
        ids.add(profile.id);validate(profileConfig(config,profile.id));
      }
      if(!ids.has(config.default_profile))throw Error('La biblioteca principal debe existir.');
      return config;
    }
    if(config.version!==1 || !Array.isArray(config.sources)) throw Error('El archivo no es una configuración de Tinta compatible.');
    if(config.repository && config.repository!==REPOSITORY) throw Error('Esta instalación solo publica en '+REPOSITORY+'.');
    if(config.sources.length>30) throw Error('Esta versión admite hasta 30 medios.');
    const base=new URL(config.public_base); if(base.protocol!=='https:') throw Error('La dirección pública debe usar HTTPS.');
    if(!Number.isInteger(config.combined.limit) || config.combined.limit<1 || config.combined.limit>500) throw Error('Todos admite de 1 a 500 artículos.');
    const ids=new Set();
    for(const s of config.sources){
      if(!/^[a-z0-9][a-z0-9-]{0,39}$/.test(s.id) || ids.has(s.id) || s.id==='todos') throw Error('El identificador debe ser único, con letras minúsculas, números o guiones. «todos» está reservado.');
      ids.add(s.id);
      if(typeof(s.link_selector||'')!=='string'||(s.link_selector||'').length>500)throw Error('El selector de enlaces admite hasta 500 caracteres.');
      if(!s.name?.trim() || s.name.length>150) throw Error('Escribe un nombre para cada medio, de hasta 150 caracteres.');
      if(!Array.isArray(s.urls) || !s.urls.length || s.urls.length>10) throw Error('Añade de 1 a 10 direcciones por medio.');
      for(const value of s.urls){const url=new URL(value);if(!['https:','http:'].includes(url.protocol)||url.username||url.password)throw Error('Usa direcciones http o https completas y sin contraseñas.');}
      if(!Number.isInteger(s.limit)||s.limit<1||s.limit>500||!Number.isInteger(s.days)||s.days<1||s.days>30)throw Error('Elige 1–500 artículos y 1–30 días.');
      if(!/^(auto|[a-z]{2,8}(?:-[a-z0-9]{2,8})*)$/i.test(s.language))throw Error('Idioma no válido. Usa auto, es, en, fr, pt-BR, zh-Hant, etc.');
      if(!['prioritize','only'].includes(s.mode)||!['recent','relevance'].includes(s.order))throw Error('Selección u orden no válido.');
      for(const [topic,value] of Object.entries(s.weights||{})) if(!(topic in TOPICS)||!Number.isFinite(value)||value<0||value>5)throw Error('Los pesos de temas van de 0 a 5.');
      for(const [word,value] of Object.entries(s.keywords||{}))if(!word||word.length>150||!Number.isFinite(value)||value<0||value>10)throw Error('Las palabras preferidas admiten pesos de 0 a 10.');
      if([...s.include,...s.exclude].some(x=>x.length>150))throw Error('Cada expresión admite hasta 150 caracteres.');
    }
    return config;
  }
  function defaultSource(name='') {return {id:slug(name),name,enabled:true,urls:[],language:'auto',limit:100,days:7,images:true,mode:'prioritize',order:'relevance',weights:{politica:3,ciencia:3,latinoamerica:2,internacional:3,economia:3,deportes:0},excluded_topics:['deportes'],include:[],exclude:[],keywords:{}};}
  function withProfiles(config){
    const value=canonical(config);
    if(value.version===2)return value;
    return {version:2,repository:value.repository,branch:value.branch,public_base:value.public_base,default_profile:'principal',profiles:[{id:'principal',name:'Persona 1',sources:value.sources,combined:value.combined}]};
  }
  function profileConfig(config,id=config.default_profile){
    if(config.version!==2)return config;
    const profile=config.profiles.find(x=>x.id===id);if(!profile)throw Error('La biblioteca seleccionada no existe.');
    return {version:1,repository:config.repository,branch:config.branch,public_base:new URL('p/'+id+'/',config.public_base.replace(/\/?$/,'/')).href,sources:profile.sources,combined:profile.combined};
  }
  function restoreDraft(published,draft,id){
    if(draft.version===2)return validate(canonical(draft));
    const result=withProfiles(published),old=validate(canonical(draft));
    const target=result.profiles.find(x=>x.id===(id||result.default_profile));
    if(!target)throw Error('La biblioteca del borrador no existe.');
    target.sources=old.sources;target.combined=old.combined;
    return validate(result);
  }
  function mergeProfiles(base,local,remote){
    base=withProfiles(base);local=withProfiles(local);remote=withProfiles(remote);
    const equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b),result=clone(remote);
    for(const profile of local.profiles){
      const before=base.profiles.find(x=>x.id===profile.id),other=remote.profiles.find(x=>x.id===profile.id);
      if(equal(profile,before))continue;
      if(!equal(other,before)&&!equal(other,profile))throw Error('La biblioteca «'+profile.name+'» cambió en GitHub. Exporta tu borrador y recarga antes de publicar.');
      const index=result.profiles.findIndex(x=>x.id===profile.id);if(index<0)result.profiles.push(clone(profile));else result.profiles[index]=clone(profile);
    }
    // Apply only explicit deletions; unrelated libraries created remotely are retained.
    for(const before of base.profiles){if(!local.profiles.some(x=>x.id===before.id)){
      const other=remote.profiles.find(x=>x.id===before.id);if(other&&!equal(other,before))throw Error('Una biblioteca cambió mientras intentabas quitarla.');
      result.profiles=result.profiles.filter(x=>x.id!==before.id);
    }}
    if(local.default_profile!==base.default_profile){if(remote.default_profile!==base.default_profile&&remote.default_profile!==local.default_profile)throw Error('La biblioteca principal cambió en GitHub.');result.default_profile=local.default_profile;}
    return validate(canonical(result));
  }
  function xml(value){return String(value).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&apos;');}
  function feedUrl(config,id){return new URL(id ? 'f/'+id+'.xml' : 'todos.xml',config.public_base.replace(/\/?$/,'/')).href;}
  function opml(config){const entries=config.sources.filter(s=>s.enabled).map(s=>`    <outline text="${xml(s.name)}" title="${xml(s.name)}" type="rss" xmlUrl="${xml(feedUrl(config,s.id))}"/>`);entries.push(`    <outline text="Todos los medios" type="rss" xmlUrl="${xml(feedUrl(config))}"/>`);return '<?xml version="1.0" encoding="UTF-8"?>\n<opml version="2.0">\n  <head><title>Tinta RSS · Mis medios</title></head>\n  <body>\n'+entries.join('\n')+'\n  </body>\n</opml>\n';}
  function encode64(text){const bytes=new TextEncoder().encode(text);let binary='';for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));return btoa(binary);}
  function decode64(text){const binary=atob(text.replace(/\s/g,''));return new TextDecoder().decode(Uint8Array.from(binary,x=>x.charCodeAt(0)));}
  const api={restoreDraft,withProfiles,profileConfig,mergeProfiles,REPOSITORY,TOPICS,clone,words,slug,keywordMap,canonical,validate,defaultSource,feedUrl,opml,encode64,decode64};
  root.TintaCore=api;
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
})(typeof globalThis!=='undefined'?globalThis:this);
