import React, {useEffect,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
// @ts-ignore CSS is loaded by the frontend bundler; TypeScript has no declaration for it.
import './style.css';

type Session={id:string;title:string};
type Message={role:'user'|'assistant';content:string;id?:number};
type Health={mock:boolean;missing_files:string[];model:string};
async function api<T>(path:string,init?:RequestInit):Promise<T>{
  const r=await fetch('/api'+path,init);
  if(!r.ok) throw new Error(await r.text());
  return r.json();
}
function Avatar(){
  const [failed,setFailed]=useState(false);
  return failed?<span className="avatar fallback">M</span>:<img src="/api/assets/avatar" className="avatar" alt="Miyako avatar" onError={()=>setFailed(true)}/>;
}
function App(){
  const [sessions,setSessions]=useState<Session[]>([]);
  const [sid,setSid]=useState('');
  const [messages,setMessages]=useState<Message[]>([]);
  const [draft,setDraft]=useState('');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [health,setHealth]=useState<Health>();
  const [theme,setTheme]=useState(()=>localStorage.getItem('theme')||'light');
  const bottom=useRef<HTMLDivElement>(null);
  const running=useRef(false);
  const controller=useRef<AbortController|null>(null);
  const refresh=async()=>setSessions(await api<Session[]>('/sessions'));
  async function select(id:string){
    if(running.current)return;
    running.current=true;setBusy(true);setError('');
    try{const list=await api<Message[]>('/sessions/'+id+'/messages');setSid(id);setMessages(list);}
    catch(e){setError(String(e));}finally{running.current=false;setBusy(false);}
  }
  async function newChat(){
    if(running.current)return;
    running.current=true;setBusy(true);setError('');
    try{const s=await api<Session>('/sessions',{method:'POST'});setSid(s.id);setMessages([]);await refresh();}
    catch(e){setError(String(e));}finally{running.current=false;setBusy(false);}
  }
  useEffect(()=>{(async()=>{
    running.current=true;setBusy(true);
    try{setHealth(await api<Health>('/health'));let rows=await api<Session[]>('/sessions');
      if(!rows.length){rows=[await api<Session>('/sessions',{method:'POST'})];}
      setSessions(rows);setSid(rows[0].id);setMessages(await api<Message[]>('/sessions/'+rows[0].id+'/messages'));
    }catch(e){setError(String(e));}finally{running.current=false;setBusy(false);}
  })()},[]);
  useEffect(()=>{bottom.current?.scrollIntoView({block:'end'});},[messages]);
  useEffect(()=>{document.documentElement.dataset.theme=theme;localStorage.setItem('theme',theme);},[theme]);
  async function send(){
    const content=draft.trim();if(!content||!sid||running.current)return;
    running.current=true;setBusy(true);setError('');setDraft('');
    const id=sid;let accepted=false;
    setMessages(m=>[...m,{role:'user',content},{role:'assistant',content:''}]);
    controller.current=new AbortController();
    try{
      const response=await fetch('/api/sessions/'+id+'/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({content}),signal:controller.current.signal});
      if(!response.ok||!response.body)throw new Error(await response.text());
      const reader=response.body.getReader(),decoder=new TextDecoder();let buffer='',doneEvent=false;
      while(true){
        const {value,done}=await reader.read();buffer+=decoder.decode(value,{stream:!done});
        let split:number;
        while((split=buffer.indexOf('\n\n'))>=0){
          const frame=buffer.slice(0,split);buffer=buffer.slice(split+2);
          if(!frame.startsWith('data: '))continue;
          const event=JSON.parse(frame.slice(6));
          if(event.type==='accepted')accepted=true;
          if(event.type==='delta')setMessages(m=>m.map((x,i)=>i===m.length-1?{...x,content:x.content+event.text}:x));
          if(event.type==='error')throw new Error(event.message);
          if(event.type==='done')doneEvent=true;
        }
        if(done)break;
      }
      if(!doneEvent)throw new Error('Stream interrupted');
    }catch(e){setError(String(e));if(!accepted)setDraft(content);}
    finally{
      try{setMessages(await api<Message[]>('/sessions/'+id+'/messages'));await refresh();}
      catch(e){setError(String(e));}
      controller.current=null;running.current=false;setBusy(false);
    }
  }
  return <div className="layout">
    <aside><h2>CyberMiyako</h2><button disabled={busy} onClick={newChat}>＋ 新会话</button>
      <div className="sessions">{sessions.map(s=><button key={s.id} disabled={busy} className={s.id===sid?'selected':''} onClick={()=>select(s.id)}>{s.title}</button>)}</div>
      <button onClick={()=>setTheme(theme==='light'?'dark':'light')}>切换主题</button>
      <p className="muted">Social Watch · Phase 2</p>
    </aside>
    <main><header><Avatar/><div><strong>Miyako</strong><small>Fictional persona simulation · {health?.mock?'Mock':health?.model||'Offline'}</small></div></header>
      {health?.missing_files.length? <details className="notice"><summary>缺少 {health.missing_files.length} 个 Persona 文件 {health.mock?'（Mock 可继续）':'（真实模式不可用）'}</summary>{health.missing_files.map(f=><div key={f}>{f}</div>)}</details>:null}
      <section className="conversation" aria-label="聊天记录">
      {!messages.length&&<p className="muted">开始一个新会话。</p>}
      {messages.map((m,i)=><div key={m.id??'pending-'+i} className={'message '+m.role}>
        {m.role==='assistant'&&<Avatar/>}
        <div className="bubble"><Markdown remarkPlugins={[remarkGfm]} components={{img:({alt})=><span>[图片：{alt||'未加载'}]</span>,a:({href,children})=><a href={href} target="_blank" rel="noreferrer">{children}</a>}}>{m.content||'…'}</Markdown></div>
      </div>)}<div ref={bottom}/></section>
      {error&&<div role="alert" className="notice">{error}</div>}
      <form onSubmit={e=>{e.preventDefault();void send();}}>
      <textarea aria-label="消息" value={draft} onChange={e=>setDraft(e.target.value)} placeholder="输入消息…" maxLength={12000} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();void send();}}}/>
      {busy&&controller.current?<button type="button" onClick={()=>controller.current?.abort()}>停止</button>:<button disabled={busy||!sid||!draft.trim()}>发送</button>}</form>
    </main>
  </div>;
}
createRoot(document.getElementById('root')!).render(<App/>);
