"""Unit tests for Job Lease TTL extensions and large artifact uploads (bounty #2964)."""

import time
import pytest
from src.storage.lease import LeaseState, JobLease, LeaseManager


def test_job_lease_expiration_and_renewal():
    lease = JobLease(job_id="job-1", worker_id="worker-a", ttl_seconds=1)
    assert not lease.is_expired()
    assert lease.state == LeaseState.ACQUIRED

    # Renew lease before expiration
    assert lease.renew(extension_seconds=5)
    assert lease.renew_count == 1
    assert not lease.is_expired()

    # Wait for expiration
    time.sleep(1.1)
    # The renewal added 5 seconds, so it shouldn't be expired yet!
    assert not lease.is_expired()


def test_lease_manager_prevent_duplicate_execution():
    manager = LeaseManager()

    # Worker A acquires lease for job-1
    lease_a = manager.acquire_lease(job_id="job-1", worker_id="worker-a", ttl_seconds=1)
    assert lease_a is not None

    # Worker B tries to acquire lease for job-1 -> should fail because Worker A has active lease
    lease_b = manager.acquire_lease(job_id="job-1", worker_id="worker-b", ttl_seconds=1)
    assert lease_b is None

    # Worker A starts uploading
    assert manager.start_artifact_upload(job_id="job-1", worker_id="worker-a")

    # Worker A extends lease because upload is taking time
    assert manager.renew_lease_during_upload(job_id="job-1", worker_id="worker-a", extension_seconds=5)

    # After extension, even if original TTL (1s) elapsed, Worker B still cannot acquire lease
    time.sleep(1.1)
    lease_b_retry = manager.acquire_lease(job_id="job-1", worker_id="worker-b", ttl_seconds=2)
    assert lease_b_retry is None

    # Worker A completes the upload successfully
    assert manager.complete_job(job_id="job-1", worker_id="worker-a")

    # Once completed, Worker B still cannot acquire or process it (duplicate execution prevented)
    lease_b_final = manager.acquire_lease(job_id="job-1", worker_id="worker-b", ttl_seconds=2)
    assert lease_b_final is None


def test_lease_renewal_metrics_emission():
    manager = LeaseManager()

    # Acquire lease
    manager.acquire_lease(job_id="job-2", worker_id="worker-c", ttl_seconds=5)
    manager.start_artifact_upload(job_id="job-2", worker_id="worker-c")

    # Renew during upload
    assert manager.renew_lease_during_upload(job_id="job-2", worker_id="worker-c", extension_seconds=10)

    # Check metrics
    metrics = manager.get_metrics()
    assert metrics["renewals_triggered"] == 1
    assert metrics["successful_renewals"] == 1
    assert metrics["expired_leases"] == 0


def test_expired_uploads_recovery_path():
    manager = LeaseManager()

    # Acquire lease with ultra short TTL
    manager.acquire_lease(job_id="job-3", worker_id="worker-d", ttl_seconds=1)
    manager.start_artifact_upload(job_id="job-3", worker_id="worker-d")

    # Let the lease expire
    time.sleep(1.2)

    # Run recovery to reclaim expired upload
    expired_jobs = manager.recover_expired_uploads()
    assert "job-3" in expired_jobs

    # Now that it has been recovered/reclaimed, a new worker can safely pick it up for retry
    new_lease = manager.acquire_lease(job_id="job-3", worker_id="worker-e", ttl_seconds=5)
    assert new_lease is not None
    assert new_lease.worker_id == "worker-e"
