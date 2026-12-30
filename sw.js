const CACHE='namyslow-3d-v213';
const ASSETS=['./','./index.html','./manifest.webmanifest','./icon.svg','./data/namyslow-osm-v1.json.gz'];
self.addEventListener('install',event=>event.waitUntil(caches.open(CACHE).then(cache=>cache.addAll(ASSETS)).then(()=>self.skipWaiting())));
self.addEventListener('activate',event=>event.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(key=>key!==CACHE).map(key=>caches.delete(key)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',event=>{
 const request=event.request;
 if(request.method!=='GET'||new URL(request.url).origin!==self.location.origin)return;
 event.respondWith((request.mode==='navigate'?fetch(request).then(response=>{
  if(response&&response.ok){return caches.open(CACHE).then(cache=>cache.put('./index.html',response.clone()).then(()=>response));}
  return response;
 }).catch(()=>caches.match('./index.html').then(fallback=>fallback||Response.error())):caches.match(request).then(cached=>{
  if(cached)return cached;
  return fetch(request).then(response=>{
   if(response&&response.ok){
    return caches.open(CACHE).then(cache=>cache.put(request,response.clone()).then(()=>response));
   }
   return response;
  }).catch(()=>{
   // Tylko nawigacja może dostać stronę startową jako tryb offline.
   if(request.mode==='navigate')return caches.match('./index.html').then(fallback=>fallback||Response.error());
   return Response.error();
  });
 }))); 
});