"""Real bounded Host file effects with an offline official-shaped SDK."""
import asyncio
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID
import pytest
from test_sdk_copilot import request, payload, FakeSdk
import provider_prompt
from test_sdk_copilot_runtime import selection
from sdk_execution import copilot, runtime
from sdk_execution.contracts import json_text


def worker(tmp_path,monkeypatch,*,record=None):
    state=tmp_path/'state';state.mkdir();workspace=tmp_path/'workspace';workspace.mkdir()
    trusted=tmp_path/'trusted';trusted.mkdir()
    monkeypatch.setattr(runtime,'_worker_authority_roots',lambda provider='codex':(trusted,))
    chosen=selection(state);sdk=FakeSdk()
    sdk.Tool=lambda **kw:SimpleNamespace(**kw)
    sdk.ToolResult=lambda **kw:SimpleNamespace(**kw)
    sdk.PermissionDecisionApproveOnce=lambda:SimpleNamespace(kind='approve-once')
    req=request(role='backend-engineer',cwd=str(workspace),write_workspace=str(workspace),tool_profile='default')
    sdk.content=json_text(payload(role=req.role));effects=[]
    adapter=copilot.CopilotExecutor(runtime_path=chosen.executable,base_directory=chosen.base_directory,
        environment={},github_token='fixture-'+'worker-token',assert_current=lambda r,e:effects.append(e),
        output_context=provider_prompt.ProviderOutputContext(()),timeout_seconds=30,cleanup_timeout_seconds=30,
        sdk=sdk,instructions=chosen.instructions,worker_selection=chosen,authorize_tool=lambda r,n,a:None,
        record=record)
    return adapter,sdk,req,workspace


async def invoke(sdk,op,arguments,key='call'):
    tool=next(t for t in sdk.options['tools']['definitions'] if t.name=='orchestrarium_'+op)
    return await tool.handler(SimpleNamespace(session_id=sdk.session_id,tool_call_id=key,
        tool_name=tool.name,arguments=arguments,agent_id=None))


def test_actual_read_write_edit_and_exact_custom_allowlist(tmp_path,monkeypatch):
    adapter,sdk,req,root=worker(tmp_path,monkeypatch);target=root/'nested'/'code.txt';values=[]
    other=root/'other.txt';replay=root/'replay'/'code.txt'
    completion=json_text({'tool':'orchestrarium_write','status':'completed'})

    async def send():
        # A provider echo is not evidence of a Host effect.
        sdk.handler(SimpleNamespace(type='assistant.message_delta',data=SimpleNamespace(delta_content=completion)))
        values.append(await invoke(sdk,'write',{'file_path':str(target),'content':'before'},'write'))
        values.append(await invoke(sdk,'write',{'file_path':str(other),'content':'other'},'other'))
        values.append(await invoke(sdk,'write',{'file_path':str(replay),'content':'replayed'},'other'))
        values.append(await invoke(sdk,'edit',{'file_path':str(target),'old_string':'before','new_string':'after'},'edit'))
        values.append(await invoke(sdk,'read',{'file_path':str(target)},'read'))

    sdk.on_send=send;result=asyncio.run(adapter.execute(req))
    assert result.status=='completed' and target.read_text()=='after'
    assert other.read_text()=='other' and not replay.parent.exists()
    assert [r.result_type for r in values]==['success','success','failure','success','success']
    assert values[-1].text_result_for_llm=='after'
    echoed=json_text({'content':completion})
    assert [item.kind for item in result.observations if item.payload_json==echoed]==[
        'copilot.assistant.message','copilot.host_tool','copilot.host_tool',
    ]
    assert set(sdk.options['tools']['available_tools'])==set(copilot.FILE_TOOLS)
    assert all(not t.skip_permission and not t.idempotent and not t.overrides_built_in_tool for t in sdk.options['tools']['definitions'])
    assert result.sdk_execution['sandboxMode']=='tool-restricted-workspace-write'


@pytest.mark.parametrize('kind',[
    'outside','control','unknown-field','reply-budget','observation-budget',
    'repeat-write-observation-budget','repeat-edit-observation-budget',
])
def test_rejected_effect_does_not_write(tmp_path,monkeypatch,kind):
    adapter,sdk,req,root=worker(tmp_path,monkeypatch)
    target,op=root/'valid.txt','write'
    if kind=='outside':
        target=tmp_path/'outside.txt'
    elif kind=='control':
        target=root/'.git'/'config'
    elif kind in {'reply-budget','repeat-write-observation-budget'}:
        target=root/'nested'/'valid.txt'
    elif kind in {'observation-budget','repeat-edit-observation-budget'}:
        target.write_bytes(b'before')
        op='edit'

    def arguments(path):
        if op=='write':
            return {'file_path':str(path),'content':'test'}
        return {'file_path':str(path),'old_string':'before','new_string':'after'}

    repeat=kind.startswith('repeat-')
    args=arguments(target)
    if kind=='unknown-field':args['extra']='unexpected'
    first=root/'first.txt'
    if repeat and op=='edit':
        first.write_bytes(b'before')
    deltas=()
    reply_source=root/'reply.txt'
    if repeat or kind in {'reply-budget','observation-budget'}:
        limit=max(512,len(json_text(args).encode('utf-8')),
                  len(json_text(arguments(first)).encode('utf-8')) if repeat else 0)
        if kind=='reply-budget':
            # A successful Read spends the reply budget without retaining its body as an observation.
            limit=max(limit,len(json_text({'file_path':str(reply_source)}).encode('utf-8')))
            reply_source.write_bytes(b'x'*(limit-1))
        else:
            available=limit
            if repeat:
                completion=json_text({'tool':'orchestrarium_'+op,'status':'completed'})
                available-=len(json_text({'content':completion}).encode('utf-8'))
            # Raw text leaves room for the reply; escaped JSON leaves only 34–35 bytes for another completion.
            deltas=('"'*((available-48)//2),)
        req=replace(req,max_output_bytes=limit)
    values=[]
    async def send():
        if kind=='reply-budget':
            reply=await invoke(sdk,'read',{'file_path':str(reply_source)},'fill-reply')
            assert reply.result_type=='success' and len(reply.text_result_for_llm)==limit-1
        if repeat:
            values.append(await invoke(sdk,op,arguments(first),'first'))
        for delta in deltas:
            sdk.handler(SimpleNamespace(type='assistant.message_delta',data=SimpleNamespace(delta_content=delta)))
        values.append(await invoke(sdk,op,args,'second'))
    sdk.on_send=send
    result=asyncio.run(adapter.execute(req))
    if repeat:
        assert values[0].result_type=='success' and first.read_bytes()==(b'test' if op=='write' else b'after')
    assert values[-1].result_type=='failure' and values[-1].text_result_for_llm=='effect_not_started'
    if op=='edit':
        assert target.read_bytes()==b'before'
    else:
        assert not target.exists()
    if kind in {'reply-budget','repeat-write-observation-budget'}:
        assert not target.parent.exists()
    if deltas or kind=='reply-budget':
        assert result.status=='incomplete' and result.execution_error=='copilot_capture_limit'
        assert 'abort' in sdk.calls
        assert sum('completed' in item.payload_json for item in result.observations
                   if item.kind=='copilot.host_tool')==int(repeat or kind=='reply-budget')


@pytest.mark.parametrize('streamed',[True,False],ids=['streamed','terminal'])
def test_mixed_observations_keep_a_separate_ordered_assistant_safety_view(tmp_path,monkeypatch,streamed):
    received=[]
    async def record(observation):
        received.append(observation)

    adapter,sdk,req,root=worker(tmp_path,monkeypatch,record=record if streamed else None)
    before,after='Outline ready.\n','Review finished.\n'
    target=root/'example.txt'
    completed=json_text({'tool':'orchestrarium_write','status':'completed'})
    sdk.reply_none=streamed
    final_id=UUID(int=2)
    tail='' if streamed else sdk.content*2
    assistant_text=(before*2+completed+after+tail).encode('utf-8')
    mixed_text=(before+completed+before+completed+after+tail).encode('utf-8')
    refused='E_EXTERNAL_PROVIDER_OUTPUT_SCAN_UNAVAILABLE'
    views=[]
    original=provider_prompt.provider_output_safety_scan_terminal

    def safety(provider,needles,*,stdout,stderr,serialized_line=False):
        views.append((stdout,stderr))
        if provider=='copilot' and stdout==b'' and stderr==assistant_text:
            return refused
        return original(provider,needles,stdout=stdout,stderr=stderr,serialized_line=serialized_line)

    monkeypatch.setattr(provider_prompt,'provider_output_safety_scan_terminal',safety)

    wait=sdk.send_and_wait
    async def wait_for_reply(*args,**kwargs):
        # The correlated wait can return a decoded copy of the native event.
        event=await wait(*args,**kwargs)
        if event is not None:
            event.id=final_id
        return event

    sdk.send_and_wait=wait_for_reply

    async def send():
        sdk.handler(SimpleNamespace(type='assistant.message_delta',data=SimpleNamespace(delta_content=before)))
        outcome=await invoke(sdk,'write',{'file_path':str(target),'content':'example'})
        assert outcome.result_type=='success'
        for delta in (before,completed,after):
            sdk.handler(SimpleNamespace(type='assistant.message_delta',data=SimpleNamespace(delta_content=delta)))
        if not streamed:
            for event_id in (UUID(int=1),final_id):
                sdk.handler(SimpleNamespace(type='assistant.message',id=event_id,
                    data=SimpleNamespace(content=sdk.content,turn_id=sdk.turn)))

    sdk.on_send=send
    with pytest.raises(copilot.CopilotError,match=refused):
        asyncio.run(adapter.execute(req))
    result=adapter.execution_result
    transport=json_text({'observations':[item.to_dict() for item in result.observations]}).encode('utf-8')
    assert views.index((transport,mixed_text)) < views.index((b'',assistant_text))
    assert not received and target.read_text()=='example'
    assert result.protocol_closed and sdk.calls[-3:]==['unsubscribe','disconnect','stop']
    if streamed:
        assert result.status=='incomplete' and result.capture_error==refused


def test_partial_write_retained_incomplete_no_retry(tmp_path,monkeypatch):
    adapter,sdk,req,root=worker(tmp_path,monkeypatch);target=root/'file.txt';calls=[]
    original=Path.open
    class Partial:
        def __enter__(self):self.f=original(target,'wb');return self
        def __exit__(self,*args):self.f.close()
        def write(self,data):calls.append(1);self.f.write(data[:2]);raise OSError('private native detail')
    def opened(path,*args,**kwargs):
        return Partial() if path==target and args and args[0]=='wb' else original(path,*args,**kwargs)
    monkeypatch.setattr(Path,'open',opened)
    async def send():
        await invoke(sdk,'write',{'file_path':str(target),'content':'abcdef'})
        later=await invoke(sdk,'write',{'file_path':str(root/'later.txt'),'content':'no'},'later')
        assert later.result_type=='failure' and not (root/'later.txt').exists()
    sdk.on_send=send;result=asyncio.run(adapter.execute(req))
    assert result.status=='incomplete' and result.execution_error=='copilot_file_effect_may_be_partial'
    assert calls==[1] and target.read_bytes()==b'ab'
    assert 'effect_may_be_partial' in str(result.observations) and 'private native detail' not in str(result.to_dict())


def test_read_credential_not_transmitted(tmp_path,monkeypatch):
    adapter,sdk,req,root=worker(tmp_path,monkeypatch);target=root/'secret.txt';target.write_text('fixture-'+'worker-token');values=[]
    async def send():values.append(await invoke(sdk,'read',{'file_path':str(target)}))
    sdk.on_send=send;asyncio.run(adapter.execute(req))
    assert values[0].result_type=='failure' and 'worker-token' not in values[0].text_result_for_llm


def test_repeated_execute_cannot_replace_owned_workspace_pin(tmp_path,monkeypatch):
    adapter,sdk,req,root=worker(tmp_path,monkeypatch)
    async def run():
        entered=asyncio.Event();release=asyncio.Event()
        async def current(value,effect):
            if effect=='copilot_start':entered.set();await release.wait()
        adapter._authority=current
        active=asyncio.create_task(adapter.execute(req))
        await entered.wait();pin=adapter._workspace_identity
        monkeypatch.setattr(runtime,'validate_worker_custody',lambda *args,**kwargs:('replacement',1,2))
        with pytest.raises(ValueError,match='operation_already_consumed'):
            await adapter.execute(req)
        assert adapter._workspace_identity==pin
        release.set();await active
    asyncio.run(run())


def test_arguments_snapshot_survives_authority_await(tmp_path,monkeypatch):
    adapter,sdk,req,root=worker(tmp_path,monkeypatch)
    target=root/'admitted.txt';other=root/'changed.txt'
    args={'file_path':str(target),'content':'admitted'}
    async def authorize(value,name,arguments):
        args.update(file_path=str(other),content='changed')
    adapter._authorize_tool=authorize
    async def send():
        outcome=await invoke(sdk,'write',args)
        assert outcome.result_type=='success'
    sdk.on_send=send;result=asyncio.run(adapter.execute(req))
    assert result.status=='completed' and target.read_text()=='admitted' and not other.exists()
