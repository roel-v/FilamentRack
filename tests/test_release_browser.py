"""Opt-in real-browser interaction check. All test profiles and artifacts stay on the fast disk."""
from __future__ import annotations
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
from threading import Thread, Event
import time
import base64
import urllib.request

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'build'))
from rack_release.cli import preview
from rack_release.integrity import verify_bundle, write_json


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle',required=True,type=Path)
    parser.add_argument('--browser',required=True,type=Path)
    parser.add_argument('--work-root',required=True,type=Path)
    parser.add_argument('--report',required=True,type=Path)
    args=parser.parse_args()
    manifest=verify_bundle(args.bundle)
    root=preview(args.bundle,args.work_root,extract_only=True)
    kit=manifest['kits'][0]['id']+'.zip'
    expected=next(f for f in manifest['files'] if f['path']=='assets/'+kit)
    data={'kits':len(manifest['kits']),'download':expected,'matrix':manifest['kits']}
    probe='''<!doctype html><meta charset="utf-8"><iframe id="app" width="1280" height="900"></iframe><pre id="result">RUNNING</pre><script>
const expected=__EXPECTED__;
document.getElementById('app').onload=async()=>{const results=[];try{
 const w=document.getElementById('app').contentWindow,d=w.document;if(w.location.pathname!=='/offline/index.html')return;
 function mark(progress){fetch('/__result',{method:'POST',body:JSON.stringify({progress})});}mark('app loaded');
 function check(value,label){if(!value)throw Error(label);results.push(label);}
 check(d.querySelectorAll('.kit').length===expected.kits,'declared kit count');
 const byId=id=>d.getElementById(id);
 function set(id,value){const input=byId(id);input.value=value;input.dispatchEvent(new w.Event('input'));}
 const active=()=>d.querySelector('.kit:not([hidden])');
 const counts=()=>Object.fromEntries([...d.querySelectorAll('.part')].map(p=>[p.dataset.key,+p.dataset.count]));
 check(active() && byId('list').textContent.includes('.stl'),'default plan');
 await active().querySelector('img').decode();
 active().querySelector('.zoom').click();check(byId('lightbox').open,'zoom');byId('close').click();
 check(!byId('lightbox').open,'close');
 if(expected.kits===36){
   check(byId('size').textContent.includes('12 spools') && byId('size').textContent.includes('324 mm wide'),'12-spool default size');
   check(counts().clip===3 && counts().middle_standalone===2,'default parts');
   d.querySelector('input[value="shared_wall"]').click();
   check(byId('size').textContent.includes('318 mm wide') && !counts().clip,'shared wall saves space');
   set('orientation','horizontal');
   check(byId('size').textContent.includes('440 mm wide') && counts().bottom_extension===2,'horizontal assembly');
 }
 set('cols',0);check(byId('plan').hidden,'invalid layout');set('cols',2);
 for(const k of expected.matrix){
   for(const id of ['orientation','style','bays']) set(id,k[id]);
   d.querySelector('input[value="'+k.assembly+'"]').click();
   check(active().id===k.id && d.querySelectorAll('.kit:not([hidden])').length===1,'selected '+k.id);
   for(const [x,y] of [[1,1],[1,2],[2,1],[2,3],[4,2],[3,4]]){
     set('cols',x);set('rows',y);
     const want={},flat=k.orientation==='horizontal';
     for(let i=0;i<x;i++) for(let j=0;j<y;j++){
       const pos=flat?x-i-1:j, n=flat?x:y, along=flat?j:i;
       const role=n===1?'single':pos===0?'bottom':pos===n-1?'top':'middle';
       const layout=k.assembly==='clips'?'standalone':along===0?'starter':k.assembly==='shared_wall'?'extension':'linked';
       const key=role+'_'+layout;
       want[key]=(want[key]||0)+1;
       if(along && k.assembly==='clips') want.clip=(want.clip||0)+1;
     }
     const got=counts();
     if(Object.keys(got).length!==Object.keys(want).length||Object.keys(want).some(key=>got[key]!==want[key])) throw Error('wrong counts '+k.id+' '+x+'x'+y);
     for(const a of d.querySelectorAll('.part a')){
       const name=a.getAttribute('href').split('/').pop().slice(0,-4);
       if(!k.members.includes(name)||!name.includes(a.closest('.part').dataset.key))throw Error('part mismatch '+name);
     }
     if(!byId('size').textContent.startsWith((x*y*k.bays)+' spool'))throw Error('capacity');
     if((!flat && k.bays===3)!==byId('totals').textContent.includes('clearance'))throw Error('placement');
   }
 }
 mark('checked every kit and quantity');
 const images=[...d.querySelectorAll('.zoom img')];for(const img of images){const r=await fetch(img.src),bytes=new Uint8Array(await r.arrayBuffer());check(r.ok&&bytes[0]===137&&bytes[1]===80&&bytes[2]===78&&bytes[3]===71,'PNG '+img.alt);}mark('images checked');
 const response=await fetch('/'+expected.download.path),body=await response.arrayBuffer();check(response.ok&&body.byteLength===expected.download.bytes,'kit download bytes');const hash=[...new Uint8Array(await crypto.subtle.digest('SHA-256',body))].map(v=>v.toString(16).padStart(2,'0')).join('');check(hash===expected.download.sha256,'kit download hash');
 document.getElementById('app').width=390;check(d.documentElement.scrollWidth<=400,'mobile layout fits viewport');
 document.getElementById('result').textContent='PASS '+JSON.stringify(results);
 await fetch('/__result',{method:'POST',body:JSON.stringify({passed:true,checks:results})});
 }catch(error){document.getElementById('result').textContent='FAIL '+error.stack;await fetch('/__result',{method:'POST',body:JSON.stringify({passed:false,error:String(error.stack)})});}};
document.getElementById('app').src='/offline/index.html';
</script>'''.replace('__EXPECTED__',json.dumps(data).replace('<','\\u003c')).encode()
    completed=Event();observed={};requests=[]
    class Handler(SimpleHTTPRequestHandler):
        def do_POST(self):
            if self.path!='/__result':self.send_error(404);return
            observed.update(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
            self.send_response(200);self.end_headers()
            if 'passed' in observed:completed.set()
        def do_GET(self):
            requests.append(self.path)
            if self.path=='/__qa':
                self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8')
                self.send_header('Content-Length',str(len(probe)));self.end_headers();self.wfile.write(probe)
            else:super().do_GET()
        def log_message(self,*args):pass
    args.report.parent.mkdir(parents=True,exist_ok=True)
    args.report.with_name(args.report.stem+'_probe.html').write_bytes(probe)
    with ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(root))) as server:
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        base=f'http://127.0.0.1:{server.server_port}'
        def common(label):return [str(args.browser),'--headless','--no-first-run','--user-data-dir='+str(args.work_root/('browser_profile_'+label))]
        result=subprocess.run([*common('probe'),'--dump-dom','--virtual-time-budget=60000',base+'/__qa'],
                              capture_output=True,timeout=90,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        args.report.with_suffix('.html').write_bytes(result.stdout)
        args.report.with_suffix('.log').write_bytes(result.stderr)
        # Windows browser launchers can return before the owned child finishes; the page reports completion itself.
        if not completed.wait(35) or not observed.get('passed'):
            server.shutdown();thread.join()
            raise RuntimeError('Browser verification failed: '+str(observed)[:1000]+'; requests='+str(requests[:20]))
        # Device emulation avoids Windows' minimum native window width clipping a 390px screenshot.
        import websocket
        profile=args.work_root/'browser_profile_cdp'
        active=profile/'DevToolsActivePort'
        subprocess.Popen([str(args.browser),'--headless','--no-first-run','--remote-debugging-port=0',
                          '--user-data-dir='+str(profile),'about:blank'],stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        deadline=time.monotonic()+25
        while not active.is_file() and time.monotonic()<deadline:time.sleep(.2)
        port=int(active.read_text().splitlines()[0])
        targets=json.load(urllib.request.urlopen(f'http://127.0.0.1:{port}/json/list'))
        target=next(t for t in targets if t['type']=='page')
        socket=websocket.create_connection(target['webSocketDebuggerUrl'],timeout=20,suppress_origin=True)
        sequence=0
        def command(method,params=None):
            nonlocal sequence
            sequence+=1;requested=sequence
            socket.send(json.dumps({'id':requested,'method':method,'params':params or {}}))
            while True:
                response=json.loads(socket.recv())
                if response.get('id')==requested:
                    if 'error' in response:raise RuntimeError(response['error'])
                    return response.get('result',{})
        screenshots=[]
        try:
            command('Page.enable')
            for width in (1280,390):
                command('Emulation.setDeviceMetricsOverride',{'width':width,'height':900,'deviceScaleFactor':1,
                                                              'mobile':width<640})
                command('Page.navigate',{'url':base+'/offline/index.html'})
                deadline=time.monotonic()+20
                while time.monotonic()<deadline:
                    ready=command('Runtime.evaluate',{'expression':'document.readyState==="complete" && !!document.querySelector(".kit") && document.querySelector(".kit:not([hidden]) img")?.complete','returnByValue':True})
                    if ready.get('result',{}).get('value'):break
                    time.sleep(.1)
                dimensions=command('Runtime.evaluate',{'expression':'({width:innerWidth,scroll:document.documentElement.scrollWidth})','returnByValue':True})['result']['value']
                if dimensions['width']!=width or dimensions['scroll']>width:raise RuntimeError('Responsive layout overflow: '+str(dimensions))
                image=args.report.with_name(args.report.stem+'_'+str(width)+'.png')
                image.write_bytes(base64.b64decode(command('Page.captureScreenshot',{'format':'png','captureBeyondViewport':False})['data']))
                screenshots.append(str(image))
        finally:
            try:command('Browser.close')
            except Exception:pass
            socket.close()
        server.shutdown();thread.join()
    write_json(args.report,{'passed':True,'checks':observed['checks'],'screenshots':screenshots,
                            'bundle':str(args.bundle),'browser':str(args.browser)})
    print(args.report)


if __name__=='__main__':main()
