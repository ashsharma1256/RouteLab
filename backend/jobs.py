"""In-memory local queue. One routing worker owns the shared endpoint limiter."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from threading import Event, Lock
from uuid import UUID, uuid4

from backend import ors, towns
from backend.api import Limiter, RequestBudget
from backend.models import Results, Route, SearchRequest, SearchStatus
from backend.optimization_config import BUDGETS, OptimizationConfig
from backend.optimizer import BUDGET_STOP, QUALITY_STOP, optimize


@dataclass
class Job:
    state: SearchStatus
    owner: str | None = None
    cancel: Event = field(default_factory=Event)
    result: Results | None = None


class SearchBudget(RequestBudget):
    """Expose dispatch progress without giving the HTTP layer access to credentials."""

    def __init__(self, key, limiter, state, cancel, progress):
        super().__init__(key, state.request_budget, limiter)
        self.cancel = cancel
        self.progress = progress

    def post(self, url, payload):
        if self.cancel.is_set():
            raise ValueError("Cancelled")
        self.progress(self.phase, self.limit - self.remaining)
        if url == ors.URL:
            payload = {**payload, "instructions": True}
        return super().post(url, payload)

    def dispatch(self, url, payload):
        self.progress(self.phase, self.limit - self.remaining)
        return super().dispatch(url, payload)


def public_message(reason):
    if reason in (BUDGET_STOP, QUALITY_STOP):
        return reason
    if reason.startswith("No cycling-road start"):
        return "No cycling-road start matched inside the requested radius."
    if "429" in reason or "quota" in reason.lower():
        return "Routing service limit reached or access unavailable. Check quota and retry later."
    return "Routing service unavailable or returned an unusable response."


def route_model(feature, key):
    p = feature["properties"]
    warnings = list(dict.fromkeys(p["feasibility"]["warnings"]))
    warnings = [w.replace(key, "[redacted]") for w in warnings]
    names, complete = towns.itinerary(feature["geometry"]["coordinates"])
    steps = [{**step, "instruction": step["instruction"].replace(key, "[redacted]"),
              "road": step["road"].replace(key, "[redacted]")} for step in p.get("steps", [])]
    return Route.model_validate({**p, "towns": names, "towns_complete": complete, "steps": steps, "geometry": feature["geometry"], "warnings": warnings})


class Searches:
    def __init__(self, limiter=None, capacity=32):
        self.jobs: dict[UUID, Job] = {}
        self.lock = Lock()
        self.capacity = capacity
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="routes")
        self.limiter = limiter or Limiter()

    def submit(
        self, request: SearchRequest, owner=None
    ) -> SearchStatus:
        state = SearchStatus(id=uuid4(), status="queued", phase="queued", requests_used=0,
                             request_budget=BUDGETS[request.mode])
        with self.lock:
            if owner is not None and any(
                job.result is None
                for job in self.jobs.values()
            ):
                raise OverflowError
            if len(self.jobs) >= self.capacity:
                finished = next((k for k, v in self.jobs.items() if v.result is not None), None)
                if finished is None:
                    raise OverflowError
                del self.jobs[finished]
            job = Job(state, owner=owner)
            self.jobs[state.id] = job
            self.worker.submit(self.run, job, request)
        return state

    def inspect(self, job_id, cancel=False, owner = None):
        with self.lock:
            job = self.jobs[job_id]
            if job.owner != owner:
                raise KeyError(job_id)
            if cancel and not job.result:
                job.cancel.set()
                if job.state.status == "queued":
                    self.finish(job, "cancelled", "Cancelled before starting.")
                else:
                    job.state = job.state.model_copy(update={"status": "cancelling"})
            return job.state, job.result

    def finish(self, job, status, message, routes=None, report=None):
        report = report or {}
        warnings = [report["shortfall"]] if report.get("shortfall") else []
        if report.get("generation_issues"):
            warnings.append("Some proposals could not be routed.")
        state = job.state.model_copy(update={"status": status, "phase": "done", "message": message})
        job.result = Results(search=state, routes=routes or [], generated=report.get("total", 0),
                             feasible=report.get("feasible", 0), warnings=warnings,
                             near_duplicates=report.get("near_duplicates", 0),
                             rejection_reasons=report.get("rejection_reasons", {}))
        job.state = state

    def run(self, job, request):
        def progress(phase, used):
            with self.lock:
                job.state = job.state.model_copy(update={"phase": phase, "requests_used": used})

        def interruptible_sleep(seconds):
            if job.cancel.wait(seconds):
                raise ValueError("Cancelled")

        with self.lock:
            if job.cancel.is_set():
                return
            job.state = job.state.model_copy(update={"status": "running", "phase": "initial"})

        # Only this worker accesses the limiter, including during backoff.
        previous_sleep = self.limiter.sleep
        self.limiter.sleep = interruptible_sleep
        try:
            key = ors.api_key()
            gateway = SearchBudget(key, self.limiter, job.state, job.cancel, progress)
            config = OptimizationConfig()
            _, selected, report = optimize(request.ride(config.final_count), key, request.traffic,
                                           request.difficulty, request.mode, config, gateway=gateway)
            routes = [route_model(f, key) for f in selected]
            reason = report["termination"]
            status = "partial" if routes else "failed"
            if reason in (BUDGET_STOP, QUALITY_STOP) or reason.startswith("No cycling-road start"):
                status = "completed"
            with self.lock:
                if job.cancel.is_set():
                    self.finish(job, "cancelled", "Cancelled.", routes, report)
                else:
                    self.finish(job, status, public_message(reason), routes, report)
        except Exception:
            with self.lock:
                self.finish(job, "failed", "Search could not finish. Check local routing configuration.")
        finally:
            self.limiter.sleep = previous_sleep

    def close(self):
        with self.lock:
            for job in self.jobs.values():
                job.cancel.set()
        self.worker.shutdown(cancel_futures=True)
