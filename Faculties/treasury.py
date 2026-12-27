"""Treasury — ledger accounting and asset tracking.

Tracks resource allocation, credit, and asset state. Does not authorize
spending — only accounts and reports. No authority — only ledgers.
"""
from dataclasses import dataclass
from typing import Any
from Core.events import Event, EventKind, EventBus


@dataclass(frozen=True, slots=True)
class LedgerEntry:
    """A single ledger entry."""
    account: str
    amount: int  # Signed integer (credits positive, debits negative)
    kind: str  # "credit", "debit", "transfer", "adjustment"
    reference: str  # Event ID or work subject
    metadata: dict | None = None


@dataclass(frozen=True, slots=True)
class AccountState:
    """Current state of an account."""
    account: str
    balance: int
    entries: list[LedgerEntry]


# Source-derived R095 and capability-overlay arithmetic; no historic module initialization.
from fractions import Fraction as F
from itertools import product

def _forecast_closure(nodes: dict, initial: set[str]) -> set[str]:
    """Conservative monotone AND/OR closure. Unproven leaf nodes never auto-enable."""
    known = set(initial)
    if not known.issubset(nodes):
        raise ValueError("UNKNOWN_INITIAL_CAPABILITY")
    while True:
        additions = set()
        for key, node in nodes.items():
            if key in known:
                continue
            req = node["requires"]
            # Root candidates never arise solely because requirements are empty.
            if not req["all"] and not req["any"]:
                continue
            if not all(dep in known for dep in req["all"]):
                continue
            if any(not any(dep in known for dep in group) for group in req["any"]):
                continue
            additions.add(key)
        if not additions:
            break
        known.update(additions)
    return known

def _forecast_need(ok,why):
 if not ok:raise ValueError(why)

def _forecast_posterior(success_ids,failure_ids):
 s=set(success_ids);f=set(failure_ids);_forecast_need(not s&f,'OUTCOME_CONFLICT')
 return F(1+len(s),2+len(s)+len(f))

def _forecast_independent(roots,prob):
 _forecast_need(set(roots)==set(prob) and len(set(roots))==len(roots),'ROOT_IDS')
 for k in roots:_forecast_need(0<=prob[k]<=1,'PROBABILITY_RANGE')
 for bits in product((False,True),repeat=len(roots)):
  weight=F(1);known=set()
  for k,on in zip(roots,bits):
   weight*=prob[k] if on else 1-prob[k]
   if on:known.add(k)
  if weight:yield known,weight

def _forecast_estimate(nodes,roots,benefit_weights,joint):
 _forecast_need(set(roots)<=set(nodes) and set(benefit_weights)<=set(nodes) and not set(roots)&set(benefit_weights),'GRAPH_SCOPE')
 _forecast_need(all(v>0 for v in benefit_weights.values()),'POSITIVE_BENEFIT_WEIGHTS')
 for k,n in nodes.items():
  deps=set(n['requires']['all'])|{x for group in n['requires']['any'] for x in group}
  _forecast_need(deps<=set(nodes),'UNKNOWN_DEPENDENCY:'+k)
 total=F(0);complete=F(0);prob={k:F(0) for k in benefit_weights};scenarios=0
 for known,weight in joint:
  _forecast_need(set(known)<=set(roots) and weight>=0,'INVALID_SCENARIO')
  total+=weight;scenarios+=1;active=_forecast_closure(nodes,set(known))
  for k in benefit_weights:
   if k in active:prob[k]+=weight
  if set(benefit_weights)<=active:complete+=weight
 _forecast_need(total==1,'SCENARIO_MASS_NOT_ONE')
 gross=sum((prob[k]*benefit_weights[k] for k in prob),F(0))
 maxv=sum(benefit_weights.values(),F(0))
 return {'probabilities':{k:str(v) for k,v in prob.items()},'expected_distinct_value':str(gross),'maximum_value':str(maxv),'normalized_estimate_0_100':str(100*gross/maxv),'complete_unlock_probability':str(complete),'scenarios':scenarios,'confirmed_realized_value':None}

# Exact recovered Soul/Glory pure arithmetic (R002 A18C6BA7E209A49B).
def _glory_points_from_qualified_snapshot(attainments,point_values,scope):
    """Pure arithmetic over independently verified, current attainment identities.
    This function does NOT qualify the input. A selected effect/valuation reader
    must establish the evidence; untrusted flags are not an authorization.
    """
    if type(scope) is not str or not scope or type(point_values) is not dict:
        raise ValueError("GLORY_INPUT_SCHEMA")
    if any(type(k) is not str or not k or type(v) not in (int, float) or v < 0
           for k,v in point_values.items()):
        raise ValueError("GLORY_VALUATION_SCHEMA")

    # Expanded quantization: support tiers from apprentice to legendary
    # R239: point values map attainment significance to glory credit
    _GLORY_TIERS = {
        'apprentice': 1,      # R239: basic capability demonstration
        'practitioner': 5,    # R239: independent operation
        ' specialist': 15,    # R239: expert domain knowledge
        'master': 35,         # R239: synthesis innovation
        'grandmaster': 70,    # R239: paradigm shift
        'legendary': 150,     # R240: sector-redefining breakthrough
    }
    distinct={}
    for row in attainments:
        if type(row) is not dict or set(row)!={"scope","attainment_id","value_id","active"}:
            raise ValueError("GLORY_ATTAINMENT_SCHEMA")
        if row["scope"]!=scope or type(row["active"]) is not bool or any(
                type(row[k]) is not str or not row[k] for k in ("attainment_id","value_id")):
            raise ValueError("GLORY_SCOPE_OR_IDENTITY")
        key=row["attainment_id"]
        if key in distinct and distinct[key]!=row:
            raise ValueError("GLORY_CONFLICTING_ATTAINMENT")
        distinct[key]=dict(row)
    active=[v for k,v in sorted(distinct.items()) if v["active"]]
    pending=[v["attainment_id"] for v in active if v["value_id"] not in point_values]
    credited=[v["attainment_id"] for v in active if v["value_id"] in point_values]
    return {"scope":scope,"distinct_active_attainments":len(active),
            "valued_subtotal":sum(point_values[v["value_id"]] for v in active
                                  if v["value_id"] in point_values),
            "glory_points":None if pending else sum(point_values[v["value_id"]] for v in active),
            "credited_attainment_ids":credited,"pending_valuation_ids":pending,
            "retired_attainment_ids":[k for k,v in sorted(distinct.items()) if not v["active"]],
            "arithmetic_only":True,"creates_grant":False}

class Treasury:
    """Ledger accounting faculty."""

    def __init__(self, event_bus: EventBus):
        self._bus = event_bus
        self._ledger: dict[str, list[LedgerEntry]] = {}

    def credit(self, account: str, amount: int, reference: str,
               metadata: dict | None = None) -> LedgerEntry:
        """Record a credit to an account."""
        entry = LedgerEntry(
            account=account,
            amount=abs(amount),
            kind="credit",
            reference=reference,
            metadata=metadata,
        )
        self._ledger.setdefault(account, []).append(entry)
        return entry

    def debit(self, account: str, amount: int, reference: str,
              metadata: dict | None = None) -> LedgerEntry:
        """Record a debit from an account."""
        entry = LedgerEntry(
            account=account,
            amount=-abs(amount),
            kind="debit",
            reference=reference,
            metadata=metadata,
        )
        self._ledger.setdefault(account, []).append(entry)
        return entry

    def transfer(self, from_account: str, to_account: str, amount: int,
                 reference: str, metadata: dict | None = None) -> tuple[LedgerEntry, LedgerEntry]:
        """Transfer between accounts."""
        debit_entry = self.debit(from_account, amount, reference, metadata)
        credit_entry = self.credit(to_account, amount, reference, metadata)
        return (debit_entry, credit_entry)

    def balance(self, account: str) -> int:
        """Get current balance of an account."""
        entries = self._ledger.get(account, [])
        return sum(e.amount for e in entries)

    def state(self, account: str) -> AccountState:
        """Get full account state."""
        entries = self._ledger.get(account, [])
        return AccountState(
            account=account,
            balance=sum(e.amount for e in entries),
            entries=entries,
        )


    def project_unvalued_attainments(self, observations, *, scope):
        """Read-only distinct evidence-bound attainments, no new points ledger.

        The caller establishes scoped observed effects. Repeated references
        cannot create additional attainment. Valuation and credit remain
        unknown rather than inferred from a review, replay or repair.
        """
        import hashlib,json
        if type(scope) is not str or not scope:raise ValueError("Scope required")
        rows={}
        for row in observations:
            if (set(row)!={"kind","outcome_ref","disposition"} or
                type(row["outcome_ref"]) is not dict or
                set(row["outcome_ref"])!={"sha256","bytes"}):
                raise ValueError("Exact scoped attainment evidence required")
            body={"scope":scope,"kind":row["kind"],"outcome_ref":row["outcome_ref"]}
            ident=hashlib.sha256(json.dumps(body,sort_keys=True,separators=(",",":"),
                ensure_ascii=True).encode()).hexdigest()
            item={**body,"disposition":row["disposition"],"attainment_sha256":ident,
                  "valuation":None,"glory_credit":"NOT_ESTABLISHED"}
            if ident in rows and rows[ident]!=item:raise ValueError("Conflicting attainment")
            rows[ident]=item
        return {"scope":scope,"attainments":[rows[k] for k in sorted(rows)],
                "distinct_observed_attainments":len(rows),"glory_balance":None,
                "new_glory_points_from_projection":0,"valuation_status":"NOT_SOURCE_QUALIFIED",
                "authority_effect":"NONE"}


    def prospective_probability(self, success_ids, failure_ids):
        """R095 exact Beta(1,1) update on caller-qualified distinct outcomes."""
        if not all(type(v) in (list,tuple) and all(type(x) is str and x for x in v) for v in (success_ids,failure_ids)):
            raise ValueError("Explicit comparable outcome identities required")
        return str(_forecast_posterior(success_ids,failure_ids))

    def estimate_prospective(self, nodes, roots, benefit_weights, *,
                             independent_probabilities=None, joint_scenarios=None):
        """Original R095 prospective benefit calculation, exact rational arithmetic.

        Independence is an explicit assumption. Neither forecast nor closure
        constitutes a demonstrated unlock, an owner value, Glory or permission.
        Unknown outcomes are not failures. No artificial graph-size limit.
        """
        def rational(x):
            if type(x) not in (int,str):raise ValueError("Exact integer or rational string required")
            return F(x)
        if type(nodes) is not dict or not nodes or type(roots) is not list or not roots:
            raise ValueError("Explicit graph and root events required")
        if any(type(k) is not str or not k for k in nodes) or len(set(roots))!=len(roots):
            raise ValueError("Distinct graph identities required")
        for node in nodes.values():
            req=node["requires"]
            if type(req["all"]) is not list or type(req["any"]) is not list or any(type(g) is not list or not g for g in req["any"]):
                raise ValueError("Explicit AND/OR prerequisites required")
        if type(benefit_weights) is not dict or not benefit_weights:
            raise ValueError("Explicit prospective benefit weights required")
        weights={k:rational(v) for k,v in benefit_weights.items()}
        if (independent_probabilities is None)==(joint_scenarios is None):
            raise ValueError("Select exactly one explicit probability model")
        if independent_probabilities is not None:
            prob={k:rational(v) for k,v in independent_probabilities.items()}
            joint=_forecast_independent(roots,prob)
            assumption="DECLARED_CONDITIONAL_INDEPENDENCE"
        else:
            if type(joint_scenarios) is not list or not joint_scenarios:
                raise ValueError("Explicit joint scenarios required")
            joint=((set(row["known"]),rational(row["weight"])) for row in joint_scenarios)
            assumption="DECLARED_JOINT_SCENARIOS"
        result=_forecast_estimate(nodes,roots,weights,joint)
        return {"result":result,"assumption":assumption,
                "value_namespace":"PROSPECTIVE_DISTINCT_BENEFIT_UNITS",
                "owner_numeric_merit":None,"glory_credit":None,"authority_effect":"NONE"}


    def glory_tier(self, value_id: str) -> str:
        """Map a value_id to a glory tier name."""
        tiers = {
            'apprentice': 1,
            'practitioner': 5,
            'specialist': 15,
            'master': 35,
            'grandmaster': 70,
            'legendary': 150,
        }
        for tier_name, points in tiers.items():
            if value_id == tier_name or str(value_id) == str(points):
                return tier_name
        return 'unranked'

    def project_realized_glory(self, attainments, point_values, *, scope):
        """Pure scoped arithmetic; inputs must be independently qualified.

        Do not treat unknown valuation as zero or a historical point as a
        new credit. Never changes the existing accounting ledger.
        """
        return _glory_points_from_qualified_snapshot(attainments,point_values,scope)

    def all_accounts(self) -> dict[str, int]:
        """Get balances for all accounts."""
        return {acc: self.balance(acc) for acc in self._ledger}


def create_treasury(event_bus: EventBus) -> Treasury:
    """Factory for creating a Treasury instance."""
    return Treasury(event_bus)


__all__ = [
    "LedgerEntry",
    "AccountState",
    "Treasury",
    "create_treasury",
]
