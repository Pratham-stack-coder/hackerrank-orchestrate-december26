"""Generate, verify and package the three challenge uploads without editing output rows."""
import subprocess,sys,zipfile,tempfile,shutil,hashlib,json,datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def run(script,cwd=ROOT):
    subprocess.run([sys.executable,str(script)],cwd=cwd,check=True)
def main():
    run(ROOT/'code/main.py')
    run(ROOT/'code/evaluation/main.py')
    run(ROOT/'code/evaluation/samples.py')
    assert all(r['allocation_match'] for r in json.loads((ROOT/'code/evaluation/sample_results.json').read_text())), 'Sample allocation regression'
    run(ROOT/'code/evaluation/semantic.py')
    ev=ROOT/'code/evaluation'
    (ev/'usage_report.md').write_text('# Scored run usage\n\nModel/API calls: 0. Input tokens: 0. Output tokens: 0. Runtime model cost: USD 0.\n\nThe scored generator is deterministic Python using SQLite and cached creative observations. Development used ChatGPT tools including visual inspection. Development tokens and costs are unavailable and are not represented as zero. Execution records are deterministic records, not hidden reasoning or coding-session exports.\n')
    hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((ROOT/'dataset').rglob('*')) if p.is_file()}
    (ev/'input_manifest.json').write_text(json.dumps(hashes,indent=2)+'\n')
    now=datetime.datetime.now(datetime.timezone.utc).isoformat()
    note='No complete native coding-session export is available to this build. The local coding environment disconnected before packaging. Earlier local log entries are not available to the remote build. The active conversation cannot be exported as a finished session yet. No transcript or private reasoning has been fabricated. This omission is disclosed under agent_trace_instructions.md, Other tools and hosted chats. Replace this disclosure with available public session exports before final submission if the platform requires them.'
    (ev/'readiness.md').write_text('# Readiness\n\nThis build runs independent scored checks, sample allocation regression, archive integrity checks and a clean-extraction reproduction. See evaluation.md for exact coverage. No official score or acceptance is claimed.\n\nTranscript limitation: '+note+'\n')
    log=ROOT/'log.txt'
    with log.open('a',encoding='utf-8') as f:
        f.write(f'\n## {now} BUILD SESSION START\n\ntool=Python submission builder\nModel: not applicable to deterministic build; development runtime identifier unavailable in build.\nRepo Root: '+str(ROOT)+f'\n\n## {now} Submission preparation summary\n\nUser Prompt:\ncomplete the full submission\n\nAgent Response Summary:\nPrepared deterministic campaign decisions, current placement clearances using inspected media, signed-finance projections, completed comparison arms and test feasibility calculations. This entry is a build summary, not a verbatim session export.\n\nActions:\n- Generated output through code/main.py.\n- Ran scored evaluator and sample allocation checks.\n- Packaged source, reports, deterministic execution records and transcript limitation disclosure.\n\nContext:\ntool=Python submission builder\n'+note+'\n')
    with zipfile.ZipFile(ROOT/'agent-trace.zip','w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('agent-trace/codex/EXPORT_UNAVAILABLE.txt',note+'\n')
    with zipfile.ZipFile(ROOT/'chat_transcript.zip','w',zipfile.ZIP_DEFLATED) as z:
        z.write(log,'log.txt');z.write(ROOT/'agent-trace.zip','agent-trace.zip')
    with zipfile.ZipFile(ROOT/'code.zip','w',zipfile.ZIP_DEFLATED) as z:
        for p in sorted((ROOT/'code').rglob('*')):
            if p.is_file() and '__pycache__' not in p.parts and p.suffix not in ['.pyc','.zip']:
                z.write(p,str(p.relative_to(ROOT)))
        z.write(ROOT/'code/README.md','README.md')
        z.write(ROOT/'code/requirements.txt','requirements.txt')
    with tempfile.TemporaryDirectory() as tmp:
        clean=Path(tmp)
        with zipfile.ZipFile(ROOT/'code.zip') as z:
            assert z.testzip() is None;z.extractall(clean)
        (clean/'dataset').symlink_to(ROOT/'dataset',target_is_directory=True)
        run(clean/'code/main.py',clean)
        assert (clean/'output.csv').read_bytes()==(ROOT/'output.csv').read_bytes(),'Clean reproduction differs'
        run(clean/'code/evaluation/main.py',clean)
    for name in ['code.zip','chat_transcript.zip','agent-trace.zip']:
        with zipfile.ZipFile(ROOT/name) as z:assert z.testzip() is None
    manifest={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in ['code.zip','output.csv','chat_transcript.zip']}
    (ROOT/'submission_manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print('PACKAGED: code.zip, output.csv, chat_transcript.zip; clean reproduction identical.')
    print('DISCLOSURE: native coding-session exports unavailable; see log.txt.')
if __name__=='__main__':main()
