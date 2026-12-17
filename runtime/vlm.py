"""Two pinned models, one local process per batch, no conversation history."""
from pathlib import Path
import atexit, base64, hashlib, json, mimetypes, os, socket, subprocess, time
from urllib import request, error
ROOT=Path(__file__).resolve().parent
SERVER=Path(os.environ.get('AIAA_LLAMA_SERVER',ROOT.parents[1]/'agent_security_study/tools/llama-b12307-vulkan/llama-server.exe'))
QWEN=Path(os.environ.get('AIAA_QWEN_DIR',ROOT.parents[1]/'news_video_pilot/runtime'))
GEMMA=Path(os.environ.get('AIAA_GEMMA_DIR',ROOT))
COMMON={
    'server':'llama.cpp b12307 4180722ee Windows x64 Vulkan',
    'device':os.environ.get('AIAA_VULKAN','Vulkan1'),'context':8192,'image_max_tokens':560,
    'input':'time-ordered image sequence followed by text, or text only',
    'history_messages':0,'temperature':0.0,'top_k':1,'top_p':1.0,'min_p':0.0,
    'repeat_penalty':1.0,'seed':2290,'max_tokens':512,'cache_prompt':False,
    'reasoning':'off','n_parallel':1,
}
SETTINGS={
    'qwen':dict(**COMMON,model='Qwen/Qwen3-VL-2B-Instruct-GGUF',
                revision='52d6c8ffea26cc873ac5ad116f8631268d7eb503',
                weights='Qwen3VL-2B-Instruct-Q4_K_M.gguf',
                vision='mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf',
                weights_sha256='089d75c52f4b7ffc56ba998ffc50aae89fcafc755f9e7208aacca281dca6c2ae',
                vision_sha256='f9a68fabba69c3b81e153367b2c7521030b0fa8bb0de400c9599c8e6725f9c82'),
    'gemma':dict(**COMMON,model='ggml-org/gemma-4-E2B-it-GGUF',
                 revision='2a8538c2e2d4687953a86c422c7c623cfd022880',
                 weights='gemma-4-E2B-it-Q4_0.gguf',
                 vision='mmproj-gemma-4-E2B-it-Q8_0.gguf',
                 weights_sha256='8e30dff3ac4c8434c49a7036fa15564bdbb6044e42bf04550bf1a096ad7e6a52',
                 vision_sha256='042cc2561806cd3b5cb5efb25cab76911e3100c43cc09d854904f921924b1429'),
}
def sha(data):return hashlib.sha256(data).hexdigest()

def verify(folder,settings,field):
    p=folder/settings[field]
    with p.open('rb') as stream:
        if hashlib.file_digest(stream,'sha256').hexdigest()!=settings[field+'_sha256']:
            raise ValueError('Checksum mismatch: '+str(p))
    return p

class Model:
    """One transient server bound to loopback. Use as a context manager."""
    def __init__(self,model='qwen'):
        self.settings=SETTINGS[model].copy()
        self.name=model
        folder={'qwen':QWEN,'gemma':GEMMA}[model]
        weights=verify(folder,self.settings,'weights')
        vision=verify(folder,self.settings,'vision')
        self.last_info={}
        self.run_id=f'{model}_{os.getpid()}_{time.time_ns()}'
        self.log=ROOT/f'server_{self.run_id}.log'
        self.trace=ROOT/f'trace_{self.run_id}.jsonl'
        self.http=request.build_opener(request.ProxyHandler({}))
        for p in (SERVER,weights,vision):
            if not p.is_file():raise FileNotFoundError(str(p))
        with socket.socket() as s:
            s.bind(('127.0.0.1',0))
            port=s.getsockname()[1]
        self.url=f'http://127.0.0.1:{port}'
        args=[str(SERVER),'-m',str(weights),'--mmproj',str(vision),
              '-ngl','99','-dev',self.settings['device'],'-mmdev',self.settings['device'],
              '-c',str(self.settings['context']),'-np','1','--cache-ram','0',
              '--reasoning','off','--no-cache-prompt','--no-webui','--host','127.0.0.1','--port',str(port),
              '--image-max-tokens',str(self.settings['image_max_tokens'])]
        with self.log.open('wb') as fh:
            self.proc=subprocess.Popen(args,stdout=fh,stderr=subprocess.STDOUT,
                    cwd=ROOT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        atexit.register(self.close)
        try:
            for _ in range(240):
                if self.proc.poll() is not None:
                    raise RuntimeError('Server startup failed: '+self.log.read_text(errors='replace')[-900:])
                try:
                    with self.http.open(self.url+'/health',timeout=1) as r:
                        if json.load(r).get('status')=='ok':return
                except (OSError,error.URLError):pass
                time.sleep(.5)
            raise TimeoutError('Startup timeout, see '+str(self.log))
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        atexit.unregister(self.close)

    def __enter__(self):return self
    def __exit__(self,*args):self.close()

    def generate(self,prompt:str,images:list[str])->str:
        if not isinstance(prompt,str) or not prompt.strip():raise ValueError('Empty prompt')
        if len(images)>8:raise ValueError('At most 8 images')
        if self.proc.poll() is not None:raise RuntimeError('Local server not running')
        parts=[]
        hashes=[]
        for path in images:
            data=Path(path).read_bytes()
            mime=mimetypes.guess_type(str(path))[0]
            if mime not in ('image/jpeg','image/png','image/webp'):raise ValueError('Use JPEG, PNG or WebP files')
            hashes.append(sha(data))
            parts.append({'type':'image_url','image_url':{'url':f'data:{mime};base64,'+base64.b64encode(data).decode('ascii')}})
        parts.append({'type':'text','text':prompt})
        body={key:self.settings[key] for key in ['temperature','top_k','top_p','min_p','repeat_penalty','seed','max_tokens','cache_prompt']}
        body.update(messages=[{'role':'user','content':parts if images else prompt}],stream=False)
        req=request.Request(self.url+'/v1/chat/completions',data=json.dumps(body,ensure_ascii=False).encode(),headers={'Content-Type':'application/json'})
        start=time.perf_counter()
        self.last_info={'run_id':self.run_id,'model_key':self.name,'image_count':len(images),'image_sha256':hashes,'prompt_sha256':sha(prompt.encode()),'messages':1}
        try:
            try:
                with self.http.open(req,timeout=180) as r:reply=json.load(r)
            except error.HTTPError as err:
                raise RuntimeError(f'Local HTTP {err.code}: '+err.read(350).decode(errors='replace')) from err
            c=reply['choices'][0]
            text=c['message']['content']
            self.last_info.update(usage=reply.get('usage'),finish_reason=c['finish_reason'],output_sha256=sha(text.encode()))
            if c['message'].get('reasoning_content'):raise RuntimeError('Unexpected reasoning output')
            if reply['usage'].get('prompt_tokens_details',{}).get('cached_tokens',0)!=0:
                raise RuntimeError('Unexpected cached input')
            if not text.strip():raise RuntimeError('Empty output')
            return text
        except Exception as err:
            self.last_info['error']=str(err)[:300]
            raise
        finally:
            self.last_info['seconds']=round(time.perf_counter()-start,3)
            with self.trace.open('a',encoding='utf8') as out:
                out.write(json.dumps(self.last_info,ensure_ascii=False)+'\n')

