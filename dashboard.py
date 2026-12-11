import pandas as pd
import streamlit as st
from honeytrap.config import Config
from honeytrap.llm import Ollama
from honeytrap.storage import Store

st.set_page_config(page_title='Honeytrap • Deception Observatory', page_icon='◈', layout='wide')
config = Config()
store = Store(config.db_path)

st.markdown('''<style>
.block-container {padding-top:2.2rem; max-width:1450px;}
[data-testid="stMetric"] {background:#142433; border:1px solid #28404e; padding:18px; border-radius:12px;}
[data-testid="stMetricLabel"] {color:#a9bac6;}
h1 {letter-spacing:-1.3px;}
.hero {padding:25px 30px; border:1px solid #335261; border-radius:16px;
background:linear-gradient(120deg,#142f3b,#11202c); margin-bottom:24px;}
.eyebrow {font-size:12px;letter-spacing:3px;color:#5ee4c1;font-weight:700;}
.hero p {color:#b5c7d2;margin-bottom:0;}
</style>''', unsafe_allow_html=True)

with st.sidebar:
    st.markdown('## ◈ HONEYTRAP')
    st.caption('AUTONOMOUS DECEPTION AGENT')
    st.divider()
    st.markdown('**Local demonstration**')
    st.code(f'ssh demo@127.0.0.1 -p {config.port}', language='bash')
    st.caption('Default demo password: demo123. A configured password overrides this.')
    st.markdown('**Model**')
    st.code(config.model, language=None)
    if st.button('Check Ollama', use_container_width=True):
        ok, details = Ollama(config).status()
        st.session_state['model_health'] = (ok, details)
    if 'model_health' in st.session_state:
        ok, details = st.session_state['model_health']
        (st.success if ok else st.warning)('Model available' if ok else 'Model unavailable — fallback enabled')
        st.caption(details)
    st.divider()
    st.caption('Commands are text. Files are virtual. Decoy credentials are fictional.')
    st.caption('ATT&CK labels are heuristic candidates, not attribution. Times are shown in UTC.')

st.markdown('''<div class="hero"><div class="eyebrow">LIVE DECEPTION OBSERVATORY</div>
<h1>Watch the story unfold.</h1><p>A virtual server, adaptive decoys, and a traceable view of every interaction.</p></div>''', unsafe_allow_html=True)


@st.fragment(run_every='3s')
def live():
    sessions = store.query('SELECT * FROM sessions ORDER BY started_at DESC LIMIT 200')
    totals = store.query('''SELECT COUNT(*) AS total, SUM(status='active') AS active FROM sessions''')[0]
    counts = store.query('''SELECT COUNT(*) AS commands, COALESCE(AVG(latency_ms),0) AS latency,
        COALESCE(SUM(source IN ('ai','ai-cache')),0) AS ai FROM commands''')[0]
    bait_count = store.query("SELECT COUNT(*) AS n FROM bait_events WHERE action='accessed'")[0]['n']
    cols = st.columns(5)
    for col, label, value in zip(cols, ['Sessions', 'Active now', 'Commands captured', 'Decoy reads', 'Mean response'],
                               [totals['total'], totals['active'] or 0, counts['commands'], bait_count, f"{counts['latency']:.0f} ms"]):
        col.metric(label, value)
    st.caption('Refreshes every 3 seconds · Persistent SQLite event trail · Up to 4 simultaneous SSH connections')
    if not sessions:
        st.info('Ready for your first session. Connect using the SSH command in the sidebar, or run the included demo script.')
        st.markdown('### A five-minute demonstration')
        st.code('whoami\nuname -a\ncd /opt/atlas\nls -la\ncat .env\nps aux\nexit', language='bash')
        return
    labels = {s['id']: f"{s['id'][:8]} · {s['username']}@{s['client_ip']} · {s['status']} · {s['started_at'][:19]} UTC" for s in sessions}
    selected = st.selectbox('Inspect a session', list(labels), format_func=labels.get, key='selected_session')
    commands = store.query('SELECT * FROM commands WHERE session_id=? ORDER BY id', (selected,))
    baits = store.query('SELECT * FROM bait_events WHERE session_id=? ORDER BY id', (selected,))
    findings = store.query('SELECT * FROM findings WHERE session_id=? ORDER BY id', (selected,))
    tabs = st.tabs(['Session replay', 'Decoy activity', 'Threat evidence', 'Performance', 'All sessions'])
    with tabs[0]:
        left, right = st.columns([3, 1])
        with left:
            st.markdown('### Terminal transcript')
            if not commands:
                st.info('Connected. Waiting for the first command…')
            transcript = '\n'.join(f"demo@atlas-staging:{r['cwd_before']}$ {r['command']}\n{r['output'].rstrip()}" for r in commands)
            st.code(transcript or '(no commands yet)', language='text')
        with right:
            st.markdown('### Session signals')
            st.metric('Commands', len(commands))
            st.metric('AI / cached responses', sum(r['source'] in ('ai', 'ai-cache') for r in commands))
            st.metric('Fallback responses', sum(r['source'] == 'fallback' for r in commands))
            st.metric('Candidate techniques', len({f['technique_id'] for f in findings}))
            st.download_button('Export session JSON', store.export(selected), file_name=f'honeytrap-{selected[:8]}.json', mime='application/json', key=f'export-{selected}')
        if commands:
            st.dataframe(pd.DataFrame(commands)[['command', 'source', 'latency_ms', 'exit_code', 'cwd_after']], hide_index=True, use_container_width=True)
    with tabs[1]:
        st.markdown('### Adaptive bait audit')
        st.caption('Created when a configured location is explored; contents remain stable for that session.')
        if baits:
            st.dataframe(pd.DataFrame(baits)[['timestamp', 'path', 'action', 'content_hash']], hide_index=True, use_container_width=True)
        else:
            st.info('No decoy interactions yet. Try: cd /opt/atlas, then cat .env')
    with tabs[2]:
        st.markdown('### Explainable ATT&CK candidates')
        st.caption('Confidence describes the command-to-technique match, not confidence that the person is malicious.')
        if findings:
            st.dataframe(pd.DataFrame(findings)[['technique_id', 'technique', 'tactic', 'evidence', 'confidence']], hide_index=True, use_container_width=True)
        else:
            st.info('No command patterns matched the prototype rules.')
    with tabs[3]:
        st.markdown('### Response path and latency')
        if commands:
            frame = pd.DataFrame(commands)
            st.bar_chart(frame[['source']].value_counts().rename('Responses').reset_index(), x='source', y='Responses', color='#5ee4c1')
            st.line_chart(frame.reset_index().rename(columns={'index': 'Command index'}), x='Command index', y='latency_ms', color='#5ee4c1')
            errors = frame[frame['ai_error'] != ''][['command', 'ai_error']]
            if not errors.empty:
                st.warning('Some requests used a safe fallback. Details below.')
                st.dataframe(errors, hide_index=True, use_container_width=True)
        else:
            st.info('Latency measurements appear after the first command.')
    with tabs[4]:
        st.dataframe(pd.DataFrame(sessions), hide_index=True, use_container_width=True)
        auth = store.query('SELECT timestamp,client_ip,username,accepted FROM auth_events ORDER BY id DESC LIMIT 50')
        with st.expander('Recent authentication attempts (passwords are never stored)'):
            st.dataframe(auth, hide_index=True, use_container_width=True)

live()
