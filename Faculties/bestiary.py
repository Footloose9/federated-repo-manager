"""Bestiary — qualification and defect classification.

Qualifies successors through tests and verification. Classifies defects
and determines if work meets quality gates. No authority to apply —
only to qualify and classify.
"""
from dataclasses import dataclass
from enum import Enum
from typing import Any
from Core.events import Event, EventKind, EventBus


class DefectClass(Enum):
    """Classification of a defect."""
    CRITICAL = "critical"       # Blocks release, must fix
    MAJOR = "major"             # Significant issue, should fix
    MINOR = "minor"             # Cosmetic or minor issue
    INFORMATIONAL = "info"      # Not a defect, just info


class QualificationResult(Enum):
    """Result of qualification."""
    PASS = "pass"
    FAIL = "fail"
    CONDITIONAL = "conditional"  # Pass with known issues


@dataclass(frozen=True, slots=True)
class TestResult:
    """Individual test result."""
    name: str
    passed: bool
    details: dict | None = None


@dataclass(frozen=True, slots=True)
class Qualification:
    """Qualification outcome."""
    subject: str
    result: QualificationResult
    test_results: list[TestResult]
    defects: list[DefectClass]
    notes: str = ""


class Bestiary:
    """Qualification and defect classification faculty."""

    def __init__(self, event_bus: EventBus):
        self._bus = event_bus

    def qualify(self, subject: str, test_results: list[TestResult],
                defect_threshold: DefectClass = DefectClass.MAJOR) -> Qualification:
        """Qualify a subject based on test results."""
        all_passed = all(t.passed for t in test_results)
        failed_tests = [t for t in test_results if not t.passed]

        # Determine defects from failed tests
        defects = []
        for t in failed_tests:
            if t.details and "defect_class" in t.details:
                try:
                    defects.append(DefectClass(t.details["defect_class"]))
                except ValueError:
                    defects.append(DefectClass.MAJOR)
            else:
                defects.append(DefectClass.MAJOR)

        # Determine qualification result
        if all_passed:
            result = QualificationResult.PASS
        elif any(d in [DefectClass.CRITICAL, DefectClass.MAJOR] for d in defects):
            if any(d == DefectClass.CRITICAL for d in defects):
                result = QualificationResult.FAIL
            elif defect_threshold == DefectClass.CRITICAL:
                result = QualificationResult.CONDITIONAL
            else:
                result = QualificationResult.FAIL
        else:
            result = QualificationResult.CONDITIONAL

        qualification = Qualification(
            subject=subject,
            result=result,
            test_results=test_results,
            defects=defects,
            notes=f"{len(test_results)} tests, {len(failed_tests)} failed, {len(defects)} defects",
        )

        # Emit event
        evt = Event(
            kind=EventKind.QUALIFIED,
            subject=subject,
            payload={
                "result": result.value,
                "test_results": [{"name": t.name, "passed": t.passed} for t in test_results],
                "defects": [d.value for d in defects],
                "notes": qualification.notes,
            },
            source_faculty="bestiary",
        )
        self._bus.publish(evt)

        return qualification


    def project_encounter(self, *, invariant, scope, evidence_ref, inference_ref, observed_defect):
        """Separate a violated invariant's identity from a particular occurrence.

        Caller independently replays the evidence. A shared symptom is not a
        proven shared causal mechanism or permanently resolved defect.
        """
        import hashlib,json
        if not all(type(x) is str and x for x in (invariant,scope,observed_defect)):
            raise ValueError("Explicit observed invariant and scope required")
        for r in (evidence_ref,inference_ref):
            if type(r) is not dict or set(r)!={"sha256","bytes"}:
                raise ValueError("Exact evidence reference required")
        def digest(x):
            return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),
                ensure_ascii=True,allow_nan=False).encode()).hexdigest()
        pattern={"invariant":invariant,"scope":scope}
        occurrence={"pattern_sha256":digest(pattern),"evidence_ref":evidence_ref,
                    "inference_ref":inference_ref,"observed_defect":observed_defect}
        return {"pattern":pattern,"pattern_sha256":digest(pattern),"occurrence":occurrence,
                "occurrence_sha256":digest(occurrence),"classification":"OBSERVED_INVARIANT_VIOLATION",
                "causal_mechanism":"NOT_ESTABLISHED_BY_SYMPTOM","permanent_resolution":"NOT_ESTABLISHED"}

    def classify_defect(self, subject: str, defect_class: DefectClass,
                        description: str) -> Qualification:
        """Classify a defect without full test suite."""
        test_result = TestResult(
            name=f"defect_classification_{defect_class.value}",
            passed=False,
            details={"defect_class": defect_class.value, "description": description},
        )
        return self.qualify(subject, [test_result])


def create_bestiary(event_bus: EventBus) -> Bestiary:
    """Factory for creating a Bestiary instance."""
    return Bestiary(event_bus)


__all__ = [
    "DefectClass",
    "QualificationResult",
    "TestResult",
    "Qualification",
    "Bestiary",
    "create_bestiary",
]
