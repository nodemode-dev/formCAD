(function(){let e;async function t(e){let t=await fetch(e);if(!t.ok)throw Error(`${e.split(`/`).pop()}: ${t.status}`);return t.arrayBuffer()}async function n(n){let r=JSON.parse(new TextDecoder().decode(await t(`${n}kernel-manifest.json`)));if(typeof WebAssembly!=`object`)throw Error(`This device has no WebAssembly.`);for(let e of[`pyodide.asm.wasm`,`python_stdlib.zip`])await t(`${n}pyodide/${e}`);e=await(await import(
/* @vite-ignore */
`${n}pyodide/pyodide.mjs`)).loadPyodide({indexURL:`${n}pyodide/`,stdout:()=>void 0,stderr:()=>void 0}),await e.loadPackage(r.packages,{messageCallback:()=>void 0,errorCallback:()=>void 0});for(let i of r.wheels)e.unpackArchive(await t(`${n}wheels/${i}`),`wheel`);return e.unpackArchive(await t(`${n}kernel.zip`),`zip`,{extractDir:`/`}),e.runPython(`
import sys, json
sys.path[:0] = ["/kernel", "/engine"]
from app.web.kernel_inproc import collections_module
collections_module()
import formcad_kernel
formcad_kernel.load_operations()
def formcad_answer(method, params):
    handler = formcad_kernel.METHODS.get(method)
    if handler is None:
        return json.dumps({"error": "Unknown method %s." % method})
    try:
        return json.dumps({"result": handler(json.loads(params))})
    except Exception as err:
        return json.dumps({"error": str(err) or type(err).__name__})
formcad_answer
`)}let r=t=>{if(!e.FS.analyzePath(t).exists)return``;let n=e.FS.stat(t);return`${Number(n.mtime)}:${n.size}`};var i=class{ws;inbox=[];wake=null;shut=!1;constructor(e){this.ws=e,e.binaryType=`arraybuffer`,e.onmessage=e=>{this.inbox.push(e.data),this.wake?.()},e.onclose=()=>{this.shut=!0,this.wake?.()}}async next(){for(;!this.inbox.length;){if(this.shut)return null;await new Promise(e=>{this.wake=e}),this.wake=null}return this.inbox.shift()}send(e){this.ws.send(e)}};async function a(t,n,i){let a=n.files.map((e,t)=>({...e,n:t,at:`/carried/${n.id}/${t}/${e.name}`,was:``}));for(let n of a){if(e.FS.mkdirTree(n.at.slice(0,n.at.lastIndexOf(`/`))),n.size>=0){let r=new Uint8Array(n.size);for(let e=0;e<n.size;){let n=new Uint8Array(await t.next());r.set(n,e),e+=n.length}e.FS.writeFile(n.at,r)}n.was=r(n.at)}let o=i(n.method,JSON.stringify(n.params));for(let i of a)if(e.FS.analyzePath(i.at).exists){if(r(i.at)!==i.was){let r=e.FS.readFile(i.at);t.send(JSON.stringify({id:n.id,file:i.n,size:r.length}));for(let e=0;e<r.length;e+=1048576)t.send(r.slice(e,e+1048576).buffer)}e.FS.unlink(i.at)}t.send(`{"id":${JSON.stringify(n.id)},${o.slice(1)}`)}async function o(e){let t=new WebSocket(e);return await new Promise((e,n)=>{t.onopen=()=>e(),t.onerror=()=>n(/* @__PURE__ */ Error(`The engine did not answer.`))}),new i(t)}self.onmessage=async e=>{let t=e.data,r=null;try{let e=await n(t.base);(r=await o(t.socket)).send(`{}`),postMessage({t:`ready`});for(let t=await r.next();typeof t==`string`;t=await r.next())await a(r,JSON.parse(t),e);postMessage({t:`gone`})}catch(e){let n=String(e.message??e);r?r.ws.close():await o(t.socket).then(e=>(e.send(JSON.stringify({trouble:n})),Promise.race([e.next(),new Promise(e=>{setTimeout(e,5e3)})]))).catch(()=>void 0),postMessage({t:`broken`,error:n})}}})();