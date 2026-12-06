"""Rule helpers: the indicator catalogue, rule operators and plain-English rule text (SPEC §8.2, §10)."""

from fastapi import APIRouter, HTTPException

from app.analytics import indicators, rules

router = APIRouter()


@router.get("/indicators")
def list_indicators() -> list[dict]:
    return indicators.catalogue()


@router.get("/rules/ops")
def list_ops() -> list[dict]:
    return [{"name": o.name, "words": o.words} for o in rules.OPS.values()]


@router.post("/rules/describe")
def describe_rule(rule: dict) -> dict:
    try:
        r = rules.validate_rule(rule)
    except rules.RuleError as e:
        raise HTTPException(400, str(e)) from None
    return {"text": rules.describe(r), "uses_fundamentals": rules.uses_fundamentals(r)}
