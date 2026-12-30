"""Loop-only tests; concrete owner/ledger integration is separately tested."""
import asyncio
from dataclasses import replace
from types import SimpleNamespace
import pytest
import test_sdk_child_choice as choice
from sdk_execution import runtime
from sdk_execution.coordinator import ChildLeadCoordinator
from sdk_execution.coordination import child_coordination_payload
from sdk_execution.contracts import json_text


def fixture(monkeypatch, *, actions=None, drift=False, missing_receipt=False, swallow_cancel=False):
    assignment=SimpleNamespace(child_id="child",coordinator_binding="host-fixture",
        child_work_item="fixture-item",scope=("fixture scope",),request_ids=("first","second"),
        required_request_ids=("first","second"),task_depth=1,assignment_sha256="a"*64)
    requests={key:replace(choice.base.inner_request(),external_dispatch_id=key+"-dispatch",
        external_evidence_run_id=key+"-evidence",artifact_id=key) for key in assignment.request_ids}
    completed={}
    attempted={}
    calls=[]
    class Authority:
        def resolve_child(self,child_id):return assignment
        def assert_child_current(self,a,effect):
            assert a is assignment
            calls.append(effect)
        def resolve(self,key):return requests[key]
        def attach_executors(self,executors):pass
        def attach_decision_worker(self,a,worker,payload):pass
        def completed_requests(self,a):return dict(completed)
        def attempted_requests(self,a):return dict(attempted)
        def received_context(self,a):return {key:{"receipt":value,"result":"scanned"} for key,value in completed.items()}
        def validate_decision(self,a,req,payload):
            assert req.child_choice_json==payload
        def receive_child_result(self,a):
            assert set(completed)==set(a.required_request_ids)
            calls.append("closed")
            return "archived-child"
        async def cancel_child(self,a):
            calls.append("cancelled")
            return {"status":"cancellation-requested","settled":False}
    authority=Authority()
    executors={key:object.__new__(runtime.SdkReviewExecutor) for key in requests}
    for key,obj in executors.items():obj.test_request=requests[key]
    monkeypatch.setattr(runtime.SdkReviewExecutor,"validate_request",lambda self:self.test_request)
    async def execute(self,request):
        key=next(key for key,value in requests.items() if value==request)
        calls.append("execute:"+key)
        if swallow_cancel:
            asyncio.current_task().cancel()
            try:
                await asyncio.sleep(0)
            except asyncio.CancelledError:
                pass  # Concrete process draining may return retained evidence.
        attempted[key]={"runId":request.external_dispatch_id,"status":"blocked" if missing_receipt else "completed"}
        if not missing_receipt:completed[key]={"runId":request.external_evidence_run_id}
        return SimpleNamespace(request=request,status="completed")
    monkeypatch.setattr(runtime.SdkReviewExecutor,"execute",execute)
    remaining=iter(actions or [("execute","second"),("execute","first"),("finish",None)])
    def factory(a,payload):
        req=choice.base.request()
        req=replace(req,child_choice_json=payload,
            prompt=child_coordination_payload(req.operation_id,req.system_instructions,payload))
        worker=object.__new__(runtime.SdkCoordinationWorker)
        worker.test_request=req
        worker.test_intent=choice.intent(req,*next(remaining))
        return worker
    async def decide(self,req):
        if drift:
            completed["first"]={"runId":"changed-during-model"}
            attempted["first"]={"runId":"changed-launch"}
        return SimpleNamespace(result=SimpleNamespace(intent_json=self.test_intent))
    monkeypatch.setattr(runtime.SdkCoordinationWorker,"__call__",decide)
    loop=ChildLeadCoordinator(child_id="child",authority=authority,decision_factory=factory,executors=executors)
    return loop,calls


def test_real_choice_order_then_child_owner_close(monkeypatch):
    loop,calls=fixture(monkeypatch)
    assert asyncio.run(loop.run())=="archived-child"
    assert [x for x in calls if x.startswith("execute:")]==["execute:second","execute:first"]
    assert calls[-1]=="closed"
    with pytest.raises(ValueError,match="already consumed"):asyncio.run(loop.run())


def test_changed_state_after_decision_cannot_delegate(monkeypatch):
    loop,calls=fixture(monkeypatch,drift=True)
    with pytest.raises(ValueError,match="state changed"):asyncio.run(loop.run())
    assert not any(x.startswith("execute:") for x in calls)


def test_uncertain_result_stops_no_retry_no_close(monkeypatch):
    loop,calls=fixture(monkeypatch,missing_receipt=True)
    result=asyncio.run(loop.run())
    assert result["status"]=="needs-reconciliation"
    assert [x for x in calls if x.startswith("execute:")]==["execute:second","execute:first"]
    assert "closed" not in calls


def test_cancel_intent_reaches_async_owner_without_delegation(monkeypatch):
    loop,calls=fixture(monkeypatch,actions=[("cancel",None)])
    assert asyncio.run(loop.run())=={"status":"cancellation-requested","settled":False}
    assert calls[-1]=="cancelled"
    assert not any(x.startswith("execute:") for x in calls)


def test_drained_executor_cannot_swallow_parent_cancellation_and_continue(monkeypatch):
    loop,calls=fixture(monkeypatch,swallow_cancel=True)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(loop.run())
    assert [x for x in calls if x.startswith("execute:")]==["execute:second"]
    assert calls[-1]=="cancelled" and "closed" not in calls


@pytest.mark.parametrize("boundary", ["finish", "archived", "reconciliation"])
def test_synchronous_child_cancellation_withholds_reply(monkeypatch, boundary):
    loop, calls = fixture(monkeypatch, missing_receipt=boundary == "reconciliation")
    current = loop._authority.assert_child_current
    receive = loop._authority.receive_child_result
    replies = []

    def check(assignment, effect):
        current(assignment, effect)
        if set(loop.results) == set(assignment.required_request_ids):
            if ((boundary == "finish" and effect == "child_decision_received")
                    or (boundary == "reconciliation" and effect == "child_state")):
                asyncio.current_task().cancel()

    def archive(assignment):
        result = receive(assignment)
        if boundary == "archived":
            asyncio.current_task().cancel()
        return result

    async def consume():
        # The same caller can use the reply before asyncio delivers cancellation.
        replies.append(await loop.run())

    monkeypatch.setattr(loop._authority, "assert_child_current", check)
    monkeypatch.setattr(loop._authority, "receive_child_result", archive)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(consume())
    assert replies == []
    assert calls.count("closed") == int(boundary == "archived")
    assert calls.count("cancelled") == int(boundary != "archived")
    assert [x for x in calls if x.startswith("execute:")] == ["execute:second", "execute:first"]


def test_cancelled_lost_child_reply_cannot_start_another_decision(monkeypatch):
    loop, calls = fixture(monkeypatch)
    execute = runtime.SdkReviewExecutor.execute

    async def lose_reply(executor, request):
        await execute(executor, request)
        asyncio.current_task().cancel()
        raise ConnectionError("reply lost after receiving")

    monkeypatch.setattr(runtime.SdkReviewExecutor, "execute", lose_reply)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(loop.run())
    assert [x for x in calls if x.startswith("execute:")] == ["execute:second"]
    assert len(loop.decisions) == calls.count("cancelled") == 1
    assert not loop.results and "closed" not in calls


@pytest.mark.parametrize("unavailable, explicit", [("authority", True), ("ledger", False)])
def test_failed_receipt_observation_keeps_original_executor_failure(monkeypatch, unavailable, explicit):
    loop, calls = fixture(monkeypatch)
    failure = ConnectionError("executor reply lost")
    transport = OSError("connection closed")
    observation = RuntimeError("private receipt detail")
    attempted = []

    async def execute(executor, request):
        attempted.append(request)
        try:
            raise transport
        except OSError:
            if explicit:
                raise failure from transport
            raise failure

    current = loop._authority.assert_child_current
    ledger = loop._authority.attempted_requests

    def check(assignment, effect):
        if unavailable == "authority" and effect == "child_result_failed":
            raise observation
        return current(assignment, effect)

    def read(assignment):
        if unavailable == "ledger" and attempted:
            raise observation
        return ledger(assignment)

    monkeypatch.setattr(runtime.SdkReviewExecutor, "execute", execute)
    monkeypatch.setattr(loop._authority, "assert_child_current", check)
    monkeypatch.setattr(loop._authority, "attempted_requests", read)
    with pytest.raises(ConnectionError) as caught:
        asyncio.run(loop.run())
    assert caught.value is failure
    assert failure.__context__ is transport
    assert failure.__cause__ is (transport if explicit else None)
    assert failure.__notes__ == ["Child receipt observation also failed: RuntimeError"]
    assert len(attempted) == 1 and "closed" not in calls


def test_failed_subtree_cleanup_does_not_replace_caller_cancellation(monkeypatch):
    loop, calls = fixture(monkeypatch)
    settlement = RuntimeError("subtree settlement unconfirmed")
    cancelled = []
    cleanup = []

    async def scenario():
        started = asyncio.Event()

        async def execute(executor, request):
            started.set()
            try:
                await asyncio.Future()
            except asyncio.CancelledError as original:
                cancelled.append(original)
                raise

        async def cancel_child(assignment):
            cleanup.append(assignment.child_id)
            raise settlement

        monkeypatch.setattr(runtime.SdkReviewExecutor, "execute", execute)
        monkeypatch.setattr(loop._authority, "cancel_child", cancel_child)
        task = asyncio.create_task(loop.run())
        await asyncio.wait_for(started.wait(), timeout=2)
        task.cancel("caller disconnected")
        with pytest.raises(asyncio.CancelledError) as caught:
            await task
        assert task.cancelled() and cancelled == [caught.value]
        assert caught.value.__context__ is None
        assert caught.value.__notes__ == ["Child cancellation settlement also failed: RuntimeError"]

    asyncio.run(scenario())
    assert cleanup == ["child"] and "closed" not in calls


@pytest.mark.parametrize("cancel_intent", [True, False])
def test_interrupted_child_cancellation_drains_same_owner_once(monkeypatch, cancel_intent):
    actions = [("cancel", None)] if cancel_intent else None
    loop, calls = fixture(monkeypatch, actions=actions, swallow_cancel=not cancel_intent)
    receipts = []

    async def scenario():
        async def cancel_child(assignment):
            receipts.append(("started", assignment.child_id))
            if len(receipts) == 1:
                task.cancel()
                await asyncio.sleep(0)
                task.cancel()
                await asyncio.sleep(0)
            receipts.append(("settled", assignment.child_id))

        monkeypatch.setattr(loop._authority, "cancel_child", cancel_child)
        task = asyncio.create_task(loop.run())
        with pytest.raises(asyncio.CancelledError):
            await task
        assert receipts == [("started", "child"), ("settled", "child")]

    asyncio.run(scenario())
    assert "closed" not in calls
