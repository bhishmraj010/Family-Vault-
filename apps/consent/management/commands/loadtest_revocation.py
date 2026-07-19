"""
Day 34: Load test for FR-2.4 (consent revocation, immediate effect).

Creates N already-granted ConsentRecords — each for its OWN subject
(FamilyMember), so every revocation and gate-check pair is fully
independent of the others — then concurrently revokes each one and
immediately re-reads its feature gate, verifying the gate closes on
the very next read with zero staleness, even under concurrent load.

(An earlier version of this command mistakenly gave all N consents
the SAME subject; since get_feature_gates() checks "does this subject
have ANY granted consent of this type", revoking one of many still
left the gate open because the other 99 were still granted. That was
a test-design bug, not a product bug — fixed by giving each consent
its own subject below.)

Usage:
    docker compose exec web python manage.py loadtest_revocation
    docker compose exec web python manage.py loadtest_revocation --count 200 --workers 20
"""
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed

from django.core.management.base import BaseCommand
from django.db import connection

from apps.accounts.models import Family, FamilyMember, User
from apps.consent.models import ConsentRecord
from apps.consent.services import get_feature_gates


class Command(BaseCommand):
    help = "Load test consent revocation for immediate-effect guarantees (FR-2.4)."

    def add_arguments(self, parser):
        parser.add_argument("--count", type=int, default=100, help="Number of consent records to revoke")
        parser.add_argument("--workers", type=int, default=10, help="Concurrent threads")

    def handle(self, *args, **options):
        count = options["count"]
        workers = options["workers"]

        self.stdout.write(f"Setting up {count} granted consent records (one subject each)...")
        family, admin_user, subject_members = self._setup_fixtures(count)
        consent_ids = self._create_granted_consents(family, admin_user, subject_members)
        self.stdout.write(self.style.SUCCESS(f"Created {len(consent_ids)} granted consent records."))

        self.stdout.write(f"Revoking all {count} concurrently across {workers} threads...")
        start = time.perf_counter()

        stale_reads = []
        errors = []
        latencies = []

        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {executor.submit(self._revoke_and_check, cid): cid for cid in consent_ids}
            for future in as_completed(futures):
                cid = futures[future]
                try:
                    latency_ms, is_stale = future.result()
                    latencies.append(latency_ms)
                    if is_stale:
                        stale_reads.append(cid)
                except Exception as e:
                    errors.append((cid, str(e)))

        total_time = time.perf_counter() - start

        self._teardown_fixtures(family)
        self._report(count, workers, total_time, latencies, stale_reads, errors)

    def _setup_fixtures(self, count):
        suffix = uuid.uuid4().hex[:8]
        admin_user = User.objects.create_user(username=f"loadtest_admin_{suffix}", password="x")
        family = Family.objects.create(name=f"LoadTestFamily_{suffix}", created_by=admin_user)
        FamilyMember.objects.create(family=family, user=admin_user, role=FamilyMember.Role.ADMIN)

        # One separate subject (its own User + FamilyMember) per consent
        # record, so each revoke/gate-check pair is fully independent —
        # this is what makes the "immediacy" check meaningful rather
        # than confounded by other still-granted consents on the same
        # subject.
        subject_users = User.objects.bulk_create([
            User(username=f"loadtest_subject_{suffix}_{i}") for i in range(count)
        ])
        subject_members = FamilyMember.objects.bulk_create([
            FamilyMember(family=family, user=u, role=FamilyMember.Role.MEMBER) for u in subject_users
        ])
        return family, admin_user, subject_members

    def _create_granted_consents(self, family, admin_user, subject_members):
        consents = [
            ConsentRecord(
                family=family,
                subject_member=member,
                consent_type=ConsentRecord.ConsentType.VOICE,
                status=ConsentRecord.Status.GRANTED,
                granted_by=admin_user,
            )
            for member in subject_members
        ]
        ConsentRecord.objects.bulk_create(consents)
        return list(
            ConsentRecord.objects.filter(family=family, subject_member__in=subject_members)
            .values_list("id", flat=True)
        )

    def _revoke_and_check(self, consent_id):
        """
        Revokes one consent record, then immediately re-fetches the
        feature gate for its (unique) subject. Returns
        (latency_ms, is_stale) — is_stale=True would mean the gate
        still reported the consent as active right after revocation
        committed, which should never happen.
        """
        # Each thread needs its own DB connection — Django connections
        # aren't safe to share across threads.
        connection.close()

        t0 = time.perf_counter()
        consent = ConsentRecord.objects.select_related("subject_member").get(id=consent_id)
        consent.transition_to(ConsentRecord.Status.REVOKED, detail="load test")

        gates = get_feature_gates(consent.subject_member)
        latency_ms = (time.perf_counter() - t0) * 1000

        is_stale = gates["voice_chat_enabled"] is True
        return latency_ms, is_stale

    def _teardown_fixtures(self, family):
        # Consent records are intentionally left in place (SET_NULL on
        # delete anonymizes them, per Day 26) — deleting the family is
        # enough cleanup and exercises that deletion path too.
        family.delete()

    def _report(self, count, workers, total_time, latencies, stale_reads, errors):
        self.stdout.write("")
        self.stdout.write(self.style.MIGRATE_HEADING("=== Load Test Results: Consent Revocation Immediacy ==="))
        self.stdout.write(f"Records revoked:     {count}")
        self.stdout.write(f"Concurrency:         {workers} threads")
        self.stdout.write(f"Total wall time:     {total_time:.3f}s")
        self.stdout.write(f"Throughput:          {count / total_time:.1f} revokes/sec")

        if latencies:
            latencies.sort()
            p50 = latencies[len(latencies) // 2]
            p95 = latencies[int(len(latencies) * 0.95)]
            p99 = latencies[int(len(latencies) * 0.99)] if len(latencies) > 1 else latencies[-1]
            self.stdout.write(f"Latency p50:         {p50:.1f}ms")
            self.stdout.write(f"Latency p95:         {p95:.1f}ms")
            self.stdout.write(f"Latency p99:         {p99:.1f}ms")

        self.stdout.write("")
        if stale_reads:
            self.stdout.write(self.style.ERROR(
                f"FAIL: {len(stale_reads)} stale read(s) detected — gate reported "
                f"active state immediately after revocation. IDs: {stale_reads[:10]}"
            ))
        else:
            self.stdout.write(self.style.SUCCESS(
                "PASS: zero stale reads — every revocation closed its feature gate immediately."
            ))

        if errors:
            self.stdout.write(self.style.ERROR(f"\n{len(errors)} error(s) occurred:"))
            for cid, err in errors[:10]:
                self.stdout.write(f"  {cid}: {err}")