"""Job lease manager with TTL extension for large artifact uploads (bounty #2964).

Workers renew leases during long uploads to prevent duplicate task execution
when the lease expires before artifact upload completes.
"""

import time
import logging
from enum import Enum
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


class LeaseState(Enum):
    ACQUIRED = "acquired"
    UPLOADING = "uploading"
    COMPLETED = "completed"
    EXPIRED = "expired"


class JobLease:
    def __init__(self, job_id: str, worker_id: str, ttl_seconds: int = 30):
        self.job_id = job_id
        self.worker_id = worker_id
        self.ttl_seconds = ttl_seconds
        self.state = LeaseState.ACQUIRED
        self.acquired_at = time.time()
        self.expires_at = self.acquired_at + ttl_seconds
        self.renew_count = 0

    def is_expired(self) -> bool:
        if self.state == LeaseState.COMPLETED:
            return False
        # If the state is EXPIRED or current time has surpassed expires_at, it is expired.
        if self.state == LeaseState.EXPIRED or time.time() > self.expires_at:
            self.state = LeaseState.EXPIRED
            return True
        return False

    def renew(self, extension_seconds: Optional[int] = None) -> bool:
        """Renew the lease if it has not yet expired or completed."""
        if self.is_expired():
            logger.warning(f"Cannot renew expired lease for job {self.job_id}")
            return False
        if self.state == LeaseState.COMPLETED:
            logger.warning(f"Cannot renew completed lease for job {self.job_id}")
            return False

        ext = extension_seconds if extension_seconds is not None else self.ttl_seconds
        self.expires_at = time.time() + ext
        self.renew_count += 1
        logger.info(f"Renewed lease for job {self.job_id} by {ext}s. Expiring in {self.expires_at - time.time():.1f}s")
        return True


class LeaseManager:
    def __init__(self):
        self._leases: Dict[str, JobLease] = {}
        # Tracks expired/recovered jobs to prevent duplicate processing
        self._completed_jobs: Dict[str, str] = {} # job_id -> worker_id
        self._renewal_metrics = {
            "renewals_triggered": 0,
            "expired_leases": 0,
            "successful_renewals": 0,
        }

    def acquire_lease(self, job_id: str, worker_id: str, ttl_seconds: int = 30) -> Optional[JobLease]:
        """Acquire a lease for a job. Returns JobLease if successful, None otherwise."""
        # 1. Check if job already completed by any worker
        if job_id in self._completed_jobs:
            logger.warning(f"Job {job_id} is already completed by {self._completed_jobs[job_id]}")
            return None

        # 2. Check if there is an active lease
        existing = self._leases.get(job_id)
        if existing and not existing.is_expired():
            # If the same worker tries to re-acquire, return the active lease
            if existing.worker_id == worker_id:
                return existing
            logger.warning(f"Job {job_id} is already leased by worker {existing.worker_id}")
            return None

        # 3. Create new lease (or replace expired lease)
        lease = JobLease(job_id, worker_id, ttl_seconds)
        self._leases[job_id] = lease
        logger.info(f"Acquired lease for job {job_id} by worker {worker_id} (TTL: {ttl_seconds}s)")
        return lease

    def start_artifact_upload(self, job_id: str, worker_id: str) -> bool:
        """Mark the lease state as UPLOADING."""
        lease = self._leases.get(job_id)
        if not lease or lease.worker_id != worker_id or lease.is_expired():
            logger.warning(f"Cannot upload: Lease not found, belongs to another worker, or expired for job {job_id}")
            return False

        lease.state = LeaseState.UPLOADING
        logger.info(f"Job {job_id} entered UPLOADING state by worker {worker_id}")
        return True

    def renew_lease_during_upload(self, job_id: str, worker_id: str, extension_seconds: int = 30) -> bool:
        """Renew the lease during active uploading to extend the lease TTL."""
        self._renewal_metrics["renewals_triggered"] += 1
        lease = self._leases.get(job_id)
        if not lease or lease.worker_id != worker_id:
            logger.warning(f"Cannot renew lease for job {job_id}: lease not found or wrong worker")
            return False

        if lease.is_expired():
            self._renewal_metrics["expired_leases"] += 1
            logger.warning(f"Cannot renew lease for job {job_id}: lease has already expired")
            return False

        success = lease.renew(extension_seconds)
        if success:
            self._renewal_metrics["successful_renewals"] += 1
        return success

    def complete_job(self, job_id: str, worker_id: str) -> bool:
        """Complete the job, persisting completion status to prevent duplicate execution."""
        lease = self._leases.get(job_id)
        if not lease or lease.worker_id != worker_id:
            logger.warning(f"Cannot complete job {job_id}: no lease found or belongs to another worker")
            return False

        # Even if expired, if no other worker has claimed/completed it, we let it complete
        # but if another worker already took it over, we fail.
        if lease.is_expired():
            # Check if another lease replaced it
            active_lease = self._leases.get(job_id)
            if active_lease and active_lease != lease and not active_lease.is_expired():
                logger.error(f"Cannot complete job {job_id}: lease expired and taken over by worker {active_lease.worker_id}")
                return False

        lease.state = LeaseState.COMPLETED
        self._completed_jobs[job_id] = worker_id
        # Safe cleanup of lease mapping
        self._leases.pop(job_id, None)
        logger.info(f"Job {job_id} successfully completed by worker {worker_id}")
        return True

    def get_metrics(self) -> dict:
        """Emit lease renewal and expiration metrics."""
        return self._renewal_metrics.copy()

    def recover_expired_uploads(self) -> List[str]:
        """Find expired leases in UPLOADING state and recover them (e.g. resetting state for retry)."""
        recovered = []
        for job_id, lease in list(self._leases.items()):
            if lease.is_expired():
                logger.info(f"Recovered expired upload for job {job_id} (Worker: {lease.worker_id})")
                self._leases.pop(job_id, None)
                recovered.append(job_id)
        return recovered
