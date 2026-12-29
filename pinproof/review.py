"""One decision path for the CLI, the desktop view and their exports."""

from .audit import audit, report
from .intent import check_intent


def compare(old, new, plan=None, strict_names=False):
    findings = audit(old, new, strict_names=strict_names)
    data = report(old, new, findings, strict_names)
    if plan is not None:
        intent = check_intent(old, new, plan)
        data["intent"] = intent
        data["status"] = "review" if intent["missing"] or intent["unexpected"] else "pass"
    return findings, data
