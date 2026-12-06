"""Exercise reservations across independent processes on the isolated test stack."""

import json
import multiprocessing as mp
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from apps.api.openai_hybrid import PRICE_VERSION, CostLedger
from scripts.local_supabase import TEST_DIR, TEST_ID, status


def worker(operation, key, body, barrier, results):
    if barrier:
        barrier.wait(timeout=12)
    value = CostLedger("final01_test", key).call(operation, body)
    results.put((os.getpid(), body, value))


def run():
    local = status(TEST_DIR, TEST_ID)
    os.environ.update(STUDENT_SUPABASE_URL=local["API_URL"],
                      STUDENT_SUPABASE_PUBLISHABLE_KEY=local["PUBLISHABLE_KEY"])
    key = local["SERVICE_ROLE_KEY"]
    context = mp.get_context("spawn")
    queue = context.Queue()
    barrier = context.Barrier(2)
    requests = [{"request_key": str(uuid4()), "account": str(uuid4()), "digest": str(i) * 64,
                 "model_id": "gpt-6-luna", "price_date": PRICE_VERSION, "max_input": 2048, "max_output": 128}
                for i in (1, 2)]
    jobs = [context.Process(target=worker, args=("reserve", key, req, barrier, queue)) for req in requests]
    for job in jobs:
        job.start()
    observed = [queue.get(timeout=25) for _ in jobs]
    for job in jobs:
        job.join(timeout=12)
        assert job.exitcode == 0
    assert len({pid for pid, _, _ in observed}) == 2
    states = sorted(item["state"] for _, _, item in observed)
    assert states == ["busy", "reserved"]
    _, selected, _ = next(item for item in observed if item[2]["state"] == "reserved")
    ledger = CostLedger("final01_test", key)
    assert ledger.call("reserve", selected)["state"] == "duplicate"
    settlement = {name: selected[name] for name in ("request_key", "account")}
    settlement.update(input_count=123, cached_count=0, written_count=0, output_count=16, reasoning_count=0)
    finalizer = context.Process(target=worker, args=("settle", key, settlement, None, queue))
    finalizer.start()
    _, _, charged = queue.get(timeout=25)
    finalizer.join(timeout=12)
    assert finalizer.exitcode == 0 and charged == {"state": "settled", "cost_nanos": 20300}
    assert ledger.call("settle", settlement | {"input_count": 1000}) == charged
    contention = {n: concurrent_requests(key, n) for n in (5, 10, 20)}
    return {"reservation_processes": 2, "states": states, "settled_after_workers_exited": True,
            "cost_nanos": charged["cost_nanos"], "idempotent": True, "external_calls": 0,
            "additional_contention": contention}


def concurrent_requests(key, size):
    barrier = Barrier(size)
    requests = [{"request_key": str(uuid4()), "account": str(uuid4()), "digest": f"{i:064x}",
                 "model_id": "gpt-6-luna", "price_date": PRICE_VERSION, "max_input": 2048, "max_output": 128}
                for i in range(size)]

    def reserve(body):
        barrier.wait(timeout=15)
        return body, CostLedger("final01_test", key).call("reserve", body)

    with ThreadPoolExecutor(max_workers=size) as threads:
        outcomes = list(threads.map(reserve, requests))
    states = sorted(result["state"] for _, result in outcomes)
    assert states == ["busy"] * (size - 1) + ["reserved"]
    selected, _ = next((body, result) for body, result in outcomes if result["state"] == "reserved")
    outcome = CostLedger("final01_test", key).call("settle", {
        "request_key": selected["request_key"], "account": selected["account"],
        "input_count": 0, "cached_count": 0, "written_count": 0, "output_count": 0, "reasoning_count": 0,
    })
    assert outcome == {"state": "settled", "cost_nanos": 0}
    return {"reserved": 1, "busy": size - 1}


if __name__ == "__main__":
    print(json.dumps(run()))
